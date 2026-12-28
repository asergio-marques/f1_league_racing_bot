"""`/driver assign` on the change queue (#283).

The command is a change on the league's lane: the driver, the division and the team named at the
ask by their ids, the queue's acknowledgement its reply, and one save (`assign_on`) writing the
placement, its `DRIVER_ASSIGN` audit entry and its line with the queue's clock. A driver with no
confirmed seat is placed in Placements, or in Ongoing, placements, unconfirmed, so no role is given
and no lineup posted. A driver who holds a confirmed seat is given a further seat mid-season, in any
of the three ongoing states, in a division where they hold none, confirmed at once: the division's
and the team's roles are given and the division's lineup posted, as a move does (#724). The guards
that read templates and the server's test-mode flag run in the change's check, at the ask and again
as it starts.

Most of these run on `season_league`'s season, in Placements: Conor alone at Golf in Am, its
second seat free, and Victor (106) approved and never placed (`approved_unplaced`). The signup
module is off unless a test turns it on; Olivier (108, `NEWCOMER`) is a member of the server holding
no profile. The further seats run on `test_driver_move._ongoing`'s season: Liam and Marco confirmed
at Echo in Pro, Conor at Golf in Am, two of Golf's seats free.
"""
from __future__ import annotations

import pytest

from tests.core.test_driver_move import _ADMIN, _end_the_races, _liam_seats, _ongoing
from tests.core.test_driver_move import _fill_golf as _fill_golf_mid_season


_NOT_PLACING = (
    "⛔ `/driver assign` is available only while the season is in placements, or mid-season "
    "while the drivers of a closed signup window are being placed or for a driver who already "
    "holds a confirmed seat."
)
_NO_SEAT = "⛔ **Golf GP** in this division has no available seats."
_NO_PROFILE = "⛓ No driver profile found for **`Olivier`**."
_TEST_MODE = (
    "⛔ Test mode is active — a real driver cannot be assigned to a team. Turn it off with "
    "`/test-mode toggle` first."
)


async def _placing(tmp_path):
    """`season_league`'s season in Placements, Golf's second seat in Am free and Victor
    approved and never placed."""
    from tests.support.season_league import GOLF, approved_unplaced, season_league

    league = await season_league(tmp_path)
    await league.write(
        "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, 2)", GOLF
    )
    await approved_unplaced(league)
    return league


async def _ask_assign(league, user_id, division="Am", team="Golf"):
    """`/driver assign` of the driver *user_id* to *team* of *division*, as the league admin
    Admin (77) runs it: the interaction. The queue is not run."""
    from leaguebot.core.cogs.driver_cog import DriverCog
    from tests.support.change_queue import tier_member
    from tests.support.season_league import ADMIN_ID
    from tests.support.settings_league import interaction
    from tests.support.undecorate import undecorate

    asked = interaction(
        league.bot, "driver assign",
        user=tier_member("admin", member_id=ADMIN_ID, display_name="Admin"),
    )
    asked.guild = league.guild
    await undecorate(DriverCog.assign)(
        DriverCog(league.bot), asked, league._member(user_id), division, team
    )
    return asked


async def _victor(league):
    """Where Victor sits, (division, team, whether confirmed), and his state."""
    rows = await league.rows(
        "SELECT d.name AS division, ti.name AS team, dsa.committed "
        "FROM driver_season_assignments dsa "
        "JOIN divisions d ON d.id = dsa.division_id "
        "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
        "JOIN team_instances ti ON ti.id = ts.team_instance_id "
        "WHERE dsa.driver_profile_id = 46"
    )
    [state] = await league.rows("SELECT current_state FROM driver_profiles WHERE id = 46")
    return (
        [(r["division"], r["team"], bool(r["committed"])) for r in rows], state["current_state"]
    )


_UNPLACED = ([], "UNASSIGNED")


def _assigning(name: str = "Victor") -> str:
    """How the queue words `/driver assign` of *name* to Golf in Am."""
    return f"Assigning **`{name}`** to **Golf GP** in **Am**"


def _assign_line(name: str = "Victor", user_id: int = 106) -> str:
    """`/driver assign`'s line in the log channel, word for word: today's, the member asking named
    as every change on the queue names them."""
    return (
        f"{_ADMIN} | /driver assign | Success\n"
        f"  user: `{name}` (`<@{user_id}>`)\n"
        f"  team: Golf GP\n"
        f"  division: Am"
    )


def _assign_refusal(reply: str) -> str:
    from leaguebot.framework.utils.log_lines import reply_reason

    return f"⛔ `/driver assign` refused for {_ADMIN} — {reply_reason(reply)}"


def _logged_refusal(reply: str) -> str:
    """`_assign_refusal`, each mention in the reason set in code, as the log channel sets it so
    that nobody is pinged."""
    import re

    from leaguebot.framework.utils.log_lines import reply_reason

    reason = re.sub(r"(<@\d+>)", r"`\1`", reply_reason(reply))
    return f"⛔ `/driver assign` refused for {_ADMIN} — {reason}"


def _assign_lines(lines):
    return [line for line in lines if "/driver assign" in line]


async def _approve_placements(league):
    await league.write("UPDATE seasons SET status = 'ACTIVE', stage = 'ONGOING'")


async def _fill_golf(league):
    """Marco takes Golf's free second seat in Am, as another assignment would leave it."""
    await league.write(
        "UPDATE team_seats SET driver_profile_id = 42 WHERE team_instance_id = 32 "
        "AND seat_number = 2"
    )
    await league.write(
        "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
        "team_seat_id, committed) SELECT 42, 7, 22, id, 0 FROM team_seats "
        "WHERE team_instance_id = 32 AND seat_number = 2"
    )


