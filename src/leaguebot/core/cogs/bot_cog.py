"""BotCog — the `/bot` group: the bot upon its server.

`/bot init` and the four settings beside it configure the bot upon the league's server, and
share one group with the commands that release the server.

Every setup command here is exempt from the interaction-channel rule, and each accepts Discord's
Administrator permission as well as the league admin role. For `/bot init` that is the
original chicken-and-egg: no configuration exists to gate against. For the other four it is
load-bearing in a different way — the ordinary guards admit a command only in the configured
interaction channel and only to holders of a configured role, so gating these on the very
settings they exist to repair would lock a league out of the exact failure they are for. A
deleted interaction channel, or a league admin role removed from the server, would otherwise
be unrecoverable short of wiping the configuration.

`/bot base-role` and `/bot driver-role` set the league's two roles, which are core's rather than
the signup module's because a module besides signup needs the base role. They are a league
manager's, and are given in the interaction channel like any other: they repair nothing the
guards read. Confirming a season's configuration fixes both until the
season ends.

`/bot hub-channel` sets the hub: the one channel every member may use, holding the panel
`leaguebot.core.services.modules.hub_service` keeps. It is a league manager's, like every other channel
command.

`/bot pack` is a league admin's command and is given in the interaction channel like any
other: it releases the settings rather than repairing them. `/bot factory-reset` is the server
owner's alone, from any channel; see `leaguebot.core.utils.channel_guard.server_owner_only`.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from leaguebot.framework.models.change import LEAGUE_LANE
from leaguebot.core.models.season import ONGOING_STAGES, SeasonStage
from leaguebot.core.services.upkeep import backup_service, factory_reset_service, pack_service
from leaguebot.core.services.seasons.season_end_changes import (
    ABORT_STAGES,
    CANCEL_BEFORE_RACED_STAGES,
)
from leaguebot.core.services.settings.bot_init_change import ANOTHER_SERVER as _ANOTHER_SERVER
from leaguebot.core.services.settings.bot_init_change import DRIVER_RESTART as _DRIVER_RESTART
from leaguebot.core.services.settings.bot_init_change import KIND as BOT_INIT
from leaguebot.core.services.settings.bot_settings import init_refusals
from leaguebot.framework.utils.background import start_background
from leaguebot.framework.utils.catch_up_gate import after_the_catch_up
from leaguebot.core.utils.season_gate import stage_label
from leaguebot.core.utils.channel_guard import (
    DRIVER_ROLE_STANDS_FOR,
    bot_setup_only,
    league_admin_only,
    league_manager_only,
    role_grant_refusal,
    server_owner_only,
)
from leaguebot.framework.services.posting.one_shot_view import (
    CONFIRMED,
    ConfirmOrKeepView,
    OneShotView,
)
from leaguebot.framework.utils.league_bot import LeagueBot, bot_of
from leaguebot.framework.utils.interaction_errors import describe, describe_fault, report_failure
from leaguebot.framework.utils.league_server import admits, guild_of
from leaguebot.framework.utils.log_lines import (
    abandoned_line,
    replaced_line,
    lane_name,
    refuse,
    reply_reasons,
)
from leaguebot.framework.utils.member_names import member_named

#: Waits for the catch-up after a restart before a command answered off the change queue acts.
_after_the_catch_up = after_the_catch_up(lambda cog: cog.bot.change_queue)


log = logging.getLogger(__name__)

#: The command as the log and the queue's notes name it, which a press of its panel does not carry.
_FACTORY_RESET = "`/bot factory-reset`"


async def _refuse_on_host(interaction: discord.Interaction, reply: str) -> None:
    """Answer the member with *reply*, seen by them alone, and record the refusal in the host's
    log alone.

    For a refusal made on another server, or before the bot is set up: there is no log channel
    of the league's to write to.
    """
    log.info(
        "%s refused for %s (%s): %s",
        describe(interaction),
        getattr(interaction.user, "display_name", "a member"),
        getattr(interaction.user, "id", None),
        reply_reasons(reply),
    )
    if interaction.response.is_done():
        await interaction.followup.send(reply, ephemeral=True)
    else:
        await interaction.response.send_message(reply, ephemeral=True)


async def _offer_panel(
    interaction: discord.Interaction, view: OneShotView, text: str
) -> None:
    """Send *text* with *view* as the command's private reply, and bind the view to its edit.

    Where the start-up hold deferred the command (`_after_the_catch_up`) the panel comes as a
    follow-up posted with `wait=True`, whose own `edit` closes it, since a deferred command's
    original response is the "thinking…" it has just ended; otherwise it is the command's
    response, closed through the original response's edit.
    """
    if interaction.response.is_done():
        offer = await interaction.followup.send(text, view=view, ephemeral=True, wait=True)
        view.bind(offer.edit)
        return
    await interaction.response.send_message(text, view=view, ephemeral=True)
    view.bind(interaction.edit_original_response)


class _ConfirmPackView(ConfirmOrKeepView):
    """The panel of `/bot pack`: "📦 Pack" carries the pack out, "Keep it" clears nothing."""

    def __init__(self, *, cog: BotCog, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._cog = cog

    async def _on_confirm(self, interaction: discord.Interaction) -> None:
        # No end note is asked after a pack that went through: it cleared the queue and the
        # confirmations it held, and nothing of the old server is noted after it. A refusal or a
        # fault leaves the league as it was, and the panel ends as any does.
        packed = False
        try:
            await self.show(interaction, CONFIRMED)
            await self.open_note_asked()
            packed = await self._cog._pack(
                interaction, what=self._what, passing_over=[self.open_key]
            )
        except Exception as exc:  # noqa: BLE001 — reported here, naming the command
            await report_failure(interaction, exc, what=self._what)
        finally:
            self.end(note=not packed)


class _ConfirmFactoryResetView(ConfirmOrKeepView):
    """The panel of `/bot factory-reset`: "💥 Erase everything" carries the reset out, "Keep it"
    erases nothing.

    Where no server configuration exists (the bot was packed, or never set up) there is no log
    channel of the league's to record a cancel, a lapse or a replacement in: the host's log
    alone does.
    """

    def __init__(self, *, cog: BotCog, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._cog = cog

    async def interaction_check(self, interaction: discord.Interaction, /) -> bool:
        """Admit a press while no server is claimed, as the command is: a bot that was packed,
        or never set up, can be factory-reset, so its panel must answer there. A press from a
        server that is not the league's is refused all the same."""
        return await admits(bot_of(interaction), interaction, while_unclaimed=True)

    async def _on_confirm(self, interaction: discord.Interaction) -> None:
        # No end note is asked after a reset that went through: it replaced the database the
        # note would be written in, and nothing of the old league is noted after it. A refusal or
        # a fault leaves the league as it was, and the panel ends as any does.
        erased = False
        try:
            await self.show(interaction, CONFIRMED)
            await self.open_note_asked()
            erased = await self._cog._factory_reset(interaction, what=self._what)
        except Exception as exc:  # noqa: BLE001 — reported here, naming the command
            await report_failure(interaction, exc, what=self._what)
        finally:
            self.end(note=not erased)

    async def _record_cancel(self, interaction: discord.Interaction) -> None:
        if await self._cog.bot.config_service.get_server_config() is None:
            self._on_the_host(abandoned_line(self._named, self._what, lapsed=False))
            return
        await super()._record_cancel(interaction)

    async def _record_lapse(self) -> None:
        if await self._cog.bot.config_service.get_server_config() is None:
            self._on_the_host(abandoned_line(self._named, self._what, lapsed=True))
            return
        await super()._record_lapse()

    async def _record_replaced(self, by: str) -> None:
        if await self._cog.bot.config_service.get_server_config() is None:
            self._on_the_host(replaced_line(self._named, self._what, by=by))
            return
        await super()._record_replaced(by)

    @staticmethod
    def _on_the_host(line: str) -> None:
        log.info("%s", line)


