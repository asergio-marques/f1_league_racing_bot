"""`/driver assign-bulk` on the change queue (#633): many drivers seated from one pasted list.

The command opens a form; the manager pastes one driver a line, `<@id>, division, team`, and
submits it. Every line is judged as a single `/driver assign` is, in the order of the list, a
seated driver's line included, and where any line is refused none is placed and the reply names
every refused line by its number. Otherwise the queue runs one change, of kind
`core.driver_assign_bulk`, whose one save seats every driver in list order, writes one
`DRIVER_ASSIGN` audit entry per driver and one log line. A driver with no confirmed seat is placed
unconfirmed, given no role and posting no lineup. Mid-season a driver who holds a confirmed seat is
given a further seat in a division where they hold none, confirmed at once (#724): after the save
each such driver's roles are given, one job per driver, and the lineup of each division such a line
touches is posted once; mid-season a line for a driver holding no confirmed seat is refused by its
number, outside the placements of a closed signup window.

These run on `season_league`'s season in Placements (`_placing_bulk`): Conor alone at Golf in
Am, its second seat free; Kilo in Am with two free seats; Delta in Pro with one free seat;
Victor (106) approved and never placed; Olivier (108) a member of the server holding no profile.
The signup module is off unless a test turns it on.
"""
from __future__ import annotations

import re

import discord
import pytest

from tests.core.test_driver_assign import _approve_placements, _fill_golf, _placing
from tests.core.test_driver_move import _ADMIN

_KIND = "core.driver_assign_bulk"
#: Noah's current account, gone from the server, and a past account of his still in it.
_NOAH, _NOAH_PAST = 109, 110
#: An account that is not in the server.
_STRANGER = 111
#: The first synthetic account test mode gives a fake driver.
_KEPT_FAKE = 9_000_000_000_000_000_001
#: Kilo's role, where a test maps one.
_KILO_ROLE = 813


def _unseated_mid_season(name: str) -> str:
    """Why a pasted line for *name*, holding no confirmed seat, is refused mid-season."""
    return (
        f"**`{name}`** holds no confirmed seat, and is placed only while the season is in "
        "placements, or mid-season while the drivers of a closed signup window are being placed."
    )


async def _placing_bulk(tmp_path):
    """`_placing`'s season, with Kilo (33) in Am holding two free seats and Delta (34) in Pro
    holding one."""
    from tests.support.season_league import AM, PRO

    league = await _placing(tmp_path)
    await league.write(
        "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, is_reserve) "
        "VALUES (33, ?, 'Kilo', 'Kilo Racing', 3, 0)", AM,
    )
    await league.write(
        "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, is_reserve) "
        "VALUES (34, ?, 'Delta', 'Delta Motorsport', 3, 0)", PRO,
    )
    for team_id, seat in ((33, 1), (33, 2), (34, 1)):
        await league.write(
            "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, ?)", team_id, seat
        )
    return league


def _admin():
    from tests.support.change_queue import tier_member
    from tests.support.season_league import ADMIN_ID

    return tier_member("admin", member_id=ADMIN_ID, display_name="Admin")


async def _open_form(league):
    """The league admin Admin (77) runs `/driver assign-bulk`: the command's interaction and the
    form it opened, or None where it opened none."""
    from unittest.mock import AsyncMock

    from leaguebot.core.cogs.driver_cog import DriverCog
    from tests.support.settings_league import interaction
    from tests.support.undecorate import undecorate

    opened = interaction(league.bot, "driver assign-bulk", user=_admin())
    opened.guild = league.guild
    forms = []

    async def _send_modal(modal, *_args, **_kwargs):
        forms.append(modal)

    opened.response.send_modal = AsyncMock(side_effect=_send_modal)
    await undecorate(DriverCog.assign_bulk)(DriverCog(league.bot), opened)
    return opened, (forms[0] if forms else None)


def _box(form):
    """The form's one text box."""
    [box] = [item for item in form.children if isinstance(item, discord.ui.TextInput)]
    return box


async def _paste(league, text: str):
    """Admin runs `/driver assign-bulk`, pastes *text* into the form and submits it: the form's
    interaction. The queue is not run."""
    from tests.support.settings_league import interaction

    _opened, form = await _open_form(league)
    _box(form)._value = text
    asked = interaction(league.bot, user=_admin())
    asked.guild = league.guild
    await form.on_submit(asked)
    return asked


def _reply(asked) -> str:
    """Everything the reply said, its parts joined, as a reply divided into messages reads."""
    from tests.support.settings_league import said

    return "\n".join(said(asked))


def _names_line(reply: str, number: int, reason: str) -> bool:
    """Whether *reply* has a line naming line *number* of the paste and *reason*."""
    return any(f"Line {number}:" in line and reason in line for line in reply.splitlines())


async def _bulk_lines(league) -> list[str]:
    from tests.support.settings_league import log_lines

    return [line for line in await log_lines(league) if "/driver assign-bulk" in line]


async def _placements(league) -> list[tuple[str, str, str, bool]]:
    """Every placement, oldest first: (account, division, team, confirmed)."""
    rows = await league.rows(
        "SELECT dp.discord_user_id AS account, d.name AS division, ti.name AS team, "
        "dsa.committed FROM driver_season_assignments dsa "
        "JOIN driver_profiles dp ON dp.id = dsa.driver_profile_id "
        "JOIN divisions d ON d.id = dsa.division_id "
        "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
        "JOIN team_instances ti ON ti.id = ts.team_instance_id ORDER BY dsa.id"
    )
    return [(r["account"], r["division"], r["team"], bool(r["committed"])) for r in rows]


async def _assign_entries(league) -> list[dict]:
    from tests.support.settings_league import audit_rows

    return [
        row for row in await audit_rows(league.db_path) if row["change_type"] == "DRIVER_ASSIGN"
    ]


# ---------------------------------------------------------------------------
# A clean paste
# ---------------------------------------------------------------------------