async def _turn_test_mode_on(league):
    await league.set_test_mode(True)


async def _turn_signup_on(league):
    await league.switch("signup", True)


_STANDINGS_FULL = (
    "⛔ The driver standings template draws too few rows. The driver was **not** assigned. "
    "Enlarge the driver standings template."
)


async def _fill_the_standings(league):
    """The image module's drawing answers that the driver standings template cannot draw
    another driver, as a league's template one row short of the division would."""
    from unittest.mock import AsyncMock

    from leaguebot.core.services.modules.image_drawing import CapacityProblem

    league.bot.image_drawing.standings_capacity_problem = AsyncMock(return_value=CapacityProblem(
        problem="The driver standings template draws too few rows",
        remedy="Enlarge the driver standings template.",
    ))


async def test_a_driver_assignment_and_its_audit_entry_and_line_are_one_save(tmp_path):
    """The core specification's placement and its record of what changed. The season is in
    Placements; Victor was approved and never placed, and Golf's second seat in Am is free.
    The league admin Admin (77) runs `/driver assign` of Victor to Golf in Am. They are
    answered at once with the queue's acknowledgement, "Assigning **`Victor`** to **Golf
    GP** in **Am**", naming its first job, and nothing is placed until the queue runs the
    change, of kind `core.driver_assign`. Once it has, Victor sits at Golf in Am, not
    confirmed, and is Assigned; one audit entry, `DRIVER_ASSIGN`, by Admin, on Am, stamped with
    the queue's clock, records him Unassigned before and at Golf in Am, Assigned, after; the
    log channel holds today's success line once; no role is given on Discord and no lineup is
    posted, the placement being unconfirmed; and the acknowledgement is updated to today's reply,
    "✅ Assigned **`Victor`** to **Golf GP** in **Am**."."""
    from tests.support.change_queue import change_rows, run_queue, step_rows
    from tests.support.season_league import AM, DIVISIONS, PRO
    from tests.support.settings_league import audit_rows, last_said, log_lines, said
    from tests.support.setup_rounds import acknowledged

    league = await _placing(tmp_path)
    asked = await _ask_assign(league, 106)

    first_job = (await step_rows(league.db_path))[0]["id"]
    assert said(asked)[0] == f"{acknowledged(_assigning())} It begins with job #{first_job}."
    assert [row["kind"] for row in await change_rows(league.db_path)] == ["core.driver_assign"]
    assert await _victor(league) == _UNPLACED
    await run_queue(league.bot)

    assert await _victor(league) == ([("Am", "Golf", False)], "ASSIGNED")
    [entry] = [
        row for row in await audit_rows(league.db_path) if row["change_type"] == "DRIVER_ASSIGN"
    ]
    assert (entry["change_type"], entry["actor_id"], entry["division_id"]) == (
        "DRIVER_ASSIGN", 77, AM
    )
    assert entry["old_value"] == {"state": "UNASSIGNED"}
    assert {key: entry["new_value"][key] for key in ("team", "division", "new_state")} == {
        "team": "Golf", "division": "Am", "new_state": "ASSIGNED",
    }
    assert entry["timestamp"] == league.clock.now.isoformat()
    assert _assign_lines(await log_lines(league)) == [_assign_line()]
    assert league.granted == {} and league.revoked == {}
    assert league.texts(DIVISIONS[AM][3].lineup) == []
    assert league.texts(DIVISIONS[PRO][3].lineup) == []
    assert last_said(asked) == "✅ Assigned **`Victor`** to **Golf GP** in **Am**."


async def test_a_failed_driver_assignment_places_nothing(tmp_path):
    """The season is in Placements; Victor was approved and never placed. The league admin runs
    `/driver assign` of Victor to Golf in Am, and as the queue runs it the database fails
    writing the audit entry. Nothing of the placement is saved, the placement, its audit entry and
    its line being one save: Victor sits nowhere and is still Unassigned, Golf's second seat
    is free, no audit entry is written and the log channel holds no success line. The league's
    lane stops at the job. Once a league admin discards the stopped job, the reply says "Nothing
    was assigned: **`Victor`** is not placed in **Am**. Run `/driver assign` again."; and the
    lane is clear."""
    from tests.support.change_queue import discard_job, run_queue, stopped_job
    from tests.support.settings_league import audit_rows, fault_in, last_said, log_lines

    league = await _placing(tmp_path)
    asked = await _ask_assign(league, 106)
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)

    assert await _victor(league) == _UNPLACED
    assert await league.rows(
        "SELECT 1 FROM team_seats WHERE team_instance_id = 32 AND seat_number = 2 "
        "AND driver_profile_id IS NULL"
    )
    assert await audit_rows(league.db_path) == []
    assert not any("| Success" in line for line in await log_lines(league))
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert last_said(asked) == (
        "Nothing was assigned: **`Victor`** is not placed in **Am**. Run `/driver assign` again."
    )
    assert await stopped_job(league.db_path) is None


async def test_an_assignment_stopped_at_its_closing_job_names_the_driver_in_code(tmp_path):
    """The core specification's Channels: a member's name is in code in the log channel. The season
    is in Placements; Victor was approved and never placed. The league admin runs `/driver
    assign` of Victor to Golf in Am, and as the queue runs it the placement is saved but the
    database fails saving the job after it, the last, which records the command in the log
    channel. The queue stops at that job, and the notice in the log channel names it "recording
    `/driver assign` of **`Victor`**". Victor sits at Golf in Am, not confirmed."""
    from tests.support.change_queue import refuse_the_job, run_queue, stopped_job
    from tests.support.settings_league import log_lines

    league = await _placing(tmp_path)
    await _ask_assign(league, 106)
    await refuse_the_job(league.db_path, "core.driver_assign", "close", True)
    await run_queue(league.bot)

    job = await stopped_job(league.db_path)
    assert job is not None and job["name"] == "close"
    [notice] = [line for line in await log_lines(league) if "is stopped at job" in line]
    assert notice.startswith(
        f"❌ The queue is stopped at job #{job['id']}: recording `/driver assign` of "
        "**`Victor`** for "
    )
    assert await _victor(league) == ([("Am", "Golf", False)], "ASSIGNED")


