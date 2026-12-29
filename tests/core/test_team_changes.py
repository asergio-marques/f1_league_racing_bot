"""`/team add`, `modify` and `remove` on the change queue (#283), the Reserve team's role with them.

Each is a change on the league's lane: the team named at the ask, the queue's acknowledgement its
reply, and one save, stamped with the queue's clock, writing the team's row of the server's list,
its role mapping, an audit entry for each and the line. Every refusal is the command's at the ask
and is judged again as the change starts; one found inside the save ends the change in its words,
writing nothing, and the lane goes on.

These run on `configuring_league`'s season 3, in Configuration, where the team list is open. The
server's list holds Echo ("Echo Racing", role 811), Golf ("Golf GP", role 812)
and the Reserve team. Admin (77) asks every change, as a league manager for `/team add` and
`/team modify`, the Reserve team's role included, and as a league admin for `/team remove`. Delta's role
(813) and Foxtrot's (814) are on the server, held by no team, and the bot can grant all four roles.
Where a team's role moves the drivers seated in it, they run on `ongoing_league`'s season instead,
with the same list.
"""
from __future__ import annotations

import dataclasses

import pytest

from tests.core.test_driver_move import _ADMIN, _as_logged
from tests.support.division_roles import make_grantable

DELTA_ROLE, FOXTROT_ROLE = 813, 814
#: The Reserve team's role where a test gives it one, and the role a test moves it to.
RESERVE_ROLE, RESERVES_ROLE = 815, 816
_ADD_FORM = "the “Add a team” form"
_FIXED = (
    "⛔ The team list is fixed for Season 3 now that its configuration has been confirmed. "
    "`/team {command}` is available again once the season has ended, or while a new season is in "
    "configuration."
)
_PROTECTED = '⛔ The team name "Reserve" is protected and cannot be managed.'


def _held_by(role_id: int, team: str) -> str:
    return f'⛔ <@&{role_id}> is already the role of "{team}". A role belongs to one team only.'


def _is_the(held: str, role_id: int) -> str:
    """The refusal of *role_id* for a team, the league having it as *held*."""
    return f"⛔ <@&{role_id}> is already {held}, so it cannot be a team's role."


def _league_has(*columns: str, role_id: int = DELTA_ROLE):
    """What makes *role_id* the league's own role in each of *columns*, written directly."""

    async def write(league):
        for column in columns:
            await league.write(f"UPDATE server_configs SET {column} = ?", role_id)

    return write


def _division_has(role_id: int = DELTA_ROLE):
    """What makes *role_id* the role of Pro, a division of season 3, written directly."""

    async def write(league):
        await league.write("UPDATE divisions SET mention_role_id = ? WHERE name = 'Pro'", role_id)

    return write


#: How a refusal names a role that is Pro's.
_PRO_S_ROLE = "the role of division **Pro**"
_NOT_KEPT_APART = "#1111: a team is not refused a division's role"

#: The league's own roles, which no team's may be: the settings holding the role, and how a
#: refusal names them. One role may be both of the first two. Pro's role, which no setting holds
#: (None), is refused in the same words.
_LEAGUE_ROLES = [
    pytest.param(("league_admin_role_id",), "the league admin role", id="league-admin"),
    pytest.param(("manager_role_id",), "the manager role", id="manager"),
    pytest.param(
        ("league_admin_role_id", "manager_role_id"),
        "the league admin role and the manager role", id="league-admin-and-manager",
    ),
    pytest.param(("base_role_id",), "the base role", id="base"),
    pytest.param(("driver_role_id",), "the driver role", id="driver"),
    pytest.param(None, _PRO_S_ROLE, id="division",
                 marks=pytest.mark.xfail(strict=True, reason=_NOT_KEPT_APART)),
]


async def _team_league(tmp_path):
    """The league of the module docstring."""
    from tests.support.season_league import configuring_league

    return await _the_server_list(await configuring_league(tmp_path))


async def _the_server_list(league):
    """*league* given the module docstring's server list and its four roles, grantable."""
    for name, full_name in (("Echo", "Echo Racing"), ("Golf", "Golf GP")):
        await league.write(
            "INSERT INTO default_teams (name, full_name, max_seats, is_reserve) "
            "VALUES (?, ?, 2, 0)",
            name, full_name,
        )
    await league.write(
        "INSERT OR IGNORE INTO default_teams (name, full_name, max_seats, is_reserve) "
        "VALUES ('Reserve', 'Reserve', -1, 1)"
    )
    for role_id, name in ((811, "Echo"), (812, "Golf"), (DELTA_ROLE, "Delta"),
                          (FOXTROT_ROLE, "Foxtrot")):
        _grantable(league, role_id, name)
    return league


def _grantable(league, role_id: int, name: str):
    """Role *role_id*, named *name*, on the server and one the bot can grant."""
    role = make_grantable(league._role(role_id))
    role.name = name
    role.mention = f"<@&{role_id}>"
    return role


async def _server_list(league):
    """The server's team list: each team's shorthand, full name and mapped role, by shorthand."""
    rows = await league.rows(
        "SELECT dt.name, dt.full_name, trc.role_id FROM default_teams dt "
        "LEFT JOIN team_role_configs trc ON trc.team_name = dt.name ORDER BY dt.name"
    )
    return {row["name"]: (row["full_name"], row["role_id"]) for row in rows}


async def _mappings(league):
    """Every role mapping, team by team."""
    rows = await league.rows("SELECT team_name, role_id FROM team_role_configs ORDER BY team_name")
    return {row["team_name"]: row["role_id"] for row in rows}


async def _division_teams(league):
    """Every division's teams: a `/team` command changes the server's list alone."""
    return await league.rows("SELECT * FROM team_instances ORDER BY id")


async def _team_audits(league):
    from tests.support.settings_league import audit_rows

    return [
        row for row in await audit_rows(league.db_path) if row["change_type"].startswith("TEAM_")
    ]


def _refusal(what: str, reply: str) -> str:
    from leaguebot.framework.utils.log_lines import reply_reason

    return f"⛔ {what} refused for {_ADMIN} — {_as_logged(reply_reason(reply))}"


def _team_lines(lines, command: str):
    return [line for line in lines if command in line]


def _check_then(league, kind: str, then):
    """Register *kind* again with a check that, once it has passed for the first change asked,
    runs *then* on the league: between the check and the save."""
    queue = league.bot.change_queue
    [change] = [each for each in queue.types if each.kind == kind]
    done: list[bool] = []

    async def _check(ctx):
        verdict = await change.check(ctx)
        if not done:
            done.append(True)
            await then(league)
        return verdict

    queue.register(dataclasses.replace(change, check=_check))
    return done


# ── /team add ─────────────────────────────────────────────────────────────────────────


async def _ask_add(league, shorthand: str = "Delta", full_name: str = "Delta Racing",
                   role_id: int = DELTA_ROLE, *, role=None):
    """The "Add a team" form submitted by Admin with *shorthand* and *full_name* as typed and the
    role *role_id* (or the double *role*) chosen: the form's interaction. The queue is not run."""
    from leaguebot.core.cogs.team_cog import TeamCog, _TeamAddModal
    from tests.support.change_queue import tier_member
    from tests.support.season_league import ADMIN_ID
    from tests.support.settings_league import interaction

    asked = interaction(
        league.bot, None, user=tier_member("manager", member_id=ADMIN_ID, display_name="Admin"),
    )
    asked.guild = league.guild
    form = _TeamAddModal(TeamCog(league.bot))
    form.shorthand._value = shorthand
    form.full_name._value = full_name
    form.role._values = [role if role is not None else league._role(role_id)]
    await form.on_submit(asked)
    return asked


def _adding(full_name: str = "Delta Racing") -> str:
    """How the queue words `/team add` of *full_name*."""
    return f"Adding **{full_name}**"


def _added(shorthand: str = "Delta", full_name: str = "Delta Racing",
           role_id: int = DELTA_ROLE) -> str:
    """`/team add`'s reply once done: today's."""
    return f'✅ Team "{full_name}" added as `{shorthand}`, with role <@&{role_id}>.'


def _add_line(shorthand: str = "Delta", full_name: str = "Delta Racing",
              role_id: int = DELTA_ROLE, role_name: str = "Delta") -> str:
    """`/team add`'s line, word for word: today's, the member named as the queue names them."""
    return (
        f"{_ADMIN} | /team add | Success\n  team: {full_name}\n  shorthand: {shorthand}\n"
        f"  role: {role_name} (`<@&{role_id}>`)"
    )


_STANDING = {
    "Echo": ("Echo Racing", 811), "Golf": ("Golf GP", 812),
    "Reserve": ("Reserve", None),
}


async def _no_live_season(league):
    """Season 3 completed: the server holds no live season, as between seasons."""
    await league.write("UPDATE seasons SET status = 'COMPLETED', stage = 'COMPLETED'")


def _season_in(stage: str):
    """A setup moving season 3 on to *stage*, its configuration confirmed: set up before the
    season starts, active from `ONGOING`."""
    status = "ACTIVE" if stage.startswith("ONGOING") else "SETUP"

    async def _moved(league):
        await league.write("UPDATE seasons SET status = ?, stage = ?", status, stage)

    return _moved


#: Where a change to the team list may be made: season 3 in Configuration, or no live season.
_LIST_OPEN = [
    pytest.param(None, id="in-configuration"),
    pytest.param(_no_live_season, id="no-live-season"),
]
#: The stages past Configuration in which the team list is fixed.
_LIST_FIXED_STAGES = ("WAITING", "SIGNUPS", "PLACEMENTS", "ONGOING")


@pytest.mark.parametrize("season", _LIST_OPEN)
async def test_a_team_add_its_row_mapping_audit_entries_and_line_are_one_save(tmp_path, season):
    """The core specification's team list, and its record of what changed. Season 3 is in
    Configuration, or completed, the server holding no live season. Admin submits the "Add a team"
    form with the shorthand "  Delta  " and the full name " Delta Racing ", stray spaces typed
    about both, and the role 813. They are answered at once with the queue's acknowledgement,
    "Adding **Delta Racing**", naming its first job, and nothing is written until the queue runs
    the change, of kind `core.team_add`. Once it has, the server's list holds Delta, "Delta
    Racing", the form having trimmed both names, mapped to 813; two audit entries, by Admin, on no
    division, stamped with the queue's clock, record the team added (`TEAM_ADD`: the shorthand and
    full name) and then its role (`TEAM_ROLE_CONFIG`: Delta, 813, where it had none); the log
    channel holds today's success line once; no role is given or taken on Discord; no division's
    teams change, the server's list alone being the command's; and the acknowledgement is updated to
    today's reply. Takes the place of `test_team_cog.py`'s mocked "with role, no season" and "in
    configuration" tests and `test_team_modals.py`'s "submitting the form records all three"."""
    from tests.support.change_queue import change_rows, run_queue, step_rows
    from tests.support.settings_league import last_said, log_lines, said
    from tests.support.setup_rounds import acknowledged

    league = await _team_league(tmp_path)
    if season is not None:
        await season(league)
    divisions = await _division_teams(league)
    asked = await _ask_add(league, "  Delta  ", " Delta Racing ")

    first_job = (await step_rows(league.db_path))[0]["id"]
    assert said(asked)[0] == f"{acknowledged(_adding())} It begins with job #{first_job}."
    assert [row["kind"] for row in await change_rows(league.db_path)] == ["core.team_add"]
    assert await _server_list(league) == _STANDING
    await run_queue(league.bot)

    assert await _server_list(league) == {**_STANDING, "Delta": ("Delta Racing", DELTA_ROLE)}
    added, mapped = await _team_audits(league)
    assert (added["change_type"], added["actor_id"], added["division_id"]) == ("TEAM_ADD", 77, None)
    assert added["new_value"] == {"shorthand": "Delta", "full_name": "Delta Racing"}
    assert mapped["change_type"] == "TEAM_ROLE_CONFIG"
    assert mapped["old_value"] == {"team": "Delta", "role_id": None}
    assert mapped["new_value"] == {"team": "Delta", "role_id": DELTA_ROLE}
    assert added["timestamp"] == mapped["timestamp"] == league.clock.now.isoformat()
    assert _team_lines(await log_lines(league), "/team add") == [_add_line()]
    assert league.granted == {} and league.revoked == {}
    assert await _division_teams(league) == divisions
    assert last_said(asked) == _added()


async def _configuration_confirmed(league):
    await league.write("UPDATE seasons SET stage = 'SIGNUPS'")


def _unmanaged(league):
    """Delta's role, managed by an integration."""
    role = _grantable(league, DELTA_ROLE, "Delta")
    role.managed = True
    return role