async def test_a_clean_paste_seats_every_driver_in_one_save_in_list_order(tmp_path):
    """The season is in Placements. The league admin Admin (77) runs `/driver assign-bulk` and
    pastes three lines: Victor into Golf in Am, Olivier (a member holding no profile, the signup
    module off) into Kilo in Am, and Conor, already at Golf in Am, into Delta in Pro. One
    change of kind `core.driver_assign_bulk` is asked, and nobody is placed until the queue runs
    it. Once it has, the three sit where the list put them, not confirmed, their placements made
    in list order; one `DRIVER_ASSIGN` audit entry per driver, by Admin, on each driver's division,
    stamped with the queue's clock, in list order; the log channel holds one success line for the
    paste, naming Admin and `/driver assign-bulk`, and stating beneath it the count and each
    driver's placement (driver, team, division) in list order; no role is given and no lineup posted; and the reply reads "✅ Assigned **3**
    driver(s).\""""
    from tests.support.change_queue import change_rows, run_queue
    from tests.support.season_league import AM, DIVISIONS, NEWCOMER, PRO

    league = await _placing_bulk(tmp_path)
    before = await _placements(league)
    asked = await _paste(
        league, "<@106>, Am, Golf\n<@108>, Am, Kilo\n<@103>, Pro, Delta"
    )

    assert [row["kind"] for row in await change_rows(league.db_path)] == [_KIND]
    assert await _placements(league) == before
    await run_queue(league.bot)

    assert (await _placements(league))[len(before):] == [
        ("106", "Am", "Golf", False),
        (str(NEWCOMER), "Am", "Kilo", False),
        ("103", "Pro", "Delta", False),
    ]
    entries = await _assign_entries(league)
    assert [(e["actor_id"], e["division_id"], e["new_value"]["team"]) for e in entries] == [
        (77, AM, "Golf"), (77, AM, "Kilo"), (77, PRO, "Delta"),
    ]
    assert all(e["timestamp"] == league.clock.now.isoformat() for e in entries)
    [line] = await _bulk_lines(league)
    head, *beneath = line.splitlines()
    assert head == f"{_ADMIN} | /driver assign-bulk | Success"
    assert any(re.search(r"\b3\b", value) for value in beneath), "the count is not stated"
    at = [
        next(
            (i for i, value in enumerate(beneath) if all(word in value for word in placement)),
            None,
        )
        for placement in (
            ("Victor", "Golf GP", "Am"),
            ("Olivier", "Kilo Racing", "Am"),
            ("Conor", "Delta Motorsport", "Pro"),
        )
    ]
    assert None not in at and at == sorted(at), f"placements not stated in list order: {line}"
    assert league.granted == {} and league.revoked == {}
    assert league.texts(DIVISIONS[AM][3].lineup) == []
    assert league.texts(DIVISIONS[PRO][3].lineup) == []
    from tests.support.settings_league import last_said

    assert last_said(asked) == "✅ Assigned **3** driver(s)."


async def test_with_signup_off_a_member_with_no_profile_is_placed_and_given_one(tmp_path):
    """The season is in Placements and the signup module is off. Olivier, a member of the server
    holding no profile, is pasted twice: into Kilo in Am and into Delta in Pro. The queue runs
    the paste. Olivier holds exactly one profile, Assigned, and sits in both, not confirmed; two
    `DRIVER_ASSIGN` audit entries are written."""
    from tests.support.change_queue import run_queue
    from tests.support.season_league import NEWCOMER

    league = await _placing_bulk(tmp_path)
    await _paste(league, "<@108>, Am, Kilo\n<@108>, Pro, Delta")
    await run_queue(league.bot)

    [profile] = await league.rows(
        "SELECT current_state FROM driver_profiles WHERE discord_user_id = ?", str(NEWCOMER)
    )
    assert profile["current_state"] == "ASSIGNED"
    assert [p for p in await _placements(league) if p[0] == str(NEWCOMER)] == [
        (str(NEWCOMER), "Am", "Kilo", False), (str(NEWCOMER), "Pro", "Delta", False),
    ]
    assert len(await _assign_entries(league)) == 2


# ---------------------------------------------------------------------------
# A refused line places nobody
# ---------------------------------------------------------------------------


async def _signup_on(league):
    await league.switch("signup", True)


async def _stranger_absent(league):
    league.absent.add(_STRANGER)


async def _past_account_gone(league):
    """Noah (109), Not Signed Up, has left the server; his past account (110) is still in it."""
    await league.write(
        "INSERT INTO driver_profiles (id, discord_user_id, current_state, is_test_driver) "
        "VALUES (49, ?, 'NOT_SIGNED_UP', 0)", str(_NOAH),
    )
    await league.write(
        "INSERT INTO driver_accounts (driver_profile_id, discord_user_id) VALUES (49, ?)",
        str(_NOAH_PAST),
    )
    league.absent.add(_NOAH)


async def _kept_fake_driver(league):
    """Test mode is off, and a fake driver a past test season left behind is kept, Not Signed Up,
    on its synthetic account, which Discord knows as no member."""
    await league.write(
        "INSERT INTO driver_profiles (id, discord_user_id, current_state, is_test_driver) "
        "VALUES (50, ?, 'NOT_SIGNED_UP', 1)", str(_KEPT_FAKE),
    )
    league.absent.add(_KEPT_FAKE)


async def _placements_open_mid_season(league):
    """The season is Ongoing with placements open, as a closed mid-season signup window leaves it:
    its divisions active, no round run, Liam's seat at Echo in Pro confirmed and every other
    placement not."""
    from tests.support.season_league import LIAM, SEASON_ID, profile_id

    await league.write(
        "UPDATE seasons SET status = 'ACTIVE', stage = 'ONGOING_PLACEMENTS' WHERE id = ?",
        SEASON_ID,
    )
    await league.write("UPDATE divisions SET status = 'ACTIVE' WHERE season_id = ?", SEASON_ID)
    await league.write("UPDATE rounds SET status = 'NOT_RUN'")
    await league.write(
        "UPDATE driver_season_assignments SET committed = 1 WHERE driver_profile_id = ?",
        profile_id(LIAM),
    )


async def _as_built(_league):
    pass


