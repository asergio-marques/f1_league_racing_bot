"""`/driver reject` — turning down an approved driver who has not been placed (issue #220).

Available where a window's drivers are settled: in Placements and in Ongoing, placements. The
driver returns to Not Signed Up and loses the driver role; their signup stays with the season, and
ceases to be approved (the signup specification).

The command is a change on the league's lane (#283): the driver named at the ask by their profile,
the queue's acknowledgement its reply, one save writing the turn-down, the approval's withdrawal
through core's driver-turned-down hook, its `DRIVER_REJECT` audit entry and its line with the
queue's clock, then a step taking the driver role that ends on a fault rather than stopping the
lane. These run on `season_league`'s season, in Placements, or `placing_league`'s, mid-season
placements, with the signup module on, the league's driver role set, and Valtteri (106) approved
for the season and never placed: Unassigned, his signup approved, holding the driver role.
"""
from __future__ import annotations

import pytest

from tests.core.test_driver_move import _ADMIN, _as_logged
from tests.core.test_driver_unassign import _charles_also_in_pro

_NOT_PLACING = (
    "⛔ `/driver reject` is available only while the season is in placements, or mid-season "
    "while the drivers of a closed signup window are being placed."
)
_GONE_ACCOUNT = 9999
_PAST_ACCOUNT = (
    f"⛔ <@106> is a past account of a driver whose current account, <@{_GONE_ACCOUNT}>, is not "
    "in the server."
)


def _not_unassigned(name: str = "Valtteri") -> str:
    return (
        f"⛔ **`{name}`** is not an Unassigned driver. A placed driver is unassigned first; a signup "
        "still in review is rejected from its panel."
    )


async def _in_placements(tmp_path):
    from tests.support.season_league import season_league

    return await season_league(tmp_path)


async def _placing_mid_season(tmp_path):
    from tests.support.season_league import placing_league

    return await placing_league(tmp_path)


async def _with_valtteri(league, *others):
    """The signup module on, the league's driver role set, and Valtteri (and each of *others*)
    approved and never placed, his signup for the season approved."""
    from tests.support.season_league import DRIVER_ROLE, UNASSIGNED, approved_unplaced

    await league.switch("signup", True)
    await league.write("UPDATE server_configs SET driver_role_id = ?", DRIVER_ROLE)
    for user_id in (UNASSIGNED, *others):
        await approved_unplaced(league, user_id)
        await league.write(
            "UPDATE signup_records SET approved = 1 WHERE discord_user_id = ?", str(user_id)
        )
    return league


async def _ask_reject(league, user_id):
    """`/driver reject` of the driver *user_id*, as the league admin Admin (77) runs it: the
    interaction. The queue is not run."""
    from leaguebot.core.cogs.driver_cog import DriverCog
    from tests.support.change_queue import tier_member
    from tests.support.season_league import ADMIN_ID
    from tests.support.settings_league import interaction
    from tests.support.undecorate import undecorate

    asked = interaction(
        league.bot, "driver reject",
        user=tier_member("admin", member_id=ADMIN_ID, display_name="Admin"),
    )
    asked.guild = league.guild
    await undecorate(DriverCog.reject)(DriverCog(league.bot), asked, league._member(user_id))
    return asked


def _rejecting(name: str = "Valtteri") -> str:
    """How the queue words `/driver reject` of *name*."""
    return f"Turning down **`{name}`**"


def _turned_down(name: str = "Valtteri") -> str:
    """`/driver reject`'s reply once done: today's."""
    return f"✅ Turned down **`{name}`**. They are no longer signed up."


def _reject_line(name: str = "Valtteri", user_id: int = 106) -> str:
    """`/driver reject`'s line in the log channel, word for word: today's, the member asking
    named as every change on the queue names them."""
    return f"{_ADMIN} | /driver reject | Success\n  user: `{name}` (`<@{user_id}>`)"


def _reject_refusal(reply: str) -> str:
    from leaguebot.framework.utils.log_lines import reply_reason

    return f"⛔ `/driver reject` refused for {_ADMIN} — {_as_logged(reply_reason(reply))}"