async def _placements_and_profiles(league):
    """Every placement and every profile, as they stand."""
    return (
        await league.rows("SELECT * FROM driver_season_assignments ORDER BY id"),
        await league.rows("SELECT * FROM driver_profiles ORDER BY id"),
    )


@pytest.mark.parametrize(
    "build, user_id, meanwhile, reply",
    [
        pytest.param(
            _placing, 106, _approve_placements, _NOT_PLACING, id="the-placements-approved",
        ),
        pytest.param(_placing, 106, _fill_golf, _NO_SEAT, id="the-last-seat-taken"),
        pytest.param(_placing, 106, _turn_test_mode_on, _TEST_MODE, id="test-mode-turned-on"),
        pytest.param(
            _placing, 106, _fill_the_standings, _STANDINGS_FULL,
            id="the-standings-template-full",
        ),
        pytest.param(
            _ongoing, 101, _end_the_races, _NOT_PLACING, id="seated-the-races-ended",
        ),
        pytest.param(
            _placing, 108, _turn_signup_on, _NO_PROFILE, id="no-profile-signup-switched-on",
        ),
    ],
)
async def test_a_driver_assignment_is_judged_again_as_it_starts(
    tmp_path, build, user_id, meanwhile, reply
):
    """The season is in Placements; Victor was approved and never placed, and Golf's second
    seat in Am is free. The league admin runs `/driver assign` of Victor to Golf in Am and is
    acknowledged; before the queue runs it, the season's placements are approved (Ongoing), Marco is
    placed in Golf's last free seat, test mode is turned on, or the image module comes to
    answer that the driver standings template cannot draw another driver. Or the season is
    ongoing, Liam confirmed at Echo in Pro, the league admin runs `/driver assign` of Liam to
    Golf in Am, and before the queue runs it the season's races end (Pending completion). Or the
    season is in Placements with the signup module off, the league admin runs `/driver assign` of
    Olivier, a member holding no profile, to Golf in Am, and before the queue runs it the signup
    module is switched on. The queue runs. The assignment is refused as it starts, in the words it
    would meet at the ask, its acknowledgement updated to them: "`/driver assign` is available only
    while the season is in placements, or mid-season while the drivers of a closed signup window
    are being placed or for a driver who already holds a confirmed seat.", "**Golf GP** in
    this division has no available seats.", "Test mode is active — a real driver cannot be assigned
    to a team. Turn it off with `/test-mode toggle` first.", the image module's own words for the
    template's problem and its remedy, between them "The driver was **not** assigned.", or "No
    driver profile found for **`Olivier`**.". Every placement and every profile stand as the
    meanwhile left them, no audit entry is written, no role is touched, no lineup posted, the log
    channel holds the refusal alone, and the queue is not stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.season_league import AM, DIVISIONS, PRO
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await build(tmp_path)
    refused = await _ask_assign(league, user_id)
    await meanwhile(league)
    standing = await _placements_and_profiles(league)
    await run_queue(league.bot)

    assert last_said(refused) == reply
    assert await _placements_and_profiles(league) == standing
    assert [
        row for row in await audit_rows(league.db_path) if row["change_type"] == "DRIVER_ASSIGN"
    ] == []
    assert _assign_lines(await log_lines(league)) == [_assign_refusal(reply)]
    assert league.granted == {} and league.revoked == {}
    assert league.texts(DIVISIONS[AM][3].lineup) == []
    assert league.texts(DIVISIONS[PRO][3].lineup) == []
    assert await stopped_job(league.db_path) is None


async def _placing_golf_full(tmp_path):
    """`_placing`'s season, Marco then placed in Golf's free second seat in Am."""
    league = await _placing(tmp_path)
    await _fill_golf(league)
    return league


async def _placing_standings_full(tmp_path):
    """`_placing`'s season, the image module answering that the driver standings template cannot
    draw another driver."""
    league = await _placing(tmp_path)
    await _fill_the_standings(league)
    return league


async def _ongoing_unseated(tmp_path):
    """`_placing`'s season with its placements approved (Ongoing): Victor approved and never
    placed, holding no confirmed seat."""
    league = await _placing(tmp_path)
    await _approve_placements(league)
    return league


async def _ongoing_delta(tmp_path):
    """`test_driver_move._ongoing`'s season, with Delta (34) in Pro holding a free seat."""
    from tests.support.season_league import PRO

    league = await _ongoing(tmp_path)
    await league.write(
        "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, is_reserve) "
        "VALUES (34, ?, 'Delta', 'Delta Motorsport', 3, 0)", PRO,
    )
    await league.write("INSERT INTO team_seats (team_instance_id, seat_number) VALUES (34, 1)")
    return league


async def _ongoing_golf_full(tmp_path):
    """`test_driver_move._ongoing`'s season, two more drivers then confirmed in Golf's free
    seats in Am."""
    league = await _ongoing(tmp_path)
    await _fill_golf_mid_season(league)
    return league


async def _ongoing_test_mode(tmp_path):
    """`test_driver_move._ongoing`'s season, test mode on."""
    league = await _ongoing(tmp_path)
    await league.set_test_mode(True)
    return league


