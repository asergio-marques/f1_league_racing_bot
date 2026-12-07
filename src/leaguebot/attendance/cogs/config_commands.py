"""`ConfigCommands`: the `/attendance config` subgroup, the settings and `show`.

Each of the eight settings asks the change queue to set it (`_ask_setting`), the setting's check
judging every refusal; `show` only reads. The three penalties ask first where the change would
recalculate the season (`_ask_penalty`): the attendance service says whether and what the panel
says (`penalty_change_confirmation`), and the cog only shows it.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable

import discord
from discord import app_commands

from leaguebot.attendance.cogs.attendance_group import (
    AFTER_THE_CATCH_UP,
    CONFIG_GROUP,
    AttendanceSubgroup,
)
from leaguebot.attendance.services.settings.attendance_settings import KINDS
from leaguebot.attendance.services.settings.penalty_recalculation import (
    penalty_change_confirmation,
)
from leaguebot.core.utils.channel_guard import league_manager_only, changes_nothing
from leaguebot.framework.services.posting.one_shot_view import OneShotView
from leaguebot.framework.services.posting.output_router import OutputRouter
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.framework.utils.interaction_errors import describe
from leaguebot.framework.utils.log_lines import record_abandoned, refuse
from leaguebot.utils.messages import chunk_message


class _ConfirmPenaltyChangeView(OneShotView):
    """The private panel a penalty command asks with, where the change recalculates the season.

    **✅ Apply** closes the panel and asks the change, which judges again when it runs, so what
    the panel named is advisory; **✖ Cancel** and a lapse change nothing, are recorded, and close
    it in place (`OneShotView`). Only the manager who ran the command may press either.
    """

    def __init__(
        self,
        *,
        member: discord.abc.User,
        change_queue: ChangeQueue,
        output_router: OutputRouter,
        what: str,
        command: str,
        ask: Callable[[discord.Interaction], Awaitable[None]],
    ) -> None:
        self._ask = ask
        self._actor_id = member.id
        self._command_what = what
        self._standing = (
            f"The penalty is unchanged. Run `/attendance config {command}` again to change it."
        )
        super().__init__(
            change_queue=change_queue,
            output_router=output_router,
            member=member,
            what=what,
            lapse_detail=self._standing,
        )

    @discord.ui.button(label="✅ Apply", style=discord.ButtonStyle.primary)
    async def apply(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id != self._actor_id:
            await refuse(interaction, "⛔ Not your action.", what=describe(interaction, button))
            return
        if not await self.claim(interaction):
            return
        await self.close(interaction, "✅ Confirmed. The outcome follows.")
        await self._ask(interaction)

    @discord.ui.button(label="✖ Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id != self._actor_id:
            await refuse(interaction, "⛔ Not your action.", what=describe(interaction, button))
            return
        if not await self.claim(interaction):
            return
        await self.close(interaction, f"✖ Cancelled. {self._standing}")
        await record_abandoned(
            interaction.client, interaction.user, what=self._command_what, lapsed=False,
            detail=self._standing,
        )


class ConfigCommands(AttendanceSubgroup):
    config = CONFIG_GROUP

    async def _ask_setting(
        self, interaction: discord.Interaction, command: str, value: int | None,
        *, what: str | None = None,
    ) -> None:
        """Ask the change queue to set the setting *command* names to *value*: a threshold's 0,
        which disables it, is asked as None.

        The setting's check judges every refusal, in the words the command has always used, as it
        is asked and again as the change starts (`attendance_settings`), so a command holds no
        rule of its own. The queue's acknowledgement is the command's response, so nothing is
        deferred; it writes the value, its `ATTENDANCE_CONFIG_SET` entry and its log line in one
        save, and answers and logs after it. *what* names the command where *interaction* is a
        press of a panel it opened.
        """
        await self.bot.change_queue.ask(
            KINDS[command], {"value": value}, interaction=interaction,
            what=what or describe(interaction),
        )

    async def _ask_penalty(
        self, interaction: discord.Interaction, command: str, value: int
    ) -> None:
        """Ask the change queue to set the penalty *command* names to *value*, asking the manager
        first on a private ✅ Apply / ✖ Cancel panel where the change recalculates the season.

        The attendance service decides whether the panel is owed and what it says
        (`penalty_change_confirmation`); a text too long for one message goes in as many as it
        needs, the buttons on the last, which is the one the panel closes in place.
        """
        text = await penalty_change_confirmation(self.bot.db_path, command, value)
        if text is None:
            await self._ask_setting(interaction, command, value)
            return
        what = describe(interaction)

        async def apply(pressed: discord.Interaction) -> None:
            await self._ask_setting(pressed, command, value, what=what)

        view = _ConfirmPenaltyChangeView(
            member=interaction.user,
            change_queue=self.bot.change_queue,
            output_router=self.bot.output_router,
            what=what,
            command=command,
            ask=apply,
        )
        *earlier, last = chunk_message(text)
        if not earlier:
            await interaction.response.send_message(last, view=view, ephemeral=True)
            view.bind(interaction.edit_original_response)
            return
        await interaction.response.send_message(earlier[0], ephemeral=True)
        for part in earlier[1:]:
            await interaction.followup.send(part, ephemeral=True)
        posted = await interaction.followup.send(last, view=view, ephemeral=True, wait=True)
        view.bind(posted.edit)

    # ── /attendance config rsvp-notice ────────────────────────────────────

    @config.command(
        name="rsvp-notice",
        description="Set how many days before the race to send the first RSVP notice.",
    )
    @app_commands.describe(days="Number of days before the race for the RSVP notice (≥ 1)")
    @league_manager_only
    @AFTER_THE_CATCH_UP
    async def config_rsvp_notice(
        self, interaction: discord.Interaction, days: int
    ) -> None:
        await self._ask_setting(interaction, "rsvp-notice", days)

    # ── /attendance config rsvp-last-notice ───────────────────────────────

    @config.command(
        name="rsvp-last-notice",
        description="Set hours before the race for the last RSVP reminder (0 = disabled).",
    )
    @app_commands.describe(hours="Hours before the race for the last notice (0 to disable)")
    @league_manager_only
    @AFTER_THE_CATCH_UP
    async def config_rsvp_last_notice(
        self, interaction: discord.Interaction, hours: int
    ) -> None:
        await self._ask_setting(interaction, "rsvp-last-notice", hours)

    # ── /attendance config rsvp-deadline ──────────────────────────────────

    @config.command(
        name="rsvp-deadline",
        description="Set the RSVP deadline in hours before the race.",
    )
    @app_commands.describe(hours="Hours before the race when RSVPs close")
    @league_manager_only
    @AFTER_THE_CATCH_UP
    async def config_rsvp_deadline(
        self, interaction: discord.Interaction, hours: int
    ) -> None:
        await self._ask_setting(interaction, "rsvp-deadline", hours)

    # ── /attendance config no-rsvp-penalty, absent-penalty, no-show-penalty ──

    @config.command(
        name="no-rsvp-penalty",
        description="Set the point penalty for failing to RSVP.",
    )
    @app_commands.describe(points="Penalty points (≥ 0)")
    @league_manager_only
    @AFTER_THE_CATCH_UP
    async def config_no_rsvp_penalty(
        self, interaction: discord.Interaction, points: int
    ) -> None:
        await self._ask_penalty(interaction, "no-rsvp-penalty", points)

    @config.command(
        name="absent-penalty",
        description="Penalty for absent drivers without ACCEPTED RSVP (stacks with no-RSVP penalty for NO_RSVP drivers).",
    )
    @app_commands.describe(points="Penalty points (≥ 0)")
    @league_manager_only
    @AFTER_THE_CATCH_UP
    async def config_absent_penalty(
        self, interaction: discord.Interaction, points: int
    ) -> None:
        await self._ask_penalty(interaction, "absent-penalty", points)

    @config.command(
        name="no-show-penalty",
        description="Penalty for a driver who RSVP'd ACCEPTED but did not attend.",
    )
    @app_commands.describe(points="Penalty points (≥ 0)")
    @league_manager_only
    @AFTER_THE_CATCH_UP
    async def config_no_show_penalty(
        self, interaction: discord.Interaction, points: int
    ) -> None:
        await self._ask_penalty(interaction, "no-show-penalty", points)

    # ── /attendance config autosack ────────────────────────────────────────

    @config.command(
        name="autosack",
        description="Set the cumulative no-show threshold that triggers auto-sack (0 = disabled).",
    )
    @app_commands.describe(points="Cumulative threshold for auto-sack (0 to disable)")
    @league_manager_only
    @AFTER_THE_CATCH_UP
    async def config_autosack(
        self, interaction: discord.Interaction, points: int
    ) -> None:
        await self._ask_setting(interaction, "autosack", None if points == 0 else points)

    # ── /attendance config autoreserve ────────────────────────────────────

    @config.command(
        name="autoreserve",
        description="Set the cumulative threshold that triggers auto-reserve (0 = disabled).",
    )
    @app_commands.describe(points="Cumulative threshold for auto-reserve (0 to disable)")
    @league_manager_only
    @AFTER_THE_CATCH_UP
    async def config_autoreserve(
        self, interaction: discord.Interaction, points: int
    ) -> None:
        await self._ask_setting(interaction, "autoreserve", None if points == 0 else points)

    # ── /attendance config show ────────────────────────────────────────────

    @config.command(
        name="show",
        description="Show the current attendance configuration for this server.",
    )
    @league_manager_only
    @changes_nothing
    async def config_show(self, interaction: discord.Interaction) -> None:
        if not await self._module_gate(interaction, record=False):
            return

        cfg = await self.bot.attendance_service.get_config()
        if cfg is None:
            await interaction.response.send_message(
                "\u274c No attendance configuration found. Enable the module first.",
                ephemeral=True,
            )
            return

        def _fmt_opt(value: int | None) -> str:
            return str(value) if value is not None else "disabled"

        lines = [
            "**Attendance Configuration**",
            "",
            "**Timing**",
            f"  RSVP notice: **{cfg.rsvp_notice_days}** day(s) before race",
            f"  Last reminder: **{cfg.rsvp_last_notice_hours}** hr(s) before race"
            + (" *(disabled)*" if cfg.rsvp_last_notice_hours == 0 else ""),
            f"  RSVP deadline: **{cfg.rsvp_deadline_hours}** hr(s) before race",
            "",
            "**Penalties**",
            f"  No-RSVP: **{cfg.no_rsvp_penalty}** pt(s)",
            f"  Absent penalty: **{cfg.absent_penalty}** pt(s)",
            f"  No-show (ACCEPTED + absent): **{cfg.no_show_penalty}** pt(s)",
            "",
            "**Auto-actions**",
            f"  Auto-reserve threshold: **{_fmt_opt(cfg.autoreserve_threshold)}**",
            f"  Auto-sack threshold: **{_fmt_opt(cfg.autosack_threshold)}**",
        ]
        await interaction.response.send_message("\n".join(lines), ephemeral=True)
