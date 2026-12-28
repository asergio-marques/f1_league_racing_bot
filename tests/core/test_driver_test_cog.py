"""The test-mode `/driver` group: every driver command acts on a fake driver as on a real one (#600).

Discord's member field cannot carry a fake driver, so while test mode is on `/driver` is a group of
its own, `DriverTestCog`, whose driver fields take text, a mention alone (#593). The text is resolved
to the driver's profile through any account they have held, and the command asks the queue for the
very change the member group asks for, the fake driver named by its test name. Each command keeps
its tier, and the group is kept off the global tree as its cog loads, so the two never clash there.

These run on `season_league`'s season (Placements unless moved on), with test mode on unless said
otherwise: Conor (103) is seated at Golf in Am; with `extra_drivers`, the fake driver Tester
(104) at Golf's second seat in Am; Victor (106) approved and never placed
(`approved_unplaced`); and Ghost (`GHOST`), a fake driver, Unassigned with no seat.
"""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

GHOST = 9000000000000000001
GHOST_PROFILE = 90
TESTER = 104


async def _league(tmp_path, *, test_mode: bool = True, ongoing: bool = False):
    """The league of the module docstring: Tester named, Ghost and Victor Unassigned."""
    from tests.support.season_league import approved_unplaced, season_league

    league = await season_league(tmp_path, extra_drivers=True, test_mode=test_mode)
    await league.write(
        "UPDATE driver_profiles SET test_display_name = 'Tester' WHERE discord_user_id = ?",
        str(TESTER),
    )
    await league.write(
        "INSERT INTO driver_profiles (id, discord_user_id, current_state, is_test_driver, "
        "test_display_name) VALUES (?, ?, 'UNASSIGNED', 1, 'Ghost')",
        GHOST_PROFILE, str(GHOST),
    )
    await approved_unplaced(league)
    if ongoing:
        await league.write("UPDATE seasons SET status = 'ACTIVE', stage = 'ONGOING'")
        await league.write("UPDATE divisions SET status = 'ACTIVE'")
        await league.write("UPDATE driver_season_assignments SET committed = 1")
    return league


def _asked_by_admin(league, command: str):
    """The interaction of the league admin Admin (77) running `/<command>`."""
    from tests.support.change_queue import tier_member
    from tests.support.season_league import ADMIN_ID
    from tests.support.settings_league import interaction

    asked = interaction(
        league.bot, command,
        user=tier_member("admin", member_id=ADMIN_ID, display_name="Admin"),
    )
    asked.guild = league.guild
    return asked


async def _run_variant(league, name: str, **params):
    """`/driver <name>` of the test-mode group, run by Admin with *params*: the interaction."""
    from leaguebot.core.cogs.driver_test_cog import DriverTestCog
    from tests.support.undecorate import undecorate

    asked = _asked_by_admin(league, f"driver {name}")
    await undecorate(getattr(DriverTestCog, name))(DriverTestCog(league.bot), asked, **params)
    return asked


#: Each command: whether it runs mid-season, the real driver and fake driver it is given, and the
#: rest of its parameters.
_COMMANDS = {
    "assign": (False, 106, GHOST, {"division": "Am", "team": "Golf"}),
    "unassign": (False, 103, TESTER, {"division": "Am"}),
    "move": (True, 103, TESTER, {"from_division": "Am", "team": "Golf"}),
    "release": (True, 103, TESTER, {"division": "Am"}),
    "reject": (False, 106, GHOST, {}),
    "sack": (True, 103, TESTER, {}),
    "nationality": (False, 106, GHOST, {"nationality": "British"}),
}
_FAKE = {GHOST: (GHOST_PROFILE, "Ghost"), TESTER: (TESTER - 60, "Tester")}


def _case(name: str, *rest):
    """A case naming the command *name*."""
    return pytest.param(name, *rest)