@pytest.mark.parametrize(
    "setup, shorthand, full_name, role_id, reply",
    [
        *[
            pytest.param(
                _season_in(stage), "Delta", "Delta Racing", DELTA_ROLE,
                _FIXED.format(command="add"), id=f"the-team-list-fixed-{stage.lower()}",
            )
            for stage in _LIST_FIXED_STAGES
        ],
        pytest.param(
            "managed", "Delta", "Delta Racing", DELTA_ROLE,
            "⛔ <@&813> is managed by Discord or a bot, so it can't be given to a team.",
            id="a-role-the-bot-cannot-grant",
        ),
        pytest.param(
            None, "Delta", "Delta Racing", 811, _held_by(811, "Echo Racing"),
            id="a-role-another-team-holds",
        ),
        pytest.param(None, "Reserve", "Reserve Racing", DELTA_ROLE, _PROTECTED,
                     id="the-reserve-name"),
        pytest.param(
            None, "Echo", "Echo Motorsport", DELTA_ROLE,
            '⛔ A default team named "Echo" already exists.', id="a-shorthand-taken",
        ),
        pytest.param(
            None, "Delta", "Echo Racing", DELTA_ROLE,
            '⛔ "Echo Racing" is already the full name of a team. A full name names one team '
            "only.",
            id="a-full-name-taken",
        ),
        pytest.param(
            None, "ECHO racing", "Delta Racing", DELTA_ROLE,
            '⛔ "Echo Racing" is already the full name of another team, so it cannot be a '
            "shorthand.",
            id="a-shorthand-another-team-s-full-name",
        ),
        pytest.param(
            None, "Delta", "GOLF", DELTA_ROLE,
            '⛔ "Golf" is already the shorthand of another team, so it cannot be a full name.',
            id="a-full-name-another-team-s-shorthand",
        ),
        pytest.param(
            None, "A,B", "Alpha Bravo", DELTA_ROLE,
            '⛔ "A,B" may hold only letters, digits, spaces, _ and -, and at least one letter or '
            "digit.",
            id="a-shorthand-outside-the-character-set",
        ),
    ],
)
async def test_a_team_add_is_refused_at_the_ask(tmp_path, setup, shorthand, full_name, role_id,
                                               reply):
    """The season is in Configuration. Admin submits the "Add a team" form where it cannot be
    done: once the season's configuration is confirmed, the form having been opened before (the
    season Waiting, in Signups, in Placements or Ongoing); with a role managed
    by an integration; with Echo's role, 811; under the Reserve team's name; under Echo's
    shorthand; under Echo's full name; under the shorthand "ECHO racing", Echo's full
    name, or with the full name "GOLF", Golf's shorthand (#744); or under the shorthand "A,B",
    which holds a character a team's name may not (#741). They are refused at once, in today's
    words, and the log channel takes the refusal, naming the form, as its one line. Nothing is asked of the queue,
    the server's list and its role mappings stand, and no audit entry is written. Takes the place
    of `test_team_cog.py`'s mocked "refused once the configuration is confirmed", "duplicate name"
    and "not added under a role another team holds" tests, `test_team_modals.py`'s "submitted after
    the list was fixed", `test_team_role_grantable.py`'s "adding a team refuses a role the bot
    cannot grant", and `test_team_cog_refusals.py`'s mocked "add form" cases: "team list fixed",
    "role cannot be granted", "role held" and "refused by the service"."""
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import last_said, log_lines

    league = await _team_league(tmp_path)
    role = _unmanaged(league) if setup == "managed" else None
    if callable(setup):
        await setup(league)
    asked = await _ask_add(league, shorthand, full_name, role_id, role=role)

    assert last_said(asked) == reply
    assert await log_lines(league) == [_refusal(_ADD_FORM, reply)]
    assert await change_rows(league.db_path) == []
    assert await _server_list(league) == _STANDING
    assert await _team_audits(league) == []


async def test_a_failed_team_add_changes_nothing(tmp_path):
    """The season is in Configuration. Admin submits the "Add a team" form for Delta, and as the
    queue runs it the database fails writing the audit entries. Nothing of it is saved, the row,
    its mapping, the entries and the line being one save: the server's list stands without Delta,
    no mapping names 813, no audit entry is written and the log channel holds no success line. The
    league's lane stops at the job. Once a league admin discards it, the reply says "Nothing was
    added: "Delta Racing" is not in the server's team list. Run `/team add` again."; and the lane
    is clear. Takes the place of the compensating delete `test_team_cog.py`'s "role taken at the
    last moment" pinned: the save writes both or neither."""
    from tests.support.change_queue import discard_job, run_queue, stopped_job
    from tests.support.settings_league import fault_in, last_said, log_lines

    league = await _team_league(tmp_path)
    asked = await _ask_add(league)
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)

    assert await _server_list(league) == _STANDING
    assert await _team_audits(league) == []
    assert not any("| Success" in line for line in await log_lines(league))
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert last_said(asked) == (
        'Nothing was added: "Delta Racing" is not in the server\'s team list. Run `/team add` '
        "again."
    )
    assert await stopped_job(league.db_path) is None


async def _golf_takes_delta_s_role(league):
    await league.write("UPDATE team_role_configs SET role_id = ? WHERE team_name = 'Golf'",
                       DELTA_ROLE)


def _gone(role_id: int) -> str:
    """The refusal of a role deleted from the server while the change waited."""
    return f"⛔ <@&{role_id}> is no longer a role on the server. Choose a role of the team's own."


async def _delta_s_role_deleted(league):
    league.roles_gone.add(DELTA_ROLE)


async def _reserves_role_deleted(league):
    league.roles_gone.add(RESERVES_ROLE)


async def _delta_added_meanwhile(league):
    await league.write(
        "INSERT INTO default_teams (name, full_name, max_seats, is_reserve) "
        "VALUES ('Delta', 'Delta F1', 2, 0)"
    )


@pytest.mark.parametrize(
    "meanwhile, reply, standing",
    [
        pytest.param(_configuration_confirmed, _FIXED.format(command="add"), _STANDING,
                     id="the-team-list-fixed"),
        pytest.param(
            _golf_takes_delta_s_role, _held_by(DELTA_ROLE, "Golf GP"),
            {**_STANDING, "Golf": ("Golf GP", DELTA_ROLE)},
            id="the-role-taken-by-another-team",
        ),
        pytest.param(
            _delta_added_meanwhile, '⛔ A default team named "Delta" already exists.',
            {**_STANDING, "Delta": ("Delta F1", None)}, id="the-shorthand-taken",
        ),
        pytest.param(_delta_s_role_deleted, _gone(DELTA_ROLE), _STANDING,
                     id="the-role-deleted"),
        pytest.param(
            _league_has("league_admin_role_id"), _is_the("the league admin role", DELTA_ROLE),
            _STANDING, id="the-role-made-the-league-admin-role",
        ),
        pytest.param(
            _division_has(), _is_the(_PRO_S_ROLE, DELTA_ROLE), _STANDING,
            id="the-role-made-a-division-s",
            marks=pytest.mark.xfail(strict=True, reason=_NOT_KEPT_APART),
        ),
    ],
)
async def test_a_team_add_is_judged_again_as_it_starts(tmp_path, meanwhile, reply, standing):
    """The season is in Configuration. Admin submits the "Add a team" form for Delta, role 813,
    and is acknowledged; before the queue runs it, the season's configuration is confirmed,
    Golf is given 813, another team takes the shorthand Delta, 813 is deleted from the
    server, or 813 is made the league admin role (#1109) or the role of Pro, a division of the
    season (#1111). The queue runs. The add is
    refused as it starts, in the words it would meet at the ask, its acknowledgement updated to
    them. The server's list stands as the meanwhile left it, no audit entry is written, the log
    channel holds the refusal, naming the form, alone, and the queue is not stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.settings_league import last_said, log_lines

    league = await _team_league(tmp_path)
    asked = await _ask_add(league)
    await meanwhile(league)
    await run_queue(league.bot)

    assert last_said(asked) == reply
    assert await _server_list(league) == standing
    assert await _team_audits(league) == []
    assert await log_lines(league) == [_refusal(_ADD_FORM, reply)]
    assert await stopped_job(league.db_path) is None


async def test_a_team_add_is_not_refused_its_role_where_the_server_is_not_in_the_cache(tmp_path):
    """The season is in Configuration. Admin submits the "Add a team" form for Delta, role 813,
    and is acknowledged; before the queue runs it, the league's server drops out of the bot's
    cache, so the role cannot be looked up. The change is not refused for the role, which cannot
    be said to be gone: only the team holding it is checked, and Delta is added, mapped to 813."""
    from tests.support.change_queue import run_queue

    league = await _team_league(tmp_path)
    await _ask_add(league)
    league.bot.get_guild.return_value = None
    await run_queue(league.bot)

    assert (await _server_list(league))["Delta"] == ("Delta Racing", DELTA_ROLE)


async def test_a_refusal_found_inside_the_save_ends_the_team_add_and_the_lane_goes_on(tmp_path):
    """The one-save decision: the refusals are read again inside the save, so a role taken between
    the check and the write cannot leave a team behind without one. The season is in Configuration.
    Admin submits the "Add a team" form for Delta (813), then for Foxtrot ("Foxtrot Motorsport", 814),
    before the queue runs. As Delta's change starts its check passes, and Golf is then given 813
    before its save. Delta's add ends in today's words, '⛔ <@&813> is already the role of
    "Golf GP". A role belongs to one team only.', its acknowledgement updated to them, and the log
    channel takes that refusal as a line: no Delta row, no mapping of its own, no audit entry. The
    lane is not stopped, and Foxtrot's add, asked after, goes through: Foxtrot is on the list with 814,
    and its success line follows Delta's refusal. Takes the place of `test_team_cog.py`'s "a role
    taken at the last moment takes the new team away again" and `test_team_cog_refusals.py`'s mocked
    "add form role taken at the last moment"."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.settings_league import last_said, log_lines

    league = await _team_league(tmp_path)
    delta = await _ask_add(league)
    foxtrot = await _ask_add(league, "Foxtrot", "Foxtrot Motorsport", FOXTROT_ROLE)
    taken = _check_then(league, "core.team_add", _golf_takes_delta_s_role)
    await run_queue(league.bot)

    assert taken == [True]
    reply = _held_by(DELTA_ROLE, "Golf GP")
    assert last_said(delta) == reply
    assert await _server_list(league) == {
        **_STANDING, "Golf": ("Golf GP", DELTA_ROLE),
        "Foxtrot": ("Foxtrot Motorsport", FOXTROT_ROLE),
    }
    assert [row["new_value"] for row in await _team_audits(league)] == [
        {"shorthand": "Foxtrot", "full_name": "Foxtrot Motorsport"}, {"team": "Foxtrot", "role_id": FOXTROT_ROLE},
    ]
    assert [
        line for line in await log_lines(league) if "/team add" in line or _ADD_FORM in line
    ] == [_refusal(_ADD_FORM, reply), _add_line("Foxtrot", "Foxtrot Motorsport", FOXTROT_ROLE, "Foxtrot")]
    assert await stopped_job(league.db_path) is None
    assert last_said(foxtrot) == _added("Foxtrot", "Foxtrot Motorsport", FOXTROT_ROLE)


async def test_a_team_add_asked_again_while_it_waits_is_refused_as_a_repeat(tmp_path):
    """The core specification's "How a change is carried out": a request repeating a change that
    has not started, with nothing else asked for since on its lane, is refused, saying so. The
    season is in Configuration. Admin submits the "Add a team" form for Delta and is acknowledged;
    before the queue runs it, they submit it again, the same. The second is refused at once, in the
    queue's words, and the log channel takes that refusal as a line; only the one change is queued.
    The queue runs it: Delta is on the list once, with one `TEAM_ADD` entry."""
    from tests.support.change_queue import change_rows, run_queue
    from tests.support.settings_league import said
    from tests.support.setup_rounds import repeated

    league = await _team_league(tmp_path)
    first, repeat = await _ask_add(league), await _ask_add(league)

    assert said(repeat) == [repeated(_adding())]
    assert len(await change_rows(league.db_path)) == 1
    await run_queue(league.bot)

    assert (await _server_list(league))["Delta"] == ("Delta Racing", DELTA_ROLE)
    assert [row["change_type"] for row in await _team_audits(league)] == [
        "TEAM_ADD", "TEAM_ROLE_CONFIG",
    ]
    assert said(first)[-1] == _added()


# ── /team remove ──────────────────────────────────────────────────────────────────────


async def _ask_remove(league, name: str = "Golf"):
    """`/team remove` of *name*, as the league admin Admin runs it: the interaction. The queue is
    not run."""
    from leaguebot.core.cogs.team_cog import TeamCog
    from tests.support.change_queue import tier_member
    from tests.support.season_league import ADMIN_ID
    from tests.support.settings_league import interaction
    from tests.support.undecorate import undecorate

    asked = interaction(
        league.bot, "team remove",
        user=tier_member("admin", member_id=ADMIN_ID, display_name="Admin"),
    )
    asked.guild = league.guild
    await undecorate(TeamCog.team_remove)(TeamCog(league.bot), asked, team=name)
    return asked


def _removing(full_name: str = "Golf GP") -> str:
    return f"Removing **{full_name}**"


def _removed(full_name: str = "Golf GP") -> str:
    return f'✅ Team "{full_name}" removed from the server list.'


def _remove_line(shorthand: str = "Golf", full_name: str = "Golf GP") -> str:
    return f"{_ADMIN} | /team remove | Success\n  team: {full_name}\n  shorthand: {shorthand}"


_REMOVE = "`/team remove`"
_NO_GOLF = "⛔ No team in the server's list has the shorthand `Golf`."


@pytest.mark.parametrize("season", _LIST_OPEN)
async def test_a_team_remove_its_row_mapping_audit_entries_and_line_are_one_save(tmp_path, season):
    """Season 3 is in Configuration, or completed, the server holding no live season. The league
    admin Admin runs `/team remove` of Golf. They
    are answered at once with the queue's acknowledgement, "Removing **Golf GP**", naming
    its first job, and nothing is written until the queue runs the change, of kind
    `core.team_remove`. Once it has, Golf is gone from the server's list and its mapping to 812
    with it; two audit entries, by Admin, on no division, stamped with the queue's clock, record
    the team removed (`TEAM_REMOVE`: the shorthand and full name it had) and then its role
    (`TEAM_ROLE_CONFIG`: Golf, 812, now none); the log channel holds today's success line once;
    no role is given or taken on Discord; no division's teams change; and the acknowledgement is
    updated to today's reply. Takes the place of `test_team_cog.py`'s mocked "no season removes
    from server only"."""
    from tests.support.change_queue import change_rows, run_queue, step_rows
    from tests.support.settings_league import last_said, log_lines, said
    from tests.support.setup_rounds import acknowledged

    league = await _team_league(tmp_path)
    if season is not None:
        await season(league)
    divisions = await _division_teams(league)
    asked = await _ask_remove(league)

    first_job = (await step_rows(league.db_path))[0]["id"]
    assert said(asked)[0] == f"{acknowledged(_removing())} It begins with job #{first_job}."
    assert [row["kind"] for row in await change_rows(league.db_path)] == ["core.team_remove"]
    assert await _server_list(league) == _STANDING
    await run_queue(league.bot)

    standing = dict(_STANDING)
    del standing["Golf"]
    assert await _server_list(league) == standing
    assert "Golf" not in await _mappings(league)
    removed, unmapped = await _team_audits(league)
    assert (removed["change_type"], removed["actor_id"], removed["division_id"]) == (
        "TEAM_REMOVE", 77, None,
    )
    assert removed["old_value"] == {"shorthand": "Golf", "full_name": "Golf GP"}
    assert unmapped["change_type"] == "TEAM_ROLE_CONFIG"
    assert unmapped["old_value"] == {"team": "Golf", "role_id": 812}
    assert unmapped["new_value"] == {"team": "Golf", "role_id": None}
    assert removed["timestamp"] == unmapped["timestamp"] == league.clock.now.isoformat()
    assert _team_lines(await log_lines(league), "/team remove") == [_remove_line()]
    assert league.granted == {} and league.revoked == {}
    assert await _division_teams(league) == divisions
    assert last_said(asked) == _removed()


