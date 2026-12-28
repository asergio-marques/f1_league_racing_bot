"""`/driver unassign` on the change queue (#283).

The command is a change on the league's lane: the driver and the division named at the ask by
their ids, the queue's acknowledgement its reply, and one save (`unassign_on`) writing the
removal, its `DRIVER_UNASSIGN` audit entry and its line with the queue's clock. The placement it
removes is never confirmed, so no role is taken back and no lineup posted.

These run on `season_league`'s season, in Placements, Conor alone at Golf in Am, his
placement not confirmed; or on `placing_league`'s, mid-season placements, where it is the same.
The signup module is off unless a test turns it on.
"""
from __future__ import annotations

import pytest

from tests.core.test_driver_move import _ADMIN


_NOT_PLACING = (
    "⛔ `/driver unassign` is available only while the season is in placements, or mid-season "
    "while the drivers of a closed signup window are being placed."
)
_NOT_THERE = "⛔ Driver is not assigned to any team in **Am**."
_CONFIRMED = (
    "⛔ That placement has been confirmed. Move the driver with `/driver move`, or release them "
    "from the division with `/driver release`."
)


async def _ask_unassign(league, user_id, division="Am", *, by_account=False):
    """`/driver unassign` of the driver *user_id* from *division*, as the league admin Admin (77)
    runs it, the driver picked in `user`, or, *by_account*, typed as `<@id>` in `account`: the
    interaction. The queue is not run."""
    from leaguebot.core.cogs.driver_cog import DriverCog
    from tests.support.change_queue import tier_member
    from tests.support.season_league import ADMIN_ID
    from tests.support.settings_league import interaction
    from tests.support.undecorate import undecorate

    asked = interaction(
        league.bot, "driver unassign",
        user=tier_member("admin", member_id=ADMIN_ID, display_name="Admin"),
    )
    asked.guild = league.guild
    await undecorate(DriverCog.unassign)(
        DriverCog(league.bot), asked, division=division,
        **({"account": f"<@{user_id}>"} if by_account else {"user": league._member(user_id)}),
    )
    return asked


async def _conor(league):
    """Where Conor sits, (division, team, whether confirmed), and his state."""
    rows = await league.rows(
        "SELECT d.name AS division, ti.name AS team, dsa.committed "
        "FROM driver_season_assignments dsa "
        "JOIN divisions d ON d.id = dsa.division_id "
        "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
        "JOIN team_instances ti ON ti.id = ts.team_instance_id "
        "WHERE dsa.driver_profile_id = 43"
    )
    [state] = await league.rows("SELECT current_state FROM driver_profiles WHERE id = 43")
    return (
        [(r["division"], r["team"], bool(r["committed"])) for r in rows], state["current_state"]
    )


_SEATED = ([("Am", "Golf", False)], "ASSIGNED")


def _unassigning(name: str = "Conor") -> str:
    """How the queue words `/driver unassign` of *name* from Am."""
    return f"Unassigning **`{name}`** from **Am**"


def _unassign_line(name: str = "Conor", user_id: int = 103) -> str:
    """`/driver unassign`'s line in the log channel, word for word: today's, the member asking
    named as every change on the queue names them."""
    return (
        f"{_ADMIN} | /driver unassign | Success\n"
        f"  user: `{name}` (`<@{user_id}>`)\n"
        f"  division: Am"
    )


def _unassign_refusal(reply: str) -> str:
    from leaguebot.framework.utils.log_lines import reply_reason

    return f"⛔ `/driver unassign` refused for {_ADMIN} — {reply_reason(reply)}"


def _unassign_lines(lines):
    return [line for line in lines if "/driver unassign" in line]


async def _unassign_audits(league):
    from tests.support.settings_league import audit_rows

    return [
        row for row in await audit_rows(league.db_path) if row["change_type"] == "DRIVER_UNASSIGN"
    ]


async def _in_placements(tmp_path):
    from tests.support.season_league import season_league

    return await season_league(tmp_path)


async def _placing_mid_season(tmp_path):
    from tests.support.season_league import placing_league

    return await placing_league(tmp_path)


