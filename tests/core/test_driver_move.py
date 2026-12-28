"""`/driver move` — a committed driver moved in one step (issue #220).

Full-time to Reserve, team to team, or between divisions: the old seat freed and the new one
taken together, the roles of the seat left revoked and those of the seat taken granted, and the
lineup of each division touched posted once. It replaces unassigning and assigning again, which
left the driver roleless in between, posted the lineup twice and let the seat be taken.

The rules of the move are pinned on `move_on`, the save every caller makes it through (the queue's
`/driver move` and an attendance sanction alike), which names the roles to take and give and the
lineups owed for a step and a job of their own; the roles' step and the lineups are pinned through
the queue, below.
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.core.services.drivers.placement_service import PlacementService


SERVER_ID = 22090
SEASON_ID = 1
PRO, AM = 11, 12
PROFILE_ID = 5
_NOW = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)
ROLES = {"Alpha": 501, "Bravo": 502, "Reserve": 509}


@pytest.fixture
async def db_path(tmp_path):
    path = str(tmp_path / "move.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, 1, 2, 3)",
            (SERVER_ID,),
        )
        await db.execute(
            "INSERT INTO seasons (id, start_date, status, season_number, stage) "
            "VALUES (?, '2026-09-17', 'ACTIVE', 1, 'ONGOING')",
            (SEASON_ID,),
        )
        instance_id = 100
        for division_id, name, role in ((PRO, "Pro", 1001), (AM, "Am", 1002)):
            await db.execute(
                "INSERT INTO divisions (id, season_id, name, mention_role_id, tier, status) "
                "VALUES (?, ?, ?, ?, ?, 'ACTIVE')",
                (division_id, SEASON_ID, name, role, division_id - 10),
            )
            for team, reserve in (("Alpha", 0), ("Bravo", 0), ("Reserve", 1)):
                instance_id += 1
                await db.execute(
                    "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, is_reserve) "
                    "VALUES (?, ?, ?, ?, 2, ?)",
                    (instance_id, division_id, team, team, reserve),
                )
                for seat in (1, 2):
                    await db.execute(
                        "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, ?)",
                        (instance_id, seat),
                    )
        for team, role in ROLES.items():
            await db.execute(
                "INSERT INTO team_role_configs (team_name, role_id, updated_at) VALUES (?, ?, '2031-03-04T05:06:07+00:00')",
                (team, role),
            )
        await db.execute(
            "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
            "VALUES (?, '4242', 'ASSIGNED')",
            (PROFILE_ID,),
        )
        await db.commit()
    return path


async def _seat(db_path, division_id, team, profile_id=PROFILE_ID, *, committed=1):
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT ts.id FROM team_seats ts JOIN team_instances ti ON ti.id = ts.team_instance_id "
            "WHERE ti.division_id = ? AND ti.name = ? AND ts.driver_profile_id IS NULL "
            "ORDER BY ts.seat_number LIMIT 1",
            (division_id, team),
        )
        seat_id = (await cursor.fetchone())["id"]
        await db.execute(
            "UPDATE team_seats SET driver_profile_id = ? WHERE id = ?", (profile_id, seat_id)
        )
        await db.execute(
            "INSERT INTO driver_season_assignments "
            "(driver_profile_id, season_id, division_id, team_seat_id, committed) "
            "VALUES (?, ?, ?, ?, ?)",
            (profile_id, SEASON_ID, division_id, seat_id, committed),
        )
        await db.commit()


async def _where(db_path, profile_id=PROFILE_ID):
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT dsa.division_id, ti.name FROM driver_season_assignments dsa "
            "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
            "JOIN team_instances ti ON ti.id = ts.team_instance_id "
            "WHERE dsa.driver_profile_id = ? ORDER BY dsa.division_id",
            (profile_id,),
        )
        return [(r["division_id"], r["name"]) for r in await cursor.fetchall()]



def _roles(db_path: str):
    """The team-role service on *db_path*, as the builder hands it to placement."""
    from leaguebot.core.services.drivers.team_role_service import TeamRoleService

    return TeamRoleService(db_path)


def _service(db_path) -> PlacementService:
    """The placement service on *db_path*, handed the team-role service the builder hands it."""
    return PlacementService(db_path, roles=_roles(db_path))


async def _move(service, to_division, team, from_division=PRO, *, profile_id=PROFILE_ID):
    """The move as a change's save makes it (`move_on` on a connection, then committed): the
    summary naming the roles to take and give and the lineups owed, no role asked of Discord."""
    async with get_connection(service._db_path) as db:
        summary = await service.move_on(
            db, driver_profile_id=profile_id, season_id=SEASON_ID,
            from_division_id=from_division, to_division_id=to_division, team_name=team,
            acting_user_id=1, acting_user_name="Manager", now=_NOW,
        )
        await db.commit()
    return summary


async def test_a_full_time_driver_is_moved_to_reserve_in_one_step(db_path):
    await _seat(db_path, PRO, "Alpha")
    service = _service(db_path)

    result = await _move(service, PRO, "Reserve")

    assert await _where(db_path) == [(PRO, "Reserve")]
    assert result["from_team"] == "Alpha" and result["to_team"] == "Reserve"
    assert result["revoke"] == [ROLES["Alpha"]]
    assert result["grant"] == [1001, ROLES["Reserve"]]
    assert result["lineups"] == [PRO]


async def test_a_move_to_a_reserve_team_with_no_role_is_refused(db_path):
    """The driver is seated at Alpha in Pro, and the Reserve team has no role, so the league runs
    without reserves. Moving them to Pro's Reserve team is refused, naming the command that sets
    the role, and they keep their seat at Alpha."""
    from leaguebot.framework.models.refusal import Refused
    await _seat(db_path, PRO, "Alpha")
    async with get_connection(db_path) as db:
        await db.execute("DELETE FROM team_role_configs WHERE team_name = 'Reserve'")
        await db.commit()

    with pytest.raises(Refused, match="/team modify team:Reserve"):
        await _move(_service(db_path), PRO, "Reserve")

    assert await _where(db_path) == [(PRO, "Alpha")]


async def test_a_driver_is_promoted_to_another_division(db_path):
    await _seat(db_path, AM, "Bravo")
    service = _service(db_path)

    result = await _move(service, PRO, "Bravo", from_division=AM)

    assert await _where(db_path) == [(PRO, "Bravo")]
    # The division role swaps; the team role is kept, the driver sitting in Bravo still.
    assert result["revoke"] == [1002]
    assert result["grant"] == [1001, ROLES["Bravo"]]
    assert result["lineups"] == [AM, PRO]


async def test_the_seat_left_is_freed(db_path):
    await _seat(db_path, PRO, "Alpha")

    await _move(_service(db_path), PRO, "Bravo")

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) AS n FROM team_seats ts JOIN team_instances ti "
            "ON ti.id = ts.team_instance_id WHERE ti.name = 'Alpha' AND ts.driver_profile_id IS NOT NULL"
        )
        assert (await cursor.fetchone())["n"] == 0


async def test_an_uncommitted_placement_is_refused(db_path):
    from leaguebot.framework.models.refusal import Refused
    await _seat(db_path, PRO, "Alpha", committed=0)

    with pytest.raises(Refused, match="not yet confirmed"):
        await _move(_service(db_path), PRO, "Reserve")

    assert await _where(db_path) == [(PRO, "Alpha")]


async def test_a_move_into_a_division_already_held_is_refused(db_path):
    from leaguebot.framework.models.refusal import Refused
    await _seat(db_path, PRO, "Alpha")
    await _seat(db_path, AM, "Alpha")

    with pytest.raises(Refused, match="already holds a seat"):
        await _move(_service(db_path), AM, "Bravo")


async def test_a_move_into_the_team_already_sat_in_is_refused(db_path):
    from leaguebot.framework.models.refusal import Refused
    await _seat(db_path, PRO, "Alpha")

    with pytest.raises(Refused, match="already sits in"):
        await _move(_service(db_path), PRO, "Alpha")


async def test_a_move_into_a_full_team_is_refused_and_changes_nothing(db_path):
    from leaguebot.framework.models.refusal import Refused
    await _seat(db_path, PRO, "Alpha")
    async with get_connection(db_path) as db:
        for profile_id in (6, 7):
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
                "VALUES (?, ?, 'ASSIGNED')",
                (profile_id, str(profile_id)),
            )
        await db.commit()
    await _seat(db_path, PRO, "Bravo", 6)
    await _seat(db_path, PRO, "Bravo", 7)

    with pytest.raises(Refused, match="no available seats"):
        await _move(_service(db_path), PRO, "Bravo")

    assert await _where(db_path) == [(PRO, "Alpha")]


@pytest.mark.parametrize("stage_name", ["PLACEMENTS", "PENDING_COMPLETION"])
async def test_the_command_is_refused_outside_the_ongoing_stages(stage_name):
    from leaguebot.core.cogs.driver_cog import DriverCog
    from leaguebot.core.models.season import SeasonStage
    from tests.support.undecorate import undecorate

    cog = DriverCog.__new__(DriverCog)
    cog.bot = MagicMock()
    # Any account names the driver (issue #243); these tests name the current one.
    cog.bot.driver_service.current_account = AsyncMock(side_effect=lambda a: str(a))
    cog.bot.season_service.get_confirmed_season = AsyncMock(
        return_value=SimpleNamespace(id=1, stage=SeasonStage(stage_name))
    )
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()

    await undecorate(DriverCog.move)(cog, interaction, MagicMock(), "Pro", "Reserve")

    assert "only while the season is ongoing" in interaction.followup.send.await_args.args[0]
    assert cog.bot.change_queue.method_calls == []


async def test_a_move_for_a_profile_that_does_not_exist_is_refused(db_path):
    from leaguebot.framework.models.refusal import Refused

    with pytest.raises(Refused, match="Driver profile not found"):
        await _move(_service(db_path), PRO, "Reserve", profile_id=999)


async def test_a_move_from_a_division_the_driver_does_not_sit_in_is_refused(db_path):
    from leaguebot.framework.models.refusal import Refused
    await _seat(db_path, AM, "Alpha")

    with pytest.raises(Refused, match="holds no seat in the division they are moved from"):
        await _move(_service(db_path), PRO, "Reserve", from_division=PRO)


# ---------------------------------------------------------------------------
# /driver move, on the change queue (#283)
# ---------------------------------------------------------------------------
#
# The command asks the change queue for a change of its own on the league's lane, the driver and
# both divisions named at the ask by their ids. The queue's acknowledgement is its reply. One save,
# stamped with the queue's clock, moves the driver (`move_on`) and writes the `DRIVER_MOVE` audit
# entry and the log channel's line; then a step moves the member's roles, which ends on a fault
# rather than stopping the lane [ARC-CHG-026], a role Discord refuses being reported in the
# reply and the line; then the lineup of each division touched is posted. These run on
# `ongoing_league`'s season: Pro (role 801, lineup channel 600) holds Liam (101) and Marco
# (102) at Echo (role 811), Am (role 802, lineup channel 700) holds Conor (103) at Golf (role
# 812, one seat of three taken), every placement confirmed; Liam and Marco hold Pro's role and
# Echo's on the server.

#: The command as the log channel names it in a refusal.
_MOVE = "`/driver move`"


async def _ongoing(tmp_path):
    """`ongoing_league`'s season, Liam and Marco holding Pro's role and Echo's on the server,
    and Golf's second and third seats free."""
    from tests.support.season_league import (
        ECHO_ROLE, LIAM, MARCO, GOLF, PRO_ROLE, ongoing_league,
    )

    league = await ongoing_league(tmp_path)
    for user_id in (LIAM, MARCO):
        league.roles_held[user_id] = {PRO_ROLE, ECHO_ROLE}
    for seat in (2, 3):
        await league.write(
            "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, ?)", GOLF, seat
        )
    return league


