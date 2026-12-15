"""Attendance's share of a round's review, as the hook the builder hands results' change types
(#439, slice 2, plan 2.6).

`AttendanceAfterReview`, in `leaguebot.attendance.services.hooks.attendance_after_review`, is built once
by the entry point and handed the placement service, the team-role service and the lineup
poster. Results' change types call it; it calls
attendance's own functions. These tests run the real hook against a database built by the
migrations, where the queued tests of the approvals (`tests/results/test_report_approval_change.py`,
`test_amendment_stage_changes.py`) drive a double of it.

Four rules this holds to.

**Each method checks attendance's switch itself, and does nothing while it is off**
(architecture.md, "How modules and core fit together"). The writers read it on the connection
they are handed.

**The writers write on the save they are handed and commit nothing**, so the round's attendance
lands with the penalties and points or not at all ("Whole approval fails"). An amendment's
recalculation rebuilds the amended round's attended flags in both directions (FR-028): a driver the
correction removes is marked absent. The league chose the correction over the driver's favour; do
not "fix" this to the upgrade-only recording.

**A sanction is one driver's, and one that does not apply raises** ("Each sanction is a job"):
autosack supersedes autoreserve (FR-025), a driver already signed off is not owed one, a driver in
the reserve team is owed an autosack but never an autoreserve (attendance spec), and a division with
no reserve team is a failure of the autoreserve, not a sanction passed over. The placement service, the team-role service and the
lineup poster are the ones handed in, never the bot's.

**A sheet Discord refuses raises**, for the queue to stop on and retry, rather than being put on
the old retry queue (defect 4).

**A sanction is checked, saved and has its roles changed in three calls** (#439 slice 8, Part C):
an autoreserve's move is checked before it is saved; the save writes on the connection handed and
names the roles to change; the role change raises where Discord refuses or cannot fetch the
driver, passes over a driver who left, changes only what the driver is no longer or now entitled
to, and acts even once attendance is off (owner, check 1).
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from leaguebot.attendance.services.hooks.attendance_after_review import sanction_card_texts
from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.results.services.review.review_state import StagedPardon
from tests.support.change_queue import http_error, in_a_job
from tests.support.switches import answer_switch


NOW = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)
SEASON_ID = 51
DIVISION_ID = 61
OTHER_DIVISION_ID = 62
AMENDED_ROUND = 3
LATEST_ROUND = 7
#: A round of division Pro still to run after round 7, so that round 7 is not the division's last
#: round, where no sanction applies (#722).
UPCOMING_ROUND = 8
ATTENDANCE_CHANNEL = 7400
OLD_SHEET = 7401
#: Full-time drivers of team Alpha, and the one in the reserve team; each profile's Discord id
#: is its own number.
LEWIS, MAX, STAND_IN = 101, 103, 102
BOT_USER_ID = 9999
#: The roles of division Pro, of team Alpha and of the Reserve team.
PRO_ROLE, ALPHA_ROLE, RESERVE_ROLE = 555, 700, 701

async def _db(tmp_path, *, attendance: bool = True, autoreserve: int | None = 10,
              autosack: int | None = 20, reserve_team: bool = True) -> str:
    """Season 51's division 61 (Pro): team Alpha seats Lewis and Max full-time, the Reserve team
    (where *reserve_team*) seats a stand-in. Rounds 3 and 7 are final and round 8 is still to run;
    round 3's Feature Race classified Max alone. The attendance channel holds the sheet posted earlier. Every
    placement is confirmed, and team Alpha and the Reserve team each have a role."""
    db_path = os.path.join(str(tmp_path), "after_review.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO attendance_config (id, module_enabled, autoreserve_threshold, "
            "autosack_threshold) VALUES (1, ?, ?, ?)",
            (int(attendance), autoreserve, autosack),
        )
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status) "
            "VALUES (?, 6, '2026-01-01', 'ACTIVE')",
            (SEASON_ID,),
        )
        for division_id, name, tier in ((DIVISION_ID, "Pro", 1), (OTHER_DIVISION_ID, "Am", 2)):
            await db.execute(
                "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
                "VALUES (?, ?, ?, ?, 555)",
                (division_id, SEASON_ID, name, tier),
            )
        await db.execute(
            "INSERT INTO attendance_division_config (division_id, attendance_channel_id, "
            "attendance_message_id) VALUES (?, ?, ?)",
            (DIVISION_ID, str(ATTENDANCE_CHANNEL), str(OLD_SHEET)),
        )
        for round_id, number in ((AMENDED_ROUND, 3), (LATEST_ROUND, 7)):
            await db.execute(
                "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
                "scheduled_at, status) VALUES (?, ?, ?, 'NORMAL', 'Silverstone', "
                "'2026-02-01T18:00:00+00:00', 'FINAL')",
                (round_id, DIVISION_ID, number),
            )
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at, status) VALUES (?, ?, 8, 'NORMAL', 'Silverstone', "
            "'2026-12-01T18:00:00+00:00', 'NOT_RUN')",
            (UPCOMING_ROUND, DIVISION_ID),
        )
        await db.execute(
            "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, is_reserve) "
            "VALUES (10, ?, 'Alpha', 'Alpha', 2, 0)",
            (DIVISION_ID,),
        )
        if reserve_team:
            await db.execute(
                "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, "
                "is_reserve) VALUES (11, ?, 'Reserve', 'Reserve', 6, 1)",
                (DIVISION_ID,),
            )
        seats = [(20, 10, 1, LEWIS), (21, 10, 2, MAX)]
        if reserve_team:
            seats.append((22, 11, 1, STAND_IN))
        for seat_id, team_id, number, profile in seats:
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
                "VALUES (?, ?, 'ASSIGNED')",
                (profile, str(profile)),
            )
            await db.execute(
                "INSERT INTO team_seats (id, team_instance_id, seat_number, driver_profile_id) "
                "VALUES (?, ?, ?, ?)",
                (seat_id, team_id, number, profile),
            )
            await db.execute(
                "INSERT INTO driver_season_assignments (driver_profile_id, season_id, "
                "division_id, team_seat_id, committed) VALUES (?, ?, ?, ?, 1)",
                (profile, SEASON_ID, DIVISION_ID, seat_id),
            )
        for team, role in (("Alpha", ALPHA_ROLE), ("Reserve", RESERVE_ROLE)):
            await db.execute(
                "INSERT INTO team_role_configs (team_name, role_id, updated_at) VALUES (?, ?, '2031-03-04T05:06:07+00:00')", (team, role)
            )
        session = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status, "
            "config_name) VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE', 'Standard')",
            (AMENDED_ROUND, DIVISION_ID),
        )
        await db.execute(
            "INSERT INTO race_session_results (session_result_id, driver_user_id, "
            "team_instance_id, finishing_position, outcome, base_time_ms, points_awarded, "
            "driver_profile_id) VALUES (?, ?, 10, 1, 'CLASSIFIED', 3600000, 25, ?)",
            (session.lastrowid, MAX, MAX),
        )
        await db.commit()
    return db_path


async def _totals(db_path: str, round_id: int, totals: dict[int, int]) -> None:
    """Each profile in *totals* attended *round_id* with that running total."""
    async with get_connection(db_path) as db:
        for profile, total in totals.items():
            await db.execute(
                "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
                "rsvp_status, attended, total_points_after) VALUES (?, ?, ?, 'ACCEPTED', 1, ?)",
                (round_id, DIVISION_ID, profile, total),
            )
        await db.commit()


def _sheet_channel() -> Any:
    channel = MagicMock()
    channel.id = ATTENDANCE_CHANNEL
    channel.send = AsyncMock(return_value=MagicMock(id=7402))
    channel.fetch_message = AsyncMock(return_value=MagicMock(delete=AsyncMock()))
    return channel


def _bot(db_path: str, *, attendance: bool = True, channel: Any = None,
         guild: Any = None) -> Any:
    """A bot double whose own placement service, team-role service and lineup poster refuse every
    call: the hook is to use the ones it is handed. Every channel it reaches is *channel*; the
    league's server is *guild*."""
    channel = channel or _sheet_channel()
    guild = guild or MagicMock()
    guild.get_channel = MagicMock(return_value=channel)
    bot = MagicMock()
    bot.db_path = db_path
    bot.user = MagicMock(id=BOT_USER_ID)
    bot.get_guild = MagicMock(return_value=guild)
    bot.config_service.get_league_server_id = AsyncMock(return_value=1)
    bot.league_settings = bot.config_service
    bot.guilds = [guild]
    bot.get_channel = MagicMock(return_value=channel)
    bot.fetch_channel = AsyncMock(return_value=channel)
    bot.output_router.post_log = AsyncMock(return_value=None)
    answer_switch(bot.module_service, "attendance", attendance)
    answer_switch(bot.module_service, "images", False)
    bot.placement_service = MagicMock(side_effect=AssertionError("the bot's placement service"))
    for name in ("sack_driver", "move_driver", "sack_on", "move_on", "guard_move",
                 "driver_role_ids"):
        setattr(bot.placement_service, name,
                AsyncMock(side_effect=AssertionError("the bot's placement service")))
    bot.team_role_service = MagicMock(side_effect=AssertionError("the bot's team-role service"))
    for name in ("grant_roles", "revoke_roles"):
        setattr(bot.team_role_service, name,
                AsyncMock(side_effect=AssertionError("the bot's team-role service")))
    bot.lineup_poster = MagicMock(side_effect=AssertionError("the bot's lineup poster"))
    for name in ("refresh_lineup", "_refresh_lineup_post"):
        setattr(bot.lineup_poster, name,
                AsyncMock(side_effect=AssertionError("the bot's lineup poster")))
    return bot