class BotCog(commands.Cog):
    def __init__(self, bot: LeagueBot) -> None:
        self.bot = bot
        # The factory reset's Discord clean-up, which outlives the command. Held so that it
        # is not collected mid-run, asyncio keeping only a weak reference to a task.
        self._clean_up: asyncio.Task | None = None

    # Not named `bot`, which is the cog's handle on the bot itself, nor `bot_…`, which
    # discord.py reserves.
    group = app_commands.Group(
        name="bot",
        description="The bot upon the league's server",
        guild_only=True,
    )

    # ------------------------------------------------------------------
    # /bot init — once per server
    # ------------------------------------------------------------------

    @group.command(
        name="init",
        description="One-time bot setup: register the manager role and channels.",
    )
    @app_commands.describe(
        manager_role="The role a league manager holds.",
        league_admin_role="The role that governs the bot and may undo a league entire.",
        interaction_channel="The channel where bot commands are accepted.",
        log_channel="The channel where calculation logs are posted.",
    )
    @bot_setup_only
    async def handle_bot_init(
        self,
        interaction: discord.Interaction,
        manager_role: discord.Role,
        league_admin_role: discord.Role,
        interaction_channel: discord.TextChannel,
        log_channel: discord.TextChannel,
    ) -> None:
        """Register the bot configuration for this server, once.

        There is no `force`: a second run is refused outright rather than overwriting.
        Each of the four settings has a command of its own now, so the only thing an
        overwrite offered was the chance to reset the others by accident — which is
        precisely what it did to test mode. `/bot pack` frees the claim for a league that
        genuinely means to start again, on this server or another.

        The league admin role is asked for here rather than left to be set afterwards
        because it is the tier that governs the bot: a server initialised without one has
        nobody who may cancel its season, and the refusal every league admin command would
        then give is a worse introduction than one more parameter.

        The roles and the two channels are judged here as well, where no server holds the league
        yet (`init_refusals`, on the interaction's server): `@everyone` as either role, which would
        hand every member that power, and a channel the bot cannot use, naming each permission,
        are refused and nothing is claimed, to the host's log alone, there being no league log
        to write to. Where this server already holds the league the question is answered
        by "runs once" through the change queue and neither is judged.
        The change type's check judges them again, on the payload's server, as the claim is
        taken (`bot_init_change`).
        """
        server_id = interaction.guild_id
        # `bot_setup_only` admits only a member of a server, so there is always one here.
        assert server_id is not None

        league = await self.bot.config_service.get_league_server_id()
        if league is not None and league != server_id:
            await _refuse_on_host(interaction, _ANOTHER_SERVER)
            return

        if self._clean_up is not None and not self._clean_up.done():
            # A new claim would be made while the last reset is still deleting the bot's
            # messages and roles here. Nothing is configured, so the host's log alone. Judged
            # only here: `BotCog._clean_up` is kept in memory on the cog, never in the
            # database the queue reads, so the change type's check cannot ask it again as the
            # change starts.
            await _refuse_on_host(
                interaction,
                "⛔ A factory reset is still cleaning up Discord. Run `/bot init` again once "
                "it has finished.",
            )
            return

        if league is None:
            refusal = await init_refusals(
                guild_of(interaction),
                server_id=server_id,
                league_admin_role_id=league_admin_role.id,
                manager_role_id=manager_role.id,
                interaction_channel_id=interaction_channel.id,
                log_channel_id=log_channel.id,
                drawing=self.bot.image_drawing,
            )
            if refusal is not None:
                await _refuse_on_host(interaction, refusal)
                return

        payload = {
            "server_id": server_id,
            "manager_role_id": manager_role.id,
            "manager_role_name": manager_role.name,
            "league_admin_role_id": league_admin_role.id,
            "league_admin_role_name": league_admin_role.name,
            "interaction_channel_id": interaction_channel.id,
            "log_channel_id": log_channel.id,
        }
        await self.bot.change_queue.ask(
            BOT_INIT, payload, interaction=interaction, what=describe(interaction),
        )

    # ------------------------------------------------------------------
    # The four settings, each a core `Setting` on the change queue
    # ------------------------------------------------------------------

    async def _ask_setting(
        self, interaction: discord.Interaction, kind: str, value: int
    ) -> None:
        """Ask the queue for one of the four `/bot` repair settings (`core/services/settings/bot_settings.py`).

        An unconfigured server is refused here, to the host's log alone, before the change is
        even asked for: there is no log channel of the league's to record a refusal in, and
        there being none is not itself a member's command to refuse through the queue. Every
        other refusal — a channel already doing another job, or already this setting, then a
        channel the bot lacks a permission in that its use needs, and a role that is `@everyone`
        or already one it must be kept apart from — is `Setting.check`'s, run at the ask and again
        as the change starts, and recorded in the league's log channel as any other refusal is. The
        write, the audit entry and the line once it has run are `setting_change`'s and `bot_settings`'s: the change overtakes a stop
        elsewhere on the league's lane, so a stopped job there cannot lock a league out of
        repairing these.
        """
        if await self.bot.config_service.get_server_config() is None:
            await _refuse_on_host(
                interaction, "⛔ This server is not configured yet — run `/bot init` first."
            )
            return
        await self.bot.change_queue.ask(
            kind, {"value": value}, interaction=interaction, what=describe(interaction),
        )

    @group.command(
        name="log-channel",
        description="Change the channel the bot writes its calculation log to.",
    )
    @app_commands.describe(channel="The channel where calculation logs are posted.")
    @bot_setup_only
    async def handle_log_channel(
        self, interaction: discord.Interaction, channel: discord.TextChannel
    ) -> None:
        await self._ask_setting(interaction, "core.setting.log_channel", channel.id)

    @group.command(
        name="interaction-channel",
        description="Change the channel the bot accepts commands in.",
    )
    @app_commands.describe(channel="The channel where bot commands are accepted.")
    @bot_setup_only
    async def handle_interaction_channel(
        self, interaction: discord.Interaction, channel: discord.TextChannel
    ) -> None:
        await self._ask_setting(interaction, "core.setting.interaction_channel", channel.id)

    @group.command(
        name="manager-role",
        description="Change the role a league manager holds.",
    )
    @app_commands.describe(role="The role a league manager holds.")
    @bot_setup_only
    async def handle_manager_role(
        self, interaction: discord.Interaction, role: discord.Role
    ) -> None:
        await self._ask_setting(interaction, "core.setting.manager_role", role.id)

    @group.command(
        name="admin-role",
        description="Change the role that governs the bot and may undo a league entire.",
    )
    @app_commands.describe(role="The role holding the league admin tier.")
    @bot_setup_only
    async def handle_admin_role(
        self, interaction: discord.Interaction, role: discord.Role
    ) -> None:
        """Set the league admin role.

        The one command that can be reached without it. A league configured before the role
        existed holds none, and every league admin command is refused until this has run —
        so it is gated on Discord's Administrator permission alongside the role, as its four
        siblings are, and runs from any channel for the same reason they do.
        """
        await self._ask_setting(interaction, "core.setting.admin_role", role.id)

    # ------------------------------------------------------------------
    # The league's two roles
    # ------------------------------------------------------------------

    async def _set_league_role(
        self,
        interaction: discord.Interaction,
        *,
        column: str,
        role: discord.Role,
        command: str,
        kind: str,
    ) -> None:
        """Shared body of `/bot base-role` and `/bot driver-role`: ask the change queue for one
        of `bot_settings`'s two league role `Setting`s.

        Not `_set_one`, whose commands repair the settings the guards read and so run from
        any channel on the Administrator permission. These are ordinary league manager
        commands, refused once a season's configuration is confirmed.

        The refusals judged here have nothing to do with a value already held, so they are
        judged before the change is even asked for, as `_ask_setting`'s unconfigured-server
        refusal is: the season's configuration being fixed without a gone role to replace
        (`configuration_fixed`), the server not yet configured, and, for the driver role, one
        Discord will not let the bot grant (`role_grant_refusal`). What *is* the queue's —
        the write, the audit entry, the line, and a role already held answered "Nothing
        changed" — is `setting_change`'s and `bot_settings`'s.

        **A role gone from the server may be replaced while it is fixed.** The roles are fixed
        so that no driver is left holding one the season's end will not revoke; nobody holds a
        deleted role, so that reason is spent, and refusing would leave a season unable to open
        a window until it ended. The ask judges this against the server only for its own
        refusal; the setting judges it again as the change starts, and reads the role it
        replaces as it saves, so the payload carries no judgement of the ask's.
        """
        from leaguebot.core.services.settings.bot_settings import season_fixed_refusal
        from leaguebot.core.services.seasons.season_lifecycle_service import configuration_fixed

        season_number = await configuration_fixed(self.bot.db_path)
        config = await self.bot.config_service.get_server_config()
        old_role_id = getattr(config, column) if config is not None else None
        replacing_gone = (
            season_number is not None
            and old_role_id is not None
            and interaction.guild is not None
            and interaction.guild.get_role(old_role_id) is None
        )
        if season_number is not None and not replacing_gone:
            await refuse(
                interaction,
                season_fixed_refusal(command, season_number),
                what=describe(interaction),
            )
            return

        if config is None:
            await _refuse_on_host(
                interaction, "⛔ This server is not configured yet — run `/bot init` first."
            )
            return

        # The driver role is granted at every approval, and the `signup.approve` change
        # only logs a grant Discord refuses. The base role is granted by the league.
        if column == "driver_role_id":
            refusal = role_grant_refusal(
                role,
                stands_for=DRIVER_ROLE_STANDS_FOR,
                remedy="Choose a role of the drivers' own.",
            )
            if refusal is not None:
                await refuse(interaction, f"❌ {refusal}", what=describe(interaction))
                return

        # The raw id, not `guild_of(interaction).id`: the payload is JSON-encoded for the
        # queue's key, and `interaction.guild_id` is already the plain int discord.py gives.
        # The setting's own check reads it to judge the fixed season again, against the
        # server's state as the change starts rather than as it was asked.
        payload: dict[str, Any] = {
            "value": role.id,
            "role_name": role.name,
            "role_mention": role.mention,
            "guild_id": interaction.guild_id,
        }
        await self.bot.change_queue.ask(
            kind, payload, interaction=interaction, what=describe(interaction),
        )

    @group.command(
        name="base-role",
        description="Set the role the league's members hold.",
    )
    @app_commands.describe(role="The role every member of the league holds.")
    @league_manager_only
    async def handle_base_role(
        self, interaction: discord.Interaction, role: discord.Role
    ) -> None:
        """Set the base role: who the league's members are.

        Where the signup module is enabled it decides who may see the signup channel, and
        is the role the opening of signups calls upon.
        """
        await self._set_league_role(
            interaction,
            column="base_role_id",
            role=role,
            command="/bot base-role",
            kind="core.setting.base_role_id",
        )

    @group.command(
        name="driver-role",
        description="Set the role the league's drivers hold.",
    )
    @app_commands.describe(
        role="The role granted when a signup is approved, and taken back when the driver leaves."
    )
    @league_manager_only
    async def handle_driver_role(
        self, interaction: discord.Interaction, role: discord.Role
    ) -> None:
        """Set the driver role: who the league's drivers are.

        Granted when a signup is approved, and revoked whenever the driver returns to Not
        Signed Up. It is granted to a person, not applied to a place, so it touches no
        channel.
        """
        await self._set_league_role(
            interaction,
            column="driver_role_id",
            role=role,
            command="/bot driver-role",
            kind="core.setting.driver_role_id",
        )

    # ------------------------------------------------------------------
    # /bot hub-channel — the hub
    # ------------------------------------------------------------------

    @group.command(
        name="hub-channel",
        description="Set the channel every member of the league uses the bot from.",
    )
    @app_commands.describe(channel="The channel to hold the hub's panel.")
    @league_manager_only
    async def handle_hub_channel(
        self, interaction: discord.Interaction, channel: discord.TextChannel
    ) -> None:
        """Point the hub at *channel*: ask the change queue for `bot_settings.hub_channel_setting`.

        The channel already doing another job, or already the hub, is judged here first, so a
        manager re-running it for the hub's own value still reads "Nothing was changed". What the
        bot holds in the channel (`HUB_NEEDS`) is not judged here: it is the setting's own
        `check`, which the queue runs at the ask and again as the change starts, straight after
        the in-use refusal. The unconfigured-server refusal is judged here and by the `check`
        as well, since a change queued ahead of this one might have claimed the channel for
        something else, or left the server unconfigured, since it was asked; what follows the
        save is `setting_change`'s and `bot_settings`'s.
        """
        from leaguebot.core.services.settings.channel_registry_service import ChannelUse, find_channel_use, refusal

        use = await find_channel_use(
            self.bot.db_path, channel.id, channel_uses_read=self.bot.channel_uses_read
        )
        if use is not None:
            await refuse(
                interaction,
                refusal(channel.mention, use, same_setting=(use == ChannelUse("hub"))),
                what=describe(interaction),
            )
            return

        if await self.bot.config_service.get_server_config() is None:
            await _refuse_on_host(
                interaction, "⛔ This server is not configured yet — run `/bot init` first."
            )
            return

        await self.bot.change_queue.ask(
            "core.setting.hub_channel_id",
            {"value": channel.id, "guild_id": interaction.guild_id},
            interaction=interaction, what=describe(interaction),
        )

    # ------------------------------------------------------------------
    # /bot pack — ready the bot for another server
    # ------------------------------------------------------------------

    @group.command(
        name="pack",
        description="Free the bot from this server so the league can move to another.",
    )
    @league_admin_only
    @_after_the_catch_up
    async def handle_pack(self, interaction: discord.Interaction) -> None:
        """Offer the admin a private panel to free this server, and clear nothing until its button.

        The refusals for a job in the queue and for a current season, the job judged first (by
        `pack_service`, which hands back the one that applies), come at once, read-only, with no
        panel to press. Otherwise the panel names what the pack clears and what it keeps,
        ends "**This cannot be undone.**", and offers "📦 Pack" beside "Keep it", lapsing after
        two minutes; its own open note, asked of the queue as it is posted, is the one change the
        pack passes over (`pack_service`). The press carries the pack out (`_pack`).
        """
        what = describe(interaction)
        refusal = await pack_service.what_stops_a_pack(self.bot.db_path)
        if refusal is not None:
            await refuse(interaction, _pack_refusal(refusal), what=what)
            return

        view = _ConfirmPackView(
            cog=self,
            change_queue=self.bot.change_queue,
            output_router=self.bot.output_router,
            member=interaction.user,
            what=what,
            confirm_label="📦 Pack",
            again="Run `/bot pack` again",
            about="bot.pack",
        )
        await _offer_panel(
            interaction,
            view,
            "⚠️ **Free this server?** The bot stops serving it: the four bot settings, the base "
            "and driver roles, the team roles, the hub and signup channels, the signup wizards, "
            "undelivered messages and scheduled jobs are cleared, and `/bot init` on another "
            "server claims it. Every driver, past seasons, the team list, points configurations "
            "and module settings are kept. **This cannot be undone.**",
        )

    async def _pack(
        self, press: discord.Interaction, *, what: str, passing_over: list[str]
    ) -> bool:
        """Clear everything tied to this server, keep the league, and free the claim; whether it
        went through. *press* is the press of the panel's button, already answered, and *what*
        the command as the log names it, which a press does not carry. *passing_over* is the key
        its panel's open note was asked under (see `pack_service`).

        The log is written *before* the pack, because the pack clears the log channel. The
        refusals for a job in the queue and for a current season, the job judged first, are
        therefore asked first, read-only, so that the log does not announce a pack that will not
        happen; the service asks again inside its own transaction, and the rare season or change
        set up between the two is recorded as a refusal.

        The line is written as the pack begins, so it says the pack is under way and what it
        will clear, never that it is done: once the pack has run there is no log channel to
        say so in. A fault inside the pack's transaction is rolled back with the
        configuration intact, so its failure line still reaches the log channel; a fault after
        the commit (cancelling the scheduler's jobs, clearing the in-memory state) finds no
        configuration and is recorded in the host's log alone.
        """
        refusal = await pack_service.what_stops_a_pack(
            self.bot.db_path, passing_over=passing_over
        )
        if refusal is not None:
            await refuse(press, _pack_refusal(refusal), what=what)
            return False

        # The press was answered as the panel closed; where Discord refused that edit it was not.
        if not press.response.is_done():
            await press.response.defer(ephemeral=True)
        await self.bot.output_router.post_log(
            f"{member_named(press.user.display_name, press.user.id)} | /bot pack | Pack under way\n"
            f"  Clearing the four bot settings, the base and driver roles, the team roles, "
            f"the hub and signup channels, the signup wizards, undelivered messages and "
            f"scheduled jobs. The bot will no longer serve this server; `/bot init` on "
            f"another claims it."
        )
        try:
            result = await pack_service.pack(
                self.bot.db_path,
                self.bot.scheduler_service,
                self.bot.in_memory_state_cleared,
                self.bot.change_queue,
                bot_packed=self.bot.bot_packed,
                actor_id=press.user.id,
                actor_name=str(press.user),
                now=self.bot.change_queue.now(),
                passing_over=passing_over,
            )
        except pack_service.PackRefused as refused:
            await refuse(press, _pack_refusal(refused), what=what)
            return False

        await press.followup.send(
            "✅ The bot no longer serves this server.\n"
            f"Cleared: the four bot settings, the base role and the driver role, "
            f"**{result.team_roles}** team role(s), the hub channel, the signup channel, "
            f"**{result.wizards}** signup wizard(s), "
            f"**{result.queued_messages}** undelivered message(s) and "
            f"**{result.scheduled_jobs}** scheduled job(s).\n"
            "Kept: every driver, past seasons, the team list, points configurations and "
            "module settings.\n"
            "Run `/bot init` on the league's new server to claim it. The bot's messages "
            "stay on this server, and their buttons now refuse.",
            ephemeral=True,
        )
        log.info("/bot pack by %s: %s", press.user, result)
        return True

    # ------------------------------------------------------------------
    # /bot factory-reset — return the bot to a fresh install
    # ------------------------------------------------------------------

    async def _refuse_factory_reset(
        self, interaction: discord.Interaction, reply: str, *, what: str
    ) -> None:
        """Refuse a factory reset: recorded in the log channel where a server configuration
        exists, in the host's log alone where none does (a clean-up still running after a reset
        has wiped it, or a bot never set up). Decided from the configuration, never from
        `log_channel_id`, as `channel_guard` decides.
        """
        if await self.bot.config_service.get_server_config() is None:
            await _refuse_on_host(interaction, reply)
        else:
            await refuse(interaction, reply, what=what)

    @group.command(
        name="factory-reset",
        description="Server owner only: back up, then erase the league and the bot's posts.",
    )
    @server_owner_only
    @_after_the_catch_up
    async def handle_factory_reset(self, interaction: discord.Interaction) -> None:
        """Offer the owner a private panel to erase the league, and erase nothing until its button.

        The refusal for a clean-up still under way comes at once, with no panel to press.
        Otherwise the panel names what the reset erases, ends "**This cannot be undone.**", and
        offers "💥 Erase everything" beside "Keep it", lapsing after two minutes; its own open
        note is asked of the queue as it is posted. The press carries the reset out
        (`_factory_reset`).
        """
        what = _FACTORY_RESET
        if self._clean_up is not None and not self._clean_up.done():
            await self._refuse_factory_reset(
                interaction,
                "⛔ A factory reset is still cleaning up Discord. Wait for it to finish.",
                what=what,
            )
            return

        view = _ConfirmFactoryResetView(
            cog=self,
            change_queue=self.bot.change_queue,
            output_router=self.bot.output_router,
            member=interaction.user,
            what=what,
            confirm_label="💥 Erase everything",
            again="Run `/bot factory-reset` again",
            about="bot.factory-reset",
        )
        await _offer_panel(
            interaction,
            view,
            "⚠️ **Erase the league entire?** A backup of the bot's databases is taken on the "
            "host first. Then the league is erased: every season and driver, every team but "
            "Reserve, every setting and every scheduled job, and the bot serves no server; the "
            "channels and messages it made on this server are deleted. **This cannot be "
            "undone.**",
        )

    async def _factory_reset(self, press: discord.Interaction, *, what: str) -> bool:
        """Back up, wipe, and clean Discord — in that order, and never the second without the
        first — and say whether the league was erased. See
        `leaguebot.core.services.upkeep.factory_reset_service`.

        *press* is the press of the panel's button, already answered, and *what* the command as
        the log names it, which a press does not carry. A clean-up begun since the panel was
        offered refuses it, as it refused the command.

        Only the server the command is given in is cleaned. A bot that was packed and not
        yet claimed may still hold the ids of another server's channels, and the owner of
        this one has no say over that one.

        No `/driver` swap follows: where test mode is on, the reply says the commands show
        correctly once the bot is restarted.
        """
        if self._clean_up is not None and not self._clean_up.done():
            await self._refuse_factory_reset(
                press,
                "⛔ A factory reset is still cleaning up Discord. Wait for it to finish.",
                what=what,
            )
            return False

        # The press was answered as the panel closed; where Discord refused that edit it was not.
        if not press.response.is_done():
            await press.response.defer(ephemeral=True)
        db_path = self.bot.db_path
        scheduler = self.bot.scheduler_service

        try:
            with scheduler.paused():
                backup = factory_reset_service.take_backup(
                    db_path, scheduler.jobstore_path, now=self.bot.change_queue.now()
                )
        except backup_service.BackupFault as exc:
            # A copy, a write or a check that failed is a fault in the bot, not a refusal, and
            # nothing has been erased: the reply says so without naming the error.
            await report_failure(
                press,
                exc,
                what=what,
                outcome="Nothing was erased: the backup could not be taken.",
            )
            return False

        # Read before the wipe takes the configuration: the reply names the restart `/driver` needs
        # where test mode is on, no swap following a reset.
        config = await self.bot.config_service.get_server_config()
        test_mode_on = config is not None and config.test_mode_active
        targets = await factory_reset_service.gather_targets(
            db_path, setting_channels_read=self.bot.setting_channels_read
        )
        # The wipe takes the configuration and with it any way to find the log channel, so
        # where the closing line goes is learned now.
        log_channel = await self.bot.output_router.log_destination()
        await factory_reset_service.wipe(
            db_path, scheduler, self.bot.in_memory_state_cleared, self.bot.change_queue
        )
        log.warning(
            "/bot factory-reset by %s (id=%s): the league was erased; backup at %s",
            press.user, press.user.id, backup.database,
        )

        progress = await _open_progress(press.user)
        where = "in a direct message to you" if progress is not None else "in the host's log"
        await press.followup.send(
            "✅ The bot is back to a fresh install, and serves no server.\n"
            f"A backup was taken first, as `{backup.database.name}`"
            + (f" and `{backup.jobstore.name}`" if backup.jobstore is not None else "")
            + ", beside the live database on the host; restoring it is the host's job.\n"
            f"The bot's channels and messages on this server are being deleted now. That "
            f"can take a long while, and progress is reported {where}."
            + (f"\n{_DRIVER_RESTART}" if test_mode_on else ""),
            ephemeral=True,
        )

        async def report(text: str) -> None:
            log.info("factory reset: %s", text.splitlines()[0])
            if progress is not None:
                try:
                    await progress.edit(content=text)
                except discord.HTTPException:
                    log.warning("factory reset: the progress message could not be edited")

        # A command runs on a bot that has logged in, which is when it has a user.
        assert self.bot.user is not None
        bot_user_id = self.bot.user.id
        who = member_named(press.user.display_name, press.user.id)

        async def conclude(text: str) -> None:
            await _close_progress(press.user, progress, text)

        async def close(ending: str, detail: str) -> None:
            await self._post_closing_line(log_channel, who, ending, detail)

        # With no report: the league's database has been wiped and the clean-up's own closing
        # line is the one line it leaves, so a fault it does not catch goes to the host's log.
        self._clean_up = start_background(
            _clean_up(
                press.guild,
                bot_user_id,
                targets,
                report,
                conclude,
                close,
                now=self.bot.change_queue.now(),
            ),
            name="factory reset clean-up",
        )
        return True

    async def _post_closing_line(
        self, log_channel: int | None, who: str, ending: str, detail: str
    ) -> None:
        """Leave the one line a factory reset leaves in the log channel, once its clean-up ends.

        Posted to *log_channel*, found before the wipe, with no retry row and no notice in the
        interaction channel (see `OutputRouter.post_log`): the fresh database belongs to a bot
        serving no server. Where there was no log channel, or it takes no line, the line goes to
        the host's log instead.
        """
        line = (
            f"{who} | /bot factory-reset | {ending}\n"
            "  Erased: the league's database and its scheduled jobs, after a backup was "
            f"taken.\n  {detail}"
        )
        if log_channel is not None and await self.bot.output_router.post_log(
            line, channel=log_channel
        ):
            return
        log.warning("factory reset: the closing line could not be posted:\n%s", line)