async def _approve_placements(league):
    await league.write("UPDATE seasons SET status = 'ACTIVE', stage = 'ONGOING'")


async def _take_conor_out_of_am(league):
    await league.write("UPDATE team_seats SET driver_profile_id = NULL WHERE driver_profile_id = 43")
    await league.write("DELETE FROM driver_season_assignments WHERE driver_profile_id = 43")


async def _confirm_conor(league):
    await league.write(
        "UPDATE driver_season_assignments SET committed = 1 WHERE driver_profile_id = 43"
    )


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(_in_placements, id="in-placements"),
        pytest.param(_placing_mid_season, id="mid-season-placements"),
    ],
)
async def test_a_driver_unassignment_and_its_audit_entry_and_line_are_one_save(tmp_path, build):
    """The core specification's removal of a placement and its record of what changed. The season
    is in Placements, or placing drivers mid-season, the signup module on; Conor sits alone at
    Golf in Am, his
    placement not confirmed. The league admin Admin (77) runs `/driver unassign` of Conor from
    Am. They are answered at once with the queue's acknowledgement, "Unassigning **`Conor`** from
    **Am**", naming its first job, and nothing is removed until the queue runs the change, of kind
    `core.driver_unassign`. Once it has, Conor sits nowhere and is Unassigned, his seat free;
    one audit entry, `DRIVER_UNASSIGN`, by Admin, on Am, stamped with the queue's clock, records
    Golf before and Conor Unassigned with no seat left after; the log channel holds today's
    success line once; no role is taken on Discord and no lineup is posted, the placement having
    been unconfirmed; and the acknowledgement is updated to today's reply, "✅ Removed
    **`Conor`** from **Golf GP** in **Am**."."""
    from tests.support.change_queue import change_rows, run_queue, step_rows
    from tests.support.season_league import AM, DIVISIONS, PRO
    from tests.support.settings_league import last_said, log_lines, said
    from tests.support.setup_rounds import acknowledged

    league = await build(tmp_path)
    await league.switch("signup", True)
    asked = await _ask_unassign(league, 103)

    first_job = (await step_rows(league.db_path))[0]["id"]
    assert said(asked)[0] == f"{acknowledged(_unassigning())} It begins with job #{first_job}."
    assert [row["kind"] for row in await change_rows(league.db_path)] == [
        "core.driver_unassign"
    ]
    assert await _conor(league) == _SEATED
    await run_queue(league.bot)

    assert await _conor(league) == ([], "UNASSIGNED")
    assert await league.rows("SELECT 1 FROM team_seats WHERE driver_profile_id = 43") == []
    [entry] = await _unassign_audits(league)
    assert (entry["actor_id"], entry["division_id"]) == (77, AM)
    assert entry["old_value"]["team"] == "Golf"
    assert entry["new_value"] == {"new_state": "UNASSIGNED", "has_remaining": False}
    assert entry["timestamp"] == league.clock.now.isoformat()
    assert _unassign_lines(await log_lines(league)) == [_unassign_line()]
    assert league.revoked == {} and league.granted == {}
    assert league.texts(DIVISIONS[AM][3].lineup) == []
    assert league.texts(DIVISIONS[PRO][3].lineup) == []
    assert last_said(asked) == "✅ Removed **`Conor`** from **Golf GP** in **Am**."