def _placement() -> Any:
    placement = MagicMock()
    for name in ("sack_driver", "move_driver"):
        setattr(placement, name, AsyncMock(return_value=None))
    return placement


def _lineups() -> Any:
    """A lineup poster double whose posting does nothing."""
    lineups = MagicMock()
    lineups.refresh_lineup = AsyncMock(return_value=None)
    return lineups


def _real_placement(db_path: str) -> Any:
    """The placement service the entry point builds, on the test's database."""
    from leaguebot.core.services.drivers.placement_service import PlacementService

    return PlacementService(db_path)


def _real_roles(db_path: str) -> Any:
    """The team-role service the entry point builds, on the test's database."""
    from leaguebot.core.services.drivers.team_role_service import TeamRoleService

    return TeamRoleService(db_path)


def _role_guild(held: tuple[int, ...] = (), *, gone: tuple[int, ...] = (),
                fetch_fails: Exception | None = None, refuses: Exception | None = None) -> Any:
    """The league's server, holding the roles of Pro, Alpha and the Reserve team save those
    *gone*. Its one member holds the roles *held*; fetching them raises *fetch_fails*, and a
    role change raises *refuses*, where given."""
    roles = {}
    for role_id in (PRO_ROLE, ALPHA_ROLE, RESERVE_ROLE):
        if role_id not in gone:
            role = MagicMock()
            role.id = role_id
            roles[role_id] = role
    member = MagicMock()
    member.roles = [roles[r] for r in held if r in roles]
    member.add_roles = AsyncMock(side_effect=refuses)
    member.remove_roles = AsyncMock(side_effect=refuses)
    guild = MagicMock()
    guild.id = 1
    guild.get_role = MagicMock(side_effect=roles.get)
    guild.get_member = MagicMock(return_value=None)
    guild.fetch_member = AsyncMock(return_value=member, side_effect=fetch_fails)
    guild.member = member
    guild.roles_by_id = roles
    return guild


def _role_ids(call: Any) -> set[int]:
    """The ids of the roles a role change was asked for."""
    return {role.id for role in call.args}


async def _sacked(db_path: str, profile: int) -> None:
    """*profile*'s autosack, as saved: back to Not Signed Up, seat and placement gone."""
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE driver_profiles SET current_state = 'NOT_SIGNED_UP' WHERE id = ?", (profile,)
        )
        await db.execute("UPDATE team_seats SET driver_profile_id = NULL WHERE driver_profile_id = ?",
                         (profile,))
        await db.execute("DELETE FROM driver_season_assignments WHERE driver_profile_id = ?",
                         (profile,))
        await db.commit()


async def _moved_to_reserve(db_path: str, profile: int) -> None:
    """*profile*'s autoreserve, as saved: their Alpha seat freed, a Reserve seat taken."""
    async with get_connection(db_path) as db:
        await db.execute("UPDATE team_seats SET driver_profile_id = NULL WHERE driver_profile_id = ?",
                         (profile,))
        await db.execute(
            "INSERT INTO team_seats (id, team_instance_id, seat_number, driver_profile_id) "
            "VALUES (23, 11, 2, ?)",
            (profile,),
        )
        await db.execute(
            "UPDATE driver_season_assignments SET team_seat_id = 23 WHERE driver_profile_id = ?",
            (profile,),
        )
        await db.commit()


async def _state(db_path: str, profile: int) -> tuple[str, int]:
    """*profile*'s state and the number of their placements, as committed."""
    async with get_connection(db_path) as db:
        row = await (await db.execute(
            "SELECT current_state FROM driver_profiles WHERE id = ?", (profile,)
        )).fetchone()
        placed = await (await db.execute(
            "SELECT COUNT(*) FROM driver_season_assignments WHERE driver_profile_id = ?",
            (profile,),
        )).fetchone()
    return row["current_state"], placed[0]


def _hook(bot: Any, placement: Any, **handed: Any) -> Any:
    """Attendance's hook for *bot*, handed *placement* and, where given, the team-role service
    (``roles``) and the lineup poster (``lineups``)."""
    from leaguebot.attendance.services.hooks.attendance_after_review import AttendanceAfterReview

    return AttendanceAfterReview(bot, placement, **handed)


def _by_profile(candidates: list[dict[str, Any]]) -> dict[int, str]:
    return {c["driver_profile_id"]: c["sanction"] for c in candidates}


async def test_a_driver_over_both_thresholds_is_owed_an_autosack_and_not_an_autoreserve(
    tmp_path,
):
    """FR-025: autosack supersedes autoreserve; a driver over the autoreserve threshold alone is
    owed an autoreserve."""
    db_path = await _db(tmp_path)
    await _totals(db_path, LATEST_ROUND, {LEWIS: 25, MAX: 12})

    candidates = await _hook(_bot(db_path), _placement()).sanction_candidates(
        LATEST_ROUND, DIVISION_ID
    )

    assert _by_profile(candidates) == {LEWIS: "AUTOSACK", MAX: "AUTORESERVE"}
    assert {c["driver_user_id"] for c in candidates} == {LEWIS, MAX}


#: Who of the reserve team is owed a sanction: each case is ``(autoreserve, autosack, the case's
#: drivers and totals, the sanction each driver owed it is owed and the other divisions it
#: reaches)``.
RESERVE_TEAM_CASES = [
    # The stand-in, in Pro's Reserve team and full-time in Am, is over the auto-sack limit and
    # owed it like anyone else, reaching Am too; Lewis, over it too but signed off, is not.
    pytest.param(10, 20, "stand-in-over-the-autosack-limit",
                 {STAND_IN: ("AUTOSACK", [OTHER_DIVISION_ID])},
                 marks=pytest.mark.xfail(strict=True, reason=(
                     "#840: a Reserve-team driver is never owed an autosack"
                 )), id="reserve-team-driver-over-the-autosack-limit"),
    # Auto-reserve alone: the stand-in is in the Reserve team already, and owed nothing.
    pytest.param(10, None, "stand-in-over-the-autoreserve-limit", {},
                 id="reserve-team-driver-over-the-autoreserve-limit"),
    # Max, moved to Reserve at an earlier round, stands over a later auto-sack limit though he
    # earned no point since; he is sacked like anyone else.
    pytest.param(None, 10, "max-moved-to-reserve-earlier", {MAX: ("AUTOSACK", [])},
                 marks=pytest.mark.xfail(strict=True, reason=(
                     "#840: a driver already moved to Reserve is never owed an autosack"
                 )), id="driver-moved-to-reserve-earlier-over-the-autosack-limit"),
]


@pytest.mark.parametrize("autoreserve,autosack,case,owed", RESERVE_TEAM_CASES)
async def test_a_reserve_team_driver_is_owed_an_autosack_but_never_an_autoreserve(
    tmp_path, autoreserve, autosack, case, owed,
):
    """Owner's decision (#840): a driver in the Reserve team is exempt from the auto-reserve
    only. Pro's rounds 3 and 7 are final and round 8 is still to run; the auto-reserve and
    auto-sack limits are as given. In one case the stand-in (Pro's Reserve team, and full-time in
    team Bravo of division Am) has 25 points at round 7 and Lewis, signed off, 25 too; in another the stand-in has 15; in the last Max was
    moved to Reserve at round 3 (his row there marks it) and has 12 at round 7. Asked who is owed
    a sanction for round 7, attendance names each driver owed with the sanction given and the
    other divisions it reaches, each candidate saying the driver is in the Reserve team and
    naming round 7 as the round judged; a signed-off driver is never named."""
    db_path = await _db(tmp_path, autoreserve=autoreserve, autosack=autosack)
    if case == "stand-in-over-the-autosack-limit":
        await _totals(db_path, LATEST_ROUND, {LEWIS: 25, STAND_IN: 25})
        async with get_connection(db_path) as db:
            await db.execute(
                "UPDATE driver_profiles SET current_state = 'NOT_SIGNED_UP' WHERE id = ?", (LEWIS,)
            )
            await db.execute(
                "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, "
                "is_reserve) VALUES (12, ?, 'Bravo', 'Bravo', 2, 0)",
                (OTHER_DIVISION_ID,),
            )
            await db.execute(
                "INSERT INTO team_seats (id, team_instance_id, seat_number, driver_profile_id) "
                "VALUES (24, 12, 1, ?)",
                (STAND_IN,),
            )
            await db.execute(
                "INSERT INTO driver_season_assignments (driver_profile_id, season_id, "
                "division_id, team_seat_id, committed) VALUES (?, ?, ?, 24, 1)",
                (STAND_IN, SEASON_ID, OTHER_DIVISION_ID),
            )
            await db.commit()
    elif case == "stand-in-over-the-autoreserve-limit":
        await _totals(db_path, LATEST_ROUND, {STAND_IN: 15})
    else:
        await _moved_to_reserve(db_path, MAX)
        await _totals(db_path, AMENDED_ROUND, {MAX: 6})
        await _totals(db_path, LATEST_ROUND, {MAX: 12})
        async with get_connection(db_path) as db:
            await db.execute(
                "UPDATE driver_round_attendance SET sanction = 'AUTORESERVE' "
                "WHERE round_id = ? AND driver_profile_id = ?",
                (AMENDED_ROUND, MAX),
            )
            await db.commit()

    candidates = await _hook(_bot(db_path), _placement()).sanction_candidates(
        LATEST_ROUND, DIVISION_ID
    )

    assert {
        c["driver_profile_id"]: (c["sanction"], c["other_divisions"]) for c in candidates
    } == owed
    for candidate in candidates:
        assert candidate["reserve"] is True
        assert candidate["judged_round_id"] == LATEST_ROUND