async def _ask_move(league, user_id, from_division="Pro", team="Golf", to_division="Am"):
    """`/driver move` of the driver *user_id* from *from_division* into *team* of *to_division*,
    as the league admin Admin (77) runs it: the interaction. The queue is not run."""
    from leaguebot.core.cogs.driver_cog import DriverCog
    from tests.support.change_queue import tier_member
    from tests.support.season_league import ADMIN_ID
    from tests.support.settings_league import interaction
    from tests.support.undecorate import undecorate

    asked = interaction(
        league.bot, "driver move",
        user=tier_member("admin", member_id=ADMIN_ID, display_name="Admin"),
    )
    asked.guild = league.guild
    await undecorate(DriverCog.move)(
        DriverCog(league.bot), asked, league._member(user_id), from_division, team, to_division
    )
    return asked


async def _seated(league):
    """Where each driver sits: (division, team, whether confirmed) by Discord id."""
    rows = await league.rows(
        "SELECT dp.discord_user_id AS user_id, d.name AS division, ti.name AS team, "
        "dsa.committed FROM driver_season_assignments dsa "
        "JOIN driver_profiles dp ON dp.id = dsa.driver_profile_id "
        "JOIN divisions d ON d.id = dsa.division_id "
        "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
        "JOIN team_instances ti ON ti.id = ts.team_instance_id"
    )
    return {int(r["user_id"]): (r["division"], r["team"], bool(r["committed"])) for r in rows}


