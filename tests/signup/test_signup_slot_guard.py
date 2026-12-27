"""The signup module's settings are fixed once a season's configuration is confirmed, its time
slots once the season's signups first open.

Issue #220. The signup module is enabled, disabled and configured only while the server holds
no active season, or while its season stands in Configuration. Confirming that configuration
fixes it until the season ends: the questions and the roles are what the season's signups are
made under. The time slots alone may change until those signups first open (issue #1004), since a
configuration may be confirmed with none and signups cannot open without one.

This replaced two narrower guards (issue #126): a slot change refused while the window was
open, and while any driver awaited placement. Both only ever arise inside a season whose
signups have already opened, so the one rule covers them.

"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from leaguebot.signup.cogs.signup_cog import SignupCog
from leaguebot.framework.db.database import get_connection
from tests.support.change_queue import run_queue
from tests.support.settings_league import audit_rows, interaction, last_said, settings_league
from tests.support.undecorate import undecorate

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


async def _seed(
    tmp_path, *, unassigned: int, slots=((1, "19:00"), (3, "20:00")), stage: str | None = None,
    opened: bool = False,
):
    """The settings league with signup alone on (`settings_league`), signups closed,
    `unassigned` drivers waiting, and `slots` set.

    *stage* seeds an active season in that stage; left unset, the server holds none. *opened*
    gives it one signup window, since closed.
    """
    league = await settings_league(tmp_path, modules=("signup",))
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO signup_module_config (id, signups_open) VALUES (?, 0)",
            (1,),
        )
        for day, time_hhmm in slots:
            await db.execute(
                "INSERT INTO signup_availability_slots (day_of_week, time_hhmm) "
                "VALUES (?, ?)",
                (day, time_hhmm),
            )
        if stage is not None:
            from leaguebot.core.models.season import SeasonStage, status_of_stage

            status = status_of_stage(SeasonStage(stage)).value
            await db.execute(
                "INSERT INTO seasons (start_date, status, season_number, stage) "
                "VALUES ('2026-09-17', ?, 3, ?)",
                (status, stage),
            )
        if opened:
            await db.execute(
                "INSERT INTO signup_windows (season_id, opened_at, closed_at) "
                "SELECT id, '2026-09-18T12:00:00+00:00', '2026-09-19T12:00:00+00:00' FROM seasons"
            )
        for i in range(1, unassigned + 1):
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
                "VALUES (?, ?, 'UNASSIGNED')",
                (i, str(9000 + i)),
            )
        await db.commit()
    return league


def _day_choice(day: int):
    choice = MagicMock()
    choice.value = str(day)
    choice.name = "Friday"
    return choice


async def _command(league, method: str, name: str, *args):
    """Run `/signup <name>` (`SignupCog.<method>`) as the member, then the queue; return the
    member's interaction."""
    asked = interaction(league.bot, f"signup {name}")
    await undecorate(getattr(SignupCog, method))(SignupCog(league.bot), asked, *args)
    await run_queue(league.bot)
    return asked


async def _add(league, day=5, time="21:00"):
    return await _command(league, "time_slot_add", "time-slot add", _day_choice(day), time)


async def _remove(league, slot_id=1):
    return await _command(league, "time_slot_remove", "time-slot remove", slot_id)


async def _slot_labels(db_path):
    from leaguebot.signup.services.signup_module_service import SignupModuleService

    return [s.display_label for s in await SignupModuleService(db_path).get_slots()]


# ---------------------------------------------------------------------------
# The slots fixed once signups have opened, the rest once the configuration is confirmed
# ---------------------------------------------------------------------------


#: Every stage a season whose signups have opened may stand in.
_OPENED_STAGES = ["SIGNUPS", "PLACEMENTS", "ONGOING", "ONGOING_SIGNUPS", "PENDING_COMPLETION"]


class TestSlotsRefusedOnceSignupsHaveOpened:
    @pytest.mark.parametrize("stage", _OPENED_STAGES)
    async def test_slot_add_is_refused(self, tmp_path, stage):
        """Season 3 stands at *stage*, its signups having opened once: a slot is refused, saying
        what fixed the slots and when they are free again, and none is added."""
        league = await _seed(tmp_path, unassigned=0, stage=stage, opened=True)
        before = await _slot_labels(league.db_path)

        asked = await _add(league)

        assert last_said(asked) == (
            "❌ The time slots are fixed for Season 3 now that its signups have opened. "
            "`/signup time-slot add` is available again once the season has ended."
        )
        assert await _slot_labels(league.db_path) == before, "no slot may have been added"

    async def test_slot_remove_is_refused(self, tmp_path):
        league = await _seed(tmp_path, unassigned=0, stage="PLACEMENTS", opened=True)
        before = await _slot_labels(league.db_path)

        asked = await _remove(league)

        assert "now that its signups have opened" in last_said(asked)
        assert "`/signup time-slot remove`" in last_said(asked)
        assert await _slot_labels(league.db_path) == before, "no slot may have been removed"


class TestRefusedOnceConfigurationIsConfirmed:
    @pytest.mark.parametrize(
        "command, name",
        [
            ("time_type", "time-type"),
            ("time_image", "time-image"),
        ],
    )
    async def test_every_setting_is_refused(self, tmp_path, command, name):
        league = await _seed(tmp_path, unassigned=0, stage="ONGOING")

        asked = await _command(league, command, name)

        assert "fixed for Season 3" in last_said(asked)
        assert await audit_rows(league.db_path) == [], "no setting may have been changed"

    async def test_the_channel_is_refused(self, tmp_path):
        """The league's two roles are fixed by the same rule, under `/bot` (issue #276);
        `test_league_role_commands.py` pins them."""
        league = await _seed(tmp_path, unassigned=0, stage="WAITING")

        asked = await _command(league, "signup_channel", "channel", MagicMock())

        assert "fixed for Season 3" in last_said(asked)


# ---------------------------------------------------------------------------
# Free with no season, in configuration, and, for the slots, until signups first open
# ---------------------------------------------------------------------------


class TestPermittedWhileFree:
    async def test_slot_change_permitted_with_no_season(self, tmp_path):
        league = await _seed(tmp_path, unassigned=2)

        await _add(league)
        assert "Friday 21:00 UTC" in await _slot_labels(league.db_path)

        await _remove(league, slot_id=1)
        assert "Monday 19:00 UTC" not in await _slot_labels(league.db_path)

    @pytest.mark.parametrize(
        "stage", ["CONFIGURATION", "COMPLETED"], ids=["configuration", "archived"]
    )
    async def test_slot_change_permitted_while_nothing_is_fixed(self, tmp_path, stage):
        """A season still in Configuration has fixed nothing yet, and an archived season holds
        nothing fixed."""
        league = await _seed(tmp_path, unassigned=0, stage=stage)

        await _add(league)

        assert "Friday 21:00 UTC" in await _slot_labels(league.db_path)

    async def test_slots_may_change_after_the_confirmation_until_signups_open(self, tmp_path):
        """Season 3's configuration is confirmed and it waits for its signups, never yet opened:
        Friday 21:00 is added, then Monday 19:00, the first in the list, removed."""
        league = await _seed(tmp_path, unassigned=0, stage="WAITING")

        await _add(league)
        await _remove(league, slot_id=1)

        assert await _slot_labels(league.db_path) == ["Wednesday 20:00 UTC", "Friday 21:00 UTC"]