@pytest.mark.parametrize("name", [_case(name) for name in sorted(_COMMANDS)])
async def test_a_fake_driver_named_by_mention_is_asked_for_as_a_real_driver_is(
    tmp_path, monkeypatch, name
):
    """Test mode is on. The member group's command is run for a real driver, and the test-mode
    group's for a fake one named by its mention: each asks the queue for the same change with the same
    payload, but for the driver, the fake one named by its test name."""
    from leaguebot.core.cogs.driver_cog import DriverCog
    from tests.support.undecorate import undecorate

    ongoing, real, fake, params = _COMMANDS[name]
    league = await _league(tmp_path, ongoing=ongoing)
    if name == "reject":
        # The turn-down of an Unassigned driver is the signup module's: with it off a driver is
        # turned down for holding only unconfirmed placements.
        await league.switch("signup", True)
    ask = AsyncMock()
    monkeypatch.setattr(league.bot.change_queue, "ask", ask)

    await undecorate(getattr(DriverCog, name))(
        DriverCog(league.bot), _asked_by_admin(league, f"driver {name}"),
        user=league._member(real), **params,
    )
    await _run_variant(league, name, user=f"<@{fake}>", **params)

    [(real_kind, real_payload), (fake_kind, fake_payload)] = [
        call.args[:2] for call in ask.await_args_list
    ]
    profile, test_name = _FAKE[fake]
    assert fake_kind == real_kind
    assert fake_payload == {
        **real_payload,
        "driver_profile_id": profile,
        "discord_user_id": str(fake),
        "driver_name": test_name,
    }


@pytest.mark.parametrize("name", [_case(name) for name in sorted(_COMMANDS)])
async def test_a_fake_driver_is_acted_on_and_never_said_to_have_left(tmp_path, name):
    """A fake driver's account is no member Discord knows, which is not their having left the
    server [COR-TST-047]. Test mode is on. Admin runs one command of the test-mode group: Ghost,
    not on the server as Discord has it, is assigned to Golf in Am, turned down, or made British;
    or Tester, the same, is unassigned, moved to Kilo in Am, released from Am, or sacked. The queue
    runs it: the change is done, the reply is its success, and neither the reply nor the log
    channel says that anybody has left the server."""
    from tests.support.change_queue import change_rows, run_queue
    from tests.support.season_league import AM, ECHO, GOLF, PRO
    from tests.support.settings_league import last_said, log_lines, said

    ongoing, _real, fake, params = _COMMANDS[name]
    league = await _league(tmp_path, ongoing=ongoing)
    league.absent.update({GHOST, TESTER})
    if name == "assign":
        await league.write(
            "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, 3)", GOLF
        )
    elif name == "reject":
        await league.switch("signup", True)
    elif name == "move":
        await league.write(
            "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, is_reserve) "
            "VALUES (33, ?, 'Kilo', 'Kilo Racing', 1, 0)", AM,
        )
        await league.write("INSERT INTO team_seats (team_instance_id, seat_number) VALUES (33, 1)")
        params = {**params, "team": "Kilo"}
    elif name == "release":
        # A driver is released from one division only while they keep a seat in another.
        await league.write(
            "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
            "VALUES (?, 3, ?)", ECHO, TESTER - 60,
        )
        await league.write(
            "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
            "team_seat_id, committed) SELECT ?, 7, ?, id, 1 FROM team_seats "
            "WHERE team_instance_id = ? AND seat_number = 3", TESTER - 60, PRO, ECHO,
        )

    asked = await _run_variant(league, name, user=f"<@{fake}>", **params)
    await run_queue(league.bot)

    [change] = [
        row for row in await change_rows(league.db_path) if row["kind"].startswith("core.driver_")
    ]
    assert change["state"] == "DONE"
    assert last_said(asked).startswith("✅")
    assert not any("left the server" in each for each in [*said(asked), *await log_lines(league)])


@pytest.mark.xfail(
    strict=True, reason="#1110: a nationality of a driver who has left is not refused"
)
async def test_a_real_driver_who_has_left_is_refused_a_nationality(tmp_path):
    """With test mode on a driver is typed, so one off the server can be named, and is refused all
    the same [COR-PLC-007, COR-TST-018]. Victor, a real driver, has left the server. Admin runs the
    test-mode `/driver nationality` of him by mention to British. The reply is "⛔ **`Victor`** has
    left the server.", the log channel takes the refusal as its one line, Victor holds no
    nationality still, and nothing is asked of the queue."""
    from tests.core.test_driver_assign import _ADMIN
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import last_said, log_lines

    league = await _league(tmp_path)
    league.absent.add(106)

    asked = await _run_variant(league, "nationality", user="<@106>", nationality="British")

    assert last_said(asked) == "⛔ **`Victor`** has left the server."
    assert await log_lines(league) == [
        f"⛔ `/driver nationality` refused for {_ADMIN} — **`Victor`** has left the server."
    ]
    [victor] = await league.rows(
        "SELECT nationality FROM driver_profiles WHERE discord_user_id = '106'"
    )
    assert victor["nationality"] is None
    assert await change_rows(league.db_path) == []