async def _liam_seats(league):
    """Where Liam sits: (division, team, whether confirmed), in division order."""
    rows = await league.rows(
        "SELECT d.name AS division, ti.name AS team, dsa.committed "
        "FROM driver_season_assignments dsa "
        "JOIN divisions d ON d.id = dsa.division_id "
        "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
        "JOIN team_instances ti ON ti.id = ts.team_instance_id "
        "WHERE dsa.driver_profile_id = 41 ORDER BY d.tier"
    )
    return [(r["division"], r["team"], bool(r["committed"])) for r in rows]


#: Where every driver sits before anything is moved.
_STANDING = {101: ("Pro", "Echo", True), 102: ("Pro", "Echo", True),
             103: ("Am", "Golf", True)}

_ADMIN = "`Admin` (`<@77>`)"


def _moving(name: str, team: str = "Golf GP", division: str = "Am") -> str:
    """How the queue words `/driver move` of *name* into *team* of *division*."""
    return f"Moving **`{name}`** to **{team}** in **{division}**"


def _moved(name: str) -> str:
    """`/driver move`'s reply once saved, word for word, as today."""
    return (
        f"✅ Moved **`{name}`** from **Echo Racing** in **Pro** to **Golf GP** in "
        "**Am**."
    )


def _move_line(name: str, user_id: int) -> str:
    """`/driver move`'s line in the log channel, word for word: today's, the member asking named
    as every change on the queue names them."""
    return (
        f"{_ADMIN} | /driver move | Success\n"
        f"  user: `{name}` (`<@{user_id}>`)\n"
        "  from: Echo Racing, Pro\n"
        "  to: Golf GP, Am"
    )


