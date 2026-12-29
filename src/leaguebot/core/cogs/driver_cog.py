"""DriverCog — the member `/driver` command group.

Each command's driver field is a Discord member; what the command does with the driver is
`driver_commands`, shared with the test-mode group (`driver_test_cog`). `/driver reject`,
`unassign`, `release` and `sack` also take `account`, a typed mention, since Discord's member field
cannot name a driver who has left the server [COR-ACC-005].
"""
from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from leaguebot.core.cogs import driver_commands
from leaguebot.core.cogs.driver_commands import ResolvedDriver
from leaguebot.core.services.drivers.driver_names import read_driver_names
from leaguebot.core.services.drivers.driver_reference import (
    NO_DRIVER,
    NOT_A_MEMBER,
    PAST_ACCOUNT_REFUSAL,
    real_driver_named,
)
from leaguebot.core.services.drivers.server_membership import has_left_server
from leaguebot.framework.utils.autocomplete import bounded_autocomplete
from leaguebot.core.utils.team_autocomplete import team_autocomplete
from leaguebot.core.utils.channel_guard import league_admin_only, league_manager_only
from leaguebot.core.utils.input_validator import parse_user_mention
from leaguebot.core.utils.nationality_autocomplete import nationality_choices
from leaguebot.framework.utils.interaction_errors import describe
from leaguebot.framework.utils.league_bot import LeagueBot
from leaguebot.framework.utils.log_lines import refuse

log = logging.getLogger(__name__)