@pytest.mark.parametrize(
    "setup, name, reply",
    [
        *[
            pytest.param(_season_in(stage), "Golf", _FIXED.format(command="remove"),
                         id=f"the-team-list-fixed-{stage.lower()}")
            for stage in _LIST_FIXED_STAGES
        ],
        pytest.param(None, "Ghost", "⛔ No team in the server's list has the shorthand `Ghost`.",
                     id="no-such-team"),
        pytest.param(None, "Reserve", _PROTECTED, id="the-reserve-team"),
    ],
)
async def test_a_team_remove_is_refused_at_the_ask(tmp_path, setup, name, reply):
    """The season is in Configuration. The league admin runs `/team remove` where it cannot be
    done: once the season's configuration is confirmed (the season Waiting, in Signups, in
    Placements or Ongoing); of Ghost, which no
    team is; or of the Reserve team. They are refused at once, in today's words, and the log
    channel takes the refusal as its one line. Nothing is asked of the queue, the server's list and
    its role mappings stand, and no audit entry is written. Takes the place of `test_team_cog.py`'s
    mocked "refused once the configuration is confirmed" and "not found" remove tests, and
    `test_team_cog_refusals.py`'s mocked "remove team list fixed", "remove unknown team" and
    "remove refused by the service"."""
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import last_said, log_lines

    league = await _team_league(tmp_path)
    if setup is not None:
        await setup(league)
    asked = await _ask_remove(league, name)

    assert last_said(asked) == reply
    assert await log_lines(league) == [_refusal(_REMOVE, reply)]
    assert await change_rows(league.db_path) == []
    assert await _server_list(league) == _STANDING
    assert await _team_audits(league) == []


async def test_a_failed_team_remove_changes_nothing(tmp_path):
    """The season is in Configuration. The league admin runs `/team remove` of Golf, and as the
    queue runs it the database fails writing the audit entries. Nothing is saved: Golf is on the
    list with 812, no audit entry is written and the log channel holds no success line. The lane
    stops at the job. Once a league admin discards it, the reply says "Nothing was removed:
    "Golf GP" stays in the server's team list. Run `/team remove` again."; and the lane is
    clear."""
    from tests.support.change_queue import discard_job, run_queue, stopped_job
    from tests.support.settings_league import fault_in, last_said, log_lines

    league = await _team_league(tmp_path)
    asked = await _ask_remove(league)
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)

    assert await _server_list(league) == _STANDING
    assert await _team_audits(league) == []
    assert not any("| Success" in line for line in await log_lines(league))
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert last_said(asked) == (
        'Nothing was removed: "Golf GP" stays in the server\'s team list. Run '
        "`/team remove` again."
    )
    assert await stopped_job(league.db_path) is None


async def _golf_removed_meanwhile(league):
    await league.write("DELETE FROM team_role_configs WHERE team_name = 'Golf'")
    await league.write("DELETE FROM default_teams WHERE name = 'Golf'")


_WITHOUT_GOLF = {key: value for key, value in _STANDING.items() if key != "Golf"}


@pytest.mark.parametrize(
    "meanwhile, reply, standing",
    [
        pytest.param(_configuration_confirmed, _FIXED.format(command="remove"), _STANDING,
                     id="the-team-list-fixed"),
        pytest.param(_golf_removed_meanwhile, _NO_GOLF, _WITHOUT_GOLF,
                     id="the-team-gone"),
    ],
)
async def test_a_team_remove_is_judged_again_as_it_starts(tmp_path, meanwhile, reply, standing):
    """The season is in Configuration. The league admin runs `/team remove` of Golf and is
    acknowledged; before the queue runs it, the season's configuration is confirmed, or Golf is
    taken off the list by other means. The queue runs. The remove is refused as it starts, in the
    words it would meet at the ask, its acknowledgement updated to them. The list stands as the
    meanwhile left it, no audit entry is written, the log channel holds the refusal alone, and the
    queue is not stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.settings_league import last_said, log_lines

    league = await _team_league(tmp_path)
    asked = await _ask_remove(league)
    await meanwhile(league)
    await run_queue(league.bot)

    assert last_said(asked) == reply
    assert await _server_list(league) == standing
    assert await _team_audits(league) == []
    assert await log_lines(league) == [_refusal(_REMOVE, reply)]
    assert await stopped_job(league.db_path) is None


async def test_a_refusal_found_inside_the_save_ends_the_team_remove_and_the_lane_goes_on(
    tmp_path,
):
    """The season is in Configuration. The league admin runs `/team remove` of Golf, then of
    Echo, before the queue runs. As Golf's change starts its check passes, and Golf is
    then taken off the list by other means before its save. Golf's remove ends in the words the
    ask would give, "⛔ No team in the server's list has the shorthand `Golf`.", its
    acknowledgement updated to them, and the log channel takes that refusal as a line: no audit
    entry of it. The lane is not
    stopped, and Echo's remove, asked after, goes through: Echo is off the list, its mapping
    with it, and its success line follows Golf's refusal."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.settings_league import last_said, log_lines

    league = await _team_league(tmp_path)
    golf = await _ask_remove(league)
    echo = await _ask_remove(league, "Echo")
    gone = _check_then(league, "core.team_remove", _golf_removed_meanwhile)
    await run_queue(league.bot)

    assert gone == [True]
    assert last_said(golf) == _NO_GOLF
    assert await _server_list(league) == {"Reserve": ("Reserve", None)}
    assert [row["old_value"] for row in await _team_audits(league)] == [
        {"shorthand": "Echo", "full_name": "Echo Racing"},
        {"team": "Echo", "role_id": 811},
    ]
    assert _team_lines(await log_lines(league), "/team remove") == [
        _refusal(_REMOVE, _NO_GOLF), _remove_line("Echo", "Echo Racing"),
    ]
    assert await stopped_job(league.db_path) is None
    assert last_said(echo) == _removed("Echo Racing")


async def test_a_team_remove_asked_again_while_it_waits_is_refused_as_a_repeat(tmp_path):
    """The season is in Configuration. The league admin runs `/team remove` of Golf and is
    acknowledged; before the queue runs it, they run it again. The second is refused at once, in
    the queue's words; only the one change is queued. The queue runs it: Golf is off the list,
    with one `TEAM_REMOVE` entry."""
    from tests.support.change_queue import change_rows, run_queue
    from tests.support.settings_league import said
    from tests.support.setup_rounds import repeated

    league = await _team_league(tmp_path)
    first, repeat = await _ask_remove(league), await _ask_remove(league)

    assert said(repeat) == [repeated(_removing())]
    assert len(await change_rows(league.db_path)) == 1
    await run_queue(league.bot)

    assert "Golf" not in await _server_list(league)
    assert [row["change_type"] for row in await _team_audits(league)] == [
        "TEAM_REMOVE", "TEAM_ROLE_CONFIG",
    ]
    assert said(first)[-1] == _removed()


# ── /team modify ──────────────────────────────────────────────────────────────────────

_MODIFY_FORM = "the “Modify a team” form"
#: The reason Discord's audit log is given for a seated driver's roles moved by `/team modify`.
_MODIFY_REASON = "Team's role changed"
_NAMES_FIXED = (
    "⛔ The team list is fixed now that the season's configuration is confirmed, so a team's "
    "shorthand and full name cannot change. Only its role can, and nothing was written."
)
_GONE = '⛔ "Golf GP" is no longer in the server\'s team list.'
_SEASON_DONE = (
    "⛔ Every division of Season 3 is done, so `/team {command}` no longer has anything to act on "
    "— completing the season revokes the team roles. Repair the mapping once the season has ended."
)
_UNGRANTABLE = (
    "⛔ <@&813> is managed by Discord or a bot, so it can't be given to a team. Nothing was "
    "written."
)


async def _ask_modify(league, team: str = "Golf", *, meanwhile=None, shorthand=None,
                      full_name=None, role_id=None, cleared=False):
    """`/team modify` of *team* run by Admin, and the "Modify a team" form it opens submitted
    with *shorthand*, *full_name* and the role *role_id*, each left as the form offered it where
    not given, or with the role field emptied where *cleared*: the form's interaction. The names
    are filled only where the form offers them. *meanwhile* runs on the league while the form
    stands open. The queue is not run."""
    from unittest.mock import AsyncMock

    from leaguebot.core.cogs.team_cog import TeamCog
    from tests.support.change_queue import tier_member
    from tests.support.season_league import ADMIN_ID
    from tests.support.settings_league import interaction
    from tests.support.undecorate import undecorate

    def _admin(command):
        asked = interaction(
            league.bot, command,
            user=tier_member("manager", member_id=ADMIN_ID, display_name="Admin"),
        )
        asked.guild = league.guild
        return asked

    cog = TeamCog(league.bot)
    opened = _admin("team modify")
    opened.response.send_modal = AsyncMock()
    await undecorate(TeamCog.team_modify)(cog, opened, team)
    form = opened.response.send_modal.await_args.args[0]
    if meanwhile is not None:
        await meanwhile(league)
    if form.shorthand is not None:
        form.shorthand._value = shorthand if shorthand is not None else form.shorthand.default
        form.full_name._value = full_name if full_name is not None else form.full_name.default
    if cleared:
        form.role._values = []
    elif role_id is None:
        form.role._values = [league._role(each.id) for each in form.role.default_values]
    else:
        form.role._values = [league._role(role_id)]
    submitted = _admin(None)
    await form.on_submit(submitted)
    return submitted


def _changing(full_name: str = "Golf GP") -> str:
    """How the queue words `/team modify` of the team *full_name* was as the form was submitted."""
    return f"Changing **{full_name}**"


def _modified(full_name: str, *changes: str) -> str:
    """`/team modify`'s reply once done, today's: the team's name as it now stands, then each
    change on a line of its own."""
    return "\n".join([f'✅ Team "{full_name}" updated.', *(f"  {each}" for each in changes)])


def _named(name: str | None, role_id: int) -> str:
    """A role as a team command's reply and line name it: its name and its mention, or the
    mention alone where *name* is None, the role being gone from the server."""
    return f"<@&{role_id}>" if name is None else f"{name} (<@&{role_id}>)"


def _was_to(was: str, new: str) -> str:
    """A value as a team command's reply and line state it: what the change replaced, an arrow
    and what it set; or what it set alone where the two are the same."""
    return new if was == new else f"{was} → {new}"


def _modify_line(full_name: str, shorthand: str, role: str | None = None, moved: int = 0) -> str:
    """`/team modify`'s line, word for word, the member named as the queue names them:
    *full_name* and *shorthand* each as `_was_to` states it, and the role line only where *role*
    gives one, the role having changed, its mentions in code."""
    role_line = "" if role is None else f"  role: {_as_logged(role)}\n"
    return (
        f"{_ADMIN} | /team modify | Success\n  team: {full_name}\n  shorthand: {shorthand}\n"
        f"{role_line}  seated drivers moved: {moved}"
    )


async def _pending_completion(league):
    """Every division of the season done: the season live, Pending completion."""
    await league.write("UPDATE seasons SET status = 'ACTIVE', stage = 'PENDING_COMPLETION'")


async def _echo_takes_delta_s_role(league):
    await league.write("UPDATE team_role_configs SET role_id = ? WHERE team_name = 'Echo'",
                       DELTA_ROLE)


async def _delta_s_role_now_managed(league):
    _unmanaged(league)


async def _glf_added_meanwhile(league):
    await league.write(
        "INSERT INTO default_teams (name, full_name, max_seats, is_reserve) "
        "VALUES ('GLF', 'GLF Racing', 2, 0)"
    )


async def _links_added_meanwhile(league):
    await league.write(
        "INSERT INTO default_teams (name, full_name, max_seats, is_reserve) "
        "VALUES ('Links', 'Golf Racing', 2, 0)"
    )


_NAMED_FROM = {"shorthand": "Golf", "full_name": "Golf GP"}
#: Golf's role as it stood, and Delta's that `/team modify` gives it, as the reply names each.
_GOLF_TO_DELTA = _was_to(_named("Golf", 812), _named("Delta", DELTA_ROLE))
#: What `/team modify` of Golf changes, and what each change saves, records, logs and replies.
_MODIFY_CHANGES = [
    pytest.param(
        {"shorthand": "GLF", "full_name": "Golf Racing", "role_id": DELTA_ROLE},
        {**_WITHOUT_GOLF, "GLF": ("Golf Racing", DELTA_ROLE)},
        [
            ("TEAM_NAMES", _NAMED_FROM, {"shorthand": "GLF", "full_name": "Golf Racing"}),
            ("TEAM_ROLE_CONFIG", {"team": "Golf", "role_id": 812},
             {"team": "GLF", "role_id": DELTA_ROLE}),
        ],
        _modify_line(
            _was_to("Golf GP", "Golf Racing"), _was_to("Golf", "GLF"),
            _GOLF_TO_DELTA,
        ),
        _modified(
            "Golf Racing",
            'Full name: "Golf GP" → "Golf Racing"',
            "Shorthand: `Golf` → `GLF`",
            "Its artwork is now looked for as `glf`, not `golf` — rename the file in the team "
            "image directory.",
            f"Role: {_GOLF_TO_DELTA}",
        ),
        id="both-names-and-the-role",
    ),
    pytest.param(
        {"full_name": "Golf Racing"},
        {**_STANDING, "Golf": ("Golf Racing", 812)},
        [("TEAM_NAMES", _NAMED_FROM, {"shorthand": "Golf", "full_name": "Golf Racing"})],
        _modify_line(_was_to("Golf GP", "Golf Racing"), "Golf"),
        _modified("Golf Racing", 'Full name: "Golf GP" → "Golf Racing"'),
        id="the-full-name-alone",
    ),
    pytest.param(
        {"shorthand": "GLF"},
        {**_WITHOUT_GOLF, "GLF": ("Golf GP", 812)},
        [
            ("TEAM_NAMES", _NAMED_FROM, {"shorthand": "GLF", "full_name": "Golf GP"}),
            ("TEAM_ROLE_CONFIG", {"team": "Golf", "role_id": 812},
             {"team": "GLF", "role_id": 812}),
        ],
        _modify_line("Golf GP", _was_to("Golf", "GLF")),
        _modified(
            "Golf GP",
            "Shorthand: `Golf` → `GLF`",
            "Its artwork is now looked for as `glf`, not `golf` — rename the file in the team "
            "image directory.",
        ),
        id="the-shorthand-alone",
    ),
    pytest.param(
        {"role_id": DELTA_ROLE},
        {**_STANDING, "Golf": ("Golf GP", DELTA_ROLE)},
        [
            ("TEAM_ROLE_CONFIG", {"team": "Golf", "role_id": 812},
             {"team": "Golf", "role_id": DELTA_ROLE}),
        ],
        _modify_line("Golf GP", "Golf", _GOLF_TO_DELTA),
        _modified("Golf GP", f"Role: {_GOLF_TO_DELTA}"),
        id="the-role-alone",
    ),
]