async def _ongoing_standings_full(tmp_path):
    """`test_driver_move._ongoing`'s season, the image module answering that the driver standings
    template cannot draw another driver."""
    league = await _ongoing(tmp_path)
    await _fill_the_standings(league)
    return league


_NOT_SIGNED_UP_REFUSED = (
    "⛔ Driver must be Unassigned or Assigned to be placed (current state: Not Signed Up)."
)
#: Noah's current account, gone from the server, and a past account of his still in it.
_NOAH, _NOAH_PAST = 109, 110
_PAST_ACCOUNT_GONE = (
    f"⛔ <@{_NOAH_PAST}> is a past account of a driver whose current account, <@{_NOAH}>, is not "
    "in the server."
)


async def _placing_signup_on(tmp_path):
    """`_placing`'s season with the signup module on, Olivier holding no profile."""
    league = await _placing(tmp_path)
    await league.switch("signup", True)
    return league


async def _placing_signup_on_not_signed_up(tmp_path):
    """`_placing_signup_on`'s season, Olivier holding a profile and Not Signed Up."""
    from tests.support.season_league import NEWCOMER

    league = await _placing_signup_on(tmp_path)
    await league.write(
        "INSERT INTO driver_profiles (id, discord_user_id, current_state, is_test_driver) "
        "VALUES (48, ?, 'NOT_SIGNED_UP', 0)", str(NEWCOMER),
    )
    return league


async def _placing_test_mode(tmp_path):
    """`_placing`'s season, the signup module off and test mode on, Olivier holding no profile."""
    league = await _placing(tmp_path)
    await league.set_test_mode(True)
    return league


async def _placing_past_account_gone(tmp_path):
    """`_placing`'s season, the signup module off: Noah (109), Not Signed Up, has left the server,
    and his past account (110) is still in it."""
    league = await _placing(tmp_path)
    await league.write(
        "INSERT INTO driver_profiles (id, discord_user_id, current_state, is_test_driver) "
        "VALUES (49, ?, 'NOT_SIGNED_UP', 0)", str(_NOAH),
    )
    await league.write(
        "INSERT INTO driver_accounts (driver_profile_id, discord_user_id) VALUES (49, ?)",
        str(_NOAH_PAST),
    )
    league.absent.add(_NOAH)
    return league


@pytest.mark.parametrize(
    "build, user_id, division, team, reply",
    [
        pytest.param(_placing_golf_full, 106, "Am", "Golf", _NO_SEAT, id="no-free-seat"),
        pytest.param(
            _ongoing_unseated, 106, "Am", "Golf", _NOT_PLACING, id="ongoing-an-unseated-driver",
        ),
        pytest.param(
            _ongoing_delta, 101, "Pro", "Delta",
            "⛔ Driver is already assigned to a team in **Pro**.",
            id="seated-into-a-division-held",
        ),
        pytest.param(
            _ongoing_golf_full, 101, "Am", "Golf", _NO_SEAT, id="seated-no-free-seat",
        ),
        pytest.param(
            _ongoing_test_mode, 101, "Am", "Golf", _TEST_MODE, id="seated-test-mode-real-driver",
        ),
        pytest.param(
            _ongoing_standings_full, 101, "Am", "Golf", _STANDINGS_FULL,
            id="seated-the-standings-template-full",
        ),
        pytest.param(
            _placing_standings_full, 106, "Am", "Golf", _STANDINGS_FULL,
            id="the-standings-template-full",
        ),
        pytest.param(
            _placing_signup_on_not_signed_up, 108, "Am", "Golf", _NOT_SIGNED_UP_REFUSED,
            id="signup-on-not-signed-up",
        ),
        pytest.param(
            _placing_signup_on, 108, "Am", "Golf", _NO_PROFILE, id="signup-on-no-profile",
        ),
        pytest.param(
            _placing_test_mode, 108, "Am", "Golf", _TEST_MODE,
            id="signup-off-test-mode-no-profile",
        ),
        pytest.param(
            _placing_past_account_gone, _NOAH_PAST, "Am", "Golf", _PAST_ACCOUNT_GONE,
            id="signup-off-past-account-gone",
        ),
    ],
)
async def test_a_driver_assignment_is_refused_at_the_ask(
    tmp_path, build, user_id, division, team, reply
):
    """The core specification's placement. Either the season is in Placements and Golf's two
    seats in Am are both taken, and the league admin runs `/driver assign` of Victor to Golf
    in Am; or the season's placements are approved (Ongoing) and the league admin runs `/driver
    assign` of Victor, who holds no confirmed seat, to Golf in Am; or the season is ongoing,
    Liam holds a confirmed seat at Echo in Pro, and the league admin runs `/driver assign` of
    Liam to Delta in Pro, a division where he already sits; or the season is in Placements with
    Golf's second seat free, the image module answers that the driver standings template cannot
    draw another driver, and the league admin runs `/driver assign` of Victor to Golf in Am
    (#140 as a league met it). The usual limits hold for a further seat mid-season too (#724): the
    season is ongoing, Liam holds a confirmed seat at Echo in Pro, and the league admin runs
    `/driver assign` of Liam to Golf in Am while Golf's seats are all taken, while test mode
    is on (Liam being a real driver), or while the driver standings template cannot draw another
    driver. They are refused at once: "**Golf GP** in this division has no
    available seats.", "`/driver assign` is available only while the season is in placements, or
    mid-season while the drivers of a closed signup window are being placed or for a driver who
    already holds a confirmed seat.", "Driver is already assigned to a team in **Pro**.", "Test
    mode is active — a real driver cannot be assigned to a team. Turn it off with `/test-mode
    toggle` first." or the image module's own words for the template's problem and its remedy, between them "The driver
    was **not** assigned.", and the log channel takes the refusal as its one line. Nothing is
    asked of the queue, nobody is placed, no audit entry is written, no profile is created and no
    role touched.

    The rest are #624's, the season in Placements with Golf's second seat free. With the signup
    module on, Olivier, Not Signed Up, is refused as he always was, his state named as the core
    specification names it: "Driver must be Unassigned or Assigned to be placed (current state:
    Not Signed Up)."; and Olivier holding no profile is refused, "No driver profile found for
    **`Olivier`**.". With the signup module off and test mode on, Olivier, a real member with no profile,
    is refused as any real driver is under test mode. With the signup module off, Noah's past
    account (110) names Noah, whose current account (109) has left the server, and the assignment
    is refused as today: "<@110> is a past account of a driver whose current account, <@109>, is
    not in the server.", no profile created for the past account. Takes the place of `test_driver_cog_refusals.py`'s "assign refused by the
    service" case and `test_driver_cog.py`'s `test_a_refused_assignment_is_reported_not_raised`,
    which mocked the service, and of the mid-season case of its
    `test_an_assignment_is_made_uncommitted`."""
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await build(tmp_path)
    placements = await league.rows("SELECT * FROM driver_season_assignments ORDER BY id")
    profiles = await league.rows("SELECT * FROM driver_profiles ORDER BY id")
    asked = await _ask_assign(league, user_id, division, team)

    assert last_said(asked) == reply
    assert await league.rows("SELECT * FROM driver_profiles ORDER BY id") == profiles
    assert _assign_lines(await log_lines(league)) == [_logged_refusal(reply)]
    assert await change_rows(league.db_path) == []
    assert await league.rows("SELECT * FROM driver_season_assignments ORDER BY id") == placements
    assert await audit_rows(league.db_path) == []
    assert league.granted == {} and league.revoked == {}