#: A driver's total against the two thresholds, and what they are owed: each case is
#: ``(autoreserve, autosack, Lewis's total at round 7, whether attendance has a config row,
#: the sanction Lewis is owed or None)``.
THRESHOLD_CASES = {
    # No configuration row at all is not a row of zeroes, and owes nobody anything.
    "no-configuration": (10, 20, 99, False, None),
    # FR-027: a league that wants the points but not the automatic consequences.
    "thresholds-unset": (None, None, 500, True, None),
    # A threshold of zero means "never", not "every driver on the grid at once".
    "thresholds-zero": (0, 0, 500, True, None),
    "below-both": (10, 20, 9, True, None),
    # At, not past: the twentieth point is the one that sacks.
    "at-the-autosack-threshold": (None, 20, 20, True, "AUTOSACK"),
    "one-short-of-the-autosack-threshold": (None, 20, 19, True, None),
    # A total nobody calculated is not read as a total to sanction on.
    "no-total-recorded": (1, None, None, True, None),
}


@pytest.mark.parametrize(
    "autoreserve,autosack,total,configured,owed",
    list(THRESHOLD_CASES.values()), ids=list(THRESHOLD_CASES),
)
async def test_who_is_owed_a_sanction_turns_on_the_thresholds_and_the_total_recorded(
    tmp_path, autoreserve, autosack, total, configured, owed,
):
    """Lewis, full-time in Pro, has the given attendance total after round 7, against the given
    auto-reserve and auto-sack thresholds (or no attendance configuration at all). He is owed the
    sanction given, and nothing where none is given. These are the threshold rules
    `/attendance sync` and a round's review share, as the old sync's run pinned them."""
    db_path = await _db(tmp_path, autoreserve=autoreserve, autosack=autosack)
    await _totals(db_path, LATEST_ROUND, {LEWIS: total})
    if not configured:
        async with get_connection(db_path) as db:
            await db.execute("DELETE FROM attendance_config")
            await db.commit()

    candidates = await _hook(_bot(db_path), _placement()).sanction_candidates(
        LATEST_ROUND, DIVISION_ID
    )

    assert _by_profile(candidates) == ({} if owed is None else {LEWIS: owed})


#: The round-judged rule's cases: ``(round 7's status, round 8's status, Lewis's totals by round,
#: the subject round, the sanction Lewis is owed or None)``. Rounds 3, 7 and 8 are Pro's, round 3
#: always final; auto-reserve is at 10 and auto-sack at 20.
ROUND_JUDGED_CASES = [
    # Mid-season a correction to round 3 is judged at the latest approved round, 7; a round
    # awaiting its appeals' verdicts is approved, and round 8 still to race keeps 7 from being
    # the last.
    pytest.param("AWAITING_APPEAL_VERDICTS", "AWAITING_REPORT_VERDICTS", {3: 5, 7: 12}, 3,
                 "AUTORESERVE", id="mid-season-judged-at-the-latest-approved-round"),
    # The subject is the division's last round: nobody is sanctioned, though Lewis was over the
    # limit at round 7 already.
    pytest.param("FINAL", "FINAL", {3: 5, 7: 12, 8: 14}, 8, None,
                 id="the-last-round-autoreserve"),
    pytest.param("FINAL", "FINAL", {3: 5, 7: 25, 8: 30}, 8, None,
                 id="the-last-round-autosack"),
    # A correction to round 3 once round 8, the last, is approved is judged at round 7, the
    # round before the last (case a, the 2026-10-09 rule kept).
    pytest.param("FINAL", "FINAL", {3: 5, 7: 12, 8: 14}, 3, "AUTORESERVE",
                 id="earlier-round-over-at-the-round-before-the-last-autoreserve"),
    pytest.param("FINAL", "FINAL", {3: 5, 7: 25, 8: 30}, 3, "AUTOSACK",
                 id="earlier-round-over-at-the-round-before-the-last-autosack"),
    # Over the limit only at the last round: never sanctioned.
    pytest.param("FINAL", "FINAL", {3: 5, 7: 8, 8: 12}, 3, None,
                 id="earlier-round-over-only-at-the-last-round"),
    # Round 8 cancelled: round 7 is the last, so nobody is sanctioned there.
    pytest.param("FINAL", "CANCELLED", {3: 5, 7: 12}, 7, None,
                 id="every-later-round-cancelled"),
]


@pytest.mark.parametrize("round_7,round_8,totals,subject,owed", ROUND_JUDGED_CASES)
async def test_who_is_owed_turns_on_the_round_judged(
    tmp_path, round_7, round_8, totals, subject, owed,
):
    """Lewis, full-time in Pro, has the given attendance total after each of Pro's rounds 3, 7
    and 8, with round 3 final and rounds 7 and 8 in the given states; auto-reserve is at 10 and
    auto-sack at 20. Results asks attendance's hook who is owed a sanction for a change to the
    given subject round. Where the subject is the division's last round (no later round left
    that is not cancelled), nobody is owed one; otherwise Lewis is owed the sanction his total
    reaches at the division's latest approved round before the last, and nothing where it
    reaches neither threshold there."""
    db_path = await _db(tmp_path)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET status = ? WHERE id = ?", (round_7, LATEST_ROUND))
        await db.execute("UPDATE rounds SET status = ? WHERE id = ?", (round_8, UPCOMING_ROUND))
        await db.commit()
    for number, total in totals.items():
        await _totals(db_path, number, {LEWIS: total})

    candidates = await _hook(_bot(db_path), _placement()).sanction_candidates(
        subject, DIVISION_ID
    )

    assert _by_profile(candidates) == ({} if owed is None else {LEWIS: owed})


async def test_an_autoreserve_in_a_division_with_no_reserve_team_raises(tmp_path):
    """Attendance spec: "a failure of the autoreserve of each driver owed one, not a sanction
    silently passed over". Pro has no Reserve team and Max is owed an autoreserve: the check
    made before the sanction is saved refuses it, for the queue to stop on, and the save
    refuses it too should it be reached. The driver is still owed it, and nothing is moved."""
    from leaguebot.framework.models.change import StepFailedOnDiscord

    db_path = await _db(tmp_path, autosack=None, reserve_team=False)
    await _totals(db_path, LATEST_ROUND, {MAX: 12})
    hook = _hook(_bot(db_path), _real_placement(db_path))
    [owed] = await hook.sanction_candidates(LATEST_ROUND, DIVISION_ID)

    with pytest.raises(StepFailedOnDiscord, match="Reserve"):
        await hook.check_sanction(LATEST_ROUND, DIVISION_ID, owed)
    async with get_connection(db_path) as db:
        with pytest.raises(Exception):
            await hook.apply_sanction_on(db, LATEST_ROUND, DIVISION_ID, owed, now=NOW)
        await db.rollback()

    assert owed["sanction"] == "AUTORESERVE"
    assert await _state(db_path, MAX) == ("ASSIGNED", 1)