def _as_logged(text: str) -> str:
    """*text* as the log channel writes it: every mention in code, so it names nobody."""
    import re

    return re.sub(r"(<@&?\d+>)", r"`\1`", text)


def _refusal(reply: str) -> str:
    from leaguebot.framework.utils.log_lines import reply_reason

    return f"⛔ {_MOVE} refused for {_ADMIN} — {reply_reason(reply)}"


def _move_lines(lines):
    return [line for line in lines if "/driver move" in line]


async def test_a_driver_move_and_its_audit_entry_and_line_are_one_save_then_roles_and_lineups(
    tmp_path,
):
    """The core specification's placements and its record of what changed. The season is
    ongoing; Liam sits at Echo in Pro, holding Pro's role and Echo's. The league admin
    Admin (77) runs `/driver move` of Liam from Pro into Golf in Am. They are answered at once
    with the queue's acknowledgement, "Moving **`Liam`** to **Golf GP** in **Am**", naming
    its first job, and nothing is moved, no role touched and no lineup posted until the queue runs
    the change, of kind `core.driver_move`. Once it has, Liam sits at Golf in Am, still
    confirmed, and every other driver where they sat; one audit entry, `DRIVER_MOVE`, by Admin, on
    Am, stamped with the queue's clock, records Pro and Echo before and Am and Golf after;
    the log channel holds today's success line once; Liam has Pro's role and Echo's taken and
    Am's and Golf's given; the lineups of Pro and of Am are each posted once in their lineup
    channel; and the acknowledgement is updated to today's reply, word for word."""
    from tests.support.change_queue import change_rows, run_queue, step_rows
    from tests.support.season_league import (
        AM, AM_ROLE, DIVISIONS, ECHO_ROLE, LIAM, GOLF_ROLE, PRO, PRO_ROLE,
    )
    from tests.support.settings_league import audit_rows, last_said, log_lines, said
    from tests.support.setup_rounds import acknowledged

    league = await _ongoing(tmp_path)
    asked = await _ask_move(league, LIAM)

    first_job = (await step_rows(league.db_path))[0]["id"]
    assert said(asked)[0] == f"{acknowledged(_moving('Liam'))} It begins with job #{first_job}."
    assert [row["kind"] for row in await change_rows(league.db_path)] == ["core.driver_move"]
    assert await _seated(league) == _STANDING
    assert league.revoked == {} and league.granted == {}
    assert league.texts(DIVISIONS[PRO][3].lineup) == []
    assert league.texts(DIVISIONS[AM][3].lineup) == []
    await run_queue(league.bot)

    assert await _seated(league) == {**_STANDING, LIAM: ("Am", "Golf", True)}
    [entry] = [
        row for row in await audit_rows(league.db_path) if row["change_type"] == "DRIVER_MOVE"
    ]
    assert (entry["change_type"], entry["actor_id"], entry["division_id"]) == (
        "DRIVER_MOVE", 77, AM
    )
    assert entry["old_value"] == {"division": "Pro", "team": "Echo"}
    assert entry["new_value"] == {"division": "Am", "team": "Golf"}
    assert entry["timestamp"] == league.clock.now.isoformat()
    assert _move_lines(await log_lines(league)) == [_move_line("Liam", LIAM)]
    assert sorted(league.revoked[LIAM]) == [PRO_ROLE, ECHO_ROLE]
    assert sorted(league.granted[LIAM]) == [AM_ROLE, GOLF_ROLE]
    assert len(league.texts(DIVISIONS[PRO][3].lineup)) == 1
    assert len(league.texts(DIVISIONS[AM][3].lineup)) == 1
    assert last_said(asked) == _moved("Liam")