@pytest.mark.parametrize("season", _LIST_OPEN)
@pytest.mark.parametrize("fields, standing, audits, line, reply", _MODIFY_CHANGES)
async def test_a_team_modify_its_row_mapping_audit_entries_and_line_are_one_save(
    tmp_path, fields, standing, audits, line, reply, season,
):
    """The core specification's team list, and its record of what changed. Season 3 is in
    Configuration, or completed, the server holding no live season. Admin runs `/team modify` of
    Golf and submits the "Modify a team" form with the shorthand GLF, the full name "Golf
    Racing" and Delta's role, 813; with the full name "Golf Racing" alone; with the shorthand
    GLF alone; or with Delta's role alone; what is not named left as the form offered it. They are answered at once with the
    queue's acknowledgement, "Changing **Golf GP**", naming its first job, and nothing is
    written until the queue runs the change, of kind `core.team_modify`. Once it has, the server's
    list holds GLF, "Golf Racing", mapped to 813, and no Golf; Golf, "Golf Racing",
    still mapped to 812; GLF, "Golf GP", its mapping to 812 following the new shorthand; or
    Golf, "Golf GP", mapped to 813.
    The audit entries, by Admin, on no division, stamped with the queue's clock, record the names
    (`TEAM_NAMES`: Golf, "Golf GP" to GLF, "Golf Racing", or to Golf, "Golf
    Racing", or to GLF, "Golf GP") and then, where the mapping changed, the mapping
    (`TEAM_ROLE_CONFIG`: Golf, 812 to GLF, 813, or to GLF, 812, the same role under both
    shorthands, or to Golf, 813), one entry for the mapping; a change of the full name alone
    writes no `TEAM_ROLE_CONFIG` entry, and one of the role alone no `TEAM_NAMES` entry. The log
    channel holds the success line once, no seated driver moved, stating each name changed as it
    was and as it became ("team: Golf GP → Golf Racing", "shorthand: Golf → GLF")
    and each name unchanged as it stands, and naming the role only where it changed, as it was
    and as it became ("role: Golf (<@&812>) → Delta (<@&813>)"); no role is given or taken on
    Discord, no driver
    being seated; no division's teams change; and the acknowledgement is updated to today's reply,
    naming each change: both names', the artwork's new filename and the role as it was and as it
    became, "Role: Golf (<@&812>) → Delta (<@&813>)"; the full name's alone;
    the shorthand's and the artwork's new filename; or the role's alone, "Role: Golf (<@&812>) →
    Delta (<@&813>)". Takes the place of `test_team_modals.py`'s
    mocked "changing both names records them and names the artwork file",
    `test_team_service_crud.py`'s "a change of name is recorded in the audit log" and
    `test_placement_role_configs.py`'s "a rename records the same role under both names"."""
    from tests.support.change_queue import change_rows, run_queue, step_rows
    from tests.support.settings_league import last_said, log_lines, said
    from tests.support.setup_rounds import acknowledged

    league = await _team_league(tmp_path)
    if season is not None:
        await season(league)
    divisions = await _division_teams(league)
    asked = await _ask_modify(league, **fields)

    first_job = (await step_rows(league.db_path))[0]["id"]
    assert said(asked)[0] == f"{acknowledged(_changing())} It begins with job #{first_job}."
    assert [row["kind"] for row in await change_rows(league.db_path)] == ["core.team_modify"]
    assert await _server_list(league) == _STANDING
    await run_queue(league.bot)

    assert await _server_list(league) == standing
    recorded = await _team_audits(league)
    assert [
        (each["change_type"], each["old_value"], each["new_value"]) for each in recorded
    ] == audits
    assert {(each["actor_id"], each["division_id"], each["timestamp"]) for each in recorded} == {
        (77, None, league.clock.now.isoformat()),
    }
    assert _team_lines(await log_lines(league), "/team modify") == [line]
    assert league.granted == {} and league.revoked == {}
    assert await _division_teams(league) == divisions
    assert last_said(asked) == reply


@pytest.mark.parametrize(
    "meanwhile, fields, reply, standing",
    [
        pytest.param(
            _golf_removed_meanwhile, {"full_name": "Golf Racing"}, _GONE, _WITHOUT_GOLF,
            id="the-team-gone-while-the-form-stood-open",
        ),
        pytest.param(
            _configuration_confirmed, {"full_name": "Golf Racing", "role_id": DELTA_ROLE},
            _NAMES_FIXED, _STANDING, id="names-changed-after-the-list-was-fixed",
        ),
        pytest.param(
            _delta_s_role_now_managed, {"role_id": DELTA_ROLE}, _UNGRANTABLE, _STANDING,
            id="a-role-the-bot-cannot-grant",
        ),
        pytest.param(
            None, {"role_id": 811}, f"{_held_by(811, 'Echo Racing')} Nothing was written.",
            _STANDING, id="a-role-another-team-holds",
        ),
        pytest.param(
            None, {"shorthand": "Echo"}, '⛔ A default team named "Echo" already exists.',
            _STANDING, id="a-shorthand-taken",
        ),
        pytest.param(
            None, {"full_name": "Echo Racing"},
            '⛔ "Echo Racing" is already the full name of a team. A full name names one team '
            "only.",
            _STANDING, id="a-full-name-taken",
        ),
        pytest.param(
            None, {"shorthand": "Echo Racing"},
            '⛔ "Echo Racing" is already the full name of another team, so it cannot be a '
            "shorthand.",
            _STANDING, id="a-shorthand-another-team-s-full-name",
        ),
        pytest.param(
            None, {"full_name": "ECHO"},
            '⛔ "Echo" is already the shorthand of another team, so it cannot be a full name.',
            _STANDING, id="a-full-name-another-team-s-shorthand",
        ),
        pytest.param(
            None, {"full_name": "Golf, Lisbon"},
            '⛔ "Golf, Lisbon" may hold only letters, digits, spaces, _ and -, and at least one '
            "letter or digit.",
            _STANDING, id="a-full-name-outside-the-character-set",
        ),
        pytest.param(
            None, {"shorthand": "Echo", "role_id": DELTA_ROLE},
            '⛔ A default team named "Echo" already exists.', _STANDING,
            id="a-shorthand-taken-with-a-new-role",
        ),
        pytest.param(
            _pending_completion, {"role_id": DELTA_ROLE}, _SEASON_DONE.format(command="modify"),
            _STANDING, id="the-season-pending-completion",
        ),
    ],
)
async def test_a_team_modify_is_refused_at_the_ask(tmp_path, meanwhile, fields, reply, standing):
    """The season is in Configuration. Admin runs `/team modify` of Golf, and the "Modify a team"
    form is submitted where it cannot be done: Golf taken off the list while the form stood open;
    a full name changed, with Delta's role, once the season's configuration was confirmed while it
    stood open, which writes not even the role; Delta's role, which an integration manages;
    Echo's role, 811; Echo's shorthand; Echo's full name; the shorthand "Echo
    Racing", Echo's full name, or the full name "ECHO", Echo's shorthand (#744); the full
    name "Golf, Lisbon",
    which holds a character a team's name may not (#741); Echo's shorthand together with
    Delta's role, which #490 saw save the role though the names were refused; or Delta's role once
    every division is done (the season Pending completion while the form stood open). They are
    refused at once, in today's words, and the log channel takes the refusal, naming the form, as
    its one line. Nothing is asked of the queue: the server's list and its mappings stand as they
    were before the form was submitted, no audit entry is written, and no role is given or taken on
    Discord. Takes the place of `test_team_modals.py`'s mocked "name changed after the list was
    fixed", "role another team holds" and "team removed while the form stood open", and
    `test_team_cog_refusals.py`'s five mocked "modify form" cases."""
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import last_said, log_lines

    league = await _team_league(tmp_path)
    asked = await _ask_modify(league, meanwhile=meanwhile, **fields)

    assert last_said(asked) == reply
    assert await log_lines(league) == [_refusal(_MODIFY_FORM, reply)]
    assert await change_rows(league.db_path) == []
    assert await _server_list(league) == standing
    assert await _team_audits(league) == []
    assert league.granted == {} and league.revoked == {}


@pytest.mark.parametrize(
    "team, full_name, held",
    [
        pytest.param("Golf", "Golf GP", None, id="golf"),
        pytest.param(
            "Reserve", "Reserve", RESERVE_ROLE, id="the-reserve-team-its-role-as-held",
        ),
        pytest.param(
            "Reserve", "Reserve", None, id="the-reserve-team-holding-no-role-left-empty",
        ),
    ],
)
async def test_a_team_modify_submitted_untouched_is_answered_with_its_line_alone(
    tmp_path, team, full_name, held,
):
    """The form submitted as it opened changes nothing [COR-TEA-031], the Reserve team
    included. The season is in Configuration. Admin runs `/team modify` of Golf and submits
    the form as it opened, every field as it was; or of the Reserve team, mapped to 815, and
    submits its form with that role as it was offered; or of the Reserve team, mapped to no role,
    and submits its form with the role field left empty. They are told 'Nothing changed:
    "Golf GP" stands as it was.' or 'Nothing changed: "Reserve" stands as it was.', and
    the log channel takes one line saying nothing changed: "/team modify | Nothing changed", the
    team, and "the form was submitted as it stood". The command answers it itself, so nothing is
    asked of the queue; the list stands, no audit entry is written and no role is given or taken. Takes the
    place of `test_team_modals.py`'s mocked "form submitted untouched changes nothing", and of
    `test_driver_move.py`'s "the same role or no guild changes nothing"."""
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import last_said, log_lines

    league = await _team_league(tmp_path)
    if held is not None:
        await _reserve_holds(league, held)
    asked = await _ask_modify(league, team)

    assert last_said(asked) == f'Nothing changed: "{full_name}" stands as it was.'
    assert await log_lines(league) == [
        f"{_ADMIN} | /team modify | Nothing changed\n  team: {full_name}\n"
        "  the form was submitted as it stood"
    ]
    assert await change_rows(league.db_path) == []
    assert await _server_list(league) == {**_STANDING, "Reserve": ("Reserve", held)}
    assert await _team_audits(league) == []
    assert league.granted == {} and league.revoked == {}