def _reject_lines(lines):
    return [line for line in lines if "/driver reject" in line]


async def _drivers(league):
    """Every driver's state and how many of their signups are approved, by profile id."""
    rows = await league.rows(
        "SELECT dp.id, dp.current_state, "
        "  (SELECT COUNT(*) FROM signup_records sr JOIN driver_accounts da "
        "     ON da.discord_user_id = sr.discord_user_id "
        "   WHERE da.driver_profile_id = dp.id AND sr.approved = 1) AS approved "
        "FROM driver_profiles dp ORDER BY dp.id"
    )
    return {row["id"]: (row["current_state"], row["approved"]) for row in rows}


async def _valtteri(league):
    """Valtteri's state, how many of his signups are approved, and how many he has."""
    from tests.support.season_league import UNASSIGNED, profile_id

    [row] = await league.rows(
        "SELECT current_state, "
        "  (SELECT COUNT(*) FROM signup_records WHERE discord_user_id = ? AND approved = 1) "
        "    AS approved, "
        "  (SELECT COUNT(*) FROM signup_records WHERE discord_user_id = ?) AS signups "
        "FROM driver_profiles WHERE id = ?",
        str(UNASSIGNED), str(UNASSIGNED), profile_id(UNASSIGNED),
    )
    return row["current_state"], row["approved"], row["signups"]


_STANDING = ("UNASSIGNED", 1, 1)


async def _reject_audits(league):
    from tests.support.settings_league import audit_rows

    return [
        row for row in await audit_rows(league.db_path) if row["change_type"] == "DRIVER_REJECT"
    ]


async def _approve_placements(league):
    await league.write("UPDATE seasons SET status = 'ACTIVE', stage = 'ONGOING'")


def _season_back_at(stage: str):
    """The season, still in setup, back at *stage*: before its placements."""

    async def back_at(league):
        await league.write("UPDATE seasons SET stage = ?", stage)

    return back_at


async def _valtteri_in_review(league):
    from tests.support.season_league import UNASSIGNED, profile_id

    await league.write(
        "UPDATE driver_profiles SET current_state = 'PENDING_ADMIN_APPROVAL' WHERE id = ?",
        profile_id(UNASSIGNED),
    )


async def _valtteri_turned_down(league):
    from tests.support.season_league import UNASSIGNED, profile_id

    await league.write(
        "UPDATE driver_profiles SET current_state = 'NOT_SIGNED_UP' WHERE id = ?",
        profile_id(UNASSIGNED),
    )


async def _valtteri_placed(league):
    """Valtteri takes McLaren's second seat in Am, unconfirmed, as `/driver assign` would leave
    him: Assigned."""
    from tests.support.season_league import AM, MCLAREN, SEASON_ID, UNASSIGNED, profile_id

    await league.write(
        "UPDATE driver_profiles SET current_state = 'ASSIGNED' WHERE id = ?",
        profile_id(UNASSIGNED),
    )
    await league.write(
        "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
        "VALUES (?, 2, ?)", MCLAREN, profile_id(UNASSIGNED),
    )
    await league.write(
        "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
        "team_seat_id, committed) SELECT ?, ?, ?, id, 0 FROM team_seats "
        "WHERE team_instance_id = ? AND seat_number = 2",
        profile_id(UNASSIGNED), SEASON_ID, AM, MCLAREN,
    )


async def _signup_off(league):
    """The signup module off."""
    await league.switch("signup", False)


def _no_unconfirmed(name: str) -> str:
    """`/driver reject`'s refusal, with the signup module off, of a driver holding a confirmed
    placement."""
    return f"⛔ **`{name}`** holds no unconfirmed placement to turn down."