async def test_a_refused_role_move_is_reported_and_the_queue_goes_on(tmp_path):
    """[ARC-CHG-026]: a member's roles moved after their driver's change end on a fault rather
    than stopping the lane. The season is ongoing; Liam and Marco sit at Echo in Pro. The league
    admin runs `/driver move` of Liam into Golf in Am, then of Marco likewise, before the queue
    runs; Discord refuses to give Liam any role (403 Missing Permissions). The queue runs both.
    Liam's move stands, saved before his roles were asked of Discord: he sits at Golf in Am, his
    Pro and Echo roles are taken, and nothing is given him. His reply is today's, then "⚠️ Done,
    but on Discord:" and a bullet naming the roles refused, Am's and Golf's, then the kind of
    fault in plain words, never Discord's own: "the roles <@&802> and <@&812> could not be given
    to <@101>: Discord refused or failed a request from the bot"; his success line carries a "not
    done:" line in the same words, its mentions written in code as the log channel writes every
    mention. The lane is not stopped, and Marco's move, asked after, is made in full: he sits at
    Golf in Am, given Am's and Golf's roles, his reply today's alone."""
    import discord

    from tests.support.change_queue import http_error, run_queue, stopped_job
    from tests.support.season_league import (
        AM_ROLE, ECHO_ROLE, LIAM, MARCO, GOLF_ROLE, PRO_ROLE,
    )
    from tests.support.settings_league import last_said, log_lines

    league = await _ongoing(tmp_path)
    refused = http_error(discord.Forbidden, status=403, text="Missing Permissions")
    league.grant_fails[LIAM] = refused
    liam = await _ask_move(league, LIAM)
    max_ = await _ask_move(league, MARCO)
    await run_queue(league.bot)

    problem = (
        f"the roles <@&{AM_ROLE}> and <@&{GOLF_ROLE}> could not be given to <@{LIAM}>: "
        "Discord refused or failed a request from the bot"
    )
    assert await _seated(league) == {
        **_STANDING, LIAM: ("Am", "Golf", True), MARCO: ("Am", "Golf", True),
    }
    assert sorted(league.revoked[LIAM]) == [PRO_ROLE, ECHO_ROLE]
    assert LIAM not in league.granted
    assert last_said(liam) == f"{_moved('Liam')}\n⚠️ Done, but on Discord:\n- {problem}"
    assert _move_lines(await log_lines(league)) == [
        f"{_move_line('Liam', LIAM)}\n  not done: {_as_logged(problem)}", _move_line("Marco", MARCO),
    ]
    assert await stopped_job(league.db_path) is None
    assert sorted(league.granted[MARCO]) == [AM_ROLE, GOLF_ROLE]
    assert last_said(max_) == _moved("Marco")


async def test_a_failed_driver_move_moves_nothing(tmp_path):
    """The season is ongoing; Liam sits at Echo in Pro. The league admin runs `/driver move`
    of Liam into Golf in Am, and as the queue runs it the database fails writing the audit
    entry. Nothing of the move is saved, the move, its audit entry and its line being one save:
    every driver sits where they sat, no audit entry is written, the log channel holds no success
    line, no role is touched on Discord and no lineup posted. The league's lane stops at the job.
    Once a league admin discards the stopped job, the reply says "Nothing was moved: **`Liam`**
    stays where they were. Run `/driver move` again."; and the lane is clear."""
    from tests.support.change_queue import discard_job, run_queue, stopped_job
    from tests.support.season_league import AM, DIVISIONS, LIAM, PRO
    from tests.support.settings_league import audit_rows, fault_in, last_said, log_lines

    league = await _ongoing(tmp_path)
    asked = await _ask_move(league, LIAM)
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)

    assert await _seated(league) == _STANDING
    assert await audit_rows(league.db_path) == []
    assert not any("| Success" in line for line in await log_lines(league))
    assert league.revoked == {} and league.granted == {}
    assert league.texts(DIVISIONS[PRO][3].lineup) == []
    assert league.texts(DIVISIONS[AM][3].lineup) == []
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert last_said(asked) == (
        "Nothing was moved: **`Liam`** stays where they were. Run `/driver move` again."
    )
    assert await stopped_job(league.db_path) is None