async def _clean_up(
    guild, bot_user_id: int, targets, report, conclude, close, *, now: datetime
) -> None:
    """Run the clean-up, and say so where something it did not expect stops it.

    *report* carries progress alone. However it ends, *conclude(text)* is awaited once with the
    closing report to the owner, then *close(ending, detail)* once, to leave the reset's closing
    line: after the clean-up, so that its deletions leave the line standing. *close* runs even
    where *conclude* raises, a fault that is not Discord's refusal (a dropped connection) among
    them: the closing line is the reset's one audit record. *now* is the moment the clean-up
    judges a message's age by.

    A clean-up that stops part-way is caught whatever the fault, logged on the host in full, and
    said so in the closing report and the closing line, which a reset that ends in silence would
    not. The closing report names the step it stopped at, read from the last progress text the
    clean-up reported, and the kind of fault in plain words (`describe_fault`), never the
    exception's own text, as for any command's failure; the exception goes to the host's log.
    """
    step: list[str] = []

    async def tracked(text: str) -> None:
        found = re.search(r"\bnow (.+?)\.\n", text)
        if found is not None:
            step[:] = [found.group(1)]
        await report(text)

    try:
        outcome = await factory_reset_service.clean_discord(
            guild, bot_user_id, targets, tracked, now=now
        )
    except Exception as exc:  # noqa: BLE001 — the last report must say it stopped
        log.exception("factory reset: the Discord clean-up stopped")
        # The owner's closing report and the log channel's line both say the kind of
        # fault only, the detail staying in the host's log.
        at = f" while {step[0]}" if step else ""
        try:
            await conclude(
                f"⛔ Factory reset: the Discord clean-up stopped{at} — {describe_fault(exc)}."
            )
        finally:
            await close(
                "Clean-up stopped part-way",
                f"Discord: the clean-up stopped: {describe_fault(exc)}.",
            )
        return
    detail = (
        f"Discord: {outcome.channels_deleted} channel(s) and "
        f"{outcome.messages_deleted} message(s) deleted."
    )
    if outcome.faults:
        detail += "\n  " + "\n  ".join(outcome.faults)
    try:
        await conclude(factory_reset_service.finished_report(outcome))
    finally:
        await close(
            "Clean-up finished with faults" if outcome.faults else "Clean-up finished", detail
        )


