"""DriverTestCog — the test-mode `/driver` command group (#600).

Discord's member field is filled with a real account only, so a fake driver's ID never reaches a
command that takes a `discord.Member`. While test mode is on, `/driver` is this group instead of the
member one (`driver_cog`): the same commands at the same tiers, each driver field a text field
taking a mention, with the server's drivers offered by name as it is typed. The text is
resolved to a driver through any account they have held (`driver_reference`), and what the command
then does is `driver_commands`', as for the member group, so a fake driver is acted on as a real
one is. Since any account's mention can be typed here, no command of this group takes the member
group's `account`; a real driver who has left the server is refused, or said to have left, by the
change itself, and a fake driver never is. `/driver assign-bulk` takes a mention a line in its pasted list, as the member group does,
and finds each through `resolve_driver`.

**Which group the server shows is the swap's** (`test_mode/driver_commands.py`): the member group is
global and this one is put on the league's server only while test mode is on. So that the two never
clash on the global tree, this cog adds no command to it as it loads. Every command re-reads the
flag as it is given and is refused while test mode is off, as the swap may have failed to take the
group down; a restart puts `/driver` right.
"""
from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from leaguebot.core.cogs import driver_commands
from leaguebot.core.cogs.driver_commands import ResolvedDriver
from leaguebot.core.services.drivers.driver_reference import (
    NO_DRIVER,
    NO_DRIVER_FOUND,
    DriverReference,
    driver_choices,
    driver_of_account,
    reference_name,
    resolve_driver,
)
from leaguebot.core.utils.channel_guard import league_admin_only, league_manager_only
from leaguebot.core.utils.input_validator import parse_user_mention
from leaguebot.core.utils.nationality_autocomplete import nationality_choices
from leaguebot.core.utils.team_autocomplete import team_autocomplete
from leaguebot.framework.utils.autocomplete import bounded_autocomplete
from leaguebot.framework.utils.interaction_errors import describe
from leaguebot.framework.utils.league_bot import LeagueBot
from leaguebot.framework.utils.log_lines import refuse

#: What a command is refused with while test mode is off.
TEST_MODE_OFF_REFUSAL = (
    "⛔ Test mode is off, so this `/driver` no longer applies. The `/driver` commands will be "
    "put right when the bot next restarts."
)

#: What the typed text is clipped to where a refusal names it.
_TEXT_SHOWN = 100