async def test_a_sanction_is_applied_through_the_placement_service_handed_in(tmp_path):
    """Plan 2.6: the hook uses the placement service it is handed, never `bot.placement_service`,
    and saves each sanction on the save it is handed. Lewis (over the autosack threshold) is
    sacked through its `sack_on`; Max (over the autoreserve threshold) is moved to the Reserve
    team through its `move_on`, each on that save."""
    db_path = await _db(tmp_path)
    await _totals(db_path, LATEST_ROUND, {LEWIS: 25, MAX: 12})
    placement = _real_placement(db_path)
    placement.sack_on = AsyncMock(wraps=placement.sack_on)
    placement.move_on = AsyncMock(wraps=placement.move_on)
    hook = _hook(_bot(db_path), placement)

    async with get_connection(db_path) as db:
        for owed in sorted(await hook.sanction_candidates(LATEST_ROUND, DIVISION_ID),
                           key=lambda c: c["driver_profile_id"]):
            await hook.apply_sanction_on(db, LATEST_ROUND, DIVISION_ID, owed, now=NOW)
        await db.commit()

    placement.sack_on.assert_awaited_once()
    assert placement.sack_on.await_args.args[0] is db
    assert placement.sack_on.await_args.kwargs["driver_profile_id"] == LEWIS
    placement.move_on.assert_awaited_once()
    assert placement.move_on.await_args.args[0] is db
    assert placement.move_on.await_args.kwargs["driver_profile_id"] == MAX
    assert placement.move_on.await_args.kwargs["team_name"] == "Reserve"


async def test_apply_sanction_on_returns_each_line_and_the_roles_and_posts_nothing(tmp_path):
    """The queue writes a job's lines in the save that marks it done, so a stop between a line
    posted from the job and that mark would leave a line for a job tried again. Saving Lewis's
    autosack and Max's autoreserve on the save it is handed, the hook returns each line and the
    roles to change, posting nothing and changing no role: Lewis's roles of Pro and Alpha to be
    taken back, Max's Alpha role swapped for the Reserve team's."""
    db_path = await _db(tmp_path)
    await _totals(db_path, LATEST_ROUND, {LEWIS: 25, MAX: 12})
    guild = _role_guild((PRO_ROLE, ALPHA_ROLE))
    bot = _bot(db_path, guild=guild)
    hook = _hook(bot, _real_placement(db_path))
    assert await hook.enabled() is True
    saved = {}
    async with get_connection(db_path) as db:
        for owed in sorted(await hook.sanction_candidates(LATEST_ROUND, DIVISION_ID),
                           key=lambda c: c["driver_profile_id"]):
            saved[owed["driver_profile_id"]] = await hook.apply_sanction_on(
                db, LATEST_ROUND, DIVISION_ID, owed, now=NOW
            )
        await db.commit()

    assert saved[LEWIS]["line"].startswith("ATTENDANCE_AUTOSACK | ")
    assert f"driver_profile_id={LEWIS}" in saved[LEWIS]["line"]
    assert saved[MAX]["line"].startswith("ATTENDANCE_AUTORESERVE | ")
    assert saved[MAX]["line"].endswith("→ moved to Reserve")
    assert saved[LEWIS]["roles"]["user_id"] == LEWIS
    assert {PRO_ROLE, ALPHA_ROLE} <= set(saved[LEWIS]["roles"]["revoke"])
    assert saved[LEWIS]["roles"]["grant"] == []
    assert saved[MAX]["roles"]["user_id"] == MAX
    assert ALPHA_ROLE in saved[MAX]["roles"]["revoke"]
    assert RESERVE_ROLE in saved[MAX]["roles"]["grant"]
    assert ALPHA_ROLE not in saved[MAX]["roles"]["grant"]
    assert RESERVE_ROLE not in saved[MAX]["roles"]["revoke"]
    bot.output_router.post_log.assert_not_awaited()
    guild.member.add_roles.assert_not_awaited()
    guild.member.remove_roles.assert_not_awaited()


async def _sanction_on(db, profile_id: int):
    """The sanction recorded on *profile_id*'s attendance row for the latest round, read on *db*."""
    row = await (await db.execute(
        "SELECT sanction FROM driver_round_attendance "
        "WHERE round_id = ? AND division_id = ? AND driver_profile_id = ?",
        (LATEST_ROUND, DIVISION_ID, profile_id),
    )).fetchone()
    return row["sanction"]


async def _sanctions_by_round(db_path: str, profile_id: int) -> dict[int, str | None]:
    """The sanction noted on each of *profile_id*'s attendance rows in Pro, by round, as committed."""
    async with get_connection(db_path) as db:
        rows = await (await db.execute(
            "SELECT round_id, sanction FROM driver_round_attendance "
            "WHERE division_id = ? AND driver_profile_id = ?",
            (DIVISION_ID, profile_id),
        )).fetchall()
    return {row["round_id"]: row["sanction"] for row in rows}


#: The total a sanction is judged on and the row its kind is noted on: each case is ``(the driver,
#: their totals by round, whether the candidate names the round judged, the total the log line
#: names, the round whose row carries the note)``. Round 8, Pro's last, is approved, so a change to
#: round 7 is judged at round 7 and the sanction applied at round 8; auto-sack is at 20.
JUDGED_TOTAL_CASES = [
    # The stand-in sat out rounds 7 and 8: their latest total, 25 at round 3, is the one judged.
    pytest.param(STAND_IN, {AMENDED_ROUND: 25}, True, 25, AMENDED_ROUND,
                 marks=pytest.mark.xfail(strict=True, reason=(
                     "#840: a reserve who sat out the round judged is not judged on their latest total"
                 )), id="reserve-who-sat-out-the-round-judged"),
    # Lewis is judged on his 25 at round 7, not the 27 he has at round 8 where it is applied.
    pytest.param(LEWIS, {LATEST_ROUND: 25, UPCOMING_ROUND: 27}, True, 25, LATEST_ROUND,
                 marks=pytest.mark.xfail(strict=True, reason=(
                     "#840: the sanction reads its total and notes its kind at the round it is applied"
                 )), id="driver-whose-total-grew-after-the-round-judged"),
    # A sanction queued before the upgrade names no round judged: it reads at the round handed.
    pytest.param(LEWIS, {LATEST_ROUND: 25, UPCOMING_ROUND: 27}, False, 27, UPCOMING_ROUND,
                 id="candidate-naming-no-round-judged"),
]


@pytest.mark.parametrize("profile,totals,names_judged,logged,noted", JUDGED_TOTAL_CASES)
async def test_the_sanction_reads_the_total_judged_and_notes_its_kind_on_the_row_carrying_it(
    tmp_path, profile, totals, names_judged, logged, noted,
):
    """Pro's rounds 3, 7 and 8 are final, 8 its last; auto-sack is at 20 and auto-reserve off.
    The driver has the given totals by round. Attendance is asked who is owed a sanction for a
    change to round 7, and the driver's autosack is applied at round 8, the latest round reached,
    with the candidate as given (in one case stripped of the round judged, as one queued before
    the upgrade would be). The log line names the total the driver was judged on, and the
    autosack is noted on the row carrying that total and no other: the warning, the line and the
    note agree."""
    db_path = await _db(tmp_path, autoreserve=None)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET status = 'FINAL' WHERE id = ?", (UPCOMING_ROUND,))
        await db.commit()
    for round_id, total in totals.items():
        await _totals(db_path, round_id, {profile: total})
    hook = _hook(_bot(db_path, guild=_role_guild()), _real_placement(db_path))
    [owed] = await hook.sanction_candidates(LATEST_ROUND, DIVISION_ID)
    if not names_judged:
        owed.pop("judged_round_id", None)

    async with get_connection(db_path) as db:
        saved = await hook.apply_sanction_on(db, UPCOMING_ROUND, DIVISION_ID, owed, now=NOW)
        await db.commit()

    assert owed["driver_profile_id"] == profile
    assert owed["sanction"] == "AUTOSACK"
    assert saved["line"].endswith(f"total={logged} >= threshold=20")
    assert await _sanctions_by_round(db_path, profile) == {
        round_id: ("AUTOSACK" if round_id == noted else None) for round_id in totals
    }