async def _open_progress(user: discord.User | discord.Member) -> discord.Message | None:
    """The direct message the clean-up edits as it goes, or None where DMs are closed.

    Off the change queue, as the clean-up it reports on is (`clean_discord`): the message is the
    reply to the owner's own command, not a post to the league, and the reset empties the database
    the queue lives in, so there is nothing to hold a refusal for Retry and Discard. A refusal is
    logged on the host and the progress goes to the log alone.
    """
    try:
        return await user.send("🧹 Factory reset: starting the Discord clean-up.")
    except discord.HTTPException:
        log.warning("factory reset: could not message %s; progress goes to the log only", user)
        return None


async def _close_progress(
    user: discord.User | discord.Member, progress: discord.Message | None, text: str
) -> None:
    """Tell the owner how the clean-up ended, as a new direct message, and remove the progress.

    Off the change queue, as `_open_progress` is, for the same reason: this is the reply to the
    owner's own command. Discord does not notify on an edit, so a clean-up of many minutes would
    end unannounced were its result only edited into the progress message; a new message notifies.

    The constraints, which a later reader might tune away:

    - The first line of *text* goes to the host's log at INFO, whatever else happens.
    - Where *progress* is None (the owner's direct messages were refused at the start), that is
      all: no new message is tried.
    - The new message is sent first, and the progress message deleted only once it is sent, so
      that a failure between the two never leaves the owner with neither.
    - Where the new message is refused, *text* is edited into the progress message instead and
      that message is kept; where that edit is refused too, only the host's log has it.
    - Where the progress message cannot be deleted, it is left, with a warning on the host. The
      owner having deleted it already (`NotFound`) is no fault and is not warned of.
    """
    log.info("factory reset: %s", text.splitlines()[0])
    if progress is None:
        return
    try:
        await user.send(text)
    except discord.HTTPException:
        log.warning(
            "factory reset: could not message %s the closing report; "
            "it goes into the progress message",
            user,
        )
        try:
            await progress.edit(content=text)
        except discord.HTTPException:
            log.warning("factory reset: the progress message could not be edited")
        return
    try:
        await progress.delete()
    except discord.NotFound:
        pass  # the owner deleted it already
    except discord.HTTPException:
        log.warning("factory reset: the progress message could not be deleted")