async def test_a_failed_driver_unassignment_removes_nothing(tmp_path):
    """The season is in Placements; Conor sits at Golf in Am. The league admin runs `/driver
    unassign` of Conor from Am, and as the queue runs it the database fails writing the audit
    entry. Nothing of the removal is saved, the removal, its audit entry and its line being one
    save: Conor still sits at Golf in Am, Assigned, no audit entry is written and the log
    channel holds no success line. The league's lane stops at the job. Once a league admin
    discards the stopped job, the reply says "Nothing was unassigned: **`Conor`** keeps their seat
    in **Am**. Run `/driver unassign` again."; and the lane is clear."""
    from tests.support.change_queue import discard_job, run_queue, stopped_job
    from tests.support.settings_league import fault_in, last_said, log_lines

    league = await _in_placements(tmp_path)
    asked = await _ask_unassign(league, 103)
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)

    assert await _conor(league) == _SEATED
    assert await _unassign_audits(league) == []
    assert not any("| Success" in line for line in await log_lines(league))
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert last_said(asked) == (
        "Nothing was unassigned: **`Conor`** keeps their seat in **Am**. "
        "Run `/driver unassign` again."
    )
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize(
    "build, meanwhile, reply, conor",
    [
        pytest.param(
            _in_placements, _approve_placements, _NOT_PLACING, _SEATED,
            id="the-placements-approved",
        ),
        pytest.param(
            _in_placements, _take_conor_out_of_am, _NOT_THERE, ([], "ASSIGNED"),
            id="no-longer-seated-there",
        ),
        pytest.param(
            _placing_mid_season, _confirm_conor, _CONFIRMED, ([("Am", "Golf", True)],
                                                                "ASSIGNED"),
            id="the-placement-confirmed",
        ),
    ],
)
async def test_a_driver_unassignment_is_judged_again_as_it_starts(
    tmp_path, build, meanwhile, reply, conor
):
    """Conor sits at Golf in Am, unconfirmed. The league admin runs `/driver unassign` of
    Conor from Am and is acknowledged; before the queue runs it, the season's placements are
    approved (Ongoing), Conor is taken out of Am, or, the season placing drivers mid-season,
    his placement is confirmed. The queue runs. The removal is refused as it starts, in the words
    it would meet at the ask, its acknowledgement updated to them: "`/driver unassign` is
    available only while the season is in placements, or mid-season while the drivers of a closed
    signup window are being placed.", "Driver is not assigned to any team in **Am**." or "That
    placement has been confirmed. Move the driver with `/driver move`, or release them from the
    division with `/driver release`.". Conor stands as the meanwhile left him, no audit entry is
    written, the log channel holds the refusal alone, no role is touched, and the queue is not
    stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.settings_league import last_said, log_lines

    league = await build(tmp_path)
    refused = await _ask_unassign(league, 103)
    await meanwhile(league)
    await run_queue(league.bot)

    assert last_said(refused) == reply
    assert await _conor(league) == conor
    assert await _unassign_audits(league) == []
    assert _unassign_lines(await log_lines(league)) == [_unassign_refusal(reply)]
    assert league.revoked == {} and league.granted == {}
    assert await stopped_job(league.db_path) is None


@pytest.mark.xfail(strict=True, reason="#1110: `/driver unassign` takes no `account`")
async def test_a_driver_who_has_left_the_server_is_unassigned(tmp_path):
    """A manager can free the seat of a driver who has left [COR-ACC-005, COR-PLC-007]. The season
    is in Placements, the signup module on; Conor sits at Golf in Am, unconfirmed, and has left the
    server. The league admin runs `/driver unassign` typing `<@103>` in `account`, from Am, and
    the queue runs it. Conor sits nowhere and is Unassigned; one `DRIVER_UNASSIGN` audit entry is
    written; the log channel holds the usual success line, naming him as his signup does; and the
    reply is the usual one, then "They have left the server."."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.season_league import CONOR
    from tests.support.settings_league import last_said, log_lines

    league = await _in_placements(tmp_path)
    await league.switch("signup", True)
    league.absent.add(CONOR)
    asked = await _ask_unassign(league, CONOR, by_account=True)
    await run_queue(league.bot)

    assert await _conor(league) == ([], "UNASSIGNED")
    assert len(await _unassign_audits(league)) == 1
    assert _unassign_lines(await log_lines(league)) == [_unassign_line()]
    assert last_said(asked) == (
        "✅ Removed **`Conor`** from **Golf GP** in **Am**. They have left the server."
    )
    assert await stopped_job(league.db_path) is None