@pytest.mark.xfail(strict=True, reason=(
    "#840: a driver already moved to Reserve is never owed an autosack, and a sack noted on the "
    "row carrying their move to Reserve would replace that note"
))
async def test_a_driver_moved_to_reserve_and_sacked_on_the_same_total_keeps_both_marks(tmp_path):
    """Owner's decision (#840, "Keep both marks"). Pro's rounds 3 and 7 are final and round 8 is
    still to run; auto-reserve is at 10 and auto-sack at 12. Max was moved to Reserve at round 7
    on 12 points (his round-7 row notes it) and sits in Pro's Reserve team. Asked who is owed a
    sanction for round 7, attendance names Max for an autosack on that same total, and it is
    applied at round 7 and committed. Pro's sheet after round 7 then marks him Sacked while he
    holds no seat; once he is seated again in Pro's Reserve team it marks him Moved to Reserve;
    once he holds a full-time seat in Pro again it marks him nothing."""
    from leaguebot.attendance.services.sheet.attendance_sheet import _sheet_rows

    db_path = await _db(tmp_path, autoreserve=10, autosack=12)
    await _moved_to_reserve(db_path, MAX)
    await _totals(db_path, LATEST_ROUND, {MAX: 12})
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE driver_round_attendance SET sanction = 'AUTORESERVE' "
            "WHERE round_id = ? AND driver_profile_id = ?",
            (LATEST_ROUND, MAX),
        )
        await db.commit()
    hook = _hook(_bot(db_path, guild=_role_guild()), _real_placement(db_path))
    [owed] = await hook.sanction_candidates(LATEST_ROUND, DIVISION_ID)
    assert (owed["driver_profile_id"], owed["sanction"]) == (MAX, "AUTOSACK")
    async with get_connection(db_path) as db:
        await hook.apply_sanction_on(db, LATEST_ROUND, DIVISION_ID, owed, now=NOW)
        await db.commit()

    async def _mark_on_the_sheet() -> str | None:
        async with get_connection(db_path) as db:
            rows = await _sheet_rows(db, LATEST_ROUND, DIVISION_ID)
        return next(row["sanction"] for row in rows if row["driver_profile_id"] == MAX)

    async def _seat_max(seat_id: int, team_id: int, number: int) -> None:
        async with get_connection(db_path) as db:
            await db.execute(
                "UPDATE team_seats SET driver_profile_id = NULL WHERE driver_profile_id = ?", (MAX,)
            )
            await db.execute("DELETE FROM driver_season_assignments WHERE driver_profile_id = ?",
                             (MAX,))
            await db.execute(
                "INSERT INTO team_seats (id, team_instance_id, seat_number) VALUES (?, ?, ?) "
                "ON CONFLICT (id) DO NOTHING",
                (seat_id, team_id, number),
            )
            await db.execute(
                "UPDATE team_seats SET driver_profile_id = ? WHERE id = ?", (MAX, seat_id)
            )
            await db.execute(
                "INSERT INTO driver_season_assignments (driver_profile_id, season_id, "
                "division_id, team_seat_id, committed) VALUES (?, ?, ?, ?, 1)",
                (MAX, SEASON_ID, DIVISION_ID, seat_id),
            )
            await db.execute(
                "UPDATE driver_profiles SET current_state = 'ASSIGNED' WHERE id = ?", (MAX,)
            )
            await db.commit()

    assert await _state(db_path, MAX) == ("NOT_SIGNED_UP", 0)
    assert await _mark_on_the_sheet() == "AUTOSACK"
    await _seat_max(25, 11, 3)
    assert await _mark_on_the_sheet() == "AUTORESERVE"
    await _seat_max(21, 10, 2)
    assert await _mark_on_the_sheet() is None


#: Whose autosack is saved: each case is ``(the driver, the role of the team they sit in, the role
#: the save must name to take back, or None where another test pins it)``. Lewis's Alpha role is
#: pinned by `test_apply_sanction_on_returns_each_line_and_the_roles_and_posts_nothing`.
@pytest.mark.parametrize("profile,team_role,revoked", [
    pytest.param(LEWIS, ALPHA_ROLE, None, id="full-time-driver"),
    pytest.param(STAND_IN, RESERVE_ROLE, RESERVE_ROLE, marks=pytest.mark.xfail(strict=True, reason=(
        "#840: a Reserve-team driver is never owed an autosack"
    )), id="reserve-team-driver"),
])
async def test_apply_sanction_on_sacks_on_the_save_it_is_handed_and_commits_nothing(
    tmp_path, profile, team_role, revoked,
):
    """The driver (Lewis, full-time in Alpha, or the stand-in, in the Reserve team) is over the
    autosack threshold. Saving the autosack on the save handed takes them back to Not Signed Up
    with no placement on that save, records the sack on their attendance row for the round, and
    commits nothing: rolled back, they are still seated and their row records no sanction. The
    stand-in's save names the Reserve team's role among those to take back. No role is changed
    and nothing is posted."""
    db_path = await _db(tmp_path, autoreserve=None)
    await _totals(db_path, LATEST_ROUND, {profile: 25})
    guild = _role_guild((PRO_ROLE, team_role))
    bot = _bot(db_path, guild=guild)
    hook = _hook(bot, _real_placement(db_path))
    [owed] = await hook.sanction_candidates(LATEST_ROUND, DIVISION_ID)

    async with get_connection(db_path) as db:
        saved = await hook.apply_sanction_on(db, LATEST_ROUND, DIVISION_ID, owed, now=NOW)
        row = await (await db.execute(
            "SELECT current_state FROM driver_profiles WHERE id = ?", (profile,)
        )).fetchone()
        placed = await (await db.execute(
            "SELECT COUNT(*) FROM driver_season_assignments WHERE driver_profile_id = ?",
            (profile,),
        )).fetchone()
        assert row["current_state"] == "NOT_SIGNED_UP"
        assert placed[0] == 0
        assert await _sanction_on(db, profile) == "AUTOSACK"
        await db.rollback()

    assert saved["line"].startswith("ATTENDANCE_AUTOSACK | ")
    if revoked is not None:
        assert revoked in saved["roles"]["revoke"]
    assert await _state(db_path, profile) == ("ASSIGNED", 1)
    async with get_connection(db_path) as db:
        assert await _sanction_on(db, profile) is None
    guild.member.remove_roles.assert_not_awaited()
    bot.output_router.post_log.assert_not_awaited()


async def test_apply_sanction_on_moves_to_reserve_and_names_the_roles_to_swap(tmp_path):
    """Max is over the autoreserve threshold alone. Saving it on the save handed, then
    committing, moves him from Alpha to the Reserve team of Pro, still placed, and records the
    move to Reserve on his attendance row for the round; the result names Alpha's role to take
    back and the Reserve team's to give, and no role is changed yet."""
    db_path = await _db(tmp_path, autosack=None)
    await _totals(db_path, LATEST_ROUND, {MAX: 12})
    guild = _role_guild((PRO_ROLE, ALPHA_ROLE))
    hook = _hook(_bot(db_path, guild=guild), _real_placement(db_path))
    [owed] = await hook.sanction_candidates(LATEST_ROUND, DIVISION_ID)

    async with get_connection(db_path) as db:
        saved = await hook.apply_sanction_on(db, LATEST_ROUND, DIVISION_ID, owed, now=NOW)
        await db.commit()

    async with get_connection(db_path) as db:
        row = await (await db.execute(
            "SELECT ti.name FROM driver_season_assignments dsa "
            "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
            "JOIN team_instances ti ON ti.id = ts.team_instance_id "
            "WHERE dsa.driver_profile_id = ?",
            (MAX,),
        )).fetchone()
        assert await _sanction_on(db, MAX) == "AUTORESERVE"
    assert row["name"] == "Reserve"
    assert saved["roles"]["user_id"] == MAX
    assert ALPHA_ROLE in saved["roles"]["revoke"]
    assert RESERVE_ROLE in saved["roles"]["grant"]
    guild.member.add_roles.assert_not_awaited()
    guild.member.remove_roles.assert_not_awaited()


async def test_change_sanction_roles_raises_where_discord_refuses(tmp_path):
    """Lewis's autosack is saved and he still holds the roles of Pro and Alpha. Discord refuses
    to take them (Missing Permissions): the role change raises `StepFailedOnDiscord`, for the
    queue to stop on."""
    from leaguebot.framework.models.change import StepFailedOnDiscord

    db_path = await _db(tmp_path)
    await _sacked(db_path, LEWIS)
    guild = _role_guild((PRO_ROLE, ALPHA_ROLE),
                        refuses=http_error(status=403, text="Missing Permissions"))
    hook = _hook(_bot(db_path, guild=guild), _real_placement(db_path),
                 roles=_real_roles(db_path))

    with pytest.raises(StepFailedOnDiscord):
        await hook.change_sanction_roles(LEWIS, LEWIS, revoke=[PRO_ROLE, ALPHA_ROLE], grant=[])


async def test_change_sanction_roles_passes_over_a_member_who_left(tmp_path):
    """Lewis's autosack is saved and he has since left the server (Discord answers Unknown
    Member): his roles went with him, so the change raises nothing, asks Discord for nothing,
    and says he was absent."""
    import discord

    db_path = await _db(tmp_path)
    await _sacked(db_path, LEWIS)
    guild = _role_guild(fetch_fails=http_error(discord.NotFound, status=404,
                                               text="Unknown Member"))
    hook = _hook(_bot(db_path, guild=guild), _real_placement(db_path),
                 roles=_real_roles(db_path))

    changed = await hook.change_sanction_roles(LEWIS, LEWIS, revoke=[PRO_ROLE, ALPHA_ROLE],
                                               grant=[])

    assert changed == {"absent": True}
    guild.member.remove_roles.assert_not_awaited()


async def test_change_sanction_roles_stops_where_the_member_cannot_be_fetched(tmp_path):
    """Lewis's autosack is saved, and Discord fails to fetch him for a reason other than his
    absence (a server error): the change raises `StepFailedOnDiscord`, rather than passing his
    roles over."""
    from leaguebot.framework.models.change import StepFailedOnDiscord

    db_path = await _db(tmp_path)
    await _sacked(db_path, LEWIS)
    guild = _role_guild(fetch_fails=http_error(status=500, text="Internal Server Error"))
    hook = _hook(_bot(db_path, guild=guild), _real_placement(db_path),
                 roles=_real_roles(db_path))

    with pytest.raises(StepFailedOnDiscord):
        await hook.change_sanction_roles(LEWIS, LEWIS, revoke=[PRO_ROLE, ALPHA_ROLE], grant=[])