async def test_a_lineup_discord_refuses_stops_the_move_and_once_discarded_is_named(tmp_path):
    """The core specification's "How a change is carried out": a post Discord refuses stops the
    queue, and one a league admin discards is left unposted. The season is ongoing; Liam sits at
    Echo in Pro, holding Pro's role and Echo's. Discord refuses every post in Am's lineup
    channel (403 Missing Access). The league admin runs `/driver move` of Liam into Golf in
    Am, and the queue runs it. The move is saved and his roles moved: he sits at Golf in Am,
    Pro's and Echo's roles taken and Am's and Golf's given; but the league's lane stops at
    Am's lineup, nothing posted there. A league admin discards the stopped job. Liam's move
    stands; the reply is today's, then "⚠️ Done, but on Discord:" and a bullet, "**Am** — its
    lineup could not be posted. No command posts it again; it is posted with the next change to
    its drivers."; the log channel's success line carries a "not done:" line in the same words;
    Pro's lineup is posted once and Am's not at all; and the lane is clear."""
    import discord

    from tests.support.change_queue import discard_job, http_error, run_queue, stopped_job
    from tests.support.season_league import (
        AM, AM_ROLE, DIVISIONS, ECHO_ROLE, LIAM, GOLF_ROLE, PRO, PRO_ROLE,
    )
    from tests.support.settings_league import last_said, log_lines

    league = await _ongoing(tmp_path)
    league.channel(DIVISIONS[AM][3].lineup).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Access"
    )
    asked = await _ask_move(league, LIAM)
    await run_queue(league.bot)

    assert await _seated(league) == {**_STANDING, LIAM: ("Am", "Golf", True)}
    assert sorted(league.revoked[LIAM]) == [PRO_ROLE, ECHO_ROLE]
    assert sorted(league.granted[LIAM]) == [AM_ROLE, GOLF_ROLE]
    assert league.texts(DIVISIONS[AM][3].lineup) == []
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    unposted = (
        "**Am** — its lineup could not be posted. No command posts it again; it is posted with "
        "the next change to its drivers."
    )
    assert await _seated(league) == {**_STANDING, LIAM: ("Am", "Golf", True)}
    assert last_said(asked) == f"{_moved('Liam')}\n⚠️ Done, but on Discord:\n- {unposted}"
    assert [line for line in await log_lines(league) if "| /driver move | Success" in line] == [
        f"{_move_line('Liam', LIAM)}\n  not done: {unposted}"
    ]
    assert len(league.texts(DIVISIONS[PRO][3].lineup)) == 1
    assert league.texts(DIVISIONS[AM][3].lineup) == []
    assert await stopped_job(league.db_path) is None


async def _end_the_races(league):
    await league.write("UPDATE seasons SET stage = 'PENDING_COMPLETION'")


async def _unconfirm_liam(league):
    await league.write(
        "UPDATE driver_season_assignments SET committed = 0 WHERE driver_profile_id = 41"
    )


async def _seat_liam_in_am(league):
    """Liam takes Golf's third seat in Am as well, as a release-and-move would leave him."""
    await league.write(
        "UPDATE team_seats SET driver_profile_id = 41 WHERE team_instance_id = 32 "
        "AND seat_number = 3"
    )
    await league.write(
        "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
        "team_seat_id, committed) SELECT 41, 7, 22, id, 1 FROM team_seats "
        "WHERE team_instance_id = 32 AND seat_number = 3"
    )


async def _fill_golf(league):
    """Two more drivers, 105 and 106, take Golf's free seats in Am, its second and third, each
    confirmed, as other moves or assignments run first would leave it."""
    for user_id, seat in ((105, 2), (106, 3)):
        profile = user_id - 60
        await league.write(
            "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
            "VALUES (?, ?, 'ASSIGNED')", profile, str(user_id),
        )
        await league.write(
            "UPDATE team_seats SET driver_profile_id = ? WHERE team_instance_id = 32 "
            "AND seat_number = ?", profile, seat,
        )
        await league.write(
            "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
            "team_seat_id, committed) SELECT ?, 7, 22, id, 1 FROM team_seats "
            "WHERE team_instance_id = 32 AND seat_number = ?", profile, seat,
        )