async def test_a_seated_fake_driver_is_given_a_seat_in_a_second_division(tmp_path):
    """Test mode is on and the season in Placements. Ghost sits at Golf in Am, and Echo in
    Pro has a third seat free. Admin runs the test-mode `/driver assign` of Ghost, by mention, to
    Echo in Pro, and the queue runs it: Ghost then holds two placements, Golf in Am and
    Echo in Pro, sits in a seat of each team, and is given no role."""
    from tests.support.change_queue import run_queue
    from tests.support.season_league import ECHO, GOLF

    league = await _league(tmp_path)
    await league.write(
        "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
        "VALUES (?, 3, ?)", GOLF, GHOST_PROFILE,
    )
    await league.write(
        "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
        "team_seat_id, committed) SELECT ?, 7, 22, id, 0 FROM team_seats "
        "WHERE team_instance_id = ? AND seat_number = 3", GHOST_PROFILE, GOLF,
    )
    await league.write(
        "UPDATE driver_profiles SET current_state = 'ASSIGNED' WHERE id = ?", GHOST_PROFILE
    )
    await league.write("INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, 3)", ECHO)

    await _run_variant(league, "assign", user=f"<@{GHOST}>", division="Pro", team="Echo")
    await run_queue(league.bot)

    placed = await league.rows(
        "SELECT d.name AS division, ti.name AS team FROM driver_season_assignments dsa "
        "JOIN divisions d ON d.id = dsa.division_id "
        "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
        "JOIN team_instances ti ON ti.id = ts.team_instance_id "
        "WHERE dsa.driver_profile_id = ? ORDER BY d.tier", GHOST_PROFILE,
    )
    seats = await league.rows(
        "SELECT team_instance_id FROM team_seats WHERE driver_profile_id = ? "
        "ORDER BY team_instance_id", GHOST_PROFILE,
    )
    assert [(r["division"], r["team"]) for r in placed] == [("Pro", "Echo"), ("Am", "Golf")]
    assert [r["team_instance_id"] for r in seats] == [ECHO, GOLF]
    assert league.granted == {}


async def test_with_signup_off_a_fake_driver_not_signed_up_is_placed(tmp_path):
    """#624. Test mode is on, the season is in Placements, and its configuration was confirmed
    with the signup module off. Ghost, a fake driver, is Not Signed Up, and Golf in Am has a
    third seat free. Admin runs the test-mode `/driver assign` of Ghost, by mention, to Golf in Am,
    and the queue runs it: Ghost is Assigned, sits at Golf in Am, not confirmed, and is given
    no role."""
    from tests.support.change_queue import run_queue
    from tests.support.season_league import GOLF

    league = await _league(tmp_path)
    await league.write(
        "UPDATE driver_profiles SET current_state = 'NOT_SIGNED_UP' WHERE id = ?", GHOST_PROFILE
    )
    await league.write("INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, 3)", GOLF)

    await _run_variant(league, "assign", user=f"<@{GHOST}>", division="Am", team="Golf")
    await run_queue(league.bot)

    placed = await league.rows(
        "SELECT d.name AS division, ti.name AS team, dsa.committed "
        "FROM driver_season_assignments dsa "
        "JOIN divisions d ON d.id = dsa.division_id "
        "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
        "JOIN team_instances ti ON ti.id = ts.team_instance_id "
        "WHERE dsa.driver_profile_id = ?", GHOST_PROFILE,
    )
    [state] = await league.rows(
        "SELECT current_state FROM driver_profiles WHERE id = ?", GHOST_PROFILE
    )
    assert [(r["division"], r["team"], bool(r["committed"])) for r in placed] == [
        ("Am", "Golf", False)
    ]
    assert state["current_state"] == "ASSIGNED"
    assert league.granted == {}