async def test_a_driver_assignment_asked_again_while_it_waits_is_refused_as_a_repeat(tmp_path):
    """The core specification's "How a change is carried out": a request repeating a change that
    has not started, with nothing else asked for since on its lane, is refused, saying so. The
    season is in Placements; Victor was approved and never placed. The league admin runs
    `/driver assign` of Victor to Golf in Am and is acknowledged; before the queue runs it,
    they run it again. The second is refused at once, in the queue's words, and the log channel
    takes that refusal as a line; only the one change is queued. The queue runs it: Victor sits
    at Golf in Am, with one audit entry, and the log channel holds the refusal and then the
    success line."""
    from tests.support.change_queue import change_rows, run_queue
    from tests.support.settings_league import audit_rows, log_lines, said
    from tests.support.setup_rounds import acknowledged, repeated

    league = await _placing(tmp_path)
    first, repeat = await _ask_assign(league, 106), await _ask_assign(league, 106)

    assert said(first)[0].startswith(acknowledged(_assigning()))
    assert said(repeat) == [repeated(_assigning())]
    assert len(await change_rows(league.db_path)) == 1
    await run_queue(league.bot)

    assert await _victor(league) == ([("Am", "Golf", False)], "ASSIGNED")
    assert [row["change_type"] for row in await audit_rows(league.db_path)] == ["DRIVER_ASSIGN"]
    assert _assign_lines(await log_lines(league)) == [
        _assign_refusal(repeated(_assigning())), _assign_line(),
    ]


async def _signup_off_newcomer(tmp_path):
    """`_placing`'s season, the signup module off, Olivier a member holding no profile."""
    return await _placing(tmp_path)


async def _signup_off_not_signed_up(tmp_path):
    """`_placing`'s season, the signup module off, Olivier a real driver Not Signed Up."""
    from tests.support.season_league import NEWCOMER

    league = await _placing(tmp_path)
    await league.write(
        "INSERT INTO driver_profiles (id, discord_user_id, current_state, is_test_driver) "
        "VALUES (48, ?, 'NOT_SIGNED_UP', 0)", str(NEWCOMER),
    )
    return league


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(_signup_off_newcomer, id="no-profile"),
        pytest.param(_signup_off_not_signed_up, id="not-signed-up"),
    ],
)
async def test_with_signup_off_a_member_not_signed_up_is_placed(tmp_path, build):
    """#624. The season is in Placements and its configuration was confirmed with the signup
    module off; test mode is off and Golf's second seat in Am is free. Olivier is a member of the
    server who holds no driver profile, or a real driver Not Signed Up. The league admin Admin
    (77) runs `/driver assign` of Olivier to Golf in Am, and the queue runs it. Olivier holds
    exactly one profile, on his account, and is Assigned, sitting at Golf in Am, not confirmed;
    one audit entry, `DRIVER_ASSIGN`, by Admin, on Am, records him Not Signed Up before and at
    Golf in Am, Assigned, after; the log channel holds the usual success line; no role is given
    on Discord, the placement being unconfirmed; and the reply is the usual "✅ Assigned **`Olivier`**
    to **Golf GP** in **Am**."."""
    from tests.support.change_queue import run_queue
    from tests.support.season_league import AM, NEWCOMER
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await build(tmp_path)
    asked = await _ask_assign(league, NEWCOMER)
    await run_queue(league.bot)

    [profile] = await league.rows(
        "SELECT id, current_state, is_test_driver FROM driver_profiles WHERE discord_user_id = ?",
        str(NEWCOMER),
    )
    assert (profile["current_state"], profile["is_test_driver"]) == ("ASSIGNED", 0)
    placed = await league.rows(
        "SELECT d.name AS division, ti.name AS team, dsa.committed "
        "FROM driver_season_assignments dsa "
        "JOIN divisions d ON d.id = dsa.division_id "
        "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
        "JOIN team_instances ti ON ti.id = ts.team_instance_id "
        "WHERE dsa.driver_profile_id = ?", profile["id"],
    )
    assert [(r["division"], r["team"], bool(r["committed"])) for r in placed] == [
        ("Am", "Golf", False)
    ]
    [entry] = [
        row for row in await audit_rows(league.db_path) if row["change_type"] == "DRIVER_ASSIGN"
    ]
    assert (entry["actor_id"], entry["division_id"]) == (77, AM)
    assert entry["old_value"] == {"state": "NOT_SIGNED_UP"}
    assert {key: entry["new_value"][key] for key in ("team", "division", "new_state")} == {
        "team": "Golf", "division": "Am", "new_state": "ASSIGNED",
    }
    assert _assign_lines(await log_lines(league)) == [_assign_line("Olivier", NEWCOMER)]
    assert league.granted == {} and league.revoked == {}
    assert last_said(asked) == "✅ Assigned **`Olivier`** to **Golf GP** in **Am**."