async def test_a_driver_whose_old_account_left_is_not_said_to_have_left(tmp_path):
    """Only the current account leaving the server is the driver leaving it [COR-ACC-027]. The
    season is in Placements; Conor (103) sits at Golf in Am. The league admin runs `/driver
    unassign` of Conor from Am. Before the queue runs it, Conor's current account becomes 5353,
    which is on the server, and 103 leaves the server. The queue runs the change: Conor sits
    nowhere, and the reply is the usual one, saying nothing of leaving."""
    from tests.support.change_queue import run_queue
    from tests.support.season_league import CONOR
    from tests.support.settings_league import last_said

    league = await _in_placements(tmp_path)
    asked = await _ask_unassign(league, CONOR)
    await league.write("UPDATE driver_profiles SET discord_user_id = '5353' WHERE id = 43")
    league.absent.add(CONOR)
    await run_queue(league.bot)

    assert await _conor(league) == ([], "NOT_SIGNED_UP")
    assert last_said(asked) == "✅ Removed **`Conor`** from **Golf GP** in **Am**."


async def _victor_unassigned(league):
    """Victor (106) is approved and never placed, Unassigned, with the signup module on."""
    from tests.support.season_league import approved_unplaced

    await league.switch("signup", True)
    await approved_unplaced(league)


_NOT_ASSIGNED = (
    "⛔ Driver must be in Assigned state to be unassigned (current state: Unassigned)."
)


@pytest.mark.parametrize(
    ("setup", "user_id", "reply"),
    [
        pytest.param(_take_conor_out_of_am, 103, _NOT_THERE, id="no-seat-in-am"),
        pytest.param(_victor_unassigned, 106, _NOT_ASSIGNED, id="an-unassigned-driver"),
    ],
)
async def test_a_driver_unassignment_is_refused_at_the_ask(tmp_path, setup, user_id, reply):
    """The season is in Placements. Either Conor holds no seat in Am, or Victor, approved
    with the signup module on and never placed, is Unassigned. The league admin runs `/driver
    unassign` of him from Am. They are refused at once: "Driver is not assigned to any team in
    **Am**." for Conor, and for Victor "Driver must be in Assigned state to be unassigned
    (current state: Unassigned).", the state named by its own name (#624); the log channel takes
    the refusal as its one line. Nothing is asked of the queue, no audit entry is written and no
    role touched. Takes the place of `test_driver_cog_refusals.py`'s "unassign refused by the
    service" case and `test_driver_cog.py`'s `test_a_refused_unassignment_is_reported_not_raised`,
    which mocked the service."""
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await _in_placements(tmp_path)
    await setup(league)
    asked = await _ask_unassign(league, user_id)

    assert last_said(asked) == reply
    assert _unassign_lines(await log_lines(league)) == [_unassign_refusal(reply)]
    assert await change_rows(league.db_path) == []
    assert await audit_rows(league.db_path) == []
    assert league.granted == {} and league.revoked == {}


async def test_unassigning_a_driver_who_holds_no_seat_names_no_team(tmp_path):
    """The season is in Placements; Conor is of Am but holds no seat in it, his seat at Golf
    freed. The league admin runs `/driver unassign` of Conor from Am, and the queue runs it. The
    reply names the division alone, "✅ Removed **`Conor`** in **Am**.", rather than an empty
    team. Takes the place of `test_driver_cog.py`'s
    `test_unassigning_a_driver_who_held_no_seat_omits_the_team`, which mocked the service."""
    from tests.support.change_queue import run_queue
    from tests.support.settings_league import last_said

    league = await _in_placements(tmp_path)
    await league.write("UPDATE team_seats SET driver_profile_id = NULL WHERE driver_profile_id = 43")
    await league.write(
        "UPDATE driver_season_assignments SET team_seat_id = NULL WHERE driver_profile_id = 43"
    )
    asked = await _ask_unassign(league, 103)
    await run_queue(league.bot)

    assert last_said(asked) == "✅ Removed **`Conor`** in **Am**."
    assert await league.rows(
        "SELECT 1 FROM driver_season_assignments WHERE driver_profile_id = 43"
    ) == []