async def test_a_failed_team_modify_changes_nothing(tmp_path):
    """The season is in Configuration. Admin submits the "Modify a team" form of Golf with the
    shorthand GLF, the full name "Golf Racing" and the role 813, and as the queue runs it the
    database fails writing the audit entries. Nothing of it is saved, the names, the mapping, the
    entries and the line being one save: Golf stands as it was, with 812, no audit entry is
    written and the log channel holds no success line. The lane stops at the job. Once a league
    admin discards it, the reply says "Nothing was changed: "Golf GP" stands as it was.
    Run `/team modify` again."; and the lane is clear."""
    from tests.support.change_queue import discard_job, run_queue, stopped_job
    from tests.support.settings_league import fault_in, last_said, log_lines

    league = await _team_league(tmp_path)
    asked = await _ask_modify(league, shorthand="GLF", full_name="Golf Racing",
                              role_id=DELTA_ROLE)
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)

    assert await _server_list(league) == _STANDING
    assert await _team_audits(league) == []
    assert not any("| Success" in line for line in await log_lines(league))
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert last_said(asked) == (
        'Nothing was changed: "Golf GP" stands as it was. Run `/team modify` again.'
    )
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize(
    "fields, meanwhile, reply, standing",
    [
        pytest.param(
            {"full_name": "Golf Racing"}, _configuration_confirmed, _NAMES_FIXED, _STANDING,
            id="the-team-list-fixed",
        ),
        pytest.param(
            {"full_name": "Golf Racing"}, _golf_removed_meanwhile, _GONE, _WITHOUT_GOLF,
            id="the-team-gone",
        ),
        pytest.param(
            {"role_id": DELTA_ROLE}, _echo_takes_delta_s_role,
            f"{_held_by(DELTA_ROLE, 'Echo Racing')} Nothing was written.",
            {**_STANDING, "Echo": ("Echo Racing", DELTA_ROLE)},
            id="the-role-taken-by-another-team",
        ),
        pytest.param(
            {"role_id": DELTA_ROLE}, _delta_s_role_now_managed, _UNGRANTABLE, _STANDING,
            id="the-role-no-longer-grantable",
        ),
        pytest.param(
            {"role_id": DELTA_ROLE}, _delta_s_role_deleted,
            f"{_gone(DELTA_ROLE)} Nothing was written.", _STANDING, id="the-role-deleted",
        ),
        pytest.param(
            {"role_id": DELTA_ROLE}, _league_has("league_admin_role_id"),
            f"{_is_the('the league admin role', DELTA_ROLE)} Nothing was written.", _STANDING,
            id="the-role-made-the-league-admin-role",
        ),
        pytest.param(
            {"role_id": DELTA_ROLE}, _division_has(),
            f"{_is_the(_PRO_S_ROLE, DELTA_ROLE)} Nothing was written.", _STANDING,
            id="the-role-made-a-division-s",
            marks=pytest.mark.xfail(strict=True, reason=_NOT_KEPT_APART),
        ),
        pytest.param(
            {"shorthand": "GLF"}, _glf_added_meanwhile,
            '⛔ A default team named "GLF" already exists.',
            {**_STANDING, "GLF": ("GLF Racing", None)}, id="the-shorthand-taken",
        ),
        pytest.param(
            {"full_name": "Golf Racing"}, _links_added_meanwhile,
            '⛔ "Golf Racing" is already the full name of a team. A full name names one team '
            "only.",
            {**_STANDING, "Links": ("Golf Racing", None)}, id="the-full-name-taken",
        ),
        pytest.param(
            {"full_name": "Links"}, _links_added_meanwhile,
            '⛔ "Links" is already the shorthand of another team, so it cannot be a full name.',
            {**_STANDING, "Links": ("Golf Racing", None)},
            id="the-full-name-taken-as-another-team-s-shorthand",
        ),
        pytest.param(
            {"role_id": DELTA_ROLE}, _pending_completion, _SEASON_DONE.format(command="modify"),
            _STANDING, id="the-season-pending-completion",
        ),
    ],
)
async def test_a_team_modify_is_judged_again_as_it_starts(tmp_path, fields, meanwhile, reply,
                                                         standing):
    """The season is in Configuration. Admin submits the "Modify a team" form of Golf, changing its
    full name to "Golf Racing" or "Links", its shorthand to GLF, or its role to Delta's, 813, and is
    acknowledged; before the queue runs it, the season's configuration is confirmed, Golf is taken
    off the list by other means, Echo is given 813, an integration takes over 813, 813 is deleted
    from the server or made the league admin role (#1109) or the role of Pro, a division of the
    season (#1111), another team takes the shorthand GLF or
    the full name "Golf Racing", another team, Links, takes as its shorthand the full name "Links"
    Golf was to take (#744), or every division is done (the season Pending completion). The queue
    runs. The change is refused as it starts, in the words it would meet at the ask, its
    acknowledgement updated to them. The server's list stands as the meanwhile left it, no audit
    entry is written, no role is given or taken, the log channel holds the refusal, naming the form,
    alone, and the queue is not stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.settings_league import last_said, log_lines

    league = await _team_league(tmp_path)
    asked = await _ask_modify(league, **fields)
    await meanwhile(league)
    await run_queue(league.bot)

    assert last_said(asked) == reply
    assert await _server_list(league) == standing
    assert await _team_audits(league) == []
    assert league.granted == {} and league.revoked == {}
    assert await log_lines(league) == [_refusal(_MODIFY_FORM, reply)]
    assert await stopped_job(league.db_path) is None


async def test_a_refusal_found_inside_the_save_ends_the_team_modify_and_the_lane_goes_on(
    tmp_path,
):
    """The season is in Configuration. Admin submits the "Modify a team" form of Golf, changing
    its full name to "Golf Racing", then that of Echo, changing its role to Foxtrot's, 814,
    before the queue runs. As Golf's change starts its check passes, and Golf is then taken
    off the list by other means before its save. Golf's change ends in the words the ask would
    give, '⛔ "Golf GP" is no longer in the server's team list.', its acknowledgement
    updated to them, and the log channel takes that refusal as a line: no audit entry of it. The
    lane is not stopped, and Echo's change, asked after, goes through: Echo is mapped to 814,
    one `TEAM_ROLE_CONFIG` entry records it (Echo, 811 to 814) and no `TEAM_NAMES` entry, its
    names being unchanged, and its success line follows Golf's refusal, stating the role as it
    was and as it became, "role: Echo (<@&811>) → Foxtrot (<@&814>)", as its reply does, "Role:
    Echo (<@&811>) → Foxtrot (<@&814>)"."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.settings_league import last_said, log_lines

    league = await _team_league(tmp_path)
    golf = await _ask_modify(league, full_name="Golf Racing")
    echo = await _ask_modify(league, "Echo", role_id=FOXTROT_ROLE)
    gone = _check_then(league, "core.team_modify", _golf_removed_meanwhile)
    await run_queue(league.bot)
    echo_to_foxtrot = _was_to(_named("Echo", 811), _named("Foxtrot", FOXTROT_ROLE))

    assert gone == [True]
    assert last_said(golf) == _GONE
    assert await _server_list(league) == {
        **_WITHOUT_GOLF, "Echo": ("Echo Racing", FOXTROT_ROLE),
    }
    assert [
        (row["change_type"], row["old_value"], row["new_value"])
        for row in await _team_audits(league)
    ] == [
        ("TEAM_ROLE_CONFIG", {"team": "Echo", "role_id": 811},
         {"team": "Echo", "role_id": FOXTROT_ROLE}),
    ]
    assert [
        line for line in await log_lines(league) if "/team modify" in line or _MODIFY_FORM in line
    ] == [
        _refusal(_MODIFY_FORM, _GONE),
        _modify_line("Echo Racing", "Echo", echo_to_foxtrot),
    ]
    assert await stopped_job(league.db_path) is None
    assert last_said(echo) == _modified("Echo Racing", f"Role: {echo_to_foxtrot}")


async def test_a_team_modify_asked_again_while_it_waits_is_refused_as_a_repeat(tmp_path):
    """The season is in Configuration. Admin submits the "Modify a team" form of Golf with the
    shorthand GLF and the full name "Golf Racing", and is acknowledged; before the queue runs
    it, they open the form again and submit it, the same. The second is refused at once, in the
    queue's words; only the one change is queued. The queue runs it: GLF is on the list, with one
    `TEAM_NAMES` entry and one `TEAM_ROLE_CONFIG` entry, its role mapping following the new
    shorthand."""
    from tests.support.change_queue import change_rows, run_queue
    from tests.support.settings_league import said
    from tests.support.setup_rounds import repeated

    league = await _team_league(tmp_path)
    fields = {"shorthand": "GLF", "full_name": "Golf Racing"}
    first = await _ask_modify(league, **fields)
    repeat = await _ask_modify(league, **fields)

    assert said(repeat) == [repeated(_changing())]
    assert len(await change_rows(league.db_path)) == 1
    await run_queue(league.bot)

    assert (await _server_list(league))["GLF"] == ("Golf Racing", 812)
    assert [row["change_type"] for row in await _team_audits(league)] == [
        "TEAM_NAMES", "TEAM_ROLE_CONFIG",
    ]
    assert said(first)[-1] == _modified(
        "Golf Racing",
        'Full name: "Golf GP" → "Golf Racing"',
        "Shorthand: `Golf` → `GLF`",
        "Its artwork is now looked for as `glf`, not `golf` — rename the file in the team "
        "image directory.",
    )


#: Echo's role as it stood, and Delta's that `/team modify` gives it, as the reply names each.
_ECHO_TO_DELTA = _was_to(_named("Echo", 811), _named("Delta", DELTA_ROLE))
#: Golf's role as it stood, and Foxtrot's that `/team modify` gives it, as the reply names each.
_GOLF_TO_FOXTROT = _was_to(_named("Golf", 812), _named("Foxtrot", FOXTROT_ROLE))
#: Delta's role, named by its mention alone, replaced by Foxtrot's: what a second `/team modify` of
#: Golf, asked while 812 stood, replaces once a first has given Golf Delta's role.
_DELTA_TO_FOXTROT = _was_to(_named(None, DELTA_ROLE), _named("Foxtrot", FOXTROT_ROLE))


async def _seated_league(tmp_path):
    """`ongoing_league`'s live season with the module docstring's server list: Liam (101) and
    Marco (102) seated at Echo in Pro, each holding Pro's role (801) and Echo's (811), and
    Conor (103) at Golf in Am, holding Am's (802) and Golf's (812); every placement
    confirmed. The test driver Tester (104), who holds no role, is seated at Golf too."""
    from tests.support.season_league import (
        AM_ROLE, CONOR, LIAM, MARCO, PRO_ROLE, ongoing_league,
    )

    league = await _the_server_list(await ongoing_league(tmp_path, test_mode=True))
    for user_id in (LIAM, MARCO):
        league.roles_held[user_id] = {PRO_ROLE, 811}
    league.roles_held[CONOR] = {AM_ROLE, 812}
    return league


async def test_a_team_modify_moves_its_seated_drivers_roles_after_the_save(tmp_path):
    """[ARC-CHG-026]: the roles of a team's members follow its change, one job for each member. The
    season is ongoing, so the form offers the role alone. Echo holds Liam, his placement confirmed,
    and Marco, his new placement not yet confirmed; the test driver Tester is moved into Echo too.
    Admin submits the "Modify a team" form of Echo with Delta's role, 813. The queue runs it. Echo
    is mapped to 813, one `TEAM_ROLE_CONFIG` entry records it (Echo, 811 to 813), and then the queue
    moves Liam's roles in a job of its own: 811 taken and 813 given, Discord's audit log told
    "Team's role changed" for each. Marco, whose placement is unconfirmed, and Tester, a test driver
    holding no role, are left alone and get no job; Golf's Conor is untouched. The reply names the
    role as it was and as it became, "Role: Echo (<@&811>) → Delta (<@&813>)", and then "1 seated
    driver(s) moved to the new role.", and the success line counts one seated driver moved and
    states the role as it was and as it became, "role: Echo (<@&811>) → Delta (<@&813>)". Takes the
    place of `test_team_modals.py`'s mocked "changing the role moves the drivers seated in the team"
    and `test_driver_move.py`'s "every confirmed driver of the team has the old role swapped for the
    new" and "an unconfirmed driver of the team is left alone"."""
    import json

    from tests.support.change_queue import run_queue, step_rows
    from tests.support.season_league import (
        ECHO, LIAM, MARCO, PRO, TEST_DRIVER, profile_id,
    )
    from tests.support.settings_league import last_said, log_lines

    league = await _seated_league(tmp_path)
    await league.write(
        "UPDATE driver_season_assignments SET committed = 0 WHERE driver_profile_id = ?",
        profile_id(MARCO),
    )
    await league.write(
        "UPDATE team_seats SET team_instance_id = ?, seat_number = 3 WHERE driver_profile_id = ?",
        ECHO, profile_id(TEST_DRIVER),
    )
    await league.write(
        "UPDATE driver_season_assignments SET division_id = ? WHERE driver_profile_id = ?",
        PRO, profile_id(TEST_DRIVER),
    )
    asked = await _ask_modify(league, "Echo", role_id=DELTA_ROLE)
    await run_queue(league.bot)

    assert (await _server_list(league))["Echo"] == ("Echo Racing", DELTA_ROLE)
    assert [
        (row["change_type"], row["old_value"], row["new_value"])
        for row in await _team_audits(league)
    ] == [
        ("TEAM_ROLE_CONFIG", {"team": "Echo", "role_id": 811},
         {"team": "Echo", "role_id": DELTA_ROLE}),
    ]
    assert [
        json.loads(row["payload"])["user_id"]
        for row in await step_rows(league.db_path) if row["name"] == "move_roles"
    ] == [LIAM]
    assert league.revoked == {LIAM: [811]}
    assert league.granted == {LIAM: [DELTA_ROLE]}
    assert league.revoke_reasons[LIAM] == league.grant_reasons[LIAM] == [_MODIFY_REASON]
    assert last_said(asked) == _modified(
        "Echo Racing", f"Role: {_ECHO_TO_DELTA}",
        "1 seated driver(s) moved to the new role.",
    )
    assert _team_lines(await log_lines(league), "/team modify") == [
        _modify_line("Echo Racing", "Echo", _ECHO_TO_DELTA, moved=1),
    ]


async def test_a_role_refused_after_a_team_modify_is_reported_and_the_queue_goes_on(tmp_path):
    """Decision 5: a role Discord refuses after a team's change is reported, and the queue goes
    on. The season is ongoing. Admin submits the "Modify a team" form of Echo with Delta's
    role, 813, then that of Golf with Foxtrot's, 814, before the queue runs; Discord refuses to
    give Liam any role (403 Missing Permissions). The queue runs both. Echo's change stands,
    saved before the roles were asked of Discord: Echo is mapped to 813; Liam has 811 taken
    and nothing given; Marco has 811 taken and 813 given. Echo's reply names the role as it was
    and as it became, "Role: Echo (<@&811>) → Delta (<@&813>)", counting the
    one driver moved in full, then "⚠️ Done, but on Discord:" and a bullet, "the role <@&813>
    could not be given to <@101>: Discord refused or failed a request from the bot"; its success
    line states the role as it was and as it became, "Echo (<@&811>) → Delta (<@&813>)",
    counts one driver moved and carries a "not done:" line in the same words, its mentions in
    code. The lane is not stopped, and Golf's change, asked after, is made in full: Golf is
    mapped to 814, Conor has 812 taken and 814 given, Tester is left alone, and its reply and
    success line state the role as it was and as it became, "Golf (<@&812>) → Foxtrot
    (<@&814>)"."""
    import discord

    from tests.support.change_queue import http_error, run_queue, stopped_job
    from tests.support.season_league import CONOR, LIAM, MARCO
    from tests.support.settings_league import last_said, log_lines

    league = await _seated_league(tmp_path)
    league.grant_fails[LIAM] = http_error(discord.Forbidden, status=403,
                                           text="Missing Permissions")
    echo = await _ask_modify(league, "Echo", role_id=DELTA_ROLE)
    golf = await _ask_modify(league, "Golf", role_id=FOXTROT_ROLE)
    await run_queue(league.bot)

    problem = (
        f"the role <@&{DELTA_ROLE}> could not be given to <@{LIAM}>: Discord refused or failed "
        "a request from the bot"
    )
    assert await _mappings(league) == {"Echo": DELTA_ROLE, "Golf": FOXTROT_ROLE}
    assert league.revoked == {LIAM: [811], MARCO: [811], CONOR: [812]}
    assert league.granted == {MARCO: [DELTA_ROLE], CONOR: [FOXTROT_ROLE]}
    assert last_said(echo) == (
        _modified("Echo Racing", f"Role: {_ECHO_TO_DELTA}",
                  "1 seated driver(s) moved to the new role.")
        + f"\n⚠️ Done, but on Discord:\n- {problem}"
    )
    assert _team_lines(await log_lines(league), "/team modify") == [
        _modify_line("Echo Racing", "Echo", _ECHO_TO_DELTA, moved=1)
        + f"\n  not done: {_as_logged(problem)}",
        _modify_line("Golf GP", "Golf", _GOLF_TO_FOXTROT, moved=1),
    ]
    assert await stopped_job(league.db_path) is None
    assert last_said(golf) == _modified(
        "Golf GP", f"Role: {_GOLF_TO_FOXTROT}", "1 seated driver(s) moved to the new role.",
    )


#: The names `TEAM_NAMES` records Golf carrying once renamed "Golf Racing".
_NAMED_RACING = {"shorthand": "Golf", "full_name": "Golf Racing"}