@pytest.mark.parametrize(
    "arrange, second, reason",
    [
        pytest.param(
            _as_built, "<@108>, Am, Golf",
            "**Golf GP** in this division has no available seats.", id="no-free-seat",
        ),
        pytest.param(
            _as_built, "<@103>, Am, Kilo",
            "Driver is already assigned to a team in **Am**.", id="already-in-the-division",
        ),
        pytest.param(
            _signup_on, "<@108>, Am, Kilo",
            "No driver profile found for **`Olivier`**.", id="signup-on-no-profile",
        ),
        pytest.param(
            _as_built, "<@108>, Masters, Kilo",
            "Division **Masters** not found in the active season.", id="unknown-division",
        ),
        pytest.param(
            _as_built, "<@108>, Am, Foxtrot",
            "No team of this division has the shorthand `Foxtrot`.", id="unknown-team",
        ),
        pytest.param(
            _stranger_absent, f"<@{_STRANGER}>, Am, Kilo",
            f"<@{_STRANGER}> is not a member of this server.", id="not-in-the-server",
        ),
        pytest.param(
            _placements_open_mid_season, "<@101>, Pro, Delta",
            "Driver is already assigned to a team in **Pro**.",
            id="mid-season-a-confirmed-driver-in-a-division-held",
        ),
        pytest.param(
            _past_account_gone, f"<@{_NOAH_PAST}>, Am, Kilo",
            f"<@{_NOAH_PAST}> is a past account of a driver whose current account, <@{_NOAH}>, "
            "is not in the server.",
            id="past-account-gone",
        ),
        pytest.param(
            _kept_fake_driver, f"<@{_KEPT_FAKE}>, Am, Kilo",
            f"<@{_KEPT_FAKE}> is not a member of this server.", id="a-kept-fake-driver",
        ),
    ],
)
async def test_a_refused_line_places_nobody(tmp_path, arrange, second, reason):
    """The season is in Placements. The league admin pastes two lines: Victor into Golf in Am,
    which would place him, then a second line that a single `/driver assign` would refuse:
    Olivier into Golf, whose last free seat the first line takes; Conor into Kilo in Am,
    where he already holds a seat; Olivier, holding no profile, with the signup module on; Olivier
    into a division named Masters, or a team Foxtrot, neither of which exists; a member who is not
    in the server; Noah's past account, whose current account has left the server; or, with test
    mode off, a fake driver a past test season kept, by its synthetic account. Or the
    season is Ongoing with placements open, Liam holding a confirmed seat at Echo in Pro, and
    the second line puts Liam into Kilo in Am. Nobody is
    placed, Victor included, no profile is made, no audit entry is written and no change is
    left on the queue; the reply names line 2 and why it was refused, and not line 1; and the log
    channel takes the refusal as its one line for the paste, naming line 2 and why it was refused,
    and not line 1."""
    from tests.support.change_queue import change_rows, run_queue

    league = await _placing_bulk(tmp_path)
    await arrange(league)
    placements = await _placements(league)
    profiles = await league.rows("SELECT * FROM driver_profiles ORDER BY id")

    asked = await _paste(league, f"<@106>, Am, Golf\n{second}")
    await run_queue(league.bot)

    reply = _reply(asked)
    assert _names_line(reply, 2, reason)
    assert "Line 1:" not in reply
    assert await _placements(league) == placements
    assert await league.rows("SELECT * FROM driver_profiles ORDER BY id") == profiles
    assert await _assign_entries(league) == []
    assert await change_rows(league.db_path) == []
    [line] = await _bulk_lines(league)
    assert "refused" in line
    # The log channel sets a mention in backticks, so that it pings nobody.
    assert _names_line(line.replace("`", ""), 2, reason.replace("`", ""))
    assert "Line 1:" not in line


@pytest.mark.parametrize(
    "paste, refused",
    [
        pytest.param(
            "<@106>, Am, Golf\n<@108>, Am, Golf\n<@103>, Am, Kilo",
            [(2, "**Golf GP** in this division has no available seats."),
             (3, "Driver is already assigned to a team in **Am**.")],
            id="seats-and-states",
        ),
        pytest.param(
            "<@106>, Am, Golf\n<@108>, Masters, Kilo\n<@103>, Pro, Foxtrot",
            [(2, "Division **Masters** not found in the active season."),
             (3, "No team of this division has the shorthand `Foxtrot`.")],
            id="divisions-and-teams",
        ),
    ],
)
async def test_every_refused_line_is_named_at_once(tmp_path, paste, refused):
    """The season is in Placements. The league admin pastes three lines, the first sound and the
    other two each refused: Olivier into Golf's seat the first line takes and Conor into
    Kilo in Am where he already sits; or Olivier into a division Masters and Conor into a team
    Foxtrot of Pro, neither of which exists. One reply names both refused lines, each by its number
    with its reason, and nobody is placed."""
    from tests.support.change_queue import run_queue

    league = await _placing_bulk(tmp_path)
    placements = await _placements(league)

    asked = await _paste(league, paste)
    await run_queue(league.bot)

    reply = _reply(asked)
    for number, reason in refused:
        assert _names_line(reply, number, reason)
    assert await _placements(league) == placements



async def _map_kilo_role(league):
    """Kilo is given a role of its own, 813."""
    await league.write(
        "INSERT INTO team_role_configs (team_name, role_id, updated_at) "
        "VALUES ('Kilo', ?, '2031-03-04T05:06:07+00:00')", _KILO_ROLE,
    )


def _placement_lines(line: str) -> dict[str, str]:
    """The log line's placement lines, by the driver each names first."""
    return {value.split()[0]: value for value in line.splitlines()[1:] if "→" in value}


async def test_a_paste_is_placed_while_placements_are_open_mid_season(tmp_path):
    """The season is Ongoing with placements open: Liam's seat at Echo in Pro is confirmed,
    Marco's beside him and Conor's at Golf in Am are not; Kilo in Am has a role of its own.
    The league admin pastes Victor (approved, never placed) into Delta in Pro, Marco into
    Kilo in Am and Liam into Kilo in Am. The queue runs it: the three sit where the list
    put them, Victor and Marco not confirmed and Liam confirmed at once; Liam alone is given
    roles, Am's and Kilo's, and nothing is taken from anyone; Am's lineup is posted once and
    Pro's, touched by Victor's unconfirmed line alone, not at all; three `DRIVER_ASSIGN` audit entries are written in list order, Liam's alone
    marked confirmed; the log line's placement of Liam alone ends "(confirmed at once)"; and
    the reply reads "✅ Assigned **3** driver(s), **1** confirmed at once.", word for word."""
    from tests.support.change_queue import run_queue
    from tests.support.season_league import AM, AM_ROLE, DIVISIONS, LIAM, PRO
    from tests.support.settings_league import last_said

    league = await _placing_bulk(tmp_path)
    await _placements_open_mid_season(league)
    await _map_kilo_role(league)
    before = await _placements(league)

    asked = await _paste(league, "<@106>, Pro, Delta\n<@102>, Am, Kilo\n<@101>, Am, Kilo")
    await run_queue(league.bot)

    assert (await _placements(league))[len(before):] == [
        ("106", "Pro", "Delta", False), ("102", "Am", "Kilo", False),
        ("101", "Am", "Kilo", True),
    ]
    assert {user: sorted(roles) for user, roles in league.granted.items()} == {
        LIAM: [AM_ROLE, _KILO_ROLE]
    }
    assert league.revoked == {}
    assert len(league.texts(DIVISIONS[AM][3].lineup)) == 1
    assert league.texts(DIVISIONS[PRO][3].lineup) == []
    entries = await _assign_entries(league)
    assert [(e["new_value"]["team"], e["new_value"].get("confirmed", False)) for e in entries] == [
        ("Delta", False), ("Kilo", False), ("Kilo", True),
    ]
    [line] = await _bulk_lines(league)
    marked = {
        name: value.endswith(" (confirmed at once)")
        for name, value in _placement_lines(line).items()
    }
    assert marked == {"`Victor`": False, "`Marco`": False, "`Liam`": True}
    assert last_said(asked) == "✅ Assigned **3** driver(s), **1** confirmed at once."