async def test_a_real_driver_named_by_id_is_still_refused_an_assignment(tmp_path):
    """Test mode is on and the season in Placements. Admin runs the test-mode `/driver assign` of
    Victor (a real driver, approved and never placed) by his mention to Golf in Am. He is refused,
    as the member group refuses him under test mode, the log channel takes the refusal as its one
    line, and nothing is asked of the queue."""
    from tests.core.test_driver_assign import _TEST_MODE, _assign_lines, _assign_refusal
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import last_said, log_lines

    league = await _league(tmp_path)
    await league.write("INSERT INTO team_seats (team_instance_id, seat_number) VALUES (32, 3)")

    asked = await _run_variant(league, "assign", user="<@106>", division="Am", team="Golf")

    assert last_said(asked) == _TEST_MODE
    assert _assign_lines(await log_lines(league)) == [_assign_refusal(_TEST_MODE)]
    assert await change_rows(league.db_path) == []


@pytest.mark.parametrize(
    "text",
    [
        "nobody", "555",
        str(GHOST),
    ],
)
async def test_text_naming_no_driver_is_refused_naming_the_text(tmp_path, text):
    """Test mode is on. Admin runs the test-mode `/driver assign` naming *text*, which is no
    mention of any driver, to Golf in Am: a name, or a bare ID, Ghost's own included, a bare ID
    naming nobody since #593. The reply refuses it, naming what was typed;
    the log channel takes the refusal as its one line; nothing is asked of the queue."""
    from tests.core.test_driver_assign import _assign_lines, _assign_refusal
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import last_said, log_lines

    league = await _league(tmp_path)

    asked = await _run_variant(league, "assign", user=text, division="Am", team="Golf")

    reply = last_said(asked)
    assert reply.startswith("⛔") and text in reply
    assert _assign_lines(await log_lines(league)) == [_assign_refusal(reply)]
    assert await change_rows(league.db_path) == []


async def _open_bulk_form(league):
    """Admin runs the test-mode `/driver assign-bulk`: the command's interaction and the form it
    opened, or None where it opened none."""
    from leaguebot.core.cogs.driver_test_cog import DriverTestCog
    from tests.support.undecorate import undecorate

    opened = _asked_by_admin(league, "driver assign-bulk")
    forms = []

    async def _send_modal(modal, *_args, **_kwargs):
        forms.append(modal)

    opened.response.send_modal = AsyncMock(side_effect=_send_modal)
    await undecorate(DriverTestCog.assign_bulk)(DriverTestCog(league.bot), opened)
    return opened, (forms[0] if forms else None)


async def _paste_bulk(league, text: str):
    """Admin runs the test-mode `/driver assign-bulk`, pastes *text* into the form and submits it:
    the form's interaction. The queue is not run."""
    from tests.core.test_driver_assign_bulk import _box

    _opened, form = await _open_bulk_form(league)
    _box(form)._value = text
    asked = _asked_by_admin(league, "driver assign-bulk")
    await form.on_submit(asked)
    return asked


async def _assign_while_off(league):
    return await _run_variant(league, "assign", user=f"<@{GHOST}>", division="Am", team="Golf")


async def _assign_bulk_while_off(league):
    opened, form = await _open_bulk_form(league)
    assert form is None
    return opened


async def _nationality_while_off(league):
    return await _run_variant(league, "nationality", user=f"<@{GHOST}>", nationality="British")


@pytest.mark.parametrize(
    "name, give",
    [
        pytest.param("assign", _assign_while_off, id="assign"),
        pytest.param("assign-bulk", _assign_bulk_while_off, id="assign-bulk"),
        pytest.param("nationality", _nationality_while_off, id="nationality"),
    ],
)
async def test_a_test_mode_command_given_while_test_mode_is_off_is_refused(tmp_path, name, give):
    """Test mode is off (a swap having failed, the test-mode group still shows). Admin runs its
    `/driver assign` of Ghost by mention to Golf in Am, its `/driver assign-bulk`, whose form does
    not open, or its `/driver nationality` of Ghost by mention to British. The reply refuses it, saying test mode is off and that a restart puts `/driver`
    right; the log channel takes the refusal as its one line; nothing is asked of the queue."""
    from leaguebot.framework.utils.log_lines import reply_reason
    from tests.core.test_driver_assign import _ADMIN
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import last_said, log_lines

    league = await _league(tmp_path, test_mode=False)

    asked = await give(league)

    reply = last_said(asked)
    assert reply.startswith("⛔")
    assert "test mode" in reply.casefold() and "restart" in reply.casefold()
    assert [line for line in await log_lines(league) if f"/driver {name}" in line] == [
        f"⛔ `/driver {name}` refused for {_ADMIN} — {reply_reason(reply)}"
    ]
    assert await change_rows(league.db_path) == []