@pytest.mark.parametrize(
    "first, second, audits, line, reply",
    [
        pytest.param(
            {"role_id": DELTA_ROLE}, {"role_id": FOXTROT_ROLE},
            [
                ("TEAM_ROLE_CONFIG", {"team": "Golf", "role_id": 812},
                 {"team": "Golf", "role_id": DELTA_ROLE}),
                ("TEAM_ROLE_CONFIG", {"team": "Golf", "role_id": DELTA_ROLE},
                 {"team": "Golf", "role_id": FOXTROT_ROLE}),
            ],
            _modify_line("Golf GP", "Golf", _DELTA_TO_FOXTROT),
            _modified("Golf GP", f"Role: {_DELTA_TO_FOXTROT}"),
            id="the-role-changed-twice",
        ),
        pytest.param(
            {"full_name": "Golf Racing"}, {"full_name": "Golf Team"},
            [
                ("TEAM_NAMES", _NAMED_FROM, _NAMED_RACING),
                ("TEAM_NAMES", _NAMED_RACING,
                 {"shorthand": "Golf", "full_name": "Golf Team"}),
            ],
            _modify_line(_was_to("Golf Racing", "Golf Team"), "Golf"),
            _modified("Golf Team", 'Full name: "Golf Racing" → "Golf Team"'),
            id="the-full-name-changed-twice",
        ),
        pytest.param(
            {"full_name": "Golf Racing"}, {"role_id": DELTA_ROLE},
            [
                ("TEAM_NAMES", _NAMED_FROM, _NAMED_RACING),
                ("TEAM_ROLE_CONFIG", {"team": "Golf", "role_id": 812},
                 {"team": "Golf", "role_id": DELTA_ROLE}),
            ],
            _modify_line("Golf Racing", "Golf", _GOLF_TO_DELTA),
            _modified("Golf Racing", f"Role: {_GOLF_TO_DELTA}"),
            id="the-role-changed-after-a-rename",
        ),
    ],
)
async def test_a_team_modify_names_what_its_save_replaced_not_what_was_asked(
    tmp_path, first, second, audits, line, reply,
):
    """The core specification's record of what changed: the line and the reply of a change state
    what its save replaced, as its audit entry does, and not what the team was when the change was
    asked. Season 3 is in Configuration. Admin submits the "Modify a team" form of Golf with
    Delta's role, 813, and then, before the queue runs, the form again with Foxtrot's role, 814; or
    with the full name "Golf Racing", and then again with "Golf Team"; or with the full name
    "Golf Racing", and then again with Delta's role alone, its names left as the form offered
    them; each form having opened on Golf as it stood, mapped to 812 and named "Golf
    GP". The queue runs both in turn, and the audit entries record each change in turn. The
    second's success line and reply state what the first had made it: the role as "<@&813> → Foxtrot
    (<@&814>)", 813 named by its mention alone, the second form having been asked with 812
    standing; or the full name as "team: Golf Racing → Golf Team" on the line and 'Full
    name: "Golf Racing" → "Golf Team"' in the reply; or, the second changing the role
    alone, its line names the team as it stands, "team: Golf Racing" and "shorthand: Golf"
    with no arrow, and the role as "Golf (<@&812>) → Delta (<@&813>)", and its reply reads
    '✅ Team "Golf Racing" updated.' with the role's line alone, no full name or shorthand
    line; the second writing no `TEAM_NAMES` entry, its names unchanged."""
    from tests.support.change_queue import run_queue
    from tests.support.settings_league import last_said, log_lines

    league = await _team_league(tmp_path)
    await _ask_modify(league, **first)
    asked = await _ask_modify(league, **second)
    await run_queue(league.bot)

    assert [
        (each["change_type"], each["old_value"], each["new_value"])
        for each in await _team_audits(league)
    ] == audits
    lines = _team_lines(await log_lines(league), "/team modify")
    assert len(lines) == 2 and lines[1] == line
    assert last_said(asked) == reply


# ── the Reserve team through /team modify ─────────────────────────────────────────────

#: The reason Discord's audit log is given for a seated driver's roles moved by the Reserve
#: team's role changed on `/team modify`.
_RESERVE_REASON = "Reserve team's role changed"


def test_the_reserve_team_s_role_has_no_command_of_its_own():
    """The `/team` commands as a league finds them in Discord: `reserve-role` is not among them,
    the Reserve team's role being set on `/team modify`'s form, and `add`, `modify` and `remove`
    still are."""
    from leaguebot.core.cogs.team_cog import TeamCog

    names = {command.name for command in TeamCog.team.commands}

    assert "reserve-role" not in names
    assert {"add", "modify", "remove"} <= names


async def _ask_reserve_role(league, role_id: int | None = RESERVES_ROLE):
    """`/team modify` of the Reserve team run by Admin, as a league manager, and the form it
    opens submitted with the role *role_id*, or with the role field emptied where *role_id* is
    None: the form's interaction. The queue is not run."""
    return await _ask_modify(league, "Reserve", role_id=role_id, cleared=role_id is None)


def _setting(cleared: bool = False) -> str:
    """How the queue words the Reserve team's form submitted, setting the role or clearing it."""
    return f"{'Clearing' if cleared else 'Setting'} the Reserve team's role"


#: The Reserve team's role as it stood, 815, "Reserve", as the reply and line name it.
_RESERVE_NAMED = _named("Reserve", RESERVE_ROLE)
#: 816, "Reserves", the role a test gives the Reserve team, as the reply and line name it.
_RESERVES_NAMED = _named("Reserves", RESERVES_ROLE)
#: 815 replaced by 816, the role the Reserve team's form gives it.
_RESERVE_TO_RESERVES = _was_to(_RESERVE_NAMED, _named("Reserves", RESERVES_ROLE))
#: 815 replaced by no role, the Reserve team's role cleared.
_RESERVE_CLEARED = _was_to(_RESERVE_NAMED, "cleared")


def _reserve_set(role: str = _RESERVE_TO_RESERVES, moved: int = 0) -> str:
    """The Reserve team's role change's reply once done: the role as `_was_to` states it, what the change
    replaced and what it set, or "cleared"; and the count of seated drivers moved where any
    were."""
    said = f"✅ Reserve team role: {role}."
    return f"{said} {moved} seated driver(s) moved to the new role." if moved else said


def _reserve_line(role: str = _RESERVE_TO_RESERVES) -> str:
    """The Reserve team's role change's line, under `/team modify`, word for word, the member
    named as the queue names them: the role as `_was_to` states it, its mentions in code."""
    return f"{_ADMIN} | /team modify | Success\n  role: {_as_logged(role)}"


async def _reserve_holds(league, role_id: int = RESERVE_ROLE):
    """The Reserve team mapped to *role_id*, a role on the server named "Reserve" that the bot
    can grant; the role a test moves it to, 816, named "Reserves", grantable too."""
    await league.write(
        "INSERT INTO team_role_configs (team_name, role_id, updated_at) VALUES ('Reserve', ?, '2031-03-04T05:06:07+00:00')", role_id
    )
    _grantable(league, role_id, "Reserve")
    _grantable(league, RESERVES_ROLE, "Reserves")
    return league


async def _reserve_team_league(tmp_path):
    """The module docstring's league, the Reserve team mapped to 815 (`_reserve_holds`)."""
    return await _reserve_holds(await _team_league(tmp_path))


_RESERVE_STANDING = {**_STANDING, "Reserve": ("Reserve", RESERVE_ROLE)}


async def _role_held_meanwhile(league):
    """Echo mapped to 816, the role the Reserve team is being given."""
    await league.write("UPDATE team_role_configs SET role_id = ? WHERE team_name = 'Echo'",
                       RESERVES_ROLE)


async def _reserve_moved_to_reserves(league):
    """The Reserve team mapped to 816, the role it is being given."""
    await league.write("UPDATE team_role_configs SET role_id = ? WHERE team_name = 'Reserve'",
                       RESERVES_ROLE)


async def _reserves_role_now_managed(league):
    _grantable(league, RESERVES_ROLE, "Reserves").managed = True


@pytest.mark.parametrize(
    "season", [*_LIST_OPEN, pytest.param(_season_in("PLACEMENTS"), id="in-placements")]
)
@pytest.mark.parametrize(
    "role_id, meanwhile, was, role",
    [
        pytest.param(RESERVES_ROLE, None, RESERVE_ROLE, _RESERVE_TO_RESERVES, id="set"),
        pytest.param(None, None, RESERVE_ROLE, _RESERVE_CLEARED, id="cleared"),
        pytest.param(RESERVES_ROLE, _reserve_moved_to_reserves, RESERVES_ROLE, _RESERVES_NAMED,
                     id="the-role-it-holds"),
    ],
)
async def test_a_team_reserve_role_its_mapping_audit_entry_and_line_are_one_save(
    tmp_path, role_id, meanwhile, was, role, season,
):
    """The core specification's team list, and its record of what changed. Season 3 is in
    Configuration, or completed, the server holding no live season, or in Placements, nobody
    seated in Reserve, and the Reserve team is mapped to the role 815, "Reserve". Admin runs `/team modify` of the Reserve team and submits its form
    with the role 816, "Reserves", or with the role field emptied, clearing it; or with 816, the
    Reserve team then being mapped to 816 by another change before the queue runs this one. They
    are answered at once with the queue's acknowledgement, "Setting the Reserve team's role" or
    "Clearing the Reserve team's role", naming its first job, and nothing is written until the
    queue runs the change, of kind `core.team_reserve_role`. Once it has, the Reserve team is
    mapped to 816 or to no role; one audit entry, by Admin, on no division, stamped with the
    queue's clock, records it (`TEAM_ROLE_CONFIG`: Reserve, 815 to 816, 815 to none, or 816 to
    816), the team's row being unchanged; the log channel holds the success line once, under
    `/team modify`, stating the role as it was and as it became, "role: Reserve (<@&815>) →
    Reserves (<@&816>)" or "role: Reserve (<@&815>) → cleared", or, where the role is the one it
    already held by the time it ran, that role alone, "role: Reserves (<@&816>)"; no role is given
    or taken on Discord, no driver being seated in the Reserve team; no division's teams change;
    and the acknowledgement is updated to the reply, stating the role in the same words: "✅
    Reserve team role: Reserve (<@&815>) → Reserves (<@&816>).", "✅ Reserve team role: Reserve
    (<@&815>) → cleared." or "✅ Reserve team role: Reserves (<@&816>).". Takes the place of `test_team_cog.py`'s mocked "set
    role calls set config" and "clear role calls delete config", and `test_team_lineup_command.py`'s
    "setting the reserve role is logged with the role" and "clearing the reserve role is logged as
    cleared"."""
    from tests.support.change_queue import change_rows, run_queue, step_rows
    from tests.support.settings_league import last_said, log_lines, said
    from tests.support.setup_rounds import acknowledged

    league = await _reserve_team_league(tmp_path)
    if season is not None:
        await season(league)
    divisions = await _division_teams(league)
    asked = await _ask_reserve_role(league, role_id)

    first_job = (await step_rows(league.db_path))[0]["id"]
    cleared = role_id is None
    assert said(asked)[0] == f"{acknowledged(_setting(cleared))} It begins with job #{first_job}."
    assert [row["kind"] for row in await change_rows(league.db_path)] == [
        "core.team_reserve_role",
    ]
    assert await _server_list(league) == _RESERVE_STANDING
    if meanwhile is not None:
        await meanwhile(league)
    await run_queue(league.bot)

    assert await _server_list(league) == {**_STANDING, "Reserve": ("Reserve", role_id)}
    [mapped] = await _team_audits(league)
    assert (mapped["change_type"], mapped["actor_id"], mapped["division_id"]) == (
        "TEAM_ROLE_CONFIG", 77, None,
    )
    assert mapped["old_value"] == {"team": "Reserve", "role_id": was}
    assert mapped["new_value"] == {"team": "Reserve", "role_id": role_id}
    assert mapped["timestamp"] == league.clock.now.isoformat()
    assert _team_lines(await log_lines(league), "/team modify") == [_reserve_line(role)]
    assert league.granted == {} and league.revoked == {}
    assert await _division_teams(league) == divisions
    assert last_said(asked) == _reserve_set(role)


@pytest.mark.parametrize(
    "setup, role_id, reply",
    [
        pytest.param(
            _reserves_role_now_managed, RESERVES_ROLE,
            "⛔ <@&816> is managed by Discord or a bot, so it can't be given to a team.",
            id="a-role-the-bot-cannot-grant",
        ),
        pytest.param(None, 811, _held_by(811, "Echo Racing"), id="a-role-another-team-holds"),
    ],
)
async def test_a_team_reserve_role_is_refused_at_the_ask(tmp_path, setup, role_id, reply):
    """The season is in Configuration, and the Reserve team is mapped to 815. Admin runs
    `/team modify` of the Reserve team and submits its form where it cannot be done: with 816 once
    an integration manages it, or with Echo's role, 811. They are refused at once, in today's
    words, and the log channel takes the refusal, naming the form, as its one line. Nothing is
    asked of the queue, the Reserve team keeps 815, no audit entry is written, and no role is
    given or taken on Discord. Takes the place of `test_team_cog.py`'s mocked "the reserve is not
    given a role another team holds", `test_team_role_grantable.py`'s `/team reserve-role` case
    of "a team command refuses a role the bot cannot grant", and `test_team_cog_refusals.py`'s
    mocked "reserve-role cannot be granted"; `/team modify` refused while the season is Pending
    completion, before any form opens, is `test_team_cog_refusals.py`'s "modify season done"."""
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import last_said, log_lines

    league = await _reserve_team_league(tmp_path)
    if setup is not None:
        await setup(league)
    asked = await _ask_reserve_role(league, role_id)

    assert last_said(asked) == reply
    assert await log_lines(league) == [_refusal(_MODIFY_FORM, reply)]
    assert await change_rows(league.db_path) == []
    assert await _server_list(league) == _RESERVE_STANDING
    assert await _team_audits(league) == []
    assert league.granted == {} and league.revoked == {}