async def _valtteri_on_an_account_gone_from_the_server(league):
    """Valtteri's current account becomes 9999, which is not in the server; 106 is then a past
    account of his."""
    from tests.support.season_league import UNASSIGNED, profile_id

    await league.write(
        "UPDATE driver_profiles SET discord_user_id = ? WHERE id = ?",
        str(_GONE_ACCOUNT), profile_id(UNASSIGNED),
    )
    league.absent.add(_GONE_ACCOUNT)


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(_in_placements, id="in-placements"),
        pytest.param(_placing_mid_season, id="mid-season-placements"),
    ],
)
@pytest.mark.xfail(strict=True, reason="#901: driver replies do not yet give names in code")
async def test_a_driver_rejection_its_withdrawal_audit_entry_and_line_are_one_save_then_the_role(
    tmp_path, build,
):
    """The core specification's turn-down of an approved driver and its record of what changed.
    The season is in Placements, or placing drivers mid-season; Valtteri is Unassigned, his signup
    approved, holding the driver role. The league admin Admin (77) runs `/driver reject` of
    Valtteri. They are answered at once with the queue's acknowledgement, "Turning down
    **`Valtteri`**", naming its first job, and nothing is changed and no role taken until the queue
    runs the change, of kind `core.driver_reject`. Once it has, Valtteri is Not Signed Up; his
    signup stays with the season but is no longer approved, withdrawn through the
    driver-turned-down hook in the same save; one audit entry, `DRIVER_REJECT`, by Admin, on no
    division, stamped with the queue's clock, records him, Unassigned before and Not Signed Up
    after;
    the log channel holds today's success line once; the driver role is taken from him; and the
    acknowledgement is updated to today's reply, "✅ Turned down **`Valtteri`**. They are no longer
    signed up."."""
    from tests.support.change_queue import change_rows, run_queue, step_rows
    from tests.support.season_league import DRIVER_ROLE, UNASSIGNED
    from tests.support.settings_league import last_said, log_lines, said
    from tests.support.setup_rounds import acknowledged

    league = await _with_valtteri(await build(tmp_path))
    asked = await _ask_reject(league, UNASSIGNED)

    first_job = (await step_rows(league.db_path))[0]["id"]
    assert said(asked)[0] == f"{acknowledged(_rejecting())} It begins with job #{first_job}."
    assert [row["kind"] for row in await change_rows(league.db_path)] == ["core.driver_reject"]
    assert await _valtteri(league) == _STANDING
    assert league.revoked == {} and league.granted == {}
    await run_queue(league.bot)

    assert await _valtteri(league) == ("NOT_SIGNED_UP", 0, 1)
    [entry] = await _reject_audits(league)
    assert (entry["actor_id"], entry["division_id"]) == (77, None)
    assert entry["old_value"] == {"state": "UNASSIGNED", "discord_user_id": str(UNASSIGNED)}
    assert entry["new_value"] == {"new_state": "NOT_SIGNED_UP"}
    assert entry["timestamp"] == league.clock.now.isoformat()
    assert _reject_lines(await log_lines(league)) == [_reject_line()]
    assert league.revoked == {UNASSIGNED: [DRIVER_ROLE]}
    assert league.revoke_reasons == {UNASSIGNED: ["Driver rejected"]}
    assert league.granted == {}
    assert last_said(asked) == _turned_down()