async def test_with_signup_off_a_second_assign_of_a_member_with_no_profile_is_refused_at_its_check(
    tmp_path,
):
    """#624. The season is in Placements and its configuration was confirmed with the signup
    module off; test mode is off. Am holds Golf, its second seat free, and Kilo, a seat
    free. Olivier is a member of the server who holds no driver profile. Before the queue runs, the
    league admin runs `/driver assign` of Olivier to Golf in Am, then of Olivier to Kilo in Am;
    both are acknowledged. The queue runs them in turn. The first places Olivier at Golf in Am,
    not confirmed, and makes his profile; the second, judged as it starts against the profile the
    first made, is refused, its acknowledgement updated to "⛔ Driver is already assigned to a
    team in **Am**.". Olivier holds one profile and the one placement, at Golf; one
    `DRIVER_ASSIGN` audit entry is written; the log channel holds the success line and then the
    refusal; and the queue is not stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.season_league import AM, NEWCOMER
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await _placing(tmp_path)
    await league.write(
        "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, is_reserve) "
        "VALUES (33, ?, 'Kilo', 'Kilo Racing', 3, 0)", AM,
    )
    await league.write("INSERT INTO team_seats (team_instance_id, seat_number) VALUES (33, 1)")
    first = await _ask_assign(league, NEWCOMER)
    second = await _ask_assign(league, NEWCOMER, team="Kilo")
    await run_queue(league.bot)

    refusal = "⛔ Driver is already assigned to a team in **Am**."
    assert last_said(first) == "✅ Assigned **`Olivier`** to **Golf GP** in **Am**."
    assert last_said(second) == refusal
    [profile] = await league.rows(
        "SELECT id, current_state FROM driver_profiles WHERE discord_user_id = ?", str(NEWCOMER)
    )
    assert profile["current_state"] == "ASSIGNED"
    placed = await league.rows(
        "SELECT ti.name AS team, dsa.committed FROM driver_season_assignments dsa "
        "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
        "JOIN team_instances ti ON ti.id = ts.team_instance_id "
        "WHERE dsa.driver_profile_id = ?", profile["id"],
    )
    assert [(r["team"], bool(r["committed"])) for r in placed] == [("Golf", False)]
    assert [
        row["change_type"] for row in await audit_rows(league.db_path)
    ] == ["DRIVER_ASSIGN"]
    assert _assign_lines(await log_lines(league)) == [
        _assign_line("Olivier", NEWCOMER), _assign_refusal(refusal),
    ]
    assert await stopped_job(league.db_path) is None


# ---------------------------------------------------------------------------
# A further seat mid-season, confirmed at once (#724)
# ---------------------------------------------------------------------------


def _confirmed_line() -> str:
    """`/driver assign`'s line in the log channel for Liam given a seat at Golf in Am
    confirmed at once, word for word."""
    return f"{_assign_line('Liam', 101)}\n  confirmed at once"


def _confirmed_reply() -> str:
    """`/driver assign`'s reply for Liam given a seat at Golf in Am confirmed at once."""
    return "✅ Assigned **`Liam`** to **Golf GP** in **Am**, confirmed at once."