class DriverTestCog(commands.Cog):
    def __init__(self, bot: LeagueBot) -> None:
        self.bot = bot

    driver = app_commands.Group(
        name="driver",
        description="Driver profile management commands",
        guild_only=True,
        default_permissions=None,
    )

    async def cog_load(self) -> None:
        """Keep the group off the global tree: discord.py adds a cog's commands to it once this
        has run, so the cog offers it none. The swap puts the group on the league's server."""
        self.__cog_app_commands__.clear()

    async def _test_mode_on(self, interaction: discord.Interaction) -> bool:
        """Whether test mode is on, read as the command is given; where it is not, the command is
        refused."""
        config = await self.bot.config_service.get_server_config()
        if config is not None and config.test_mode_active:
            return True
        await refuse(interaction, TEST_MODE_OFF_REFUSAL, what=describe(interaction))
        return False

    async def _name_of(
        self, interaction: discord.Interaction, reference: DriverReference
    ) -> str:
        """The name a driver is called by: a fake driver's test name, otherwise as `driver_names`
        names them."""
        return await reference_name(
            self.bot.db_path, self.bot.driver_names_read, interaction.guild, reference
        )

    async def _driver(self, interaction: discord.Interaction, text: str) -> ResolvedDriver | None:
        """The driver *text* names; None, having refused, where it names none."""
        reference = await resolve_driver(self.bot.db_path, text)
        if reference is None:
            await _refuse_unknown(interaction, text)
            return None
        return ResolvedDriver(reference.discord_user_id, await self._name_of(interaction, reference))

    async def _the_member_to_make_current(
        self, interaction: discord.Interaction, text: str
    ) -> ResolvedDriver | None:
        """The account *text* names, to be made a driver's current one: any member of the server,
        whether or not it has a driver profile, or a driver's past account as it stands. A fake
        driver is returned as it is, for the reassignment to refuse; None, having refused, where
        *text* is no account or no member of the server holds it."""
        reference = await resolve_driver(self.bot.db_path, text)
        if reference is not None and reference.is_test_driver:
            return ResolvedDriver(
                reference.discord_user_id, await self._name_of(interaction, reference)
            )
        parsed = parse_user_mention(text)
        if parsed is None:
            await _refuse_unknown(interaction, text)
            return None
        guild = interaction.guild
        member = guild.get_member(parsed) if guild is not None else None
        if member is None and guild is not None:
            try:
                member = await guild.fetch_member(parsed)
            except discord.HTTPException:
                member = None
        if member is None:
            await refuse(
                interaction,
                f"⛔ `{parsed}` is not a member of this server, and only a member may be made a "
                "driver's current account.",
                what=describe(interaction),
            )
            return None
        return ResolvedDriver(str(member.id), member.display_name)

    # ------------------------------------------------------------------
    # /driver reassign
    # ------------------------------------------------------------------

    @driver.command(
        name="reassign",
        description="Make another Discord account a driver's current one.",
    )
    @app_commands.describe(
        old_user="Any account of the driver's: a mention.",
        new_user="The account to make current: any member of the server, or one of the driver's past accounts.",
    )
    @league_manager_only
    async def reassign(
        self,
        interaction: discord.Interaction,
        old_user: str,
        new_user: str,
    ) -> None:
        """Make *new_user* the current account of the driver *old_user* names.

        Only while drivers are being placed (`driver_commands.reassign_stage_ok`); a fake driver is
        refused on either side, as a real driver may not be given a test-mode account.
        """
        await interaction.response.defer(ephemeral=True)
        if not await self._test_mode_on(interaction):
            return
        if not await driver_commands.reassign_stage_ok(self.bot, interaction):
            return
        old = await self._driver(interaction, old_user)
        if old is None:
            return
        new = await self._the_member_to_make_current(interaction, new_user)
        if new is None:
            return
        await driver_commands.reassign(self.bot, interaction, old.account, new)

    # ------------------------------------------------------------------
    # /driver assign
    # ------------------------------------------------------------------

    @driver.command(
        name="assign",
        description="Assign a driver to a team and division.",
    )
    @app_commands.describe(
        user="The driver to assign: a mention.",
        division="Division tier number or name.",
        team="The team's shorthand.",
    )
    @league_manager_only
    async def assign(
        self,
        interaction: discord.Interaction,
        user: str,
        division: str,
        team: str,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        if not await self._test_mode_on(interaction):
            return
        driver = await self._driver(interaction, user)
        if driver is None:
            return
        await driver_commands.assign(self.bot, interaction, driver, division, team)

    # ------------------------------------------------------------------
    # /driver assign-bulk
    # ------------------------------------------------------------------

    async def _resolve_pasted(
        self, interaction: discord.Interaction, account: int
    ) -> ResolvedDriver | str:
        """The driver a pasted mention names, found through any account they have held
        (`driver_of_account`), or the words that say none was found. The paste takes mentions only,
        so the words do not invite an ID."""
        reference = await driver_of_account(self.bot.db_path, account)
        if reference is None:
            return NO_DRIVER_FOUND.format(text=account)
        return ResolvedDriver(reference.discord_user_id, await self._name_of(interaction, reference))

    @driver.command(
        name="assign-bulk",
        description="Assign many drivers to teams and divisions from a pasted list.",
    )
    @league_manager_only
    async def assign_bulk(self, interaction: discord.Interaction) -> None:
        """Open the form that takes the list, a driver a line (`driver_commands.assign_bulk`).

        Not deferred: a form is the interaction's first response, which a deferral forbids; so
        test mode is read before it opens, and a refusal is the interaction's first reply.
        """
        if not await self._test_mode_on(interaction):
            return
        await interaction.response.send_modal(
            driver_commands.AssignBulkModal(self.bot, self._resolve_pasted)
        )

    # ------------------------------------------------------------------
    # /driver unassign
    # ------------------------------------------------------------------

    @driver.command(
        name="unassign",
        description="Remove a driver's placement from a specific division.",
    )
    @app_commands.describe(
        user="The driver to unassign: a mention.",
        division="Division tier number or name.",
    )
    @league_manager_only
    async def unassign(
        self,
        interaction: discord.Interaction,
        user: str,
        division: str,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        if not await self._test_mode_on(interaction):
            return
        driver = await self._driver(interaction, user)
        if driver is None:
            return
        await driver_commands.unassign(self.bot, interaction, driver, division)

    # ------------------------------------------------------------------
    # /driver move
    # ------------------------------------------------------------------

    @driver.command(
        name="move",
        description="Move a confirmed driver to another team, in the same division or another.",
    )
    @app_commands.describe(
        user="The driver to move: a mention.",
        from_division="Division tier number or name the driver is moved from.",
        team="The shorthand of the team the driver is moved into.",
        to_division="Division tier number or name moved into. Omit for the same division.",
    )
    @league_manager_only
    async def move(
        self,
        interaction: discord.Interaction,
        user: str,
        from_division: str,
        team: str,
        to_division: str | None = None,
    ) -> None:
        """Move a committed driver in one step (`driver_commands.move`)."""
        await interaction.response.defer(ephemeral=True)
        if not await self._test_mode_on(interaction):
            return
        driver = await self._driver(interaction, user)
        if driver is None:
            return
        await driver_commands.move(self.bot, interaction, driver, from_division, team, to_division)

    # ------------------------------------------------------------------
    # /driver release
    # ------------------------------------------------------------------

    @driver.command(
        name="release",
        description="Release a confirmed driver from one division, keeping their other seats.",
    )
    @app_commands.describe(
        user="The driver to release: a mention.",
        division="Division tier number or name to release them from.",
    )
    @league_manager_only
    async def release(
        self,
        interaction: discord.Interaction,
        user: str,
        division: str,
    ) -> None:
        """Release a committed driver from one division, in the ongoing stages."""
        await interaction.response.defer(ephemeral=True)
        if not await self._test_mode_on(interaction):
            return
        driver = await self._driver(interaction, user)
        if driver is None:
            return
        await driver_commands.release(self.bot, interaction, driver, division)

    # ------------------------------------------------------------------
    # /driver reject
    # ------------------------------------------------------------------

    @driver.command(
        name="reject",
        description="Turn down a driver, returning them to Not Signed Up.",
    )
    @app_commands.describe(user="The driver to turn down: a mention.")
    @league_manager_only
    async def reject(self, interaction: discord.Interaction, user: str) -> None:
        """Turn down a driver (`driver_commands.reject`)."""
        await interaction.response.defer(ephemeral=True)
        if not await self._test_mode_on(interaction):
            return
        driver = await self._driver(interaction, user)
        if driver is None:
            return
        await driver_commands.reject(self.bot, interaction, driver)

    # ------------------------------------------------------------------
    # /driver sack
    # ------------------------------------------------------------------

    @driver.command(
        name="sack",
        description="Sack a driver: revoke any roles held, clear assignments, revert to Not Signed Up.",
    )
    @app_commands.describe(user="The driver to sack: a mention.")
    @league_admin_only
    async def sack(self, interaction: discord.Interaction, user: str) -> None:
        await interaction.response.defer(ephemeral=True)
        if not await self._test_mode_on(interaction):
            return
        driver = await self._driver(interaction, user)
        if driver is None:
            return
        await driver_commands.sack(self.bot, interaction, driver)

    # ------------------------------------------------------------------
    # /driver nationality
    # ------------------------------------------------------------------

    @driver.command(
        name="nationality",
        description="Set or clear a driver's nationality, while the signup module is off.",
    )
    @app_commands.describe(
        user="The driver whose nationality to set: a mention.",
        nationality="A nationality, or a country, or `other`. Leave out to clear it.",
    )
    @league_manager_only
    async def nationality(
        self,
        interaction: discord.Interaction,
        user: str,
        nationality: str | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        if not await self._test_mode_on(interaction):
            return
        driver = await self._driver(interaction, user)
        if driver is None:
            return
        await driver_commands.nationality(self.bot, interaction, driver, nationality)

    # ------------------------------------------------------------------
    # The autocompletes
    # ------------------------------------------------------------------

    @bounded_autocomplete()
    async def _driver_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        """A driver is offered by name, a fake driver by its test name, each sending its mention.

        While test mode is off none is offered: the command is refused then, and a kept fake driver
        is named by no command (core specification, Test mode)."""
        config = await self.bot.config_service.get_server_config()
        if config is None or not config.test_mode_active:
            return []
        return await driver_choices(self.bot.db_path, self.bot.driver_names_read, current)

    @bounded_autocomplete()
    async def _team_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        """A team is typed by its shorthand; offered under both its names, Reserve included
        where the league runs with reserves."""
        return await team_autocomplete(
            self.bot, current, include_reserve=await self.bot.team_role_service.runs_reserves()
        )

    @bounded_autocomplete()
    async def _nationality_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        """The nationalities the typed text could mean, each by its adjective."""
        return nationality_choices(current)

    reassign.autocomplete("old_user")(_driver_autocomplete)
    assign.autocomplete("user")(_driver_autocomplete)
    unassign.autocomplete("user")(_driver_autocomplete)
    move.autocomplete("user")(_driver_autocomplete)
    release.autocomplete("user")(_driver_autocomplete)
    reject.autocomplete("user")(_driver_autocomplete)
    sack.autocomplete("user")(_driver_autocomplete)
    nationality.autocomplete("user")(_driver_autocomplete)
    nationality.autocomplete("nationality")(_nationality_autocomplete)
    assign.autocomplete("team")(_team_autocomplete)
    move.autocomplete("team")(_team_autocomplete)


async def _refuse_unknown(interaction: discord.Interaction, text: str) -> None:
    """Refuse a driver field naming no driver, naming what was typed."""
    shown = text.strip()[:_TEXT_SHOWN]
    await refuse(
        interaction,
        NO_DRIVER.format(text=shown),
        what=describe(interaction),
    )