async def test_change_sanction_roles_stops_where_a_role_to_grant_is_gone(tmp_path):
    """Max's autoreserve is saved, his seat now the Reserve team's, but the Reserve team's role
    has been deleted from the server: the change raises `StepFailedOnDiscord`, and Max is given
    no role."""
    from leaguebot.framework.models.change import StepFailedOnDiscord

    db_path = await _db(tmp_path)
    await _moved_to_reserve(db_path, MAX)
    guild = _role_guild((PRO_ROLE, ALPHA_ROLE), gone=(RESERVE_ROLE,))
    hook = _hook(_bot(db_path, guild=guild), _real_placement(db_path),
                 roles=_real_roles(db_path))

    with pytest.raises(StepFailedOnDiscord):
        await hook.change_sanction_roles(MAX, MAX, revoke=[ALPHA_ROLE], grant=[RESERVE_ROLE])

    guild.member.add_roles.assert_not_awaited()


async def test_change_sanction_roles_leaves_a_role_the_driver_is_entitled_to_again(tmp_path):
    """Lewis's autosack named the roles of Pro and Alpha to take back, but before its role
    change ran a manager placed him in Alpha again. A retried role change takes neither: he is
    entitled to both. And the Reserve team's role, named to give Max for an autoreserve a
    manager has since undone, is not given, Max being back in Alpha."""
    db_path = await _db(tmp_path)
    guild = _role_guild((PRO_ROLE, ALPHA_ROLE))
    hook = _hook(_bot(db_path, guild=guild), _real_placement(db_path),
                 roles=_real_roles(db_path))

    await hook.change_sanction_roles(LEWIS, LEWIS, revoke=[PRO_ROLE, ALPHA_ROLE], grant=[])
    await hook.change_sanction_roles(MAX, MAX, revoke=[], grant=[RESERVE_ROLE])

    for call in guild.member.remove_roles.await_args_list:
        assert not _role_ids(call) & {PRO_ROLE, ALPHA_ROLE}
    for call in guild.member.add_roles.await_args_list:
        assert RESERVE_ROLE not in _role_ids(call)


async def test_a_sanction_s_roles_are_changed_even_once_attendance_is_off(tmp_path):
    """Owner, check 1: "Change the roles anyway". Lewis's autosack was saved and attendance was
    then turned off before its role change ran. The hook still takes back his roles of Pro and
    Alpha: of the methods that leave the switch alone, `enabled` reports it, `sync_hint` reads
    none, and `change_sanction_roles` acts whatever it says."""
    db_path = await _db(tmp_path, attendance=False)
    await _sacked(db_path, LEWIS)
    guild = _role_guild((PRO_ROLE, ALPHA_ROLE))
    hook = _hook(_bot(db_path, attendance=False, guild=guild), _real_placement(db_path),
                 roles=_real_roles(db_path))

    await hook.change_sanction_roles(LEWIS, LEWIS, revoke=[PRO_ROLE, ALPHA_ROLE], grant=[])

    taken = set().union(*(_role_ids(c) for c in guild.member.remove_roles.await_args_list))
    assert taken == {PRO_ROLE, ALPHA_ROLE}


async def test_check_sanction_refuses_a_full_reserve_block(tmp_path):
    """Max is owed an autoreserve, and the placement service's guard refuses the move to the
    Reserve team of Pro (its block in the lineup picture is full). The check made before the
    sanction is saved raises `StepFailedOnDiscord` carrying the guard's refusal, for the queue
    to stop on, and nothing is moved."""
    from leaguebot.framework.models.change import StepFailedOnDiscord
    from leaguebot.framework.models.refusal import Refused

    db_path = await _db(tmp_path, autosack=None)
    await _totals(db_path, LATEST_ROUND, {MAX: 12})
    placement = _real_placement(db_path)
    placement.guard_move = AsyncMock(side_effect=Refused("The Reserve block of Pro is full."))
    hook = _hook(_bot(db_path), placement)
    [owed] = await hook.sanction_candidates(LATEST_ROUND, DIVISION_ID)

    with pytest.raises(StepFailedOnDiscord, match="Reserve block of Pro is full"):
        await hook.check_sanction(LATEST_ROUND, DIVISION_ID, owed)

    placement.guard_move.assert_awaited_once()
    assert await _state(db_path, MAX) == ("ASSIGNED", 1)


async def test_an_unexpected_value_error_is_a_failure_not_a_refusal(tmp_path):
    """Max is owed an autoreserve, and the placement service's guard raises a bug's `ValueError`
    rather than a refusal. The check made before the sanction is saved lets it go on as a fault,
    in its own words, rather than wording it as a failure on Discord's side; nothing is moved."""
    db_path = await _db(tmp_path, autosack=None)
    await _totals(db_path, LATEST_ROUND, {MAX: 12})
    placement = _real_placement(db_path)
    placement.guard_move = AsyncMock(
        side_effect=ValueError("invalid literal for int() with base 10: 'x'")
    )
    hook = _hook(_bot(db_path), placement)
    [owed] = await hook.sanction_candidates(LATEST_ROUND, DIVISION_ID)

    with pytest.raises(ValueError, match="invalid literal") as raised:
        await hook.check_sanction(LATEST_ROUND, DIVISION_ID, owed)

    assert type(raised.value) is ValueError
    assert await _state(db_path, MAX) == ("ASSIGNED", 1)


async def test_a_sheet_discord_refuses_raises_and_is_not_put_on_the_retry_queue(tmp_path):
    """Defect 4: the sheet's failure stops the queue and is retried there, so it raises
    `StepFailedOnDiscord`; nothing is put on the old retry queue, and the sheet posted earlier is
    still the one recorded."""
    from leaguebot.framework.models.change import StepFailedOnDiscord

    db_path = await _db(tmp_path)
    await _totals(db_path, LATEST_ROUND, {LEWIS: 3, MAX: 1})
    channel = _sheet_channel()
    channel.send = AsyncMock(side_effect=http_error(status=403, text="Missing Access"))
    hook = _hook(_bot(db_path, channel=channel), _placement())

    with patch("leaguebot.framework.services.posting.retry_service.enqueue", new=AsyncMock()) as enqueue:
        with pytest.raises(StepFailedOnDiscord):
            with in_a_job():
                await hook.post_sheet(LATEST_ROUND, DIVISION_ID, as_text=False)

    channel.send.assert_awaited_once()
    enqueue.assert_not_awaited()
    async with get_connection(db_path) as db:
        row = await (await db.execute(
            "SELECT attendance_message_id FROM attendance_division_config WHERE division_id = ?",
            (DIVISION_ID,),
        )).fetchone()
    assert row["attendance_message_id"] == str(OLD_SHEET)


async def test_every_method_does_nothing_while_attendance_is_off(tmp_path):
    """Each method checks attendance's switch itself; the writers read it on the connection they
    are handed. With attendance off and Lewis over the autosack threshold: no driver is owed a
    sanction, the check of his sanction refuses nothing, saving it writes nothing and gives
    None, nothing is posted or written, an amendment's review is offered no pardon, a reverted
    amendment has no pardon put back (not even one its snapshot kept while attendance was on), a
    round ended not held has no reading of its check-in planned, and an amendment's approval is
    told of no fault in attendance's channels, though the server holds none of them. The methods
    that act whatever the switch, the change of a saved sanction's roles and the reads that write
    nothing, are pinned by their own tests."""
    db_path = await _db(tmp_path, attendance=False)
    await _totals(db_path, AMENDED_ROUND, {LEWIS: 25, MAX: 0})
    await _totals(db_path, LATEST_ROUND, {LEWIS: 25})
    channel = _sheet_channel()
    placement = _placement()
    lineups = _lineups()
    hook = _hook(_bot(db_path, attendance=False, channel=channel), placement, lineups=lineups)
    owed = {"driver_profile_id": LEWIS, "driver_user_id": LEWIS, "sanction": "AUTOSACK",
            "other_divisions": []}

    assert await hook.enabled() is False
    assert await hook.sanction_candidates(LATEST_ROUND, DIVISION_ID) == []
    await hook.check_sanction(LATEST_ROUND, DIVISION_ID, owed)
    await hook.announce_sanction(LATEST_ROUND, DIVISION_ID, owed, as_text=False)
    await hook.post_sheet(LATEST_ROUND, DIVISION_ID, as_text=False)
    await hook.refresh_lineup(DIVISION_ID, as_text=False)
    async with get_connection(db_path) as db:
        # A pardon of Lewis's, kept by an amendment's snapshot taken while attendance was on;
        # then attendance is switched off and the pardon is gone.
        await db.execute("UPDATE attendance_config SET module_enabled = 1")
        await db.execute(
            "INSERT INTO attendance_pardons (attendance_id, pardon_type, justification, "
            "granted_by, granted_at) SELECT id, 'ABSENT', 'earlier', 1, '2026-02-02T00:00:00' "
            "FROM driver_round_attendance WHERE round_id = ? AND driver_profile_id = ?",
            (AMENDED_ROUND, LEWIS),
        )
        saved = await hook.pardons_of_on(db, AMENDED_ROUND)
        await db.execute("UPDATE attendance_config SET module_enabled = 0")
        await db.execute("DELETE FROM attendance_pardons")
        before = db.total_changes
        await hook.record_on(db, AMENDED_ROUND, DIVISION_ID, [], NOW)
        await hook.rewrite_pardons_on(db, AMENDED_ROUND, [], NOW)
        await hook.put_back_pardons_on(db, AMENDED_ROUND, saved)
        await hook.recalculate_on(db, AMENDED_ROUND, DIVISION_ID)
        assert await hook.apply_sanction_on(db, LATEST_ROUND, DIVISION_ID, owed, now=NOW) is None, (
            "None is how the job knows nothing was applied"
        )
        assert list(await hook.check_in_read_on(db, {
            "round_id": AMENDED_ROUND, "division_id": DIVISION_ID, "division_name": "Pro",
            "round_number": 3,
        })) == []
        assert db.total_changes == before
        pardons = await (await db.execute("SELECT id FROM attendance_pardons")).fetchall()
        assert pardons == [], "the pardon kept while attendance was on is not put back"
    assert await hook.pardons_to_review([object()]) == []
    no_channels = MagicMock()
    no_channels.get_channel = MagicMock(return_value=None)
    assert await hook.recalculation_faults(SEASON_ID, no_channels) == []

    assert placement.method_calls == []
    assert lineups.method_calls == []
    channel.send.assert_not_awaited()


