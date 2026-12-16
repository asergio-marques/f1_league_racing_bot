"""The test-mode command surface for driver nationality.

`/test-mode roster list` prints each fake driver with its ID, its state, the driver's nationality
and the seats it holds (#600); `/test-mode roster add`, on the change queue, is in
test_test_mode_roster_add. These tests run the callbacks
against a migrated database with Discord stubbed — no gateway, no server, no running bot.

The guards are unwrapped as the other cog suites unwrap them: the tier guards have their
own cover, and a stubbed interaction is not a `discord.Member`.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import aiosqlite
import pytest


# Imported as a module: pytest tries to collect a bare `TestModeCog` name as a test class.
from leaguebot.core.cogs import test_mode_cog
from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.core.services.settings.config_service import ConfigService
from tests.support.delete_hooks import DRIVER_HOOKS, delete_hooks
from tests.support.driver_records_hooks import signed_up_read
from tests.support.undecorate import undecorate

SERVER_ID = 6161
DIVISION = "Division 1"


# ── Stubs ─────────────────────────────────────────────────────────────────


class _Response:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def is_done(self) -> bool:
        return bool(self.messages)

    async def defer(self, **kwargs):
        pass

    async def send_message(self, content, **kwargs):
        self.messages.append(content)


class _Followup:
    """Where a deferred command's replies land — one call per message sent."""

    def __init__(self) -> None:
        self.messages: list[str] = []

    async def send(self, content, **kwargs):
        self.messages.append(content)


class _Interaction:
    def __init__(self) -> None:
        self.guild_id = SERVER_ID
        self.guild = None
        self.response = _Response()
        self.followup = _Followup()
        self.user = SimpleNamespace(display_name="Tester", id=1)
        # The bot a refusal or a failure reaches the log channel through, as Discord's
        # interaction carries its client.
        self.client = SimpleNamespace(output_router=SimpleNamespace(post_log=AsyncMock()))

    @property
    def sent(self) -> list[str]:
        """Every message the command sent, however it sent it, in order."""
        return self.response.messages + self.followup.messages

    @property
    def reply(self) -> str:
        assert self.sent, "the command replied with nothing"
        return self.sent[-1]


def _unwrap(cmd):
    """The innermost callback, bypassing whatever tier guard the command wears."""
    return undecorate(cmd)


# ── Fixtures ──────────────────────────────────────────────────────────────


@pytest.fixture
async def db_path(tmp_path):
    path = str(tmp_path / "testmode_cog.db")
    await run_migrations(path)
    async with aiosqlite.connect(path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id, test_mode_active) "
            "VALUES (?, 1, 2, 3, 1)",
            (SERVER_ID,),
        )
        cursor = await db.execute(
            "INSERT INTO seasons (start_date, status, season_number) "
            "VALUES ('2026-03-01', 'SETUP', 1)"
        )
        season_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO divisions (season_id, name, mention_role_id, status, tier) "
            "VALUES (?, ?, 1, 'ACTIVE', 1)",
            (season_id, DIVISION),
        )
        division_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO team_instances (division_id, name, full_name, max_seats, is_reserve) "
            "VALUES (?, 'RDL', 'Redline Racing', 2, 0)",
            (division_id,),
        )
        team_id = cursor.lastrowid
        for seat_number in (1, 2):
            await db.execute(
                "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, ?)",
                (team_id, seat_number),
            )
        await db.commit()
    return path


@pytest.fixture
def cog(db_path):
    """The test-mode cog on a bot carrying the hook a driver's signup is read through, as the
    entry point's does."""
    from tests.support.review_workflows import sign_up_driver_names_read

    bot = SimpleNamespace(
        db_path=db_path,
        config_service=ConfigService(db_path),
        output_router=SimpleNamespace(post_log=AsyncMock()),
    )
    sign_up_driver_names_read(bot)
    return test_mode_cog.TestModeCog(bot)


async def _add(cog, *, name="Mock Alpha"):
    """Create the fake driver *name*, at Not Signed Up and unseated, through the roster's writer:
    the listing's tests need fake drivers, not the command that creates them. Signup is asked who
    has signed up as the builder asks it."""
    from leaguebot.core.services.test_mode.test_roster_service import add_test_driver_on

    async with get_connection(cog.bot.db_path) as db:
        result = await add_test_driver_on(db, name, signed_up_read=signed_up_read())
        await db.commit()
    assert not isinstance(result, str), result
    return result