@pytest.mark.parametrize(
    "build, setup, user_id, reply",
    [
        pytest.param(
            _in_placements, _season_back_at("CONFIGURATION"), 106, _NOT_PLACING,
            id="in-configuration",
        ),
        pytest.param(
            _in_placements, _season_back_at("SIGNUPS"), 106, _NOT_PLACING, id="in-signups",
        ),
        pytest.param(
            _in_placements, _approve_placements, 106, _NOT_PLACING, id="placements-approved",
        ),
        pytest.param(
            _in_placements, None, 103, _not_unassigned("Charles"), id="a-placed-driver",
            marks=pytest.mark.xfail(
                strict=True, reason="#901: driver replies do not yet give names in code"),
        ),
        pytest.param(
            _in_placements, _valtteri_in_review, 106, _not_unassigned(), id="a-signup-in-review",
            marks=pytest.mark.xfail(
                strict=True, reason="#901: driver replies do not yet give names in code"),
        ),
        pytest.param(
            _in_placements, _valtteri_turned_down, 106, _not_unassigned(), id="not-signed-up",
            marks=pytest.mark.xfail(
                strict=True, reason="#901: driver replies do not yet give names in code"),
        ),
        pytest.param(
            _in_placements, _valtteri_on_an_account_gone_from_the_server, 106, _PAST_ACCOUNT,
            id="a-past-account-whose-current-one-left",
        ),
        pytest.param(
            _placing_mid_season, _signup_off, 101, _no_unconfirmed("Lewis"),
            id="signup-off-mid-season-a-confirmed-driver",
            marks=pytest.mark.xfail(
                strict=True, reason="#901: driver replies do not yet give names in code"),
        ),
    ],
)
async def test_a_driver_rejection_is_refused_at_the_ask(tmp_path, build, setup, user_id, reply):
    """The season is in Placements; Valtteri is Unassigned and approved, Charles (103) placed at
    McLaren in Am. The league admin runs `/driver reject` where it cannot be done: the season
    still in Configuration or in Signups; the placements approved and the season Ongoing; of
    Charles, a placed driver; of Valtteri with his signup back in review, or already Not Signed Up;
    or of Valtteri's account 106 once his current account is another that has left the server.
    They are refused at once, in today's words, and the log channel takes the refusal as its one
    line. Nothing is asked of the queue, every driver's state and approvals stand, no audit entry
    is written and no role is touched. Takes the place of the mocked "refused outside the placing
    stages" and "only an Unassigned driver" tests.

    #624: mid-season, while the drivers of a closed window are placed, with the signup module off,
    Lewis (101), whose placement at Ferrari in Pro is confirmed, is refused: "**`Lewis`** holds no
    unconfirmed placement to turn down."."""
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await _with_valtteri(await build(tmp_path))
    if setup is not None:
        await setup(league)
    standing = await _drivers(league)
    asked = await _ask_reject(league, user_id)

    assert last_said(asked) == reply
    assert await log_lines(league) == [_reject_refusal(reply)]
    assert await change_rows(league.db_path) == []
    assert await _drivers(league) == standing
    assert await audit_rows(league.db_path) == []
    assert league.revoked == {} and league.granted == {}