async def test_fake_drivers_pasted_by_mention_are_placed(tmp_path):
    """Test mode is on and the season in Placements; Golf in Am and Echo in Pro each have a
    third seat free. Admin runs the test-mode `/driver assign-bulk` and pastes two lines, each
    naming a fake driver by mention: Ghost (Unassigned) into Golf in Am, and Tester (seated at
    Golf in Am) into Echo in Pro. One change of kind `core.driver_assign_bulk` is asked, and
    the queue runs it: Ghost sits at Golf in Am and Tester at Echo in Pro as well, neither
    confirmed; no role is given; and the reply reads "✅ Assigned **2** driver(s)." Discord knows
    neither account, and neither driver is said to have left the server [COR-TST-047]."""
    from tests.support.change_queue import change_rows, run_queue
    from tests.support.season_league import ECHO, GOLF
    from tests.support.settings_league import last_said

    league = await _league(tmp_path)
    league.absent.update({GHOST, TESTER})
    for team in (GOLF, ECHO):
        await league.write(
            "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, 3)", team
        )

    asked = await _paste_bulk(league, f"<@{GHOST}>, Am, Golf\n<@{TESTER}>, Pro, Echo")

    assert [row["kind"] for row in await change_rows(league.db_path)] == [
        "core.driver_assign_bulk"
    ]
    await run_queue(league.bot)

    rows = await league.rows(
        "SELECT dp.discord_user_id AS account, d.name AS division, ti.name AS team, "
        "dsa.committed FROM driver_season_assignments dsa "
        "JOIN driver_profiles dp ON dp.id = dsa.driver_profile_id "
        "JOIN divisions d ON d.id = dsa.division_id "
        "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
        "JOIN team_instances ti ON ti.id = ts.team_instance_id "
        "WHERE dp.discord_user_id IN (?, ?) ORDER BY dsa.id", str(GHOST), str(TESTER),
    )
    placed = [(r["account"], r["division"], r["team"], bool(r["committed"])) for r in rows]
    assert [p for p in placed if p[0] == str(GHOST)] == [(str(GHOST), "Am", "Golf", False)]
    assert [p for p in placed if p[0] == str(TESTER) and p[1] == "Pro"] == [
        (str(TESTER), "Pro", "Echo", False)
    ]
    assert league.granted == {}
    assert last_said(asked) == "✅ Assigned **2** driver(s)."


async def test_a_pasted_mention_naming_no_driver_is_refused_as_a_numbered_line(tmp_path):
    """Test mode is on and the season in Placements; Golf in Am has a third seat free. Admin
    runs the test-mode `/driver assign-bulk` and pastes Ghost into Golf in Am, then a mention
    of 555, an account no driver has held, into Golf in Am. The reply names line 2, saying no
    driver was found for 555 without inviting an ID (the paste takes mentions only), and not
    line 1; nobody is placed; the log channel takes the refusal
    as its one line for the paste; and nothing is asked of the queue."""
    from tests.core.test_driver_assign_bulk import _reply
    from tests.support.change_queue import change_rows
    from tests.support.season_league import GOLF
    from tests.support.settings_league import log_lines

    league = await _league(tmp_path)
    await league.write(
        "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, 3)", GOLF
    )
    placements = await league.rows("SELECT * FROM driver_season_assignments ORDER BY id")

    asked = await _paste_bulk(league, f"<@{GHOST}>, Am, Golf\n<@555>, Am, Golf")

    reply = _reply(asked)
    [line] = [line for line in reply.splitlines() if "Line 2:" in line]
    assert "No driver found for" in line and "555" in line
    assert "an ID" not in line, "the paste takes mentions only, so the reason invites no ID"
    assert "Line 1:" not in reply
    assert await league.rows("SELECT * FROM driver_season_assignments ORDER BY id") == placements
    [logged] = [line for line in await log_lines(league) if "/driver assign-bulk" in line]
    assert "refused" in logged
    assert await change_rows(league.db_path) == []