async def _seat(cog, driver, *, team="RDL") -> None:
    """Seat *driver* in the first free seat of *team* in Division 1, committed, as `/driver
    assign` and the placements' commit leave a driver."""
    async with get_connection(cog.bot.db_path) as db:
        seat = await (
            await db.execute(
                "SELECT ts.id, ti.division_id FROM team_seats ts "
                "JOIN team_instances ti ON ti.id = ts.team_instance_id "
                "WHERE ti.name = ? AND ts.driver_profile_id IS NULL "
                "ORDER BY ts.seat_number LIMIT 1",
                (team,),
            )
        ).fetchone()
        season = await (await db.execute("SELECT id FROM seasons")).fetchone()
        await db.execute(
            "UPDATE team_seats SET driver_profile_id = ? WHERE id = ?",
            (driver["profile_id"], seat["id"]),
        )
        await db.execute(
            "INSERT INTO driver_season_assignments "
            "(driver_profile_id, season_id, division_id, team_seat_id, committed) "
            "VALUES (?, ?, ?, ?, 1)",
            (driver["profile_id"], season["id"], seat["division_id"], seat["id"]),
        )
        await db.execute(
            "UPDATE driver_profiles SET current_state = 'ASSIGNED' WHERE id = ?",
            (driver["profile_id"],),
        )
        await db.commit()


async def _signed_up(cog, driver, nationality) -> None:
    """An approved signup to the season by *driver*, giving *nationality*, which the driver holds
    as the approval leaves it."""
    async with get_connection(cog.bot.db_path) as db:
        season = await (await db.execute("SELECT id FROM seasons")).fetchone()
        await db.execute(
            "INSERT INTO signup_records (season_id, discord_user_id, nationality, created_at, "
            "approved) VALUES (?, ?, ?, '2026-03-01T12:00:00+00:00', 1)",
            (season["id"], str(driver["discord_user_id"]), nationality),
        )
        await db.execute(
            "UPDATE driver_profiles SET nationality = ? WHERE id = ?",
            (nationality, driver["profile_id"]),
        )
        await db.commit()


# ── /test-mode roster list ────────────────────────────────────────────────



def _line_of(rendered: str, name: str) -> str:
    """The listing's one line naming *name*."""
    [line] = [line for line in rendered.splitlines() if name in line]
    return line