@pytest.mark.parametrize("stage", ["ONGOING", "ONGOING_SIGNUPS", "ONGOING_PLACEMENTS"])
async def test_a_confirmed_driver_is_given_a_further_seat_confirmed_at_once(tmp_path, stage):
    """#724. The season is ongoing, with signups open, or with the placements of a closed signup
    window being made; Liam holds a confirmed seat at Echo in Pro, with Pro's role and
    Echo's, and Golf in Am has seats free. The league admin Admin (77) runs `/driver assign`
    of Liam to Golf in Am. They are answered at once with the queue's acknowledgement,
    "Assigning **`Liam`** to **Golf GP** in **Am**", naming its first job. Once the queue
    has run it, Liam sits at Echo in Pro and at Golf in Am, both confirmed, still
    Assigned, and has taken part in Am; one `DRIVER_ASSIGN` audit entry, by Admin, on Am, records
    him Assigned before and at Golf in Am, confirmed, after; the log channel holds the success
    line ending "confirmed at once"; Liam is given Am's role and Golf's and nothing is taken
    from him; Am's lineup is posted once and Pro's not at all; and the reply reads "✅ Assigned
    **`Liam`** to **Golf GP** in **Am**, confirmed at once.\""""
    from tests.support.change_queue import run_queue, step_rows
    from tests.support.season_league import (
        AM, AM_ROLE, DIVISIONS, LIAM, GOLF_ROLE, PRO, SEASON_ID, profile_id,
    )
    from tests.support.settings_league import audit_rows, last_said, log_lines, said
    from tests.support.setup_rounds import acknowledged

    league = await _ongoing(tmp_path)
    await league.write("UPDATE seasons SET stage = ?", stage)
    asked = await _ask_assign(league, LIAM)

    first_job = (await step_rows(league.db_path))[0]["id"]
    assert said(asked)[0] == (
        f"{acknowledged(_assigning('Liam'))} It begins with job #{first_job}."
    )
    await run_queue(league.bot)

    assert await _liam_seats(league) == [("Pro", "Echo", True), ("Am", "Golf", True)]
    [state] = await league.rows(
        "SELECT current_state FROM driver_profiles WHERE id = ?", profile_id(LIAM)
    )
    assert state["current_state"] == "ASSIGNED"
    assert await league.rows(
        "SELECT 1 FROM driver_division_memberships WHERE season_id = ? AND division_id = ? "
        "AND driver_profile_id = ?", SEASON_ID, AM, profile_id(LIAM),
    )
    [entry] = [
        row for row in await audit_rows(league.db_path) if row["change_type"] == "DRIVER_ASSIGN"
    ]
    assert (entry["actor_id"], entry["division_id"]) == (77, AM)
    assert entry["old_value"] == {"state": "ASSIGNED"}
    assert {
        key: entry["new_value"][key] for key in ("team", "division", "new_state", "confirmed")
    } == {"team": "Golf", "division": "Am", "new_state": "ASSIGNED", "confirmed": True}
    assert _assign_lines(await log_lines(league)) == [_confirmed_line()]
    assert sorted(league.granted[LIAM]) == [AM_ROLE, GOLF_ROLE]
    assert league.revoked == {}
    assert len(league.texts(DIVISIONS[AM][3].lineup)) == 1
    assert league.texts(DIVISIONS[PRO][3].lineup) == []
    assert last_said(asked) == _confirmed_reply()


async def test_a_refused_role_on_a_seat_confirmed_at_once_is_reported_and_the_seat_kept(tmp_path):
    """#724, "as a move does": roles given after the save end on a fault rather than stopping the
    lane. The season is ongoing; Liam holds a confirmed seat at Echo in Pro, and Discord
    refuses to give him any role (403 Missing Permissions). The league admin runs `/driver
    assign` of Liam to Golf in Am, and the queue runs it. The seat stands, saved before his
    roles were asked of Discord: Liam sits at Golf in Am, confirmed, and nothing is given or
    taken from him; Am's lineup is posted once. The reply is the usual one, then "⚠️ Done, but on
    Discord:" and a bullet, "the roles <@&802> and <@&812> could not be given to <@101>: Discord
    refused or failed a request from the bot"; the success line carries a "not done:" line in the
    same words, its mentions in code; and the lane is not stopped."""
    import discord

    from tests.core.test_driver_move import _as_logged
    from tests.support.change_queue import http_error, run_queue, stopped_job
    from tests.support.season_league import AM, AM_ROLE, DIVISIONS, LIAM, GOLF_ROLE
    from tests.support.settings_league import last_said, log_lines

    league = await _ongoing(tmp_path)
    league.grant_fails[LIAM] = http_error(discord.Forbidden, status=403, text="Missing Permissions")
    asked = await _ask_assign(league, LIAM)
    await run_queue(league.bot)

    problem = (
        f"the roles <@&{AM_ROLE}> and <@&{GOLF_ROLE}> could not be given to <@{LIAM}>: "
        "Discord refused or failed a request from the bot"
    )
    assert await _liam_seats(league) == [("Pro", "Echo", True), ("Am", "Golf", True)]
    assert LIAM not in league.granted and league.revoked == {}
    assert len(league.texts(DIVISIONS[AM][3].lineup)) == 1
    assert last_said(asked) == f"{_confirmed_reply()}\n⚠️ Done, but on Discord:\n- {problem}"
    assert _assign_lines(await log_lines(league)) == [
        f"{_confirmed_line()}\n  not done: {_as_logged(problem)}"
    ]
    assert await stopped_job(league.db_path) is None