@pytest.mark.xfail(strict=True, reason="#901: driver replies do not yet give names in code")
async def test_a_failed_driver_rejection_changes_nothing(tmp_path):
    """The season is in Placements; Valtteri is Unassigned and approved. The league admin runs
    `/driver reject` of Valtteri, and as the queue runs it the database fails writing the audit
    entry. Nothing of the rejection is saved, the turn-down, the approval's withdrawal, its audit
    entry and its line being one save: Valtteri is Unassigned with his signup approved, no audit
    entry is written, the log channel holds no success line and no role is touched on Discord.
    The league's lane stops at the job. Once a league admin discards the stopped job, the reply
    says "Nothing was turned down: **`Valtteri`** is still an Unassigned driver. Run `/driver
    reject` again."; and the lane is clear."""
    from tests.support.change_queue import discard_job, run_queue, stopped_job
    from tests.support.season_league import UNASSIGNED
    from tests.support.settings_league import audit_rows, fault_in, last_said, log_lines

    league = await _with_valtteri(await _in_placements(tmp_path))
    asked = await _ask_reject(league, UNASSIGNED)
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)

    assert await _valtteri(league) == _STANDING
    assert await audit_rows(league.db_path) == []
    assert not any("| Success" in line for line in await log_lines(league))
    assert league.revoked == {} and league.granted == {}
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert last_said(asked) == (
        "Nothing was turned down: **`Valtteri`** is still an Unassigned driver. Run `/driver reject` "
        "again."
    )
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize(
    "meanwhile, reply, standing",
    [
        pytest.param(
            _approve_placements, _NOT_PLACING, _STANDING, id="the-placements-approved",
        ),
        pytest.param(
            _valtteri_in_review, _not_unassigned(), ("PENDING_ADMIN_APPROVAL", 1, 1),
            id="back-in-review",
            marks=pytest.mark.xfail(
                strict=True, reason="#901: driver replies do not yet give names in code"),
        ),
        pytest.param(
            _valtteri_on_an_account_gone_from_the_server, _PAST_ACCOUNT, _STANDING,
            id="now-a-past-account-whose-current-one-left",
        ),
        pytest.param(
            _valtteri_placed, _not_unassigned(), ("ASSIGNED", 1, 1), id="placed-meanwhile",
            marks=pytest.mark.xfail(
                strict=True, reason="#901: driver replies do not yet give names in code"),
        ),
    ],
)
async def test_a_driver_rejection_is_judged_again_as_it_starts(
    tmp_path, meanwhile, reply, standing,
):
    """The season is in Placements; Valtteri is Unassigned and approved. The league admin runs
    `/driver reject` of Valtteri and is acknowledged; before the queue runs it, the placements are
    approved and the season is Ongoing, Valtteri's signup is put back in review, Valtteri's
    current account becomes another that has left the server, or, the signup module being on,
    Valtteri is placed at McLaren in Am, unconfirmed, and Assigned. The queue runs. The rejection is
    refused as it starts, in the words it would meet at the ask, its acknowledgement updated to
    them. Valtteri stands as the meanwhile left him, his signup still approved, no audit entry is
    written, the log channel holds the refusal alone, no role is touched, and the queue is not
    stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.season_league import UNASSIGNED
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await _with_valtteri(await _in_placements(tmp_path))
    refused = await _ask_reject(league, UNASSIGNED)
    await meanwhile(league)
    await run_queue(league.bot)

    assert last_said(refused) == reply
    assert await _valtteri(league) == standing
    assert await audit_rows(league.db_path) == []
    assert await log_lines(league) == [_reject_refusal(reply)]
    assert league.revoked == {} and league.granted == {}
    assert await stopped_job(league.db_path) is None


@pytest.mark.xfail(strict=True, reason="#901: driver replies do not yet give names in code")
async def test_a_driver_rejection_asked_again_while_it_waits_is_refused_as_a_repeat(tmp_path):
    """The core specification's "How a change is carried out": a request repeating a change that
    has not started, with nothing else asked for since on its lane, is refused, saying so. The
    season is in Placements; Valtteri is Unassigned and approved. The league admin runs `/driver
    reject` of Valtteri and is acknowledged; before the queue runs it, they run it again. The
    second is refused at once, in the queue's words, and the log channel takes that refusal as a
    line; only the one change is queued. The queue runs it: Valtteri is Not Signed Up, with one
    audit entry, and the log channel holds the refusal and then the success line."""
    from tests.support.change_queue import change_rows, run_queue
    from tests.support.season_league import UNASSIGNED
    from tests.support.settings_league import log_lines, said
    from tests.support.setup_rounds import acknowledged, repeated

    league = await _with_valtteri(await _in_placements(tmp_path))
    first, repeat = (
        await _ask_reject(league, UNASSIGNED), await _ask_reject(league, UNASSIGNED)
    )

    assert said(first)[0].startswith(acknowledged(_rejecting()))
    assert said(repeat) == [repeated(_rejecting())]
    assert len(await change_rows(league.db_path)) == 1
    await run_queue(league.bot)

    assert await _valtteri(league) == ("NOT_SIGNED_UP", 0, 1)
    assert len(await _reject_audits(league)) == 1
    assert _reject_lines(await log_lines(league)) == [
        _reject_refusal(repeated(_rejecting())), _reject_line(),
    ]


@pytest.mark.xfail(strict=True, reason="#901: driver replies do not yet give names in code")
async def test_the_driver_role_goes_after_the_rejection_is_saved_and_a_refusal_is_reported(
    tmp_path,
):
    """The rejection is saved before the driver role is taken, and a role Discord refuses ends its
    own step rather than stopping the lane (architecture.md, "A job that fails stops its lane").
    The season is in Placements; Valtteri and Kimi (105) are both Unassigned and approved, holding
    the driver role. The league admin runs `/driver reject` of Valtteri, then of Kimi, before the
    queue runs; Discord refuses to take any role from Valtteri (403 Missing Permissions). The queue
    runs both. Valtteri's rejection stands, saved before his role was asked of Discord: he is Not
    Signed Up, his signup no longer approved, and he still holds the driver role. His reply is
    today's, then "⚠️ Done, but on Discord:" and a bullet, "the role <@&820> could not be taken
    from <@106>: Discord refused or failed a request from the bot"; his success line carries a
    "not done:" line in the same words, its mentions written in code as the log channel writes
    every mention. The lane is not stopped, and Kimi's rejection, asked after, goes through: his
    success line written, the driver role taken, his reply today's alone. Takes the place of
    `test_driver_ongoing_commands.py`'s mocked "rejection whose role cannot be removed"."""
    import discord

    from tests.support.change_queue import http_error, run_queue, stopped_job
    from tests.support.season_league import DRIVER_ROLE, SIGNING_UP, UNASSIGNED
    from tests.support.settings_league import last_said, log_lines

    league = await _with_valtteri(await _in_placements(tmp_path), SIGNING_UP)
    league.revoke_fails[UNASSIGNED] = http_error(
        discord.Forbidden, status=403, text="Missing Permissions"
    )
    valtteri = await _ask_reject(league, UNASSIGNED)
    kimi = await _ask_reject(league, SIGNING_UP)
    await run_queue(league.bot)

    problem = (
        f"the role <@&{DRIVER_ROLE}> could not be taken from <@{UNASSIGNED}>: Discord refused or "
        "failed a request from the bot"
    )
    assert await _valtteri(league) == ("NOT_SIGNED_UP", 0, 1)
    assert league.roles_held[UNASSIGNED] == {DRIVER_ROLE}
    assert last_said(valtteri) == f"{_turned_down()}\n⚠️ Done, but on Discord:\n- {problem}"
    assert _reject_lines(await log_lines(league)) == [
        f"{_reject_line()}\n  not done: {_as_logged(problem)}",
        _reject_line("Kimi", SIGNING_UP),
    ]
    assert await stopped_job(league.db_path) is None
    assert league.revoked[SIGNING_UP] == [DRIVER_ROLE]
    assert last_said(kimi) == _turned_down("Kimi")