async def _ongoing_bulk(tmp_path):
    """`_placing_bulk`'s season with its placements approved (Ongoing): every placement
    confirmed, Liam and Marco at Echo in Pro and Conor at Golf in Am, Golf's second seat
    in Am free, Kilo's two and Delta's one; Victor approved and never placed."""
    from tests.support.season_league import SEASON_ID

    league = await _placing_bulk(tmp_path)
    await league.write(
        "UPDATE seasons SET status = 'ACTIVE', stage = 'ONGOING' WHERE id = ?", SEASON_ID
    )
    await league.write("UPDATE divisions SET status = 'ACTIVE' WHERE season_id = ?", SEASON_ID)
    await league.write("UPDATE rounds SET status = 'NOT_RUN'")
    await league.write("UPDATE driver_season_assignments SET committed = 1")
    return league


@pytest.mark.parametrize("liam_refused", [False, True], ids=["roles-given", "liam-roles-refused"])
async def test_a_paste_gives_seated_drivers_further_seats_confirmed_at_once(
    tmp_path, liam_refused
):
    """#724, the owner's decision of 2026-12-04. The season is ongoing: Liam confirmed at Echo
    in Pro, Conor at Golf in Am; Golf has a seat free, and Delta in Pro, which has no role
    of its own, has one. Discord gives every role asked, or refuses to give Liam any (403 Missing
    Permissions). The league admin pastes Liam into Golf in Am and Conor into Delta in Pro,
    and the queue runs it. Both new seats are confirmed at once and every old one kept; Liam is
    given Am's role and Golf's (unless Discord refused them) and Conor Pro's alone, and
    nothing is taken from anyone; Pro's lineup and Am's are each posted once; two `DRIVER_ASSIGN`
    audit entries are written, both marked confirmed; both of the log line's placements end
    "(confirmed at once)"; and the reply reads "✅ Assigned **2** driver(s), **2** confirmed at
    once.", followed where Liam's roles were refused by "⚠️ Done, but on Discord:" and a bullet
    naming them. The lane is not stopped."""
    from tests.support.change_queue import http_error, run_queue, stopped_job
    from tests.support.season_league import (
        AM, AM_ROLE, CONOR, DIVISIONS, LIAM, GOLF_ROLE, PRO, PRO_ROLE,
    )
    from tests.support.settings_league import last_said

    league = await _ongoing_bulk(tmp_path)
    if liam_refused:
        league.grant_fails[LIAM] = http_error(
            discord.Forbidden, status=403, text="Missing Permissions"
        )
    before = await _placements(league)

    asked = await _paste(league, "<@101>, Am, Golf\n<@103>, Pro, Delta")
    await run_queue(league.bot)

    assert (await _placements(league)) == before + [
        ("101", "Am", "Golf", True), ("103", "Pro", "Delta", True),
    ]
    granted = {CONOR: [PRO_ROLE]} if liam_refused else {
        LIAM: [AM_ROLE, GOLF_ROLE], CONOR: [PRO_ROLE],
    }
    assert {user: sorted(roles) for user, roles in league.granted.items()} == granted
    assert league.revoked == {}
    assert len(league.texts(DIVISIONS[PRO][3].lineup)) == 1
    assert len(league.texts(DIVISIONS[AM][3].lineup)) == 1
    entries = await _assign_entries(league)
    assert [(e["division_id"], e["new_value"].get("confirmed")) for e in entries] == [
        (AM, True), (PRO, True),
    ]
    [line] = await _bulk_lines(league)
    assert all(
        value.endswith(" (confirmed at once)") for value in _placement_lines(line).values()
    )
    assert set(_placement_lines(line)) == {"`Liam`", "`Conor`"}
    reply = "✅ Assigned **2** driver(s), **2** confirmed at once."
    if liam_refused:
        reply += (
            f"\n⚠️ Done, but on Discord:\n- the roles <@&{AM_ROLE}> and <@&{GOLF_ROLE}> could "
            f"not be given to <@{LIAM}>: Discord refused or failed a request from the bot"
        )
    assert last_said(asked) == reply
    assert await stopped_job(league.db_path) is None


async def test_mid_season_a_line_without_a_confirmed_seat_is_refused_and_nobody_placed(tmp_path):
    """#724. The season is ongoing: Liam confirmed at Echo in Pro, Victor approved and never
    placed. The league admin pastes Liam into Kilo in Am, then Victor into Golf in Am.
    The reply names line 2, "**`Victor`** holds no confirmed seat, and is placed only while the
    season is in placements, or mid-season while the drivers of a closed signup window are being
    placed.", and not line 1. Nobody is placed, Liam included; no role is given or taken, no
    lineup posted, no audit entry written and no change left on the queue."""
    from tests.support.change_queue import change_rows, run_queue
    from tests.support.season_league import AM, DIVISIONS, PRO

    league = await _ongoing_bulk(tmp_path)
    placements = await _placements(league)

    asked = await _paste(league, "<@101>, Am, Kilo\n<@106>, Am, Golf")
    await run_queue(league.bot)

    reply = _reply(asked)
    assert _names_line(reply, 2, _unseated_mid_season("Victor"))
    assert "Line 1:" not in reply
    assert await _placements(league) == placements
    assert league.granted == {} and league.revoked == {}
    assert league.texts(DIVISIONS[AM][3].lineup) == []
    assert league.texts(DIVISIONS[PRO][3].lineup) == []
    assert await _assign_entries(league) == []
    assert await change_rows(league.db_path) == []