async def test_a_failed_team_reserve_role_changes_nothing(tmp_path):
    """The season is in Configuration, and the Reserve team is mapped to 815. Admin submits the
    Reserve team's `/team modify` form with 816, and as the queue runs it the database fails writing the audit
    entry. Nothing of it is saved, the mapping, the entry and the line being one save: the Reserve
    team keeps 815, no audit entry is written and the log channel holds no success line. The
    league's lane stops at the job. Once a league admin discards it, the reply says "Nothing was
    changed: the Reserve team's role stands as it was. Run `/team modify` again."; and the
    lane is clear."""
    from tests.support.change_queue import discard_job, run_queue, stopped_job
    from tests.support.settings_league import fault_in, last_said, log_lines

    league = await _reserve_team_league(tmp_path)
    asked = await _ask_reserve_role(league)
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)

    assert await _server_list(league) == _RESERVE_STANDING
    assert await _team_audits(league) == []
    assert not any("| Success" in line for line in await log_lines(league))
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert last_said(asked) == (
        "Nothing was changed: the Reserve team's role stands as it was. Run "
        "`/team modify` again."
    )
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize(
    "meanwhile, reply, standing",
    [
        pytest.param(
            _pending_completion, _SEASON_DONE.format(command="modify"), _RESERVE_STANDING,
            id="the-season-pending-completion",
        ),
        pytest.param(
            _role_held_meanwhile, _held_by(RESERVES_ROLE, "Echo Racing"),
            {**_RESERVE_STANDING, "Echo": ("Echo Racing", RESERVES_ROLE)},
            id="the-role-taken-by-another-team",
        ),
        pytest.param(
            _reserves_role_now_managed,
            "⛔ <@&816> is managed by Discord or a bot, so it can't be given to a team.",
            _RESERVE_STANDING, id="the-role-no-longer-grantable",
        ),
        pytest.param(_reserves_role_deleted, _gone(RESERVES_ROLE), _RESERVE_STANDING,
                     id="the-role-deleted"),
        pytest.param(
            _league_has("league_admin_role_id", role_id=RESERVES_ROLE),
            _is_the("the league admin role", RESERVES_ROLE), _RESERVE_STANDING,
            id="the-role-made-the-league-admin-role",
        ),
        pytest.param(
            _division_has(RESERVES_ROLE), _is_the(_PRO_S_ROLE, RESERVES_ROLE), _RESERVE_STANDING,
            id="the-role-made-a-division-s",
            marks=pytest.mark.xfail(strict=True, reason=_NOT_KEPT_APART),
        ),
    ],
)
async def test_a_team_reserve_role_is_judged_again_as_it_starts(tmp_path, meanwhile, reply,
                                                               standing):
    """The season is in Configuration, and the Reserve team is mapped to 815. Admin submits the
    Reserve team's `/team modify` form with 816 and is acknowledged; before the queue runs it, every
    division is done (the season Pending completion), Echo is given 816, an integration takes over
    816, or 816 is deleted from the server or made the league admin role (#1109) or the role of
    Pro, a division of the season (#1111). The queue runs.
    The change is refused as it starts, in the words it would meet at the ask, the season's naming
    `/team modify`, its acknowledgement updated to them. The server's list stands as the meanwhile
    left it, the Reserve team keeping 815, no audit entry is written, no role is given or taken, the
    log channel holds the refusal, naming the form, alone, and the queue is not stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.settings_league import last_said, log_lines

    league = await _reserve_team_league(tmp_path)
    asked = await _ask_reserve_role(league)
    await meanwhile(league)
    await run_queue(league.bot)

    assert last_said(asked) == reply
    assert await _server_list(league) == standing
    assert await _team_audits(league) == []
    assert league.granted == {} and league.revoked == {}
    assert await log_lines(league) == [_refusal(_MODIFY_FORM, reply)]
    assert await stopped_job(league.db_path) is None


async def test_a_refusal_found_inside_the_save_ends_the_team_reserve_role_and_the_lane_goes_on(
    tmp_path,
):
    """The one-save decision: the refusals are read again inside the save, so a role taken
    between the check and the write is not given to two teams. The season is in Configuration,
    and the Reserve team is mapped to 815. Admin submits the Reserve team's `/team modify` form
    with 816, then the "Add a team" form for Foxtrot ("Foxtrot Motorsport", 814), before the queue runs. As the Reserve
    team's change starts its check passes, and Echo is then given 816 before its save. The
    change ends in today's words, '⛔ <@&816> is already the role of "Echo Racing". A role
    belongs to one team only.', its acknowledgement updated to them, and the log channel takes that refusal
    as a line, naming the form: the Reserve team keeps 815, and no audit entry of it is written. The lane is not
    stopped, and Foxtrot's add, asked after, goes through: Foxtrot is on the list with 814, and its
    success line follows the refusal."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.settings_league import last_said, log_lines

    league = await _reserve_team_league(tmp_path)
    reserve = await _ask_reserve_role(league)
    foxtrot = await _ask_add(league, "Foxtrot", "Foxtrot Motorsport", FOXTROT_ROLE)
    taken = _check_then(league, "core.team_reserve_role", _role_held_meanwhile)
    await run_queue(league.bot)

    assert taken == [True]
    reply = _held_by(RESERVES_ROLE, "Echo Racing")
    assert last_said(reserve) == reply
    assert await _server_list(league) == {
        **_RESERVE_STANDING, "Echo": ("Echo Racing", RESERVES_ROLE),
        "Foxtrot": ("Foxtrot Motorsport", FOXTROT_ROLE),
    }
    assert [row["new_value"] for row in await _team_audits(league)] == [
        {"shorthand": "Foxtrot", "full_name": "Foxtrot Motorsport"}, {"team": "Foxtrot", "role_id": FOXTROT_ROLE},
    ]
    assert [
        line for line in await log_lines(league)
        if _MODIFY_FORM in line or "/team add" in line or _ADD_FORM in line
    ] == [
        _refusal(_MODIFY_FORM, reply),
        _add_line("Foxtrot", "Foxtrot Motorsport", FOXTROT_ROLE, "Foxtrot"),
    ]
    assert await stopped_job(league.db_path) is None
    assert last_said(foxtrot) == _added("Foxtrot", "Foxtrot Motorsport", FOXTROT_ROLE)


@pytest.mark.parametrize("columns, held", _LEAGUE_ROLES)
@pytest.mark.parametrize("command", ["add", "modify", "reserve"])
async def test_a_team_is_refused_a_role_the_league_has_as_its_own(tmp_path, command, columns, held):
    """[COR-ROL-030], [COR-ROL-032], [COR-TEA-025]: the bot grants a team's role to each driver it
    places, so one that is the league admin or manager role would give them that power (#1109), and
    one that is a division's would be given to, and taken from, drivers by both (#1111). The season
    is in Configuration, the Reserve team is mapped to 815, and a grantable role is the league admin
    role, the manager role, both, the base role, the driver role or the role of Pro, a division of
    the season. Admin submits it in the "Add a
    team" form for Delta, in the "Modify a team" form of Golf, or in the Reserve team's. They are
    refused at once, told what the role is already, and the log channel takes the refusal
    as its one line. Nothing is asked of the queue, the server's list stands and no audit entry is
    written."""
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import last_said, log_lines

    league = await _reserve_team_league(tmp_path)
    role_id = RESERVES_ROLE if command == "reserve" else DELTA_ROLE
    if columns is None:
        await _division_has(role_id)(league)
    else:
        await _league_has(*columns, role_id=role_id)(league)
    reply = _is_the(held, role_id)
    if command == "add":
        asked, form = await _ask_add(league), _ADD_FORM
    elif command == "modify":
        asked, form = await _ask_modify(league, role_id=role_id), _MODIFY_FORM
        reply = f"{reply} Nothing was written."
    else:
        asked, form = await _ask_reserve_role(league, role_id), _MODIFY_FORM

    assert last_said(asked) == reply
    assert await log_lines(league) == [_refusal(form, reply)]
    assert await change_rows(league.db_path) == []
    assert await _server_list(league) == _RESERVE_STANDING
    assert await _team_audits(league) == []


@pytest.mark.parametrize("command", ["add", "modify", "reserve"])
async def test_a_team_may_have_the_role_a_division_of_an_ended_season_had(tmp_path, command):
    """[COR-ROL-032]: a division's role is kept apart while its season is live, and is free once it
    has ended (#1111). Season 3 is completed, no season is live, the Reserve team is mapped to 815,
    and the role of the season's Pro division is a grantable role, 813 or 816. Admin submits that role in
    the "Add a team" form for Delta, in the "Modify a team" form of Golf, or in the Reserve team's.
    They are not refused: the queue runs the change, and the team is mapped to the role."""
    from tests.support.change_queue import run_queue

    league = await _reserve_team_league(tmp_path)
    role_id = RESERVES_ROLE if command == "reserve" else DELTA_ROLE
    await _division_has(role_id)(league)
    await _no_live_season(league)
    if command == "add":
        await _ask_add(league)
    elif command == "modify":
        await _ask_modify(league, role_id=role_id)
    else:
        await _ask_reserve_role(league, role_id)
    await run_queue(league.bot)

    team = {"add": "Delta", "modify": "Golf", "reserve": "Reserve"}[command]
    assert (await _mappings(league))[team] == role_id


@pytest.mark.parametrize("command", ["add", "modify", "reserve"])
async def test_a_team_s_save_refuses_a_role_made_the_league_admin_role_since_its_check(
    tmp_path, command
):
    """`/bot admin-role` overtakes a stop on the league lane, so it may take a role after a team's
    change has passed its check (#1109). The season is in Configuration and the Reserve team is
    mapped to 815. Admin submits a role in the "Add a team" form for Delta, in the "Modify a team"
    form of Golf, or in the Reserve team's; the change's check passes as it starts, and the role is
    made the league admin role before its save. The change ends refused in the words the ask would
    give, the log channel taking the refusal: the server's list stands, no audit entry is written,
    no role is given or taken, and the queue is not stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.settings_league import last_said, log_lines

    league = await _reserve_team_league(tmp_path)
    role_id = RESERVES_ROLE if command == "reserve" else DELTA_ROLE
    reply = _is_the("the league admin role", role_id)
    if command == "add":
        asked, kind, form = await _ask_add(league), "core.team_add", _ADD_FORM
    elif command == "modify":
        asked = await _ask_modify(league, role_id=role_id)
        kind, form, reply = "core.team_modify", _MODIFY_FORM, f"{reply} Nothing was written."
    else:
        asked = await _ask_reserve_role(league, role_id)
        kind, form = "core.team_reserve_role", _MODIFY_FORM
    taken = _check_then(league, kind, _league_has("league_admin_role_id", role_id=role_id))
    await run_queue(league.bot)

    assert taken == [True]
    assert last_said(asked) == reply
    assert await log_lines(league) == [_refusal(form, reply)]
    assert await _server_list(league) == _RESERVE_STANDING
    assert await _team_audits(league) == []
    assert league.granted == {} and league.revoked == {}
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize("renamed", [False, True], ids=["the-same", "the-old-role-renamed-between"])
async def test_a_team_reserve_role_asked_again_while_it_waits_is_refused_as_a_repeat(
    tmp_path, renamed
):
    """The season is in Configuration, and the Reserve team is mapped to 815. Admin submits the
    Reserve team's `/team modify` form with 816 and is acknowledged; before the queue runs it,
    they open the form and submit it again, the same — or the same after the server renamed 815,
    a name the ask carries only to show. The
    second is refused at once, in the queue's words; only the one change is queued. The queue runs
    it: the Reserve team is mapped to 816, with one `TEAM_ROLE_CONFIG` entry, and the first is
    answered "✅ Reserve team role: Reserve (<@&815>) → Reserves (<@&816>).", the role it replaced,
    named as the server named it at the first ask, and the role it set."""
    from tests.support.change_queue import change_rows, run_queue
    from tests.support.settings_league import said
    from tests.support.setup_rounds import repeated

    league = await _reserve_team_league(tmp_path)
    first = await _ask_reserve_role(league)
    if renamed:
        league._role(RESERVE_ROLE).name = "Old Reserve"
    repeat = await _ask_reserve_role(league)

    assert said(repeat) == [repeated(_setting())]
    assert len(await change_rows(league.db_path)) == 1
    await run_queue(league.bot)

    assert (await _server_list(league))["Reserve"] == ("Reserve", RESERVES_ROLE)
    assert [row["change_type"] for row in await _team_audits(league)] == ["TEAM_ROLE_CONFIG"]
    assert said(first)[-1] == _reserve_set()


async def _reserve_seated_league(tmp_path, *seated: int):
    """`_seated_league`'s live season with a Reserve team in Pro and in Am, the Reserve team
    mapped to 815 (`_reserve_holds`), and each driver of *seated* moved from their team into
    their division's Reserve team, in the same seat, confirmed, holding their division's role and
    815 in place of their team's."""
    from tests.support.season_league import AM, AM_ROLE, PRO, PRO_ROLE, SEATS, TEAMS, profile_id

    league = await _reserve_holds(await _seated_league(tmp_path))
    reserves = {PRO: 33, AM: 34}
    for division_id, instance_id in reserves.items():
        await league.write(
            "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, is_reserve) "
            "VALUES (?, ?, 'Reserve', 'Reserve', -1, 1)",
            instance_id, division_id,
        )
    for user_id in seated:
        division_id = TEAMS[SEATS[user_id][0]][0]
        await league.write(
            "UPDATE team_seats SET team_instance_id = ? WHERE driver_profile_id = ?",
            reserves[division_id], profile_id(user_id),
        )
        league.roles_held[user_id] = {PRO_ROLE if division_id == PRO else AM_ROLE, RESERVE_ROLE}
    return league


async def test_a_team_reserve_role_moves_its_seated_drivers_roles_after_the_save(tmp_path):
    """[ARC-CHG-026]: the roles of a team's members follow its change, one job for each member.
    The season is ongoing, and the Reserve team is mapped to
    815. Liam sits in Pro's Reserve team and Conor in Am's, each placement confirmed and each
    holding 815; Marco stays at Echo. Admin submits the Reserve team's `/team modify` form with
    816. The queue runs it. The Reserve team is mapped to 816, one `TEAM_ROLE_CONFIG` entry
    recording it, and then the queue moves Liam's roles and Conor's, each in a job of its own:
    815 taken from each and 816 given, Discord's audit log told "Reserve team's role changed" for
    each. Marco is left alone and gets no job. The reply states the role as it was and as it became,
    "Reserve team role: Reserve (<@&815>) → Reserves (<@&816>).", then "2 seated driver(s) moved
    to the new role.", and the success line states the role in the same words. Takes the place of
    `test_team_cog.py`'s mocked "the drivers seated in reserve follow its new role"."""
    import json

    from tests.support.change_queue import run_queue, step_rows
    from tests.support.season_league import CONOR, LIAM
    from tests.support.settings_league import last_said, log_lines

    league = await _reserve_seated_league(tmp_path, LIAM, CONOR)
    asked = await _ask_reserve_role(league)
    await run_queue(league.bot)

    assert (await _server_list(league))["Reserve"] == ("Reserve", RESERVES_ROLE)
    assert [
        (row["change_type"], row["old_value"], row["new_value"])
        for row in await _team_audits(league)
    ] == [
        ("TEAM_ROLE_CONFIG", {"team": "Reserve", "role_id": RESERVE_ROLE},
         {"team": "Reserve", "role_id": RESERVES_ROLE}),
    ]
    assert sorted(
        json.loads(row["payload"])["user_id"]
        for row in await step_rows(league.db_path) if row["name"] == "move_roles"
    ) == [LIAM, CONOR]
    assert league.revoked == {LIAM: [RESERVE_ROLE], CONOR: [RESERVE_ROLE]}
    assert league.granted == {LIAM: [RESERVES_ROLE], CONOR: [RESERVES_ROLE]}
    assert league.grant_reasons[LIAM] == league.grant_reasons[CONOR] == [_RESERVE_REASON]
    assert league.revoke_reasons[LIAM] == league.revoke_reasons[CONOR] == [_RESERVE_REASON]
    assert last_said(asked) == _reserve_set(moved=2)
    assert _team_lines(await log_lines(league), "/team modify") == [_reserve_line()]