@pytest.mark.parametrize(
    "meanwhile, reply, liam_after",
    [
        pytest.param(
            _end_the_races, "⛔ `/driver move` is available only while the season is ongoing.",
            [("Pro", "Echo", True)], id="the-races-ended",
        ),
        pytest.param(
            _unconfirm_liam,
            "⛔ That placement is not yet confirmed. Change it with `/driver unassign` and "
            "`/driver assign`.",
            [("Pro", "Echo", False)], id="the-placement-unconfirmed",
        ),
        pytest.param(
            _seat_liam_in_am,
            "⛔ Driver already holds a seat in the division they would move into.",
            [("Pro", "Echo", True), ("Am", "Golf", True)],
            id="a-seat-taken-in-the-division-moved-into",
        ),
        pytest.param(
            _fill_golf, "⛔ **Golf GP** in this division has no available seats.",
            [("Pro", "Echo", True)], id="the-team-moved-into-filled",
        ),
    ],
)
async def test_a_driver_move_is_judged_again_as_it_starts(tmp_path, meanwhile, reply, liam_after):
    """The season is ongoing; Liam sits at Echo in Pro. The league admin runs `/driver move` of
    Liam into Golf in Am and is acknowledged; before the queue runs it, the season's races end
    (Pending completion), Liam's placement in Pro is made unconfirmed, Liam takes a seat in Am as
    well, or two other drivers take Golf's two free seats in Am. The queue runs. The move is
    refused as it starts, in the words it would meet at the ask, its acknowledgement updated to
    them. Liam's seats, in division order, stand as the meanwhile left them, no audit entry is
    written, the log channel holds the refusal alone, no role is touched, no lineup posted, and the
    queue is not stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.season_league import AM, DIVISIONS, LIAM, PRO
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await _ongoing(tmp_path)
    refused = await _ask_move(league, LIAM)
    await meanwhile(league)
    await run_queue(league.bot)

    assert last_said(refused) == reply
    assert await _liam_seats(league) == liam_after
    assert await audit_rows(league.db_path) == []
    assert await log_lines(league) == [_refusal(reply)]
    assert league.revoked == {} and league.granted == {}
    assert league.texts(DIVISIONS[PRO][3].lineup) == []
    assert league.texts(DIVISIONS[AM][3].lineup) == []
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize(
    "setup, mover, team, to_division, reply",
    [
        pytest.param(
            _unconfirm_liam, 101, "Golf", "Am",
            "⛔ That placement is not yet confirmed. Change it with `/driver unassign` and "
            "`/driver assign`.",
            id="an-unconfirmed-placement",
        ),
        pytest.param(
            _seat_liam_in_am, 101, "Golf", "Am",
            "⛔ Driver already holds a seat in the division they would move into.",
            id="a-seat-held-in-the-division-moved-into",
        ),
        pytest.param(
            None, 101, "Echo", None, "⛔ Driver already sits in **Echo Racing** in this division.",
            id="the-team-already-sat-in",
        ),
        pytest.param(
            None, 103, "Echo", "Pro", "⛔ **Echo Racing** in this division has no available seats.",
            id="a-full-team",
        ),
    ],
)
async def test_a_driver_move_is_refused_at_the_ask(
    tmp_path, setup, mover, team, to_division, reply
):
    """The core specification's placements. The season is ongoing; Liam and Marco sit at Echo
    in Pro, its two seats, and Conor at Golf in Am. The league admin runs `/driver move` that
    cannot be done: of Liam from Pro into Golf in Am, his Pro placement unconfirmed, or while
    he holds a seat in Am as well; of Liam from Pro into Echo, where he sits; or of Conor
    from Am into Echo in Pro, which is full. They are refused at once, in today's words, and
    the log channel takes the refusal as its one line. Nothing is asked of the queue, every
    driver sits where they sat, no audit entry is written and no role touched. Takes the place of
    `test_driver_cog_refusals.py`'s "move refused by the service" case, which mocked the
    service."""
    from tests.support.change_queue import change_rows
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await _ongoing(tmp_path)
    if setup is not None:
        await setup(league)
    before = await _seated(league)
    from_division = "Am" if mover == 103 else "Pro"
    asked = await _ask_move(league, mover, from_division, team, to_division)

    assert last_said(asked) == reply
    assert await log_lines(league) == [_refusal(reply)]
    assert await change_rows(league.db_path) == []
    assert await _seated(league) == before
    assert await audit_rows(league.db_path) == []
    assert league.revoked == {} and league.granted == {}


async def test_a_driver_move_asked_again_while_it_waits_is_refused_as_a_repeat(tmp_path):
    """The core specification's "How a change is carried out": a request repeating a change that
    has not started, with nothing else asked for since on its lane, is refused, saying so. The
    season is ongoing; Liam sits at Echo in Pro. The league admin runs `/driver move` of Liam
    into Golf in Am and is acknowledged; before the queue runs it, they run it again. The
    second is refused at once, in the queue's words, and the log channel takes that refusal as a
    line; only the one change is queued. The queue runs it: Liam sits at Golf in Am, with one
    audit entry, and the log channel holds the refusal and then the success line."""
    from tests.support.change_queue import change_rows, run_queue
    from tests.support.season_league import LIAM
    from tests.support.settings_league import audit_rows, log_lines, said
    from tests.support.setup_rounds import acknowledged, repeated

    league = await _ongoing(tmp_path)
    first, repeat = await _ask_move(league, LIAM), await _ask_move(league, LIAM)

    assert said(first)[0].startswith(acknowledged(_moving("Liam")))
    assert said(repeat) == [repeated(_moving("Liam"))]
    assert len(await change_rows(league.db_path)) == 1
    await run_queue(league.bot)

    assert (await _seated(league))[LIAM] == ("Am", "Golf", True)
    assert len([
        row for row in await audit_rows(league.db_path) if row["change_type"] == "DRIVER_MOVE"
    ]) == 1
    assert _move_lines(await log_lines(league)) == [
        _refusal(repeated(_moving("Liam"))), _move_line("Liam", LIAM),
    ]


@pytest.mark.xfail(strict=True, reason="#1110: a move of a driver who has left is not refused")
async def test_a_driver_who_left_the_server_before_the_move_runs_is_not_moved(tmp_path):
    """Nobody who has left the server is given a seat [COR-PLC-007, COR-QUE-014]. The season is
    ongoing; Liam sits at Echo in Pro. The league admin runs `/driver move` of Liam into Golf in Am
    and is acknowledged, and Liam leaves the server before the queue runs it. The move is refused
    as it starts: the reply becomes "⛔ **`Liam`** has left the server.", and the log channel holds
    that refusal alone. Every driver sits where they sat, no audit entry is written, no role is
    touched, no lineup is posted, and the lane is not stopped."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.season_league import AM, DIVISIONS, LIAM, PRO
    from tests.support.settings_league import audit_rows, last_said, log_lines

    league = await _ongoing(tmp_path)
    asked = await _ask_move(league, LIAM)
    league.absent.add(LIAM)
    await run_queue(league.bot)

    left = "⛔ **`Liam`** has left the server."
    assert last_said(asked) == left
    assert _move_lines(await log_lines(league)) == [_refusal(left)]
    assert await _seated(league) == _STANDING
    assert await audit_rows(league.db_path) == []
    assert league.revoked == {} and league.granted == {}
    assert league.texts(DIVISIONS[PRO][3].lineup) == []
    assert league.texts(DIVISIONS[AM][3].lineup) == []
    assert await stopped_job(league.db_path) is None