#: A third division, Rookie, its role and its lineup channel, and Foxtrot, its team, which has no
#: role of its own.
_ROOKIE, _ROOKIE_ROLE, _ROOKIE_LINEUP, _FOXTROT = 23, 803, 800, 35


async def _ongoing_with_rookie(tmp_path):
    """`_ongoing_bulk`'s season with a third division, Rookie (role 803, its lineup channel 800),
    holding Foxtrot, a team with no role of its own and one free seat."""
    from tests.support.review_league import channel
    from tests.support.season_league import SEASON_ID

    league = await _ongoing_bulk(tmp_path)
    await league.write(
        "INSERT INTO divisions (id, season_id, name, mention_role_id, tier, status, "
        "lineup_channel_id) VALUES (?, ?, 'Rookie', ?, 3, 'ACTIVE', ?)",
        _ROOKIE, SEASON_ID, _ROOKIE_ROLE, _ROOKIE_LINEUP,
    )
    await league.write(
        "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, is_reserve) "
        "VALUES (?, ?, 'Foxtrot', 'Foxtrot Motorsport', 3, 0)", _FOXTROT, _ROOKIE,
    )
    await league.write(
        "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, 1)", _FOXTROT
    )
    lineup = league._recording(channel(_ROOKIE_LINEUP, league.events))
    lineup.guild = league.guild
    league.channels[_ROOKIE_LINEUP] = lineup
    return league


async def test_a_seated_driver_pasted_twice_is_given_his_roles_in_one_job(tmp_path):
    """#724: roles are given once per driver. The season is ongoing: Liam confirmed at Echo in
    Pro; Golf in Am has a seat free, and a third division, Rookie, holds Foxtrot, a team with no
    role of its own, with a seat free. The league admin pastes Liam into Golf in Am and Liam
    into Foxtrot in Rookie, and the queue runs it. Liam sits in both, each confirmed at once, and
    keeps his seat at Echo; the change plans one job giving roles, and Liam is given Am's
    role, Golf's and Rookie's, once each, and nothing is taken; the lineups of Am and of Rookie
    are each posted once and Pro's not at all; and the reply reads "✅ Assigned **2** driver(s),
    **2** confirmed at once."."""
    from leaguebot.core.services.drivers.role_moves import MOVE_ROLES
    from tests.support.change_queue import run_queue, step_rows
    from tests.support.season_league import AM, AM_ROLE, DIVISIONS, LIAM, GOLF_ROLE, PRO
    from tests.support.settings_league import last_said

    league = await _ongoing_with_rookie(tmp_path)
    before = await _placements(league)

    asked = await _paste(league, "<@101>, Am, Golf\n<@101>, Rookie, Foxtrot")
    await run_queue(league.bot)

    assert await _placements(league) == before + [
        ("101", "Am", "Golf", True), ("101", "Rookie", "Foxtrot", True),
    ]
    assert [step["name"] for step in await step_rows(league.db_path)].count(MOVE_ROLES) == 1
    assert sorted(league.granted[LIAM]) == [AM_ROLE, _ROOKIE_ROLE, GOLF_ROLE]
    assert league.revoked == {}
    assert len(league.texts(DIVISIONS[AM][3].lineup)) == 1
    assert len(league.texts(_ROOKIE_LINEUP)) == 1
    assert league.texts(DIVISIONS[PRO][3].lineup) == []
    assert last_said(asked) == "✅ Assigned **2** driver(s), **2** confirmed at once."


async def test_under_test_mode_a_seated_fake_driver_pasted_is_given_no_role(tmp_path):
    """#724 and the core specification's [COR-TST-046]: a driver created by test mode
    is never given a Discord role. The season is ongoing and test mode is on: Tester (104), a fake
    driver, is confirmed at Golf in Am, and Echo in Pro has a seat free. The league admin
    pastes Tester into Echo in Pro, and the queue runs it. Tester sits at Echo in Pro,
    confirmed at once, and keeps his seat at Golf; no job giving roles is planned and no role
    is given or taken from anyone; Pro's lineup is posted once; and the reply reads "✅ Assigned
    **1** driver(s), **1** confirmed at once."."""
    from leaguebot.core.services.drivers.role_moves import MOVE_ROLES
    from tests.support.change_queue import run_queue, step_rows
    from tests.support.season_league import DIVISIONS, ECHO, PRO, TEST_DRIVER, ongoing_league
    from tests.support.settings_league import last_said

    league = await ongoing_league(tmp_path, test_mode=True)
    await league.write(
        "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, 3)", ECHO
    )
    before = await _placements(league)

    asked = await _paste(league, f"<@{TEST_DRIVER}>, Pro, Echo")
    await run_queue(league.bot)

    assert await _placements(league) == before + [(str(TEST_DRIVER), "Pro", "Echo", True)]
    assert MOVE_ROLES not in [step["name"] for step in await step_rows(league.db_path)]
    assert league.granted == {} and league.revoked == {}
    assert len(league.texts(DIVISIONS[PRO][3].lineup)) == 1
    assert last_said(asked) == "✅ Assigned **1** driver(s), **1** confirmed at once."


async def test_a_lineup_discord_refuses_stops_a_paste_and_once_discarded_is_named(tmp_path):
    """#724 and the core specification's [COR-QUE-081, COR-QUE-084]: a post Discord refuses
    stops the queue, and one a league admin discards is left unposted. The season is ongoing:
    Liam confirmed at Echo in Pro, and Golf in Am has a seat free; Discord refuses every
    post in Am's lineup channel (403 Missing Access). The league admin pastes Liam into Golf in
    Am, and the queue runs it. The seat is saved, confirmed at once, and Liam is given Am's role
    and Golf's; but the league's lane stops at Am's lineup, nothing posted there. A league
    admin discards the stopped job. The seat stands; the reply is "✅ Assigned **1** driver(s),
    **1** confirmed at once.", then "⚠️ Done, but on Discord:" and a bullet, "**Am** — its lineup
    could not be posted. No command posts it again; it is posted with the next change to its
    drivers."; the log channel's success line carries a "not done:" line in the same words; and
    the lane is clear."""
    from tests.support.change_queue import discard_job, http_error, run_queue, stopped_job
    from tests.support.season_league import AM, AM_ROLE, DIVISIONS, LIAM, GOLF_ROLE
    from tests.support.settings_league import last_said

    league = await _ongoing_bulk(tmp_path)
    league.channel(DIVISIONS[AM][3].lineup).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Access"
    )
    before = await _placements(league)
    asked = await _paste(league, "<@101>, Am, Golf")
    await run_queue(league.bot)

    assert await _placements(league) == before + [("101", "Am", "Golf", True)]
    assert sorted(league.granted[LIAM]) == [AM_ROLE, GOLF_ROLE]
    assert league.texts(DIVISIONS[AM][3].lineup) == []
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    unposted = (
        "**Am** — its lineup could not be posted. No command posts it again; it is posted with "
        "the next change to its drivers."
    )
    assert await _placements(league) == before + [("101", "Am", "Golf", True)]
    assert last_said(asked) == (
        f"✅ Assigned **1** driver(s), **1** confirmed at once.\n⚠️ Done, but on Discord:\n"
        f"- {unposted}"
    )
    [line] = [line for line in await _bulk_lines(league) if "Success" in line]
    assert f"not done: {unposted}" in line
    assert league.texts(DIVISIONS[AM][3].lineup) == []
    assert await stopped_job(league.db_path) is None