@pytest.mark.parametrize("attendance", [True, False], ids=["on", "off"])
async def test_the_read_methods_answer_from_attendance_s_own_tables(tmp_path, attendance):
    """The reads that write nothing answer whatever attendance's switch says. Round 3 of Pro
    carries Lewis's attendance row and a recorded NO_SHOW pardon of his; round 7 carries none yet,
    and Am has no rounds. The hook gives Lewis's row of round 3 (and none of Max's, who has none),
    the pardon with Lewis's profile and Discord account, and round 3 as Pro's latest scored
    round, then round 7 once it carries a total, newest first; Am has none."""
    db_path = await _db(tmp_path, attendance=attendance)
    await _totals(db_path, AMENDED_ROUND, {LEWIS: 25})
    async with get_connection(db_path) as db:
        row = await (await db.execute(
            "SELECT id FROM driver_round_attendance WHERE round_id = ?", (AMENDED_ROUND,)
        )).fetchone()
        await db.execute(
            "INSERT INTO attendance_pardons (attendance_id, pardon_type, justification, "
            "granted_by, granted_at) VALUES (?, 'NO_SHOW', 'power cut', 77, '2026-02-02T00:00:00')",
            (row["id"],),
        )
        await db.commit()
    hook = _hook(_bot(db_path, attendance=attendance), _placement())

    assert await hook.attendance_row_of(AMENDED_ROUND, DIVISION_ID, LEWIS) == {
        "id": row["id"], "rsvp_status": "ACCEPTED",
    }
    assert await hook.attendance_row_of(AMENDED_ROUND, DIVISION_ID, MAX) is None
    assert await hook.recorded_pardons(AMENDED_ROUND) == [{
        "attendance_id": row["id"], "pardon_type": "NO_SHOW", "justification": "power cut",
        "granted_by": 77, "granted_at": "2026-02-02T00:00:00", "driver_profile_id": LEWIS,
        "discord_user_id": str(LEWIS),
    }]
    assert await hook.recorded_pardons(LATEST_ROUND) == []
    assert await hook.latest_scored_round(DIVISION_ID) == AMENDED_ROUND
    assert await hook.latest_scored_round(OTHER_DIVISION_ID) is None

    await _totals(db_path, LATEST_ROUND, {LEWIS: 50})

    assert await hook.latest_scored_round(DIVISION_ID) == LATEST_ROUND


@pytest.mark.parametrize("attendance", [True, False], ids=["on", "off"])
async def test_the_drivers_called_to_a_round_s_check_in_are_read_whatever_the_switch(
    tmp_path, attendance,
):
    """Round 3 of Pro holds attendance rows for Lewis and Max, and round 7 one for the stand-in;
    Max has since moved to a new Discord account (9103). Attendance is on, or off. Asked who was
    called to round 3's check-in, the hook gives Lewis and Max, each with their profile and their
    current account, Max's new one, and not the stand-in, whose row is round 7's; round 8, which
    nobody has been called to, gives nobody. The read writes nothing, so it answers whatever
    attendance's switch says (#720)."""
    db_path = await _db(tmp_path, attendance=attendance)
    await _totals(db_path, AMENDED_ROUND, {LEWIS: 0, MAX: 0})
    await _totals(db_path, LATEST_ROUND, {STAND_IN: 0})
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE driver_profiles SET discord_user_id = '9103' WHERE id = ?", (MAX,)
        )
        await db.commit()
    hook = _hook(_bot(db_path, attendance=attendance), _placement())

    called = await hook.called_to_check_in(AMENDED_ROUND, DIVISION_ID)

    assert sorted(
        (row["driver_profile_id"], row["discord_user_id"]) for row in called
    ) == [(LEWIS, str(LEWIS)), (MAX, "9103")]
    assert list(await hook.called_to_check_in(UPCOMING_ROUND, DIVISION_ID)) == []


async def test_an_amendment_s_review_is_offered_every_pardon_while_attendance_is_on(tmp_path):
    """Attendance is on. Handed the two pardons an amended round carries, the hook gives both
    back, in their order, for the amendment's review to offer."""
    db_path = await _db(tmp_path, attendance=True)
    hook = _hook(_bot(db_path, attendance=True), _placement())
    pardons = [object(), object()]

    assert await hook.pardons_to_review(pardons) == pardons


async def test_an_amendment_s_review_is_offered_no_pardon_while_attendance_is_off(tmp_path):
    """Attendance is off. Handed the two pardons an amended round carries, the hook gives none
    back, since the appeals stage would write no pardon back while the module is off."""
    db_path = await _db(tmp_path, attendance=False)
    hook = _hook(_bot(db_path, attendance=False), _placement())

    assert await hook.pardons_to_review([object(), object()]) == []


async def test_the_amended_round_s_attendance_is_rebuilt_both_ways_on_the_save_it_is_handed(
    tmp_path,
):
    """FR-028 (was test_the_recompute_rebuilds_the_amended_rounds_attendance): round 3's
    corrected classification has Max and not Lewis, so Lewis is marked absent and Max present,
    and round 7's running total is carried from round 3's. Rolled back, nothing stays: the hook
    commits nothing of its own."""
    db_path = await _db(tmp_path)
    await _totals(db_path, AMENDED_ROUND, {LEWIS: 0, MAX: 0})
    await _totals(db_path, LATEST_ROUND, {LEWIS: 0, MAX: 0})
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE driver_round_attendance SET attended = 0 WHERE driver_profile_id = ? "
            "AND round_id = ?",
            (MAX, AMENDED_ROUND),
        )
        await db.commit()

    async def _rows(db: Any) -> dict[tuple[int, int], Any]:
        cursor = await db.execute(
            "SELECT round_id, driver_profile_id, attended, points_awarded, total_points_after "
            "FROM driver_round_attendance"
        )
        return {(r["round_id"], r["driver_profile_id"]): r for r in await cursor.fetchall()}

    async with get_connection(db_path) as db:
        await _hook(_bot(db_path), _placement()).recalculate_on(db, AMENDED_ROUND, DIVISION_ID)
        rows = await _rows(db)
        await db.rollback()

    assert rows[(AMENDED_ROUND, LEWIS)]["attended"] == 0
    assert rows[(AMENDED_ROUND, MAX)]["attended"] == 1
    lewis_3, lewis_7 = rows[(AMENDED_ROUND, LEWIS)], rows[(LATEST_ROUND, LEWIS)]
    assert lewis_7["total_points_after"] == (
        (lewis_3["total_points_after"] or 0) + (lewis_7["points_awarded"] or 0)
    )
    async with get_connection(db_path) as db:
        assert (await _rows(db))[(AMENDED_ROUND, LEWIS)]["attended"] == 1