class DriverCog(commands.Cog):
    def __init__(self, bot: LeagueBot) -> None:
        self.bot = bot

    driver = app_commands.Group(
        name="driver",
        description="Driver profile management commands",
        guild_only=True,
        default_permissions=None,
    )

    async def _resolved(
        self, interaction: discord.Interaction, user: discord.Member
    ) -> ResolvedDriver | None:
        """The driver *user* names, as `/driver assign`, `move` and `nationality` act on them.

        Any account a driver has held names them, so a manager may give a command one the
        driver has since left. Everything the command does — the roles, the lineup, the
        log — belongs to the account the driver uses now, so it is swapped in here, before
        anything reads it. An account no driver holds is returned as it came.

        Where the current account has left the server the command is refused with the manager
        told so; returns None, having replied.
        """
        current = await self.bot.driver_service.current_account(user.id)
        if current == str(user.id):
            return ResolvedDriver(current, user.display_name)
        driver = await self._driver_on_current_account(interaction.guild, user.id, current)
        if isinstance(driver, str):
            await refuse(interaction, f"⛔ {driver}", what=describe(interaction))
            return None
        return driver

    async def _driver_on_current_account(
        self, guild: discord.Guild | None, account: int, current: str
    ) -> ResolvedDriver | str:
        """The driver on *current*, the current account of the driver the *account* names, or
        the words that say that it has left: that *account* is not in the server, or that it is
        a past account of a driver whose current account is not.

        Only Discord's answer that it knows no such member says so (`has_left_server`). Where
        Discord cannot say, the driver is acted on, under the name `driver_names` gives them.
        """
        number = int(current)
        member = guild.get_member(number) if guild is not None else None
        if member is not None:
            return ResolvedDriver(current, member.display_name)
        if await has_left_server(guild, number):
            if current == str(account):
                return NOT_A_MEMBER.format(account=account)
            return PAST_ACCOUNT_REFUSAL.format(account=account, current=current).removeprefix("⛔ ")
        names = await read_driver_names(
            self.bot.db_path, self.bot.driver_names_read, guild, [number]
        )
        return ResolvedDriver(current, names[number])

    async def _settled(
        self,
        interaction: discord.Interaction,
        user: discord.Member | None,
        account: str | None,
    ) -> ResolvedDriver | None:
        """The driver `/driver reject`, `unassign`, `release` or `sack` settles, named by *user*
        or, for an account no longer on the server, by a mention typed in *account*
        [COR-ACC-005].

        Any account a driver has held names them [COR-ACC-003], and these four act on one who has
        left the server [COR-PLC-007], so nothing here asks whether they have: the current account
        is acted on, under the name `real_driver_named` gives. A member holding no driver is
        returned as they came, for the command to refuse. Returns None, having replied, where
        neither field or both are given, or *account* is not a mention or names no driver.

        Both given are refused, rather than *user* winning as `old_user` does in `/driver
        reassign`: sacking or rejecting the wrong person is worse than a second try.
        """
        if user is not None and account is None:
            current = await self.bot.driver_service.current_account(user.id)
            if current != str(user.id):
                guild = interaction.guild
                member = guild.get_member(int(current)) if guild is not None else None
                if member is not None:
                    return ResolvedDriver(current, member.display_name)
                driver = await self._named(guild, int(current))
                if driver is not None:
                    return driver
            return ResolvedDriver(str(user.id), user.display_name)
        if user is None and account is not None:
            number = parse_user_mention(account)
            if number is None:
                refusal = (
                    "⛔ `account` must be a mention, typed as `<@id>`, of any account of the "
                    "driver's."
                )
            else:
                driver = await self._named(interaction.guild, number)
                if driver is not None:
                    return driver
                refusal = NO_DRIVER.format(text=account)
        elif user is None:
            refusal = "⛔ Give `user`, or `account` for a driver no longer on the server."
        else:
            refusal = "⛔ Give `user` or `account`, not both."
        await refuse(interaction, refusal, what=describe(interaction))
        return None

    async def _named(self, guild: discord.Guild | None, account: int) -> ResolvedDriver | None:
        """The real driver holding *account*, on the account they use now, or None."""
        found = await real_driver_named(
            self.bot.db_path, self.bot.driver_names_read, guild, account
        )
        if found is None:
            return None
        reference, name = found
        return ResolvedDriver(reference.discord_user_id, name)

    # ------------------------------------------------------------------
    # /driver reassign
    # ------------------------------------------------------------------

    @driver.command(
        name="reassign",
        description="Make another Discord account a driver's current one.",
    )
    @app_commands.describe(
        old_user="Any account of the driver's (a member; use old_account for one no longer in the server).",
        old_account="Any account of the driver's no longer in the server, as a typed mention `<@id>`.",
        new_user="The account to make current: a new one, or one of the driver's past accounts.",
    )
    @league_manager_only
    async def reassign(
        self,
        interaction: discord.Interaction,
        new_user: discord.Member,
        old_user: discord.Member | None = None,
        old_account: str | None = None,
    ) -> None:
        """Make *new_user* the current account of the driver the old account names.

        Only while drivers are being placed (`driver_commands.reassign_stage_ok`).
        """
        await interaction.response.defer(ephemeral=True)
        if not await driver_commands.reassign_stage_ok(self.bot, interaction):
            return

        # The old account: a member picked, or a typed mention for one no longer in the server
        if old_user is not None:
            resolved_old_id = str(old_user.id)
        elif old_account is not None:
            parsed_old_id = parse_user_mention(old_account)
            if parsed_old_id is None:
                await refuse(
                    interaction,
                    "⛔ `old_account` must be a mention, typed as `<@id>`, of any account of the driver's.",
                    what=describe(interaction),
                )
                return
            resolved_old_id = str(parsed_old_id)
        else:
            await refuse(
                interaction,
                "⛔ You must supply either `old_user` or `old_account` (a typed mention).",
                what=describe(interaction),
            )
            return

        await driver_commands.reassign(
            self.bot,
            interaction,
            resolved_old_id,
            ResolvedDriver(str(new_user.id), new_user.display_name),
        )

    # ------------------------------------------------------------------
    # /driver assign
    # ------------------------------------------------------------------

    @driver.command(
        name="assign",
        description="Assign a driver to a team and division.",
    )
    @app_commands.describe(
        user="The Discord member to assign.",
        division="Division tier number or name.",
        team="The team's shorthand.",
    )
    @league_manager_only
    async def assign(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        division: str,
        team: str,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        driver = await self._resolved(interaction, user)
        if driver is None:
            return
        await driver_commands.assign(self.bot, interaction, driver, division, team)

    # ------------------------------------------------------------------
    # /driver assign-bulk
    # ------------------------------------------------------------------

    async def _resolve_pasted(
        self, interaction: discord.Interaction, account: int
    ) -> ResolvedDriver | str:
        """The driver a pasted mention names, as a command acts on them, or the words that say
        why not: the account's driver is found by the current account they use now, whichever
        account was pasted, and is refused only where Discord knows no member by that one."""
        current = await self.bot.driver_service.current_account(account)
        return await self._driver_on_current_account(interaction.guild, account, current)

    @driver.command(
        name="assign-bulk",
        description="Assign many drivers to teams and divisions from a pasted list.",
    )
    @league_manager_only
    async def assign_bulk(self, interaction: discord.Interaction) -> None:
        """Open the form that takes the list, a driver a line (`driver_commands.assign_bulk`).

        Not deferred: a form is the interaction's first response, which a deferral forbids.
        """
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
        division="Division tier number or name.",
        user="The driver. Use account instead for one no longer on the server.",
        account="A driver no longer on the server: a typed mention `<@id>` of any account of theirs.",
    )
    @league_manager_only
    async def unassign(
        self,
        interaction: discord.Interaction,
        division: str,
        user: discord.Member | None = None,
        account: str | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        driver = await self._settled(interaction, user, account)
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
        user="The Discord member to move.",
        from_division="Division tier number or name the driver is moved from.",
        team="The shorthand of the team the driver is moved into.",
        to_division="Division tier number or name moved into. Omit for the same division.",
    )
    @league_manager_only
    async def move(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        from_division: str,
        team: str,
        to_division: str | None = None,
    ) -> None:
        """Move a committed driver in one step (`driver_commands.move`)."""
        await interaction.response.defer(ephemeral=True)
        driver = await self._resolved(interaction, user)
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
        division="Division tier number or name to release them from.",
        user="The driver. Use account instead for one no longer on the server.",
        account="A driver no longer on the server: a typed mention `<@id>` of any account of theirs.",
    )
    @league_manager_only
    async def release(
        self,
        interaction: discord.Interaction,
        division: str,
        user: discord.Member | None = None,
        account: str | None = None,
    ) -> None:
        """Release a committed driver from one division, in the ongoing stages."""
        await interaction.response.defer(ephemeral=True)
        driver = await self._settled(interaction, user, account)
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
    @app_commands.describe(
        user="The driver. Use account instead for one no longer on the server.",
        account="A driver no longer on the server: a typed mention `<@id>` of any account of theirs.",
    )
    @league_manager_only
    async def reject(
        self,
        interaction: discord.Interaction,
        user: discord.Member | None = None,
        account: str | None = None,
    ) -> None:
        """Turn down a driver (`driver_commands.reject`)."""
        await interaction.response.defer(ephemeral=True)
        driver = await self._settled(interaction, user, account)
        if driver is None:
            return
        await driver_commands.reject(self.bot, interaction, driver)

    # ------------------------------------------------------------------
    # /driver sack
    # ------------------------------------------------------------------

    @driver.command(
        name="sack",
        description="Sack a driver: revoke all roles, clear assignments, revert to Not Signed Up.",
    )
    @app_commands.describe(
        user="The driver. Use account instead for one no longer on the server.",
        account="A driver no longer on the server: a typed mention `<@id>` of any account of theirs.",
    )
    @league_admin_only
    async def sack(
        self,
        interaction: discord.Interaction,
        user: discord.Member | None = None,
        account: str | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        driver = await self._settled(interaction, user, account)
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
        user="The driver whose nationality to set.",
        nationality="A nationality, or a country, or `other`. Leave out to clear it.",
    )
    @league_manager_only
    async def nationality(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        nationality: str | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        driver = await self._resolved(interaction, user)
        if driver is None:
            return
        await driver_commands.nationality(self.bot, interaction, driver, nationality)

    # ------------------------------------------------------------------
    # The team parameter's autocomplete
    # ------------------------------------------------------------------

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

    assign.autocomplete("team")(_team_autocomplete)
    move.autocomplete("team")(_team_autocomplete)
    nationality.autocomplete("nationality")(_nationality_autocomplete)