@pytest.mark.xfail(strict=True, reason="#1110: a move's reply does not say that the driver has left")
async def test_a_driver_who_leaves_after_the_move_is_judged_is_moved_and_said_to_have_left(
    tmp_path,
):
    """A driver who leaves once the move has been judged is moved all the same, and the reply says
    that they have left [COR-PLC-038]. The season is ongoing; Liam sits at Echo in Pro. The league
    admin runs `/driver move` of Liam into Golf in Am; the queue judges it while Liam is on the
    server, and its save fails on the database, stopping the lane. Liam leaves the server, and a
    league manager presses Retry on the stopped job. Liam sits at Golf in Am, still confirmed; no
    role is taken from him or given him, and nothing is reported of his roles; the lineups of Pro
    and of Am are each posted once; the log channel's success line is the usual one; and the reply
    is the usual one, then "They have left the server."."""
    from tests.support.change_queue import retry_job, run_queue, stopped_job
    from tests.support.season_league import AM, DIVISIONS, LIAM, PRO
    from tests.support.settings_league import fault_in, last_said, log_lines

    league = await _ongoing(tmp_path)
    asked = await _ask_move(league, LIAM)
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)
    league.absent.add(LIAM)
    await retry_job(league.bot)

    assert await _seated(league) == {**_STANDING, LIAM: ("Am", "Golf", True)}
    assert _move_line("Liam", LIAM) in _move_lines(await log_lines(league))
    assert LIAM not in league.revoked and LIAM not in league.granted
    assert len(league.texts(DIVISIONS[PRO][3].lineup)) == 1
    assert len(league.texts(DIVISIONS[AM][3].lineup)) == 1
    assert await stopped_job(league.db_path) is None
    assert last_said(asked) == f"{_moved('Liam')} They have left the server."