async def test_a_first_reserve_role_is_accepted_once_the_season_is_ongoing(tmp_path):
    """The season is ongoing and has run without reserves, the Reserve team mapped to no role.
    Admin submits the Reserve team's `/team modify` form with 816. The queue runs it: the Reserve
    team is mapped to 816, so the league has reserves from then on, and the reply reads "✅ Reserve
    team role: no role → Reserves (<@&816>)."."""
    from tests.support.change_queue import run_queue
    from tests.support.settings_league import last_said

    league = await _seated_league(tmp_path)
    await _reserves_on_the_server(league)
    asked = await _ask_reserve_role(league)
    await run_queue(league.bot)

    assert (await _server_list(league))["Reserve"] == ("Reserve", RESERVES_ROLE)
    assert last_said(asked) == _reserve_set(_was_to("no role", _RESERVES_NAMED))


async def _in_placements(league):
    """The season put back in Placements, not yet confirmed, and every placement with it."""
    await league.write("UPDATE driver_season_assignments SET committed = 0")
    await _season_in("PLACEMENTS")(league)


async def _into_reserve(league, user_id: int, instance_id: int):
    """The driver's seat moved into the division's Reserve team *instance_id* (33 is Pro's, 34
    Am's, as `_reserve_seated_league` makes them)."""
    from tests.support.season_league import profile_id

    await league.write(
        "UPDATE team_seats SET team_instance_id = ? WHERE driver_profile_id = ?",
        instance_id, profile_id(user_id),
    )


async def _assert_clearing_refused(league, asked) -> str:
    """The role stands: the reply is a refusal, the log channel's one line on it is that refusal,
    naming the form, nothing is recorded and no driver's roles are touched. Returns the reply."""
    from tests.support.settings_league import last_said, log_lines

    reply = last_said(asked)
    assert reply.startswith("⛔ "), reply
    assert await log_lines(league) == [_refusal(_MODIFY_FORM, reply)]
    assert (await _server_list(league))["Reserve"] == ("Reserve", RESERVE_ROLE)
    assert await _team_audits(league) == []
    assert league.granted == {} and league.revoked == {}
    return reply


@pytest.mark.parametrize("stage", ["ONGOING", "ONGOING_SIGNUPS", "ONGOING_PLACEMENTS"])
async def test_the_reserve_role_cannot_be_cleared_in_an_ongoing_stage(tmp_path, stage):
    """The Reserve team is mapped to 815 and nobody sits in it. Admin opens its `/team modify` form
    in Placements, the season's placements are confirmed while the form stands open (the season
    ongoing, or ongoing with signups or placements open), and Admin submits it with the role field
    emptied. They are refused at once and the log channel takes the refusal; nothing is asked of
    the queue and the Reserve team keeps 815."""
    from tests.support.change_queue import change_rows

    league = await _reserve_seated_league(tmp_path)
    await _in_placements(league)
    asked = await _ask_modify(league, "Reserve", cleared=True, meanwhile=_season_in(stage))

    await _assert_clearing_refused(league, asked)
    assert await change_rows(league.db_path) == []


async def test_the_reserve_role_cannot_be_cleared_while_drivers_sit_in_reserve(tmp_path):
    """The season is in Placements, no placement confirmed, and the Reserve team is mapped to 815.
    Liam sits in Pro's Reserve team and Tester, a driver test mode created, in Am's; Marco sits at
    Echo. Admin submits the Reserve team's `/team modify` form with the role field emptied. They
    are refused at once, the refusal naming Liam and Tester and not Marco; nothing is asked of the
    queue and the Reserve team keeps 815."""
    from tests.support.change_queue import change_rows
    from tests.support.season_league import LIAM, MARCO, TEST_DRIVER

    league = await _reserve_seated_league(tmp_path, LIAM)
    await _into_reserve(league, TEST_DRIVER, 34)
    await _in_placements(league)
    asked = await _ask_reserve_role(league, None)

    reply = await _assert_clearing_refused(league, asked)
    assert f"<@{LIAM}>" in reply and f"<@{TEST_DRIVER}>" in reply
    assert f"<@{MARCO}>" not in reply
    assert await change_rows(league.db_path) == []


async def test_the_refusal_to_clear_the_reserve_role_names_a_fake_driver(tmp_path):
    """The season is in Placements and the Reserve team is mapped to 815. Tester, a driver test
    mode created, sits in Am's Reserve team. Admin submits the Reserve team's `/team modify` form
    with the role field emptied. The refusal puts the test name beside the mention of an account no
    member holds."""
    from tests.support.season_league import TEST_DRIVER

    league = await _reserve_seated_league(tmp_path)
    await league.write(
        "UPDATE driver_profiles SET test_display_name = 'Tester' WHERE discord_user_id = ?",
        str(TEST_DRIVER),
    )
    await _into_reserve(league, TEST_DRIVER, 34)
    await _in_placements(league)
    asked = await _ask_reserve_role(league, None)

    reply = await _assert_clearing_refused(league, asked)
    assert f"<@{TEST_DRIVER}> (Tester)" in reply


async def _liam_into_reserve(league):
    from tests.support.season_league import LIAM

    await _into_reserve(league, LIAM, 33)


@pytest.mark.parametrize("in_the_save", [False, True], ids=["as-it-starts", "in-the-save"])
@pytest.mark.parametrize(
    "meanwhile, named",
    [
        pytest.param(_season_in("ONGOING"), None, id="the-placements-confirmed"),
        pytest.param(_liam_into_reserve, "<@101>", id="a-driver-placed-in-reserve"),
    ],
)
async def test_clearing_the_reserve_role_is_judged_again(tmp_path, meanwhile, named, in_the_save):
    """The season is in Placements, the Reserve team mapped to 815 and nobody seated in it. Admin
    submits its `/team modify` form with the role field emptied and is acknowledged. Before the
    queue runs the change, or once its check has passed and before its save, the season's
    placements are confirmed, or Liam is placed in Pro's Reserve team. The change is refused, the
    second naming Liam, its acknowledgement updated to the refusal, which the log channel takes:
    the Reserve team keeps 815 and the queue is not stopped."""
    from tests.support.change_queue import run_queue, stopped_job

    league = await _reserve_seated_league(tmp_path)
    await _in_placements(league)
    asked = await _ask_reserve_role(league, None)
    if in_the_save:
        _check_then(league, "core.team_reserve_role", meanwhile)
    else:
        await meanwhile(league)
    await run_queue(league.bot)

    reply = await _assert_clearing_refused(league, asked)
    assert named is None or named in reply
    assert await stopped_job(league.db_path) is None


async def test_a_role_refused_after_a_team_reserve_role_is_reported_and_the_queue_goes_on(
    tmp_path,
):
    """Decision 5: a role Discord refuses after a team's change is reported, and the queue goes
    on. The season is ongoing, and the Reserve team is mapped to 815. Liam and Marco sit in Pro's
    Reserve team, each holding 815; Conor stays at Golf. Admin submits the Reserve team's
    `/team modify` form with 816, then submits the "Modify a team" form of Golf with Foxtrot's role, 814, before the queue
    runs; Discord refuses to give Liam any role (403 Missing Permissions). The queue runs both.
    The Reserve team's change stands, saved before the roles were asked of Discord: it is mapped
    to 816; Liam has 815 taken and nothing given; Marco has 815 taken and 816 given. Its reply
    states the role as it was and as it became, "Reserve (<@&815>) → Reserves (<@&816>)", as its
    success line does, counting the one driver moved in full, then "⚠️ Done, but on Discord:" and a bullet,
    "the role <@&816> could not be given to <@101>: Discord refused or failed a request from the
    bot"; its success line carries a "not done:" line in the same words, its mentions in code.
    The lane is not stopped, and Golf's change, asked after, is made in full: Golf is
    mapped to 814, Conor has 812 taken and 814 given, and its reply reports no problem, naming the
    role as it was and as it became, "Role: Golf (<@&812>) → Foxtrot (<@&814>)"."""
    import discord

    from tests.support.change_queue import http_error, run_queue, stopped_job
    from tests.support.season_league import CONOR, LIAM, MARCO
    from tests.support.settings_league import last_said, log_lines

    league = await _reserve_seated_league(tmp_path, LIAM, MARCO)
    league.grant_fails[LIAM] = http_error(discord.Forbidden, status=403,
                                           text="Missing Permissions")
    reserve = await _ask_reserve_role(league)
    golf = await _ask_modify(league, "Golf", role_id=FOXTROT_ROLE)
    await run_queue(league.bot)

    problem = (
        f"the role <@&{RESERVES_ROLE}> could not be given to <@{LIAM}>: Discord refused or "
        "failed a request from the bot"
    )
    assert await _mappings(league) == {
        "Echo": 811, "Golf": FOXTROT_ROLE, "Reserve": RESERVES_ROLE,
    }
    assert league.revoked == {LIAM: [RESERVE_ROLE], MARCO: [RESERVE_ROLE], CONOR: [812]}
    assert league.granted == {MARCO: [RESERVES_ROLE], CONOR: [FOXTROT_ROLE]}
    assert last_said(reserve) == f"{_reserve_set(moved=1)}\n⚠️ Done, but on Discord:\n- {problem}"
    assert [
        line for line in _team_lines(await log_lines(league), "/team modify")
        if "team: Golf" not in line
    ] == [
        f"{_reserve_line()}\n  not done: {_as_logged(problem)}",
    ]
    assert await stopped_job(league.db_path) is None
    assert last_said(golf) == _modified(
        "Golf GP", f"Role: {_GOLF_TO_FOXTROT}", "1 seated driver(s) moved to the new role.",
    )


async def _golf_s_role_deleted(league):
    """Golf's role, 812, deleted from the server, Golf still mapped to it."""
    league.roles_gone.add(812)


async def _golf_unmapped(league):
    """Golf mapped to no role."""
    await league.write("DELETE FROM team_role_configs WHERE team_name = 'Golf'")


async def _reserve_s_role_deleted(league):
    """The Reserve team mapped to 815 (`_reserve_holds`), and 815 then deleted from the server."""
    await _reserve_holds(league)
    league.roles_gone.add(RESERVE_ROLE)


async def _reserves_on_the_server(league):
    """816, "Reserves", on the server and grantable, the Reserve team mapped to no role."""
    _grantable(league, RESERVES_ROLE, "Reserves")


#: Delta's role, as the reply and line name the role a change sets.
_DELTA_NAMED = _named("Delta", DELTA_ROLE)


async def _reserve_unmapped(league):
    """The Reserve team mapped to no role."""
    await league.write("DELETE FROM team_role_configs WHERE team_name = 'Reserve'")


@pytest.mark.parametrize(
    "setup, meanwhile, team, role_id, role",
    [
        pytest.param(
            _golf_s_role_deleted, None, "Golf", DELTA_ROLE,
            _was_to(_named(None, 812), _DELTA_NAMED), id="modify-its-role-deleted",
        ),
        pytest.param(
            _golf_unmapped, None, "Golf", DELTA_ROLE, _was_to("no role", _DELTA_NAMED),
            id="modify-no-role-held",
        ),
        pytest.param(
            _reserve_s_role_deleted, None, "Reserve", RESERVES_ROLE,
            _was_to(_named(None, RESERVE_ROLE), _RESERVES_NAMED),
            id="reserve-role-its-role-deleted",
        ),
        pytest.param(
            _reserves_on_the_server, None, "Reserve", RESERVES_ROLE,
            _was_to("no role", _RESERVES_NAMED), id="reserve-role-no-role-held-set",
        ),
        pytest.param(
            _reserve_holds, _reserve_unmapped, "Reserve", None, "cleared",
            id="reserve-role-no-role-held-cleared",
        ),
    ],
)
async def test_a_team_role_change_names_a_former_role_it_cannot_name_as_best_it_can(
    tmp_path, setup, meanwhile, team, role_id, role,
):
    """The core specification's record of what changed, as the owner decided for #748: a role a
    team's change replaced is named by its name and its mention where it can be, by its mention
    alone where it is gone from the server, and as "no role" where the team held none; and where
    the change replaced nothing, what it set is written alone. Season 3 is in Configuration.
    Admin submits the "Modify a team" form of Golf with Delta's role, 813, Golf's role, 812,
    having been deleted from the server, or Golf mapped to no role; or submits the Reserve
    team's form with 816, "Reserves", the Reserve team's role, 815, having been deleted from the
    server, or the Reserve team mapped to no role; or submits it with the role field emptied, the
    Reserve team holding 815, and another change then leaves it holding none before the queue
    runs this one. The queue runs the change, and the team is mapped to the role asked, or to
    none. The success line, under `/team modify`, and the reply state Golf's role as "<@&812>
    → Delta (<@&813>)" or "no role → Delta (<@&813>)"; the Reserve team's as "<@&815> →
    Reserves (<@&816>)" or "no role → Reserves (<@&816>)", or, clearing a role the team no longer
    held, "cleared" alone: "role: cleared" on the line and "✅ Reserve team role: cleared." as the
    reply."""
    from tests.support.change_queue import run_queue
    from tests.support.settings_league import last_said, log_lines

    league = await _team_league(tmp_path)
    await setup(league)
    if team == "Golf":
        asked = await _ask_modify(league, role_id=role_id)
        line, reply = _modify_line("Golf GP", "Golf", role), _modified(
            "Golf GP", f"Role: {role}",
        )
    else:
        asked = await _ask_reserve_role(league, role_id)
        line, reply = _reserve_line(role), _reserve_set(role)
    if meanwhile is not None:
        await meanwhile(league)
    await run_queue(league.bot)

    assert (await _mappings(league)).get(team) == role_id
    assert _team_lines(await log_lines(league), "/team modify") == [line]
    assert last_said(asked) == reply