class TestRosterListShowsIt:
    async def _list(self, cog, division=None) -> str:
        """The whole listing, however many messages it took to send it, for *division* or, where
        it is None, for every fake driver."""
        interaction = _Interaction()
        await _unwrap(test_mode_cog.TestModeCog.roster_list)(cog, interaction, division)
        return "\n".join(interaction.sent)

    async def test_the_column_is_headed(self, cog):
        """Mock Alpha is created; the listing, no division named, is headed with a state and a
        nationality column."""
        await _add(cog)

        rendered = await self._list(cog)

        assert "State" in rendered
        assert "Nationality" in rendered

    async def test_the_footer_names_a_team_by_its_shorthand(self, cog):
        """Mock Alpha is created; the listing's footer gives the results paste format with a
        team named by its shorthand, never by a role mention, which the paste refuses."""
        await _add(cog)

        rendered = await self._list(cog)

        assert "`Position, <@user_id>, <team shorthand>, ...`" in rendered
        assert "<@&" not in rendered

    async def test_an_unseated_driver_is_listed_with_its_id_and_state(self, cog):
        """Mock Alpha is created and nothing more: no seat, no signup. The listing, no division
        named, shows Mock Alpha on a line of its own with the mention its ID makes, its state Not
        Signed Up, and that it holds no seat."""
        driver = await _add(cog, name="Mock Alpha")

        line = _line_of(await self._list(cog), "Mock Alpha")

        assert f"<@{driver['discord_user_id']}>" in line
        assert "Not Signed Up" in line
        assert "none" in line.lower()

    @pytest.mark.xfail(strict=True, reason="#878: the driver holds no nationality of their own to list")
    async def test_a_drivers_own_is_printed(self, cog):
        """Mock Alpha's approved signup to the season gave Brazilian, which Mock Alpha holds:
        Mock Alpha's line shows Brazilian."""
        driver = await _add(cog, name="Mock Alpha")
        await _signed_up(cog, driver, "Brazilian")

        line = _line_of(await self._list(cog), "Mock Alpha")

        assert "Brazilian" in line

    async def test_a_driver_without_one_prints_a_dash(self, cog):
        """Mock Alpha has no signup and holds no nationality: its line marks the nationality with
        a dash."""
        await _add(cog, name="Mock Alpha")

        line = _line_of(await self._list(cog), "Mock Alpha")

        assert "—" in line

    @pytest.mark.xfail(strict=True, reason="#878: the driver holds no nationality of their own to list")
    async def test_a_driver_added_after_a_signed_up_fake_driver_was_deleted_prints_a_dash(
        self, cog
    ):
        """Mock Alpha's approved signup to the season gave British, which Mock Alpha holds. Mock
        Alpha is then deleted,
        as a database from before fake drivers were kept may have had them deleted, and signup
        keeps Mock Alpha's signup. Mock Bravo is created next and has never signed up: Mock Bravo
        takes another ID than Mock Alpha held, and its line marks the nationality with a dash,
        not British."""
        from leaguebot.core.services.test_mode.test_roster_service import (
            delete_test_drivers_on,
        )

        alpha = await _add(cog, name="Mock Alpha")
        await _signed_up(cog, alpha, "British")
        async with get_connection(cog.bot.db_path) as db:
            await delete_test_drivers_on(
                db, [alpha["profile_id"]], **delete_hooks(*DRIVER_HOOKS)
            )
            await db.commit()
        bravo = await _add(cog, name="Mock Bravo")

        line = _line_of(await self._list(cog), "Mock Bravo")

        assert bravo["discord_user_id"] != alpha["discord_user_id"]
        assert "British" not in line
        assert "—" in line

    async def test_a_seated_driver_shows_its_team_and_division(self, cog):
        """Mock Alpha is seated at Redline Racing (shorthand RDL) in Division 1, as `/driver
        assign` and the placements' commit leave a driver: its line shows the seat as `RDL =
        Redline Racing (Division 1)`, so the shorthand a results paste takes can be copied from
        it, and its state Assigned."""
        driver = await _add(cog, name="Mock Alpha")
        await _seat(cog, driver)

        line = _line_of(await self._list(cog), "Mock Alpha")

        assert "RDL = Redline Racing (Division 1)" in line
        assert "Assigned" in line

    async def test_a_division_named_lists_only_the_drivers_seated_in_it(self, cog):
        """Mock Alpha is seated at Redline in Division 1 and Mock Bravo is not seated. The
        listing for Division 1 shows Mock Alpha and not Mock Bravo; the listing with no division
        named shows both."""
        alpha = await _add(cog, name="Mock Alpha")
        await _seat(cog, alpha)
        await _add(cog, name="Mock Bravo")

        in_division = await self._list(cog, DIVISION)
        everyone = await self._list(cog)

        assert "Mock Alpha" in in_division
        assert "Mock Bravo" not in in_division
        assert "Mock Alpha" in everyone
        assert "Mock Bravo" in everyone

    async def test_a_roster_too_large_for_one_message_is_sent_as_several(self, cog):
        """The bug: past about twenty drivers Discord refused the whole listing.

        A body over 2000 characters is answered with a 400, not truncated, so the
        manager got no roster at all and a traceback in the log. Twenty-five fake drivers are
        created, none seated, and listed with no division named: the listing spans several
        messages, none over 2000 characters, and every driver is in it.
        """
        for i in range(25):
            await _add(cog, name=f"Mock Driver {i:02d}")

        interaction = _Interaction()
        await _unwrap(test_mode_cog.TestModeCog.roster_list)(cog, interaction, None)

        assert len(interaction.sent) > 1, "a roster this size must span several messages"
        for message in interaction.sent:
            assert len(message) <= 2000, f"a page of {len(message)} chars would 400"
        # Every driver still reaches the manager, across however many messages it took.
        whole = "\n".join(interaction.sent)
        for i in range(25):
            assert f"Mock Driver {i:02d}" in whole