async def _standings_room_for_one_more(league):
    """The image module's drawing answers that the driver standings template draws one more race
    driver of Am than it seats now, and no more."""
    from unittest.mock import AsyncMock

    from leaguebot.core.services.modules.image_drawing import CapacityProblem
    from tests.support.season_league import AM

    [row] = await league.rows(
        "SELECT COUNT(*) AS seated FROM driver_season_assignments dsa "
        "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
        "JOIN team_instances ti ON ti.id = ts.team_instance_id "
        "WHERE dsa.division_id = ? AND ti.is_reserve = 0", AM,
    )
    room = row["seated"] + 1

    async def _problem(drivers):
        if drivers <= room:
            return None
        return CapacityProblem(
            problem="The driver standings template draws too few rows",
            remedy="Enlarge the driver standings template.",
        )

    league.bot.image_drawing.standings_capacity_problem = AsyncMock(side_effect=_problem)


async def test_a_paste_that_together_outgrows_a_graphic_is_refused(tmp_path):
    """The season is in Placements, and the driver standings template can draw one more race
    driver of Am and no more. The league admin pastes Victor into Golf in Am and Olivier into
    Kilo in Am: either line alone would fit, as a single `/driver assign` would be let
    through, but together they would carry Am past what the standings can draw. The reply names
    line 2 with the template's problem, and not line 1; nobody is placed, no audit entry is
    written and no change is left on the queue."""
    from tests.support.change_queue import change_rows, run_queue

    league = await _placing_bulk(tmp_path)
    await _standings_room_for_one_more(league)
    placements = await _placements(league)

    asked = await _paste(league, "<@106>, Am, Golf\n<@108>, Am, Kilo")
    await run_queue(league.bot)

    reply = _reply(asked)
    assert _names_line(reply, 2, "The driver standings template draws too few rows")
    assert "Line 1:" not in reply
    assert await _placements(league) == placements
    assert await _assign_entries(league) == []
    assert await change_rows(league.db_path) == []


async def test_a_refusal_too_long_for_one_message_arrives_in_parts(tmp_path):
    """The season is in Placements. The league admin pastes eighty lines, each putting Olivier into
    a team Foxtrot of Am, which does not exist: a paste the form's 4000-character box takes. Every
    line is refused, and the refusal is too long for one Discord message, so it arrives in more
    than one, each under 2000 characters, together naming every one of the eighty lines; nobody
    is placed."""
    from tests.support.change_queue import run_queue
    from tests.support.settings_league import said

    league = await _placing_bulk(tmp_path)
    placements = await _placements(league)
    paste = "\n".join("<@108>, Am, Foxtrot" for _ in range(80))
    assert len(paste) <= 4000, "longer than the form accepts"

    asked = await _paste(league, paste)
    await run_queue(league.bot)

    parts = said(asked)
    assert len(parts) > 1
    assert all(len(part) < 2000 for part in parts)
    reply = "\n".join(parts)
    for number in range(1, 81):
        assert _names_line(reply, number, "No team of this division has the shorthand `Foxtrot`.")
    assert await _placements(league) == placements

async def _pending_completion(league):
    """The season's races have ended: Pending completion."""
    await league.write("UPDATE seasons SET status = 'ACTIVE', stage = 'PENDING_COMPLETION'")


async def _archive(league):
    from unittest.mock import AsyncMock

    from leaguebot.core.services.seasons.season_service import SeasonImmutableError

    league.bot.season_service.assert_season_mutable = AsyncMock(side_effect=SeasonImmutableError())


@pytest.mark.parametrize(
    "arrange, words",
    [
        pytest.param(
            _pending_completion,
            "⛔ `/driver assign-bulk` is available only while the season is in placements, or "
            "mid-season while the drivers of a closed signup window are being placed or for a "
            "driver who already holds a confirmed seat.",
            id="pending-completion",
        ),
        pytest.param(_archive, "This season is archived", id="season-archived"),
    ],
)
async def test_a_refusal_of_the_whole_paste_is_said_once(tmp_path, arrange, words):
    """The season's races have ended (Pending completion), or the season is archived. The league
    admin pastes Victor into Golf in Am and Olivier into Kilo in Am. The paste is refused
    once for the whole list, not line by line: "`/driver assign-bulk` is available only while the
    season is in placements, or mid-season while the drivers of a closed signup window are being
    placed or for a driver who already holds a confirmed seat.", or that the season is archived;
    and nobody is placed."""
    from tests.support.change_queue import change_rows, run_queue

    league = await _placing_bulk(tmp_path)
    await arrange(league)
    placements = await _placements(league)

    asked = await _paste(league, "<@106>, Am, Golf\n<@108>, Am, Kilo")
    await run_queue(league.bot)

    reply = _reply(asked)
    assert reply.count(words) == 1
    assert "Line " not in reply
    assert await _placements(league) == placements
    assert await change_rows(league.db_path) == []