async def test_recording_a_round_carries_every_later_round_s_total_on_the_save_it_is_handed(
    tmp_path,
):
    """#238, on the hook (was test_finalize_reviews.py's
    test_an_amended_round_redistributes_every_later_round): round 7, already final, holds a
    running total for Max worked out before round 3 was recorded. Recording round 3 carries
    round 7's total on from round 3's, on the connection handed in; rolled back, round 7 keeps
    the total it held."""
    db_path = await _db(tmp_path)
    await _totals(db_path, AMENDED_ROUND, {MAX: 0})
    await _totals(db_path, LATEST_ROUND, {MAX: 99})

    async def _total(db: Any, round_id: int) -> Any:
        cursor = await db.execute(
            "SELECT points_awarded, total_points_after FROM driver_round_attendance "
            "WHERE round_id = ? AND driver_profile_id = ?",
            (round_id, MAX),
        )
        return await cursor.fetchone()

    async with get_connection(db_path) as db:
        await _hook(_bot(db_path), _placement()).record_on(
            db, AMENDED_ROUND, DIVISION_ID, [], NOW,
        )
        recorded, later = await _total(db, AMENDED_ROUND), await _total(db, LATEST_ROUND)
        await db.rollback()

    assert later["total_points_after"] != 99
    assert later["total_points_after"] == (
        (recorded["total_points_after"] or 0) + (later["points_awarded"] or 0)
    )
    async with get_connection(db_path) as db:
        assert (await _total(db, LATEST_ROUND))["total_points_after"] == 99


async def test_the_round_carries_exactly_the_pardons_handed_in_on_the_save_it_is_handed(
    tmp_path,
):
    """An amendment's pardons: the round's pardons go and the approved set is written whole, a
    pardon staged now stamped with the time handed in. Rolled back, the earlier pardon stands."""
    db_path = await _db(tmp_path)
    await _totals(db_path, AMENDED_ROUND, {LEWIS: 1})
    async with get_connection(db_path) as db:
        attendance_id = (await (await db.execute(
            "SELECT id FROM driver_round_attendance WHERE round_id = ? AND driver_profile_id = ?",
            (AMENDED_ROUND, LEWIS),
        )).fetchone())["id"]
        await db.execute(
            "INSERT INTO attendance_pardons (attendance_id, pardon_type, justification, "
            "granted_by, granted_at) VALUES (?, 'ABSENT', 'earlier', 1, '2026-02-02T00:00:00')",
            (attendance_id,),
        )
        await db.commit()
    pardon = StagedPardon(driver_user_id=LEWIS, driver_profile_id=LEWIS,
                          attendance_id=attendance_id, pardon_type="NO_SHOW",
                          justification="late start", grantor_id=555)

    async def _pardons(db: Any) -> list[tuple[str, int, str]]:
        cursor = await db.execute(
            "SELECT pardon_type, granted_by, granted_at FROM attendance_pardons ORDER BY id"
        )
        return [tuple(r) for r in await cursor.fetchall()]

    async with get_connection(db_path) as db:
        await _hook(_bot(db_path), _placement()).rewrite_pardons_on(
            db, AMENDED_ROUND, [pardon], NOW
        )
        written = await _pardons(db)
        await db.rollback()

    assert written == [("NO_SHOW", 555, NOW.isoformat())]
    async with get_connection(db_path) as db:
        assert [p[0] for p in await _pardons(db)] == ["ABSENT"]


_FULL_TIMER_SACKED = (
    "has reached the 20 attendance point limit in order to be removed from their full-time "
    "seat. Therefore, they have been removed from all driving seats effective immediately, and "
    "their current full-time seat will be offered to another driver."
)
_RESERVE_SACKED = (
    "has reached the 20 attendance point limit in order to be removed from all driving seats. "
    "Therefore, they have been removed from all driving seats effective immediately."
)


@pytest.mark.parametrize(("sanction", "flag", "justification"), [
    pytest.param("AUTORESERVE", {}, "they have been demoted to a reserve driver effective "
                 "immediately, and their current full-time seat will be offered to another "
                 "driver.", id="autoreserve"),
    pytest.param("AUTOSACK", {"reserve": True}, _RESERVE_SACKED,
                 marks=pytest.mark.xfail(strict=True, reason=(
                     "#840: the announcement words a sack the same for a Reserve-team driver"
                 )), id="reserve-team-driver-sacked"),
    pytest.param("AUTOSACK", {"reserve": False}, _FULL_TIMER_SACKED, id="full-timer-sacked"),
    pytest.param("AUTOSACK", {}, _FULL_TIMER_SACKED, id="sack-queued-with-no-reserve-flag"),
])
async def test_a_sanction_announcement_shares_the_round_s_verdict_heading(
    tmp_path, sanction, flag, justification,
):
    """Image spec, verdict banner: one heading per approval over its verdicts and its sanctions.
    Round 3's verdicts went out under the written heading, recorded against the round; Max's
    sanction is announced beneath it, with no second heading, even from a fresh hook (as after
    a restart). The card's justification follows the candidate: an autoreserve (limit 10) says
    he was demoted; an autosack (limit 20) of a candidate marked as a Reserve-team driver says
    he was removed from all driving seats and names no full-time seat; one marked as not, or
    queued before candidates carried the mark, says his full-time seat will be offered to
    another driver."""
    from tests.support.review_league import (
        DIVISION_ID as PRO,
        MAX as MAX_ID,
        MAX_PROFILE,
        ROUND_ID,
        VERDICTS_CHANNEL,
        candidate,
        review_league,
        verdict_headings,
    )

    league = await review_league(tmp_path, attendance=True)
    league.channel(VERDICTS_CHANNEL).seed(8950, "**Season 1 Pro Round 3**")
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE attendance_config SET autoreserve_threshold = 10, autosack_threshold = 20"
        )
        await db.execute(
            "INSERT INTO verdict_banner_messages (round_id, channel_id, message_id, posted_at) "
            "VALUES (?, ?, '8950', '2026-10-05T11:00:00+00:00')",
            (ROUND_ID, str(VERDICTS_CHANNEL)),
        )
        await db.commit()

    with in_a_job():
        await _hook(league.bot, _placement()).announce_sanction(
            ROUND_ID, PRO, {**candidate(MAX_PROFILE, MAX_ID, sanction), **flag}, as_text=False
        )

    assert len(league.sent_to(VERDICTS_CHANNEL)) == 1
    assert verdict_headings(league) == []
    [card] = league.sent_to(VERDICTS_CHANNEL)
    content = league.channel(VERDICTS_CHANNEL).messages[card].content
    assert content.endswith(justification)
    assert ("full-time seat" in content) is (flag.get("reserve") is not True)


async def test_the_sheet_s_record_writes_nothing_while_attendance_is_off(tmp_path):
    """The review's sheet job saves the new sheet's id through the hook, on the job's own save.
    Pro's sheet 7401 stands and a new one, 7402, has been posted in its place. With attendance
    off, the record writes nothing and 7401 is still Pro's sheet; switched on, the record makes
    7402 Pro's sheet. Neither commits: the save handed does."""
    db_path = await _db(tmp_path, attendance=False)
    hook = _hook(_bot(db_path, attendance=False), _placement())
    posted = {"new": 7402, "old": str(OLD_SHEET), "channel_id": ATTENDANCE_CHANNEL,
              "takes_slot": True}

    async def _recorded() -> tuple[int, Any]:
        async with get_connection(db_path) as db:
            before = db.total_changes
            await hook.record_sheet_on(db, DIVISION_ID, posted)
            written = db.total_changes - before
            await db.commit()
            row = await (await db.execute(
                "SELECT attendance_message_id FROM attendance_division_config "
                "WHERE division_id = ?", (DIVISION_ID,),
            )).fetchone()
        return written, row["attendance_message_id"]

    assert await _recorded() == (0, str(OLD_SHEET))

    async with get_connection(db_path) as db:
        await db.execute("UPDATE attendance_config SET module_enabled = 1")
        await db.commit()

    written, saved = await _recorded()
    assert written == 1
    assert str(saved) == "7402"


@pytest.mark.parametrize(
    ("sanction", "reserve", "label", "outcome"),
    [
        pytest.param("AUTOSACK", False, "Sacked",
                     "they have been removed from all driving seats", id="full-timer-sacked"),
        pytest.param("AUTORESERVE", False, "Moved to Reserve",
                     "they have been demoted to a reserve driver", id="moved-to-reserve"),
        pytest.param(
            "AUTOSACK", True, "Sacked",
            " in order to be removed from all driving seats. Therefore, they have been removed "
            "from all driving seats effective immediately.",
            marks=pytest.mark.xfail(strict=True, reason=(
                "#840: a Reserve-team driver's sack card has no wording of its own"
            )),
            id="reserve-team-driver-sacked",
        ),
    ],
)
def test_a_sanction_card_names_the_driver_the_limit_and_what_became_of_them(
    sanction, reserve, label, outcome
):
    """Attendance writes the sanction card's wording: a sacking and a move to the reserve each
    carry their label, say the driver reached the limit of 20 points, and say what became of
    the driver's seat. A full-timer's card speaks of their full-time seat; a Reserve-team
    driver's sack card says they reached the limit to be removed from all driving seats, and
    names no full-time seat. A card asked for with no word of the reserve is the full-timer's."""
    handed = {"reserve": True} if reserve else {}
    got_label, description, justification = sanction_card_texts(
        sanction, "<@101> (Lewis)", 20, **handed
    )

    assert got_label == label
    assert description == f"{label} due to accumulation of attendance points."
    assert justification.startswith("<@101> (Lewis) has reached the 20 attendance point limit")
    assert outcome in justification
    assert ("full-time seat" in justification) is not reserve