async def test_a_driver_unassignment_asked_again_while_it_waits_is_refused_as_a_repeat(tmp_path):
    """The core specification's "How a change is carried out": a request repeating a change that
    has not started, with nothing else asked for since on its lane, is refused, saying so. The
    season is in Placements, the signup module on; Conor sits at Golf in Am. The league admin runs `/driver
    unassign` of Conor from Am and is acknowledged; before the queue runs it, they run it
    again. The second is refused at once, in the queue's words, and the log channel takes that
    refusal as a line; only the one change is queued. The queue runs it: Conor sits nowhere,
    with one audit entry, and the log channel holds the refusal and then the success line."""
    from tests.support.change_queue import change_rows, run_queue
    from tests.support.settings_league import log_lines, said
    from tests.support.setup_rounds import acknowledged, repeated

    league = await _in_placements(tmp_path)
    await league.switch("signup", True)
    first, repeat = await _ask_unassign(league, 103), await _ask_unassign(league, 103)

    assert said(first)[0].startswith(acknowledged(_unassigning()))
    assert said(repeat) == [repeated(_unassigning())]
    assert len(await change_rows(league.db_path)) == 1
    await run_queue(league.bot)

    assert await _conor(league) == ([], "UNASSIGNED")
    assert len(await _unassign_audits(league)) == 1
    assert _unassign_lines(await log_lines(league)) == [
        _unassign_refusal(repeated(_unassigning())), _unassign_line(),
    ]


async def _conor_also_in_pro(league):
    """Conor takes Echo's third seat in Pro as well, unconfirmed, as a second `/driver
    assign` would leave him."""
    from tests.support.season_league import CONOR, ECHO, PRO, SEASON_ID, profile_id

    await league.write(
        "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
        "VALUES (?, 3, ?)", ECHO, profile_id(CONOR),
    )
    await league.write(
        "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
        "team_seat_id, committed) SELECT ?, ?, ?, id, 0 FROM team_seats "
        "WHERE team_instance_id = ? AND seat_number = 3",
        profile_id(CONOR), SEASON_ID, PRO, ECHO,
    )


async def _nothing_else(league):
    return None


@pytest.mark.parametrize(
    "elsewhere, left, state",
    [
        pytest.param(_nothing_else, [], "NOT_SIGNED_UP", id="last-placement"),
        pytest.param(
            _conor_also_in_pro, [("Pro", "Echo", False)], "ASSIGNED", id="another-left"
        ),
    ],
)
async def test_with_signup_off_an_unassignment_leaves_the_driver_as_the_placements_left(
    tmp_path, elsewhere, left, state
):
    """#624. The season is in Placements and its configuration was confirmed with the signup
    module off; Conor sits at Golf in Am, unconfirmed, and either holds no other placement
    or sits at Echo in Pro as well, also unconfirmed. The league admin Admin (77) runs `/driver
    unassign` of Conor from Am, and the queue runs it. Conor no longer sits in Am. With no
    other placement left he goes back to Not Signed Up, as he was before he was placed, and keeps
    his profile; with his Pro placement left he stays Assigned there. One audit entry,
    `DRIVER_UNASSIGN`, by Admin, on Am, records Golf before and his state after; the log
    channel holds the usual success line; no role is touched; and the reply is the usual "✅
    Removed **`Conor`** from **Golf GP** in **Am**."."""
    from tests.support.change_queue import run_queue
    from tests.support.season_league import AM
    from tests.support.settings_league import last_said, log_lines

    league = await _in_placements(tmp_path)
    await elsewhere(league)
    asked = await _ask_unassign(league, 103)
    await run_queue(league.bot)

    assert await _conor(league) == (left, state)
    [entry] = await _unassign_audits(league)
    assert (entry["actor_id"], entry["division_id"]) == (77, AM)
    assert entry["old_value"]["team"] == "Golf"
    assert entry["new_value"] == {"new_state": state, "has_remaining": bool(left)}
    assert _unassign_lines(await log_lines(league)) == [_unassign_line()]
    assert league.revoked == {} and league.granted == {}
    assert last_said(asked) == "✅ Removed **`Conor`** from **Golf GP** in **Am**."