@pytest.mark.xfail(strict=True, reason="#1110: an assignment of a driver who has left is not refused")
async def test_a_driver_who_left_the_server_before_the_assignment_runs_is_given_no_seat(tmp_path):
    """Nobody who has left the server is given a seat [COR-PLC-007, COR-QUE-014]. The season is
    ongoing; Liam holds a confirmed seat at Echo in Pro. The league admin runs `/driver assign` of
    Liam to Golf in Am and is acknowledged, and Liam leaves the server before the queue runs it.
    The assignment is refused as it starts: the reply becomes "⛔ **`Liam`** has left the server.",
    and the log channel holds that refusal alone. Liam sits at Echo in Pro alone, no audit entry is
    written, no role is touched, Am's lineup is not posted, and the lane is not stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.season_league import AM, DIVISIONS, LIAM
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await _ongoing(tmp_path)
    asked = await _ask_assign(league, LIAM)
    league.absent.add(LIAM)
    await run_queue(league.bot)

    left = "⛔ **`Liam`** has left the server."
    assert last_said(asked) == left
    assert _assign_lines(await log_lines(league)) == [_assign_refusal(left)]
    assert await _liam_seats(league) == [("Pro", "Echo", True)]
    assert await audit_rows(league.db_path) == []
    assert league.granted == {} and league.revoked == {}
    assert league.texts(DIVISIONS[AM][3].lineup) == []
    assert await stopped_job(league.db_path) is None


@pytest.mark.xfail(
    strict=True, reason="#1110: an assignment's reply does not say that the driver has left"
)
async def test_a_driver_who_leaves_after_the_assignment_is_judged_is_seated_and_said_to_have_left(
    tmp_path,
):
    """A driver who leaves once the assignment has been judged is seated all the same, and the
    reply says that they have left [COR-PLC-038]. The season is ongoing; Liam holds a confirmed
    seat at Echo in Pro. The league admin runs `/driver assign` of Liam to Golf in Am; the queue
    judges it while Liam is on the server, and its save fails on the database, stopping the lane.
    Liam leaves the server, and a league manager presses Retry on the stopped job. Liam sits at
    Echo in Pro and at Golf in Am, both confirmed; no role is given him or taken from him, and
    nothing is reported of his roles; Am's lineup is posted once; the log channel's success line is
    the usual one; and the reply is the usual one, then "They have left the server."."""
    from tests.support.change_queue import retry_job, run_queue, stopped_job
    from tests.support.season_league import AM, DIVISIONS, LIAM
    from tests.support.settings_league import fault_in, last_said, log_lines

    league = await _ongoing(tmp_path)
    asked = await _ask_assign(league, LIAM)
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)
    league.absent.add(LIAM)
    await retry_job(league.bot)

    assert await _liam_seats(league) == [("Pro", "Echo", True), ("Am", "Golf", True)]
    assert _confirmed_line() in _assign_lines(await log_lines(league))
    assert LIAM not in league.granted and LIAM not in league.revoked
    assert len(league.texts(DIVISIONS[AM][3].lineup)) == 1
    assert await stopped_job(league.db_path) is None
    assert last_said(asked) == f"{_confirmed_reply()} They have left the server."


async def test_a_member_reassigned_while_their_assignment_waits_is_not_refused_for_the_old_account(
    tmp_path,
):
    """Only the current account leaving the server is the driver leaving it [COR-ACC-027]. The
    season is in Placements, the signup module off, and Olivier (108) is a member holding no
    profile. The league admin runs `/driver assign` of Olivier to Golf in Am. Before the queue runs
    it, Olivier is given a profile and then a new current account, 5353, which is on the server,
    and 108 leaves the server. The queue runs the assignment: Olivier's driver sits at Golf in Am,
    and the reply is the usual one, saying nothing of leaving."""
    from tests.support.change_queue import run_queue
    from tests.support.season_league import NEWCOMER
    from tests.support.settings_league import last_said

    league = await _placing(tmp_path)
    asked = await _ask_assign(league, NEWCOMER)
    await league.write(
        "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
        "VALUES (48, ?, 'NOT_SIGNED_UP')", str(NEWCOMER),
    )
    await league.write("UPDATE driver_profiles SET discord_user_id = '5353' WHERE id = 48")
    league.absent.add(NEWCOMER)
    await run_queue(league.bot)

    assert last_said(asked) == "✅ Assigned **`Olivier`** to **Golf GP** in **Am**."
    [seat] = await league.rows(
        "SELECT ti.name AS team FROM team_seats ts "
        "JOIN team_instances ti ON ti.id = ts.team_instance_id WHERE ts.driver_profile_id = 48"
    )
    assert seat["team"] == "Golf"


async def test_a_lineup_discord_refuses_stops_a_seat_confirmed_at_once_and_once_discarded_is_named(
    tmp_path,
):
    """#724 and the core specification's [COR-QUE-081, COR-QUE-084]: a post Discord refuses
    stops the queue, and one a league admin discards is left unposted. The season is ongoing; Liam
    holds a confirmed seat at Echo in Pro, and Discord refuses every post in Am's lineup channel
    (403 Missing Access). The league admin runs `/driver assign` of Liam to Golf in Am, and the
    queue runs it. The seat is saved and his roles given: he sits at Golf in Am, confirmed, and
    is given Am's role and Golf's; but the league's lane stops at Am's lineup, nothing posted
    there. A league admin discards the stopped job. The seat stands; the reply is "✅ Assigned
    **`Liam`** to **Golf GP** in **Am**, confirmed at once.", then "⚠️ Done, but on
    Discord:" and a bullet, "**Am** — its lineup could not be posted. No command posts it again;
    it is posted with the next change to its drivers."; the log channel's success line carries a
    "not done:" line in the same words; Am's lineup is not posted at all; and the lane is
    clear."""
    import discord

    from tests.support.change_queue import discard_job, http_error, run_queue, stopped_job
    from tests.support.season_league import AM, AM_ROLE, DIVISIONS, LIAM, GOLF_ROLE
    from tests.support.settings_league import last_said, log_lines

    league = await _ongoing(tmp_path)
    league.channel(DIVISIONS[AM][3].lineup).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Access"
    )
    asked = await _ask_assign(league, LIAM)
    await run_queue(league.bot)

    assert await _liam_seats(league) == [("Pro", "Echo", True), ("Am", "Golf", True)]
    assert sorted(league.granted[LIAM]) == [AM_ROLE, GOLF_ROLE]
    assert league.texts(DIVISIONS[AM][3].lineup) == []
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    unposted = (
        "**Am** — its lineup could not be posted. No command posts it again; it is posted with "
        "the next change to its drivers."
    )
    assert await _liam_seats(league) == [("Pro", "Echo", True), ("Am", "Golf", True)]
    assert last_said(asked) == f"{_confirmed_reply()}\n⚠️ Done, but on Discord:\n- {unposted}"
    assert [line for line in await log_lines(league) if "| /driver assign | Success" in line] == [
        f"{_confirmed_line()}\n  not done: {unposted}"
    ]
    assert league.texts(DIVISIONS[AM][3].lineup) == []
    assert await stopped_job(league.db_path) is None