async def test_a_fake_driver_rejection_takes_no_role(tmp_path):
    """The core specification's fake driver, never granted or revoked a Discord role. Test mode is
    on and the season in Placements, the league's driver role set; Ghost, a fake driver, is
    Unassigned, and the server double would hand back a member for its ID holding the driver role.
    The league admin Admin (77) runs `/driver reject` of Ghost and the queue runs the change: Ghost
    is Not Signed Up, and no role is taken from or given to anyone."""
    from tests.support.change_queue import run_queue
    from tests.support.season_league import DRIVER_ROLE

    league = await _with_valtteri(await _in_placements(tmp_path))
    await league.set_test_mode(True)
    await league.write(
        "INSERT INTO driver_profiles (id, discord_user_id, current_state, is_test_driver, "
        "test_display_name) VALUES (90, ?, 'UNASSIGNED', 1, 'Ghost')", str(_GHOST),
    )
    league.roles_held.setdefault(_GHOST, set()).add(DRIVER_ROLE)

    await _ask_reject(league, _GHOST)
    await run_queue(league.bot)

    [state] = await league.rows("SELECT current_state FROM driver_profiles WHERE id = 90")
    assert state["current_state"] == "NOT_SIGNED_UP"
    assert league.revoked == {} and league.granted == {}



_GHOST = 9000000000000000001


async def _charles_twice_placed(build, tmp_path):
    """*build*'s season, the signup module off and the league's driver role set, Charles at
    McLaren in Am and at Ferrari in Pro, neither placement confirmed."""
    from tests.support.season_league import DRIVER_ROLE

    league = await build(tmp_path)
    await league.write("UPDATE server_configs SET driver_role_id = ?", DRIVER_ROLE)
    await _charles_also_in_pro(league)
    return league