def _queue_refusal(job_id: int, stopped: bool, lane: str = LEAGUE_LANE) -> str:
    """Why pack will not run while a lane holds a job, naming the job it would wait on and the
    lane it is on: the queue (the league's), or the turns in a conversation's channel."""
    where = lane_name(lane)
    if stopped:
        return (
            f"⛔ The bot does not leave a server while a lane holds a job: job #{job_id} on "
            f"{where} is stopped. A league manager or admin can press Retry on its notice in "
            f"the log channel, or a league admin Discard, and then pack again."
        )
    return (
        f"⛔ The bot does not leave a server while a lane holds a job: job #{job_id} on "
        f"{where} is still to run. Let it finish, then pack again."
    )


def _pack_refusal(refused: pack_service.PackRefused) -> str:
    """The words for the refusal the pack service handed back: the job's, or the season's. The
    service decides which applies (the job first); this only words it."""
    if refused.job_id is not None:
        return _queue_refusal(refused.job_id, refused.stopped, refused.lane)
    if refused.season_number is not None:
        return _current_season_refusal(refused.season_number, refused.stage)
    raise AssertionError("PackRefused with neither a job nor a season")


def _season_ending(stage: SeasonStage | None) -> str:
    """The sentence that ends a pack's season refusal: the one command that ends a season at
    *stage*, as the season commands themselves admit it, and for a season with no stage (a
    damaged database alone gives one) no command, as none is known to work."""
    if stage in ABORT_STAGES:
        return "Abort it with `/season abort` first."
    if stage in CANCEL_BEFORE_RACED_STAGES:
        return "Cancel it with `/season cancel` first."
    if stage in ONGOING_STAGES:
        return (
            "Complete it with `/season complete` once every round is finished, or cancel it "
            "with `/season cancel`, first."
        )
    if stage is SeasonStage.PENDING_COMPLETION:
        return "Complete it with `/season complete` first."
    return "End it first."


def _current_season_refusal(season_number: int, stage: SeasonStage | None) -> str:
    """Why pack will not run while the league has a current season: it names the season and
    its stage, then the one command that ends it there (`_season_ending`)."""
    return (
        f"⛔ Season {season_number} is under way (stage: {stage_label(stage)}), so the bot "
        f"cannot leave this server. {_season_ending(stage)}"
    )