async def test_a_real_driver_pasted_beside_a_fake_one_is_refused(tmp_path):
    """Test mode is on and the season in Placements; Golf in Am has a third seat free. Admin
    runs the test-mode `/driver assign-bulk` and pastes Ghost, a fake driver, into Golf in Am,
    then Victor, a real driver approved and never placed, by mention into Golf in Am. The
    reply names line 2, refused as the single `/driver assign` refuses a real driver under test
    mode ("Test mode is active — a real driver cannot be assigned to a team."), and not line 1;
    nobody is placed, Ghost included; and nothing is left on the queue."""
    from tests.core.test_driver_assign_bulk import _names_line, _reply
    from tests.support.change_queue import change_rows, run_queue
    from tests.support.season_league import GOLF

    league = await _league(tmp_path)
    await league.write(
        "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, 3)", GOLF
    )
    placements = await league.rows("SELECT * FROM driver_season_assignments ORDER BY id")

    asked = await _paste_bulk(league, f"<@{GHOST}>, Am, Golf\n<@106>, Am, Golf")
    await run_queue(league.bot)

    reply = _reply(asked)
    assert _names_line(
        reply, 2, "Test mode is active — a real driver cannot be assigned to a team."
    )
    assert "Line 1:" not in reply
    assert await league.rows("SELECT * FROM driver_season_assignments ORDER BY id") == placements
    assert await change_rows(league.db_path) == []

@pytest.mark.parametrize(
    "old_user, new_user",
    [(f"<@{TESTER}>", "<@555>"), ("<@103>", f"<@{TESTER}>")],
    ids=["old", "new"],
)
async def test_reassign_refuses_a_fake_driver_on_either_side(tmp_path, old_user, new_user):
    """Test mode is on and the season in Placements. Admin runs the test-mode `/driver reassign`
    with the fake driver Tester as the driver's account, or as the account to make current. It is
    refused as a test-mode driver, the log channel takes the refusal as its one line, and nothing
    is asked of the queue."""
    from tests.core.test_driver_reassign import _reassign_lines, _reassign_refusal
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import last_said, log_lines

    league = await _league(tmp_path)

    asked = await _run_variant(league, "reassign", old_user=old_user, new_user=new_user)

    reply = last_said(asked)
    assert "test-mode driver" in reply
    assert _reassign_lines(await log_lines(league)) == [_reassign_refusal(reply)]
    assert await change_rows(league.db_path) == []


async def test_reassign_makes_a_server_member_with_no_profile_current(tmp_path):
    """Test mode is on and the season in Placements. Admin runs the test-mode `/driver reassign`
    of Conor (103), by mention, to the server member 555, who has no driver profile: the queue
    is asked for one reassignment, of Conor's account 103 onto 555."""
    import json

    from tests.support.change_queue import change_rows

    league = await _league(tmp_path)

    await _run_variant(league, "reassign", old_user="<@103>", new_user="<@555>")

    [row] = await change_rows(league.db_path)
    payload = json.loads(row["payload"])
    assert row["kind"] == "core.driver_reassign"
    assert (payload["old_user_id"], payload["new_user_id"]) == ("103", "555")


async def test_reassign_refuses_an_id_that_is_not_a_member(tmp_path):
    """Test mode is on and the season in Placements. Admin runs the test-mode `/driver reassign`
    of Conor by mention to 555, by mention, who is not a member of the server. The reply refuses it, naming 555,
    the log channel takes the refusal as its one line, and nothing is asked of the queue."""
    from tests.core.test_driver_reassign import _reassign_lines, _reassign_refusal
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import last_said, log_lines

    league = await _league(tmp_path)
    league.absent.add(555)

    asked = await _run_variant(league, "reassign", old_user="<@103>", new_user="<@555>")

    reply = last_said(asked)
    assert reply.startswith("⛔") and "555" in reply
    assert _reassign_lines(await log_lines(league)) == [_reassign_refusal(reply)]
    assert await change_rows(league.db_path) == []