async def _charles_state(league):
    """Charles's placements, as (division id, confirmed), the seats he holds, and his state."""
    from tests.support.season_league import CHARLES, profile_id

    placements = await league.rows(
        "SELECT division_id, committed FROM driver_season_assignments "
        "WHERE driver_profile_id = ? ORDER BY division_id", profile_id(CHARLES),
    )
    seats = await league.rows(
        "SELECT team_instance_id, seat_number FROM team_seats WHERE driver_profile_id = ? "
        "ORDER BY team_instance_id", profile_id(CHARLES),
    )
    [state] = await league.rows(
        "SELECT current_state FROM driver_profiles WHERE id = ?", profile_id(CHARLES)
    )
    return (
        [(row["division_id"], bool(row["committed"])) for row in placements],
        [(row["team_instance_id"], row["seat_number"]) for row in seats],
        state["current_state"],
    )


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(_in_placements, id="in-placements"),
        pytest.param(_placing_mid_season, id="mid-season-placements"),
    ],
)
@pytest.mark.xfail(strict=True, reason="#901: driver replies do not yet give names in code")
async def test_with_signup_off_a_rejection_removes_every_unconfirmed_placement(tmp_path, build):
    """#624. The season is in Placements, or placing drivers mid-season, and its configuration was
    confirmed with the signup module off; the league's driver role is set. Charles (103) sits at
    McLaren in Am and at Ferrari in Pro, neither placement confirmed, and is Assigned. The league
    admin Admin (77) runs `/driver reject` of Charles, and the queue runs it. Both placements are
    removed and both seats freed; Charles is Not Signed Up and keeps his profile; one audit entry,
    `DRIVER_REJECT`, by Admin, on no division, records him Assigned before and Not Signed Up
    after; the log channel holds the usual success line once; no role is taken from or given to
    anyone, none having been granted for an unconfirmed placement; and the reply is the usual "✅
    Turned down **`Charles`**. They are no longer signed up."."""
    from tests.support.change_queue import run_queue
    from tests.support.season_league import CHARLES
    from tests.support.settings_league import last_said, log_lines

    league = await _charles_twice_placed(build, tmp_path)
    asked = await _ask_reject(league, CHARLES)
    await run_queue(league.bot)

    assert await _charles_state(league) == ([], [], "NOT_SIGNED_UP")
    [entry] = await _reject_audits(league)
    assert (entry["actor_id"], entry["division_id"]) == (77, None)
    assert entry["old_value"]["state"] == "ASSIGNED"
    assert entry["new_value"]["new_state"] == "NOT_SIGNED_UP"
    assert _reject_lines(await log_lines(league)) == [_reject_line("Charles", CHARLES)]
    assert league.revoked == {} and league.granted == {}
    assert last_said(asked) == _turned_down("Charles")


@pytest.mark.xfail(strict=True, reason="#901: driver replies do not yet give names in code")
async def test_with_signup_off_a_failed_rejection_keeps_every_placement(tmp_path):
    """#624. The season is in Placements, the signup module off; Charles sits at McLaren in Am and
    at Ferrari in Pro, neither confirmed. The league admin runs `/driver reject` of Charles, and
    as the queue runs it the database fails writing the audit entry. Nothing is saved: Charles
    keeps both placements and seats and is Assigned, no audit entry is written and the log channel
    holds no success line. The lane stops at the job; once a league admin discards it, the reply
    says "Nothing was turned down: **`Charles`** keeps their placements. Run `/driver reject`
    again."."""
    from tests.support.change_queue import discard_job, run_queue, stopped_job
    from tests.support.season_league import AM, CHARLES, FERRARI, MCLAREN, PRO
    from tests.support.settings_league import fault_in, last_said, log_lines

    league = await _charles_twice_placed(_in_placements, tmp_path)
    asked = await _ask_reject(league, CHARLES)
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)

    assert await _charles_state(league) == (
        [(PRO, False), (AM, False)], [(FERRARI, 3), (MCLAREN, 1)], "ASSIGNED"
    )
    assert await _reject_audits(league) == []
    assert not any("| Success" in line for line in await log_lines(league))
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert last_said(asked) == (
        "Nothing was turned down: **`Charles`** keeps their placements. Run `/driver reject` again."
    )