@pytest.mark.parametrize(
    "meanwhile, refused",
    [
        pytest.param(
            _fill_golf, [(1, "**Golf GP** in this division has no available seats.")],
            id="the-last-seat-taken",
        ),
        pytest.param(
            _approve_placements,
            [(1, _unseated_mid_season("Victor")), (2, _unseated_mid_season("Olivier"))],
            id="the-placements-approved",
        ),
        pytest.param(
            _signup_on, [(2, "No driver profile found for **`Olivier`**.")],
            id="the-signup-module-switched-on",
        ),
    ],
)
async def test_a_paste_is_judged_again_as_it_starts(tmp_path, meanwhile, refused):
    """The season is in Placements. The league admin pastes Victor into Golf in Am and Olivier
    (a member holding no profile, the signup module off) into Kilo in Am and is acknowledged;
    before the queue runs it, Marco takes Golf's last free seat, the season's placements are
    approved, or the signup module is switched on. The queue runs. The paste is refused as it
    starts, its reply updated to name each refused line by its number and say why: line 1, Golf
    has no seat free; line 2, "No driver profile found for **`Olivier`**."; or line 1, Victor, and
    line 2, Olivier, each "holds no confirmed seat, and is placed only while the season is in
    placements, or mid-season while the drivers of a closed signup window are being placed.";
    nobody is placed, Olivier is given no profile, no audit entry is written, and the queue is not
    stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.season_league import NEWCOMER

    league = await _placing_bulk(tmp_path)
    asked = await _paste(league, "<@106>, Am, Golf\n<@108>, Am, Kilo")
    await meanwhile(league)
    placements = await _placements(league)
    await run_queue(league.bot)

    from tests.support.settings_league import last_said

    for number, reason in refused:
        assert _names_line(last_said(asked), number, reason)
    assert await _placements(league) == placements
    assert await league.rows(
        "SELECT 1 FROM driver_profiles WHERE discord_user_id = ?", str(NEWCOMER)
    ) == []
    assert await _assign_entries(league) == []
    assert await stopped_job(league.db_path) is None


@pytest.mark.xfail(
    strict=True, reason="#1110: a pasted list is not refused for a driver who has left"
)
async def test_a_paste_with_drivers_who_left_before_it_runs_is_refused_naming_each(tmp_path):
    """Nobody who has left the server is given a seat [COR-PLC-007], and one refused line refuses
    the list, every refused line being named [COR-PLC-016, COR-PLC-019]. The season is in
    Placements, the signup module off. The league admin pastes four lines: Marco into Golf in Am,
    Victor and Olivier (a member holding no profile) into Kilo in Am's two free seats, and Conor
    into Delta in Pro, and is acknowledged. Before the queue runs it, Victor and Conor leave the
    server, and Liam takes one of Kilo's two seats. The paste is refused as it starts: the reply
    names line 2, "**`Victor`** has left the server.", and line 4, the same of Conor, and neither
    line 1 nor line 3, Victor's line taking no seat from Olivier's. The log channel's one line for
    the paste names the same two. Nobody is placed, Olivier is given no profile, no audit entry is
    written, and the queue is not stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.season_league import CONOR, NEWCOMER
    from tests.support.settings_league import last_said

    league = await _placing_bulk(tmp_path)
    asked = await _paste(
        league, "<@102>, Am, Golf\n<@106>, Am, Kilo\n<@108>, Am, Kilo\n<@103>, Pro, Delta"
    )
    league.absent.update({106, CONOR})
    await league.write(
        "UPDATE team_seats SET driver_profile_id = 41 WHERE team_instance_id = 33 "
        "AND seat_number = 1"
    )
    await league.write(
        "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
        "team_seat_id, committed) SELECT 41, 7, 22, id, 0 FROM team_seats "
        "WHERE team_instance_id = 33 AND seat_number = 1"
    )
    placements = await _placements(league)
    await run_queue(league.bot)

    [line] = await _bulk_lines(league)
    assert "refused" in line
    for told in (last_said(asked), line):
        assert _names_line(told, 2, "**`Victor`** has left the server.")
        assert _names_line(told, 4, "**`Conor`** has left the server.")
        assert "Line 1:" not in told and "Line 3:" not in told
    assert await _placements(league) == placements
    assert await league.rows(
        "SELECT 1 FROM driver_profiles WHERE discord_user_id = ?", str(NEWCOMER)
    ) == []
    assert await _assign_entries(league) == []
    assert await stopped_job(league.db_path) is None


@pytest.mark.xfail(
    strict=True, reason="#1110: a pasted list's reply does not name a driver who has left"
)
async def test_a_driver_who_leaves_after_the_paste_is_judged_is_seated_and_named_as_having_left(
    tmp_path,
):
    """A driver who leaves once the paste has been judged is seated all the same, and the reply
    names them as having left [COR-PLC-038]. The season is ongoing: Liam confirmed at Echo in Pro,
    Conor at Golf in Am. The league admin pastes Liam into Golf in Am and Conor into Delta in Pro.
    The queue judges the paste while both are on the server, and its save fails on the database,
    stopping the lane. Liam leaves the server, and a league manager presses Retry on the stopped
    job. Both seats are given, confirmed; Conor is given Pro's role, Liam none and nothing is
    reported of his; and the reply is the usual one, then "**`Liam`** has left the server." on a
    line of its own, saying nothing of the kind of Conor. The lane is not stopped."""
    from tests.support.change_queue import retry_job, run_queue, stopped_job
    from tests.support.season_league import CONOR, LIAM, PRO_ROLE
    from tests.support.settings_league import fault_in, last_said

    league = await _ongoing_bulk(tmp_path)
    before = await _placements(league)
    asked = await _paste(league, "<@101>, Am, Golf\n<@103>, Pro, Delta")
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)
    league.absent.add(LIAM)
    await retry_job(league.bot)

    assert await _placements(league) == before + [
        ("101", "Am", "Golf", True), ("103", "Pro", "Delta", True),
    ]
    assert league.granted == {CONOR: [PRO_ROLE]}
    assert await stopped_job(league.db_path) is None
    assert last_said(asked).splitlines() == [
        "✅ Assigned **2** driver(s), **2** confirmed at once.",
        "**`Liam`** has left the server.",
    ]


@pytest.mark.xfail(
    strict=True, reason="#1110: any fault of Discord's has a driver said to be off the server"
)
async def test_a_line_whose_driver_discord_cannot_look_up_is_placed(tmp_path):
    """Only Discord's answer that it knows no such member says that a driver has left. The season
    is in Placements; Victor is approved and never placed, and Discord fails (a server error)
    whenever it is asked for him. The league admin pastes Victor into Golf in Am, and the queue
    runs it. The line is not refused as one of a driver off the server, when it is given or as it
    runs: Victor sits at Golf in Am, named on the log channel's line as his signup names him, and
    the reply says nothing of leaving."""
    from tests.support.change_queue import http_error, run_queue
    from tests.support.settings_league import last_said

    league = await _placing_bulk(tmp_path)
    league.fetch_fails[106] = http_error(status=500)

    asked = await _paste(league, "<@106>, Am, Golf")
    await run_queue(league.bot)

    assert last_said(asked) == "✅ Assigned **1** driver(s)."
    assert [p for p in await _placements(league) if p[0] == "106"] == [
        ("106", "Am", "Golf", False)
    ]
    [line] = await _bulk_lines(league)
    assert set(_placement_lines(line)) == {"`Victor`"}