async def test_reassign_refuses_a_bare_id_as_the_account_to_make_current(tmp_path):
    """Test mode is on and the season in Placements. Admin runs the test-mode `/driver reassign`
    of Conor, by mention, to `555`, a bare ID, though 555 is a member of the server with no
    driver profile. A bare ID names no account (#593): the reply refuses it, naming `555`, the log
    channel takes the refusal as its one line, and nothing is asked of the queue."""
    from tests.core.test_driver_reassign import _reassign_lines, _reassign_refusal
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import last_said, log_lines

    league = await _league(tmp_path)

    asked = await _run_variant(league, "reassign", old_user="<@103>", new_user="555")

    reply = last_said(asked)
    assert reply.startswith("⛔") and "555" in reply
    assert _reassign_lines(await log_lines(league)) == [_reassign_refusal(reply)]
    assert await change_rows(league.db_path) == []


@pytest.mark.parametrize(
    "test_mode",
    [
        pytest.param(
            True, id="test mode on",
        ),
        pytest.param(False, id="test mode off"),
    ],
)
@pytest.mark.parametrize(
    ("name", "field"),
    [*(_case(name, "user") for name in sorted(_COMMANDS)), ("reassign", "old_user")],
)
async def test_each_driver_field_offers_drivers_by_name(tmp_path, name, field, test_mode):
    """The season is in Placements, test mode on or off. Admin starts typing in the driver field of
    the test-mode `/driver <name>`, `old_user` on reassign and `user` on the rest: the field is a
    text field. With test mode on it offers the drivers the server's name list gives, by name, for
    what is typed, nothing typed and "gH" alike, "gH" offering Ghost alone, picking him filling in
    his mention (#593). With it off, the group still shown where the swap failed, it offers no
    driver at all, so that a kept fake driver such as Ghost is named nowhere. Reassign has no
    `old_account`."""
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    import discord

    from leaguebot.core.cogs.driver_test_cog import DriverTestCog
    from leaguebot.core.services.drivers.driver_reference import driver_choices

    league = await _league(tmp_path, test_mode=test_mode)
    command = DriverTestCog(league.bot).driver.get_command(name)
    parameter = command.get_parameter(field)

    assert parameter.type is discord.AppCommandOptionType.string
    assert parameter.autocomplete
    if name == "reassign":
        assert command.get_parameter("old_account") is None
    for typed in ("", "gH"):
        asked = _asked_by_admin(league, f"driver {name}")
        asked.response.is_done = MagicMock(return_value=False)
        asked.response.autocomplete = AsyncMock()
        await command._invoke_autocomplete(asked, field, SimpleNamespace(**{field: typed}))
        [offered] = asked.response.autocomplete.await_args.args
        if not test_mode:
            assert offered == []
            continue
        listed = await driver_choices(league.db_path, league.bot.driver_names_read, typed)
        assert [(c.name, c.value) for c in offered] == [(c.name, c.value) for c in listed]
        if typed:
            assert [(c.name, c.value) for c in offered] == [("Ghost", f"<@{GHOST}>")]


async def test_both_groups_load_and_the_global_tree_carries_the_member_group(tmp_path):
    """Both `/driver` cogs are added to one bot, the member group's first: neither clashes with the
    other, and the global command tree carries `/driver` once, the member group's."""
    import discord
    from discord.ext import commands

    from leaguebot.core.cogs.driver_cog import DriverCog
    from leaguebot.core.cogs.driver_test_cog import DriverTestCog

    bot = commands.Bot(command_prefix="!", intents=discord.Intents.none())
    member_cog, test_cog = DriverCog(bot), DriverTestCog(bot)

    await bot.add_cog(member_cog)
    await bot.add_cog(test_cog)

    assert [c.name for c in bot.tree.get_commands()].count("driver") == 1
    assert bot.tree.get_command("driver") is member_cog.driver


async def test_both_driver_groups_carry_the_same_commands():
    """The member `/driver` group and the test-mode one, each made for one bot: they carry the
    same commands by name, `assign-bulk` and `nationality` among them, so that whichever group the server shows, a
    league manager has every `/driver` command."""
    import discord
    from discord.ext import commands

    from leaguebot.core.cogs.driver_cog import DriverCog
    from leaguebot.core.cogs.driver_test_cog import DriverTestCog

    bot = commands.Bot(command_prefix="!", intents=discord.Intents.none())
    member = sorted(c.name for c in DriverCog(bot).driver.commands)
    test = sorted(c.name for c in DriverTestCog(bot).driver.commands)

    assert member == test
    assert "assign-bulk" in member
    assert "nationality" in member