async def test_a_paste_is_judged_again_by_its_save(tmp_path, monkeypatch):
    """The season is in Placements. The league admin pastes Victor into Golf in Am and Olivier
    into Kilo in Am and is acknowledged. The queue runs it, and its check as it starts lets it
    through; between the check and the save, Marco takes Golf's last free seat. The save judges
    the paste again before it writes and refuses it: nobody of the paste is placed, Olivier is given
    no profile, no audit entry is written, the reply names line 1 and why it was refused, the log
    channel's refusal names it too, and the queue is not stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.season_league import NEWCOMER
    from tests.support.settings_league import last_said

    league = await _placing_bulk(tmp_path)
    asked = await _paste(league, "<@106>, Am, Golf\n<@108>, Am, Kilo")
    placement = league.bot.placement_service
    guard = placement.guard_assign_paste

    async def _then_the_seat_is_taken(*args, **kwargs):
        # The check's last guard: once it has passed, the seat is taken before the save runs.
        faults = await guard(*args, **kwargs)
        monkeypatch.setattr(placement, "guard_assign_paste", guard)
        await _fill_golf(league)
        return faults

    monkeypatch.setattr(placement, "guard_assign_paste", _then_the_seat_is_taken)
    await run_queue(league.bot)

    assert placement.guard_assign_paste is guard, "the check did not run as the change started"
    reason = "**Golf GP** in this division has no available seats."
    assert _names_line(last_said(asked), 1, reason)
    assert "Line 2:" not in last_said(asked)
    assert [p for p in await _placements(league) if p[0] in ("106", str(NEWCOMER))] == []
    assert await league.rows(
        "SELECT 1 FROM driver_profiles WHERE discord_user_id = ?", str(NEWCOMER)
    ) == []
    assert await _assign_entries(league) == []
    [line] = await _bulk_lines(league)
    assert "refused" in line and _names_line(line, 1, reason)
    assert await stopped_job(league.db_path) is None


async def test_a_fault_in_the_save_places_nobody(tmp_path):
    """The season is in Placements. The league admin pastes Victor into Golf in Am and Olivier
    into Kilo in Am, and as the queue runs it the database fails writing an audit entry.
    Nothing of the paste is saved: nobody is placed, Olivier is given no profile, no audit entry is
    written and the log channel holds no success line. The league's lane stops at the job; once a
    league admin discards it, the reply says nothing was assigned, and the lane is clear."""
    from tests.support.change_queue import discard_job, run_queue, stopped_job
    from tests.support.season_league import NEWCOMER
    from tests.support.settings_league import audit_rows, fault_in, last_said

    league = await _placing_bulk(tmp_path)
    placements = await _placements(league)
    asked = await _paste(league, "<@106>, Am, Golf\n<@108>, Am, Kilo")
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)

    assert await _placements(league) == placements
    assert await league.rows(
        "SELECT 1 FROM driver_profiles WHERE discord_user_id = ?", str(NEWCOMER)
    ) == []
    assert await audit_rows(league.db_path) == []
    assert not any("Success" in line for line in await _bulk_lines(league))
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert "Nothing was assigned" in last_said(asked)
    assert await stopped_job(league.db_path) is None


# ---------------------------------------------------------------------------
# The form
# ---------------------------------------------------------------------------


async def test_the_command_opens_the_form_without_deferring(tmp_path):
    """The league admin runs `/driver assign-bulk`. The form opens as the interaction's first
    response, which a deferral would forbid, so the command does not defer."""
    league = await _placing_bulk(tmp_path)

    opened, form = await _open_form(league)

    assert form is not None
    opened.response.send_modal.assert_awaited_once()
    opened.response.defer.assert_not_awaited()


async def test_the_form_stays_within_discord_s_limits(tmp_path):
    """The form `/driver assign-bulk` opens: Discord refuses a form whose title or label runs past
    45 characters, or whose placeholder runs past 100, with an error rather than a message. Its
    one box is a paragraph taking 4000 characters, Discord's most."""
    league = await _placing_bulk(tmp_path)

    _opened, form = await _open_form(league)
    box = _box(form)

    assert len(form.title) <= 45
    assert len(box.label) <= 45
    assert box.placeholder is None or len(box.placeholder) <= 100
    assert box.style == discord.TextStyle.paragraph
    assert box.max_length == 4000


async def test_a_submission_defers_before_it_replies(tmp_path):
    """The league admin submits a paste of Victor into Golf in Am. The form's interaction is
    deferred before anything else is said to it, as the lines are resolved against the server
    and the database, which can outrun Discord's three seconds."""
    from unittest.mock import AsyncMock

    from tests.support.settings_league import interaction

    league = await _placing_bulk(tmp_path)
    _opened, form = await _open_form(league)
    _box(form)._value = "<@106>, Am, Golf"
    asked = interaction(league.bot, user=_admin())
    asked.guild = league.guild
    order = []
    deferring, following = asked.response.defer.side_effect, asked.followup.send.side_effect

    async def _defer(*args, **kwargs):
        order.append("defer")
        return await deferring(*args, **kwargs)

    async def _follow(*args, **kwargs):
        order.append("follow-up")
        return await following(*args, **kwargs)

    asked.response.defer = AsyncMock(side_effect=_defer)
    asked.followup.send = AsyncMock(side_effect=_follow)
    await form.on_submit(asked)

    assert order[0] == "defer"
    asked.response.send_message.assert_not_awaited()


async def test_a_paste_that_cannot_be_read_is_refused_at_the_form(tmp_path):
    """The league admin pastes three lines: Victor with a division but no team, a bare Discord
    ID in place of a mention, and Olivier into Kilo in Am. The form refuses the paste, naming
    lines 1 and 2 and not line 3; nothing is asked of the queue and nobody is placed."""
    from tests.support.change_queue import change_rows

    league = await _placing_bulk(tmp_path)
    placements = await _placements(league)

    asked = await _paste(league, "<@106>, Am\n102, Am, Golf\n<@108>, Am, Kilo")

    reply = _reply(asked)
    assert "Line 1:" in reply and "Line 2:" in reply
    assert "Line 3:" not in reply
    assert await change_rows(league.db_path) == []
    assert await _placements(league) == placements
