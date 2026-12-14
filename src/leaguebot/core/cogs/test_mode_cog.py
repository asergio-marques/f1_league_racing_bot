"""TestModeCog — /test-mode command group.

Provides subcommands for system-level testing without waiting for the real
APScheduler triggers:

  /test-mode toggle            — enable or disable test mode (state persists), a change on
                                 the change queue
  /test-mode nationality       — toggle whether the signup wizard asks a fake driver's
                                 nationality
  /test-mode advance           — immediately execute the next pending phase
  /test-mode review            — show season/round/phase status summary (ephemeral)
  /test-mode set-former-driver — set or clear a driver's former-driver flag
  /test-mode roster …          — create, list and remove fake drivers; `sign-up-bulk` also signs
                                 a pasted list up and approves it, the one place a fake driver's
                                 signup is made for it, and only while signups are open
  /test-mode backup …          — save the whole database, and put it back
  /test-mode purge [channel]   — delete the bot's own old messages, sparing every post it still
                                 relies on: previewed first, then confirmed

A module's own test tool sits under that module's group, not here, and is test mode's all the
same: `/attendance test rsvp` sets the RSVP status of fake drivers. `/test-mode roster
sign-up-bulk` is the one exception: it sits here because it creates the roster's drivers, and
signup's part is handed to signup through the two hooks `fake_signups_ready_read` and
`fake_signups_approved`, and which accounts hold a signup, which the add, remove and clear
commands and both imports judge by, through `signed_up_read` (architecture.md, "What each part
may do" and "How modules and core fit together").

Every command here is a league admin's — the core specification places the whole of test
mode at that tier, backup and restore no more than the rest — and is given in the
interaction channel.
Every command but toggle additionally requires test mode to be active. Toggle itself is
refused outside a season's Configuration, and to *enable* test mode while the server holds real
drivers.
"""

from __future__ import annotations

import asyncio
import functools
import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from leaguebot.core.services.drivers.driver_reference import (
    NO_DRIVER,
    driver_choices,
    reference_name,
    resolve_driver,
)
from leaguebot.core.services.test_mode.driver_commands import COMMANDS_NAMED
from leaguebot.core.services.test_mode.test_mode_settings import NOT_IN_TEST_MODE
from leaguebot.core.services.test_mode.test_roster_sign_up_change import (
    TEST_ROSTER_SIGN_UP_BULK,
    sign_up_payload,
)
from leaguebot.core.services.test_mode.test_roster_changes import (
    TEST_ROSTER_ADD,
    TEST_ROSTER_ADD_BULK,
    TEST_ROSTER_CLEAR,
    TEST_ROSTER_REMOVE,
    bulk_payload,
)
from leaguebot.core.services.test_mode import test_mode_purge
from leaguebot.core.services.test_mode.test_mode_former_driver_change import TEST_MODE_FORMER_DRIVER
from leaguebot.core.services.test_mode.test_mode_purge_change import ALL as _PURGE_ALL
from leaguebot.core.services.test_mode.test_mode_purge_change import KIND as _PURGE_KIND
from leaguebot.core.services.test_mode.test_mode_toggle_change import TEST_MODE_TOGGLE
from leaguebot.core.services.test_mode.test_mode_service import (
    PhaseEntry,
    build_review_summary,
    AdvanceStatus,
    advance_next_step,
)
from leaguebot.core.services.upkeep import backup_service, restore_staging
from leaguebot.framework.utils.autocomplete import bounded_autocomplete
from leaguebot.framework.utils.catch_up_gate import after_the_catch_up
from leaguebot.core.utils.channel_guard import league_admin_only, changes_nothing
from leaguebot.core.utils.input_validator import parse_user_id
from leaguebot.framework.utils.interaction_errors import describe, describe_form, report_failure
from leaguebot.framework.utils.league_bot import LeagueBot
from leaguebot.utils.messages import chunk_message, paginate_fenced
from leaguebot.framework.utils.league_server import LeagueModal, guild_of
from leaguebot.framework.services.posting.one_shot_view import OneShotView
from leaguebot.framework.utils.log_lines import record_abandoned, refuse
from leaguebot.core.utils.roster_import import format_roster_errors as _format_roster_errors
from leaguebot.core.utils.roster_import import (
    format_sign_up_errors as _format_sign_up_errors,
    parse_roster_csv,
    parse_sign_up_csv,
)

#: How the restore names itself in its lines.
_BACKUP_RESTORE = "`/test-mode backup restore`"
#: The staged reply's sentence: once staged, the bot takes nothing until it is restarted.
_TAKES_NOTHING = (
    "Until it is restarted, the bot takes nothing: every command, button and form is refused, "
    "and no timed work runs."
)
#: Why the press is refused where the change in hand outlasted the wait.
_NOT_STILL = (
    "a change in hand did not finish within a minute; nothing was restored, and the bot carries on."
)
#: What a failed staging that left nothing staged says became of the restore.
_CARRIES_ON = "Nothing was restored, and the bot carries on as before."
#: What a failed staging that left a staged file it could not remove says, and what to do next.
_STAYS_STILL = (
    "Nothing was restored, but a staged file could not be removed, so the bot takes nothing "
    "until it is restarted. Restart the bot: as it starts it discards the staged file, restores "
    "nothing and carries on as before."
)


def _fault_of(outcome: restore_staging.RestoreOutcome) -> backup_service.BackupFault:
    """The fault a failed staging carries, which `FAILED_RESUMED` and `FAILED_STILL` always do."""
    if outcome.fault is None:
        raise ValueError(f"a {outcome.kind.name} staging carries its fault")
    return outcome.fault


#: How the purge names itself in its lines.
_PURGE = "`/test-mode purge`"

#: What the typed text is clipped to where a refusal names it.
_TEXT_SHOWN = 100

#: Waits for the catch-up after a restart before a command answered off the change queue acts.
_after_the_catch_up = after_the_catch_up(lambda cog: cog.bot.change_queue)


if TYPE_CHECKING:
    from leaguebot.framework.services.posting.output_router import OutputRouter
    from leaguebot.framework.services.queue.change_queue import ChangeQueue

log = logging.getLogger(__name__)


class TestModeCog(commands.Cog):
    def __init__(self, bot: LeagueBot) -> None:
        self.bot = bot

    # ------------------------------------------------------------------
    # Command group
    # ------------------------------------------------------------------

    test_mode = app_commands.Group(
        name="test-mode",
        description="Test mode commands for system verification",
        guild_only=True,
        default_permissions=None,
    )

    # ------------------------------------------------------------------
    # /test-mode toggle
    # ------------------------------------------------------------------

    @test_mode.command(
        name="toggle",
        description="Enable or disable test mode. State persists across bot restarts.",
    )
    @league_admin_only
    async def toggle(self, interaction: discord.Interaction) -> None:
        """Ask the change that flips test mode for the season in configuration.

        The command reads test mode once, to say which way it goes, and the change carries that
        state, judging it as it is asked and again as it starts (`test_mode_toggle_change`).
        """
        config = await self.bot.config_service.get_server_config()
        entering = config is not None and not config.test_mode_active
        await self.bot.change_queue.ask(
            TEST_MODE_TOGGLE, {"on": entering}, interaction=interaction, what=describe(interaction)
        )

    # ------------------------------------------------------------------
    # /test-mode nationality
    # ------------------------------------------------------------------

    @test_mode.command(
        name="nationality",
        description="Toggle whether the signup wizard asks a fake driver's nationality.",
    )
    @league_admin_only
    async def nationality(self, interaction: discord.Interaction) -> None:
        """The test-mode counterpart of /signup nationality.

        While test mode is active this switch stands in for the signup one: it decides whether
        a fake driver's signup wizard asks nationality, and so whether the graphics of a server
        under test show flags, without the setting real signups run on being touched.
        """
        config = await self.bot.config_service.get_server_config()
        if config is None or not config.test_mode_active:
            await refuse(interaction, NOT_IN_TEST_MODE, what=describe(interaction))
            return

        await self.bot.change_queue.ask(
            "core.setting.test_mode_nationality_required",
            {"value": not config.test_mode_nationality_required},
            interaction=interaction,
            what=describe(interaction),
        )

    # ------------------------------------------------------------------
    # /test-mode advance
    # ------------------------------------------------------------------

    @test_mode.command(
        name="advance",
        description="Run the next scheduled event now: a forecast, a check-in step, results or a cleanup.",
    )
    @league_admin_only
    async def advance(self, interaction: discord.Interaction) -> None:
        # Check test mode is active before doing any heavy work
        config = await self.bot.config_service.get_server_config(

        )
        if config is None or not config.test_mode_active:
            await refuse(
                interaction,
                "ℹ️ Test mode is not active. Use `/test-mode toggle` to enable it first.",
                what=describe(interaction),
            )
            return

        # Defer because phase execution posts to Discord channels (can take seconds)
        await interaction.response.defer(ephemeral=True)

        # One moment for the step offered and the steps passed over, so that a race time falling
        # between two readings cannot leave a step both offered and named, or neither.
        run = await advance_next_step(
            self.bot.db_path,
            self.bot.round_jobs,
            now=self.bot.change_queue.now(),
            announce=functools.partial(self._announce_advance, interaction),
            pending_steps_read=self.bot.pending_steps_read,
            advance_steps=self.bot.advance_steps,
        )
        entry = run.entry

        if entry is None:
            # The weather steps of raced rounds passed over on the way, named before the step
            # advanced.
            passed_over = [_passed_over_line(step) for step in run.passed_over]
            if passed_over:
                said = (
                    "Nothing else is due: the weather steps above were passed over, their races "
                    "having been run. There is nothing left to advance."
                )
                # The log channel's line stands alone: nothing sits above it there.
                reason = (
                    "Nothing is due but the weather steps of rounds whose races have been run, "
                    "which were passed over. There is nothing left to advance."
                )
            else:
                said = reason = (
                    "All phases for all rounds and divisions have been executed. "
                    "There is nothing left to advance."
                )
            await refuse(
                interaction,
                "\n".join([*passed_over, f"ℹ️ {said}"])
                + "\nUse `/season complete` when all rounds are finalized to end the season.",
                what=describe(interaction),
                reason=reason,
            )
            return

        # A step that failed is reported here, to name the step and the round; any other fault
        # goes to the command tree's handler.
        if run.failure is not None:
            failure = run.failure
            await report_failure(
                interaction,
                failure.__cause__ or failure,
                what=self._advance_what(interaction, failure.step, entry, track=failure.track),
            )
            return
        outcome = run.outcome
        assert outcome is not None  # an entry picked ends in an outcome or a failure
        if outcome.status is AdvanceStatus.REFUSED:
            await refuse(interaction, outcome.reply, what=describe(interaction))
            return
        await interaction.followup.send(outcome.reply, ephemeral=True)
        if outcome.status is AdvanceStatus.ASKED:
            await self.bot.output_router.post_log(
                f"{interaction.user.display_name} (<@{interaction.user.id}>) | /test-mode advance | Success\n"
                f"{outcome.log}",
            )

    @staticmethod
    async def _announce_advance(
        interaction: discord.Interaction,
        entry: PhaseEntry,
        passed_over: list[PhaseEntry],
    ) -> None:
        """Name the steps passed over to the maintainer and note the step picked, before it
        runs."""
        lines = [_passed_over_line(step) for step in passed_over]
        for part in chunk_message("\n".join(lines)) if lines else ():
            await interaction.followup.send(part, ephemeral=True)

        phase_number = entry["phase_number"]
        log.info(
            "Test mode advance: Phase %s, round=%d (id=%d), division=%s, track=%s",
            "mystery-notice" if phase_number == 0 else phase_number,
            entry["round_number"],
            entry["round_id"],
            entry["division_name"],
            entry["track_name"],
        )

    @staticmethod
    def _advance_what(
        interaction: discord.Interaction,
        step: str,
        entry: PhaseEntry,
        *,
        track: str | None = None,
    ) -> str:
        """Name *step* of a round as the failure reply and the log line should read it:
        the command, the step, the division and the round (and the track of a weather phase)."""
        where = f"{entry['division_name']}, Round {entry['round_number']}"
        if track is not None:
            where += f" ({track})"
        return f"{describe(interaction)} at {step} for {where}"

    # ------------------------------------------------------------------
    # /test-mode review
    # ------------------------------------------------------------------

    @test_mode.command(
        name="review",
        description="Show season configuration and phase completion status.",
    )
    @league_admin_only
    @changes_nothing
    async def review(self, interaction: discord.Interaction) -> None:
        config = await self.bot.config_service.get_server_config(

        )
        if config is None or not config.test_mode_active:
            await interaction.response.send_message(
                "ℹ️ Test mode is not active. Use `/test-mode toggle` to enable it first.",
                ephemeral=True,
            )
            return

        summary = await build_review_summary(
            self.bot.db_path,
            self.bot.round_jobs,
            now=self.bot.change_queue.now(),
            review_marks_read=self.bot.review_marks_read,
        )
        # Discord message limit is 2000 characters; chunk if needed.
        chunks = [summary[i:i + 2000] for i in range(0, len(summary), 2000)]
        await interaction.response.send_message(chunks[0], ephemeral=True)
        for chunk in chunks[1:]:
            await interaction.followup.send(chunk, ephemeral=True)

    # ------------------------------------------------------------------
    # /test-mode set-former-driver
    # ------------------------------------------------------------------

    @test_mode.command(
        name="set-former-driver",
        description="Manually set the former-driver flag on a driver profile (test mode only).",
    )
    @app_commands.describe(
        user="The driver whose flag is being updated: a mention or an ID, a fake driver's too.",
        value="The new value for the former-driver flag.",
    )
    @league_admin_only
    async def set_former_driver(
        self,
        interaction: discord.Interaction,
        user: str,
        value: bool,
    ) -> None:
        """Ask the change that sets the flag of the driver *user* names.

        The driver is a text field, a mention or an ID of any account they have held, because
        Discord's member field cannot carry a fake driver; text naming no driver is refused here,
        naming what was typed. Test mode and the profile are judged by the change, as it is asked
        and as it starts (`test_mode_former_driver_change`).
        """
        reference = await resolve_driver(self.bot.db_path, user)
        if reference is None:
            await refuse(
                interaction,
                NO_DRIVER.format(text=user.strip()[:_TEXT_SHOWN]),
                what=describe(interaction),
            )
            return
        name = await reference_name(
            self.bot.db_path, self.bot.driver_names_read, interaction.guild, reference
        )
        await self.bot.change_queue.ask(
            TEST_MODE_FORMER_DRIVER,
            {"user_id": reference.discord_user_id, "name": name, "value": value},
            interaction=interaction,
            what=describe(interaction),
        )

    @bounded_autocomplete()
    async def _driver_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        """A driver is offered by name, a fake driver by its test name, each sending its ID.

        While test mode is off none is offered: the command is refused then, and a kept fake driver
        is named by no command (core specification, Test mode)."""
        config = await self.bot.config_service.get_server_config()
        if config is None or not config.test_mode_active:
            return []
        return await driver_choices(self.bot.db_path, self.bot.driver_names_read, current)

    set_former_driver.autocomplete("user")(_driver_autocomplete)

    # ------------------------------------------------------------------
    # /test-mode purge
    # ------------------------------------------------------------------

    @test_mode.command(
        name="purge",
        description="Delete the bot's own old messages, sparing every post it still relies on.",
    )
    @app_commands.describe(
        channel="The one channel to clear. Leave empty for every channel the bot uses but the log."
    )
    @league_admin_only
    @_after_the_catch_up
    async def purge(
        self, interaction: discord.Interaction, channel: discord.TextChannel | None = None
    ) -> None:
        """Show how many of the bot's messages a purge would take from each channel, then ask the
        `core.test_mode_purge` change on a confirmation by the member who ran the command.

        Refused outside test mode, in the change's own words. The command defers before it reads
        any channel back, which can take long, and answers by follow-up. What a purge takes is
        `test_mode_purge`'s rule and the preview its one call; the counts are advisory, the
        messages being chosen again when the change's turn comes. A preview records nothing, and
        nothing to delete is a reply with no buttons.
        """
        config = await self.bot.config_service.get_server_config()
        if config is None or not config.test_mode_active:
            await refuse(interaction, NOT_IN_TEST_MODE, what=describe(interaction))
            return

        await interaction.response.defer(ephemeral=True)
        guild = guild_of(interaction)
        shown = await test_mode_purge.preview(
            self.bot.db_path,
            guild,
            guild.me,
            channel_id=None if channel is None else channel.id,
            setting_channels_read=self.bot.setting_channels_read,
            held_messages_read=self.bot.held_messages_read,
            before=self.bot.change_queue.now(),
        )
        if shown.refusal is not None:
            await refuse(interaction, shown.refusal, what=describe(interaction))
            return

        passed = (
            "\nPassed over, which the bot cannot clear:\n"
            + "\n".join(f"• {reason}" for reason in shown.passed_over.values())
            if shown.passed_over else ""
        )
        if not any(shown.counts.values()):
            await interaction.followup.send(
                f"ℹ️ There is nothing to delete: no message of the bot's is left to take.{passed}",
                ephemeral=True,
            )
            return

        view = _ConfirmPurgeView(
            cog=self,
            member=interaction.user,
            change_queue=self.bot.change_queue,
            output_router=self.bot.output_router,
            # The channels passed over go too: each is judged again at the change's turn, so the
            # log line names one still out of reach and one put right since is cleared.
            channel_ids=[*shown.counts, *shown.passed_over],
            channel=_PURGE_ALL if channel is None else channel.id,
        )
        counted = "\n".join(
            f"• <#{each}> — {count} message(s)" for each, count in shown.counts.items() if count
        )
        offer = await interaction.followup.send(
            f"⚠️ **Delete the bot's old messages?**\n{counted}\n"
            f"Every post the bot holds a record of, every post still carrying a button and "
            f"whatever is posted after you confirm is left. A member's message is never "
            f"touched. **This cannot be undone.** The counts are as of now: the messages are "
            f"chosen again when the purge runs.{passed}",
            view=view,
            ephemeral=True,
            wait=True,
        )
        view.bind(offer.edit)

    # ------------------------------------------------------------------
    # /test-mode backup (subgroup)
    # ------------------------------------------------------------------
    #
    # Under `/test-mode` because that is the only circumstance in which they run. They
    # copy and replace the whole database, and the test-mode gate below is what stands
    # between that and a league's history — putting them anywhere else would suggest they
    # were an ordinary administrative tool.

    backup = app_commands.Group(
        name="backup",
        description="Save the database while testing, and put it back.",
        parent=test_mode,
        guild_only=True,
        default_permissions=None,
    )

    async def _refuse_outside_test_mode(
        self, interaction: discord.Interaction, *, record: bool = True
    ) -> bool:
        """Reply and return True where the server is not in test mode, having recorded the
        refusal in the log channel unless *record* is False.

        Read at the moment of the command rather than trusted from earlier: the flag can
        be turned off between one command and the next, and a restore is not something to
        run on the strength of a stale reading. `/test-mode backup status` is a view, and
        passes `record=False`: a view records nothing.
        """
        config = await self.bot.config_service.get_server_config(

        )
        if config is not None and config.test_mode_active:
            return False
        reply = (
            "⛔ The backup commands run only while the server is in **test mode**. They "
            "copy and replace the whole database, which is not something to do to a "
            "league that is running. Turn test mode on with `/test-mode toggle` first."
        )
        if record:
            await refuse(interaction, reply, what=describe(interaction))
        else:
            await interaction.followup.send(reply, ephemeral=True)
        return True

    # ── save ──────────────────────────────────────────────────────────────

    @backup.command(
        name="save",
        description="Save the current database and scheduler as a backup.",
    )
    @league_admin_only
    @_after_the_catch_up
    async def backup_save(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        if await self._refuse_outside_test_mode(interaction):
            return

        db_path = self.bot.db_path
        scheduler = self.bot.scheduler_service

        # Paused around the copy, so no job fires while it is taken. The copy runs in a worker
        # thread, so a large database does not freeze the bot's loop while it is taken; what goes
        # on writing meanwhile is for SQLite's backup API, through which the copy goes, to cope
        # with.
        try:
            with scheduler.paused():
                await asyncio.to_thread(backup_service.save, db_path, scheduler.jobstore_path)
        except backup_service.BackupFault as exc:
            # A copy, write or check that failed: a fault in the bot, and one that left the
            # previous backup as it was. Any other error goes to the tree's failure handler,
            # which says the save may have been partly done.
            await report_failure(
                interaction,
                exc,
                what=describe(interaction),
                outcome="The previous backup is unchanged.",
            )
            return
        except backup_service.BackupError as exc:
            # Locked: something the maintainer can act on, so a refusal.
            await refuse(interaction, f"⛔ {exc}", what=describe(interaction))
            return

        state = backup_service.state(db_path)
        await interaction.followup.send(
            f"✅ Saved. The backup holds {state.size_bytes // 1024} KB and replaces "
            f"whatever was there before.\n"
            f"Lock it with `/test-mode backup lock` if you want to keep this one.",
            ephemeral=True,
        )
        await self.bot.output_router.post_log(
            f"{interaction.user.display_name} (<@{interaction.user.id}>) | /test-mode backup save | Success\n"
            f"  size: {state.size_bytes // 1024} KB",
        )
        log.info(
            "backup save: by %s", interaction.user
        )

    # ── lock ──────────────────────────────────────────────────────────────

    @backup.command(
        name="lock",
        description="Lock or unlock the saved backup, so a save cannot overwrite it.",
    )
    @league_admin_only
    @_after_the_catch_up
    async def backup_lock(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        if await self._refuse_outside_test_mode(interaction):
            return

        db_path = self.bot.db_path
        if not backup_service.state(db_path).exists:
            await refuse(
                interaction,
                "⛔ There is no saved backup to lock. Take one with "
                "`/test-mode backup save`.",
                what=describe(interaction),
            )
            return

        locked = backup_service.set_lock(
            db_path, who=interaction.user.display_name, now=self.bot.change_queue.now()
        )
        await interaction.followup.send(
            "🔒 Locked. `/test-mode backup save` will refuse to overwrite it until you "
            "run this again."
            if locked
            else "🔓 Unlocked. `/test-mode backup save` will overwrite it from now on.",
            ephemeral=True,
        )
        await self.bot.output_router.post_log(
            f"{interaction.user.display_name} (<@{interaction.user.id}>) | /test-mode backup lock | Success\n"
            f"  backup: {'locked' if locked else 'unlocked'}",
        )

    # ── status ────────────────────────────────────────────────────────────

    @backup.command(
        name="status",
        description="Show whether a backup exists, when it was taken, and if it is locked.",
    )
    @league_admin_only
    @changes_nothing
    async def backup_status(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        if await self._refuse_outside_test_mode(
            interaction, record=False
        ):
            return

        state = backup_service.state(self.bot.db_path)
        if not state.exists or state.taken_at is None:
            await interaction.followup.send(
                "📭 There is no saved backup. Take one with `/test-mode backup save`.",
                ephemeral=True,
            )
            return

        lines = [
            "📦 **Saved backup**",
            f"  Taken: {discord.utils.format_dt(state.taken_at, 'F')}",
            f"  Size: {state.size_bytes // 1024} KB",
            f"  Readable: {'yes' if state.readable else '**no — it cannot be restored**'}",
            f"  Locked: {state.locked_by if state.locked else 'no'}",
        ]
        await interaction.followup.send("\n".join(lines), ephemeral=True)

    # ── restore ───────────────────────────────────────────────────────────

    @backup.command(
        name="restore",
        description="Replace the database with the saved backup. Needs a restart.",
    )
    @league_admin_only
    @_after_the_catch_up
    async def backup_restore(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        if await self._refuse_outside_test_mode(interaction):
            return

        state = backup_service.state(self.bot.db_path)
        if not state.exists or state.taken_at is None:
            await refuse(
                interaction,
                "⛔ There is no saved backup to restore. Take one with "
                "`/test-mode backup save`.",
                what=describe(interaction),
            )
            return
        if not state.readable:
            await refuse(
                interaction,
                "⛔ The saved backup is not a readable database, so it will not be "
                "restored. Take a fresh one with `/test-mode backup save`.",
                what=describe(interaction),
            )
            return

        # Confirmed rather than done: everything the bot currently holds is about to be
        # replaced by a snapshot of some earlier moment, and the command that does it is
        # one word from `/test-mode backup save`.
        view = _ConfirmRestoreView(
            cog=self,
            member=interaction.user,
            change_queue=self.bot.change_queue,
            output_router=self.bot.output_router,
        )
        offer = await interaction.followup.send(
            f"⚠️ **Restore the backup taken "
            f"{discord.utils.format_dt(state.taken_at, 'R')}?**\n"
            f"Everything the bot holds now — seasons, rounds, drivers, results and every "
            f"scheduled job — is replaced by what that backup holds. A copy of the current "
            f"database is kept beside it first.\n"
            f"**The bot must be restarted afterwards** to pick it up.",
            view=view,
            ephemeral=True,
            wait=True,
        )
        view.bind(offer.edit)

    # ------------------------------------------------------------------
    # /test-mode roster (subgroup)
    # ------------------------------------------------------------------

    roster = app_commands.Group(
        name="roster",
        description="Manage fake driver roster for test mode.",
        parent=test_mode,
        guild_only=True,
        default_permissions=None,
    )

    # /test-mode roster add ------------------------------------------------

    @roster.command(
        name="add",
        description="Add a fake driver, at Not Signed Up.",
    )
    @app_commands.describe(driver_name="Display name for the fake driver.")
    @league_admin_only
    async def roster_add(self, interaction: discord.Interaction, driver_name: str) -> None:
        """Ask the change that creates the fake driver.

        Test mode and the season's stage are judged by the change, as it is asked and as it starts
        (`test_roster_changes`). The driver is created with a name alone, at Not Signed Up: its
        division, team and seat are decided by `/driver assign` once its signup is approved.
        """
        await self.bot.change_queue.ask(
            TEST_ROSTER_ADD,
            {"driver_name": driver_name},
            interaction=interaction,
            what=describe(interaction),
        )

    # /test-mode roster add-bulk -------------------------------------------

    @roster.command(
        name="add-bulk",
        description="Add a whole roster of fake drivers from the generator's roster.csv.",
    )
    @league_admin_only
    async def roster_add_bulk(self, interaction: discord.Interaction) -> None:
        """Open the box a roster is pasted into.

        **Does not defer.** `send_modal` has to be the interaction's first response, so nothing
        before it may answer or defer but a refusal that ends the command. `roster_add` hands
        the interaction to the change queue, which answers it; this command asks nothing until
        the form is submitted. Do not "correct" it.
        """
        config = await self.bot.config_service.get_server_config(

        )
        if config is None or not config.test_mode_active:
            await refuse(
                interaction,
                NOT_IN_TEST_MODE,
                what=describe(interaction),
            )
            return

        await interaction.response.send_modal(_RosterImportModal(self))

    # /test-mode roster sign-up-bulk ---------------------------------------

    @roster.command(
        name="sign-up-bulk",
        description="Add fake drivers from a pasted list, signed up and approved, while signups are open.",
    )
    @league_admin_only
    async def roster_sign_up_bulk(self, interaction: discord.Interaction) -> None:
        """Open the box a list of fake drivers to sign up is pasted into.

        **Does not defer**, for the reason `roster_add_bulk` gives: `send_modal` has to be the
        interaction's first response. Whether signups are open, and everything else the database
        must answer, is judged by the change, as it is asked and as it starts
        (`test_roster_sign_up_change`).
        """
        config = await self.bot.config_service.get_server_config()
        if config is None or not config.test_mode_active:
            await refuse(
                interaction,
                NOT_IN_TEST_MODE,
                what=describe(interaction),
            )
            return

        await interaction.response.send_modal(_SignUpBulkModal(self))

    # /test-mode roster remove --------------------------------------------

    @roster.command(
        name="remove",
        description="Remove a single fake driver by their synthetic user ID.",
    )
    @app_commands.describe(
        user_id="Synthetic user ID of the fake driver (shown in /test-mode roster list or roster add).",
    )
    @league_admin_only
    async def roster_remove(
        self,
        interaction: discord.Interaction,
        user_id: str,
    ) -> None:
        """Ask the change that removes the fake driver, once the ID reads as a number.

        Test mode and the driver are judged by the change, as it is asked and
        as it starts (`test_roster_changes`).
        """
        discord_uid = parse_user_id(user_id)
        if discord_uid is None:
            await refuse(
                interaction,
                "❌ `user_id` must be a numeric Discord user ID.",
                what=describe(interaction),
            )
            return
        await self.bot.change_queue.ask(
            TEST_ROSTER_REMOVE,
            {"user_id": str(discord_uid)},
            interaction=interaction,
            what=describe(interaction),
        )

    # /test-mode roster list -----------------------------------------------

    @roster.command(
        name="list",
        description="Show the fake drivers (cheat sheet for result submission).",
    )
    @app_commands.describe(division="Optional. Only the fake drivers seated in this division.")
    @league_admin_only
    @changes_nothing
    async def roster_list(
        self,
        interaction: discord.Interaction,
        division: str | None = None,
    ) -> None:
        """List every fake driver, or those seated in *division*, with its ID, state, the
        nationality its signup gave and each seat it holds."""
        # A roster outgrows one Discord message somewhere past twenty drivers, and the listing
        # is then sent as several — so the reply is deferred and every page goes out through
        # followup.
        await interaction.response.defer(ephemeral=True)

        config = await self.bot.config_service.get_server_config(

        )
        if config is None or not config.test_mode_active:
            await interaction.followup.send(
                NOT_IN_TEST_MODE,
                ephemeral=True,
            )
            return

        from leaguebot.core.services.test_mode.test_roster_service import list_test_drivers

        result = await list_test_drivers(
            division,
            self.bot.db_path,
            self.bot.driver_names_read,
        )

        if isinstance(result, str):
            await interaction.followup.send(f"⛔ {result}", ephemeral=True)
            return

        where = f" in **{division}**" if division is not None else ""
        if not result:
            await interaction.followup.send(
                f"ℹ️ No fake drivers{where}. Use `/test-mode roster add` to create some.",
                ephemeral=True,
            )
            return

        body = [
            f"{'Name':<20} {'Mention':<30} {'State':<26} {'Nationality':<14} Seats",
            "-" * 110,
        ]
        for driver in result:
            mention = f"<@{driver.discord_user_id}>"
            state = driver.state.replace("_", " ").title()
            seats = (
                "; ".join(
                    f"{shorthand} = {team} ({name})" for shorthand, team, name in driver.seats
                )
                or "none"
            )
            body.append(
                f"{driver.display_name:<20} {mention:<30} {state:<26} "
                f"{driver.nationality or '—':<14} {seats}"
            )

        for page in paginate_fenced(
            header=f"**Fake Driver Roster — {division}**" if division else "**Fake Driver Roster**",
            body_lines=body,
            footer=(
                "Copy mention strings above when submitting results in the format:\n"
                "`Position, <@user_id>, <team shorthand>, ...`"
            ),
        ):
            await interaction.followup.send(page, ephemeral=True)

    # /test-mode roster clear ----------------------------------------------

    @roster.command(
        name="clear",
        description="Remove all fake drivers from a division.",
    )
    @app_commands.describe(division="Name of the division to clear.")
    @league_admin_only
    async def roster_clear(
        self,
        interaction: discord.Interaction,
        division: str,
    ) -> None:
        """Ask the change that clears the division of its fake drivers.

        Test mode and the division are judged by the change, as it is asked
        and as it starts (`test_roster_changes`).
        """
        await self.bot.change_queue.ask(
            TEST_ROSTER_CLEAR,
            {"division": division},
            interaction=interaction,
            what=describe(interaction),
        )

    # (submit-results removed — use /test-mode advance which now handles result submission)


class _RosterImportModal(LeagueModal, title="Import a test roster"):
    """The box a `roster.csv` is pasted into.

    **4000 characters is the whole of what Discord allows a text input**, which is roughly
    130 drivers at the width a roster takes, `ID,Driver name` (a 19-digit ID, a comma, a name of
    about ten characters and a line break, some 30 characters a row). A larger roster is imported in
    more than one paste: the import adds to the fake drivers a season already holds.
    """

    # The placeholder is capped at 100 characters by Discord, which is not room for an
    # example row; it names the file instead, and the label carries the shape.
    csv_text: discord.ui.TextInput = discord.ui.TextInput(
        label="Paste roster.csv, header and all",
        style=discord.TextStyle.paragraph,
        placeholder="ID,Driver name",
        required=True,
        max_length=4000,
    )

    def __init__(self, cog: "TestModeCog") -> None:
        super().__init__()
        self._cog = cog

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Ask the change that creates the roster, once the file reads on its own.

        What a file shows wrong by itself is refused here, before the ask. Test mode, the
        season's stage and everything the database must answer are judged by the change, as it is
        asked and as it starts (`test_roster_changes`).
        """
        await interaction.response.defer(ephemeral=True)

        drivers, errors = parse_roster_csv(str(self.csv_text.value))
        if errors:
            await refuse(
                interaction,
                _format_roster_errors(errors),
                what=describe_form(self),
            )
            return

        await self._cog.bot.change_queue.ask(
            TEST_ROSTER_ADD_BULK,
            bulk_payload(drivers),
            interaction=interaction,
            what=describe_form(self),
        )


class _SignUpBulkModal(LeagueModal, title="Sign up fake drivers"):
    """The box a list of fake drivers to sign up is pasted into: `ID,Driver name,Nationality`.

    The nationality may be blank, and 4000 characters, the whole of what Discord allows a text
    input, is a list of about a hundred drivers (some 38 characters a row, the nationality
    included); a longer list is pasted in more than one go.
    """

    csv_text: discord.ui.TextInput = discord.ui.TextInput(
        label="Paste ID,Driver name,Nationality",
        style=discord.TextStyle.paragraph,
        placeholder="ID,Driver name,Nationality",
        required=True,
        max_length=4000,
    )

    def __init__(self, cog: "TestModeCog") -> None:
        super().__init__()
        self._cog = cog

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Ask the change that signs the list up, once the list reads on its own.

        What the text shows wrong by itself is refused here, before the ask. Test mode, whether
        signups are open and everything the database must answer are judged by the change, as it
        is asked and as it starts (`test_roster_sign_up_change`).
        """
        await interaction.response.defer(ephemeral=True)

        drivers, errors = parse_sign_up_csv(str(self.csv_text.value))
        if errors:
            await refuse(
                interaction,
                _format_sign_up_errors(errors),
                what=describe_form(self),
            )
            return

        await self._cog.bot.change_queue.ask(
            TEST_ROSTER_SIGN_UP_BULK,
            sign_up_payload(drivers),
            interaction=interaction,
            what=describe_form(self),
        )


def _passed_over_line(step: PhaseEntry) -> str:
    """The line naming a raced round's weather step `/test-mode advance` passed over, in the shape
    of its reply where the change queue drops a step as not due, marked ⏭️ as the review marks
    it: a mystery round's notice as advance names it, a phase by its number."""
    where = f"**{step['division_name']}** — **Round {step['round_number']}**"
    what = (
        "The **Mystery Round notice**" if step["phase_number"] == 0
        else f"**Phase {step['phase_number']}**"
    )
    return f"⏭️ {what} for {where} was not due: its race has been run."


class _ConfirmRestoreView(OneShotView):
    """The confirmation on a restore, and the staging behind it.

    It closes in place, with no buttons, on a confirm, a cancel and a lapse (`OneShotView`).
    """

    def __init__(
        self,
        *,
        cog: "TestModeCog",
        member: discord.abc.User,
        change_queue: ChangeQueue,
        output_router: OutputRouter,
    ) -> None:
        self._not_restored = f"Nothing was restored. Run {_BACKUP_RESTORE} again to restore."
        super().__init__(
            change_queue=change_queue,
            output_router=output_router,
            member=member,
            what=_BACKUP_RESTORE,
            lapse_detail=self._not_restored,
        )
        self._cog = cog
        self._requester_id = member.id

    @discord.ui.button(label="♻️ Restore", style=discord.ButtonStyle.danger)
    async def confirm(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if interaction.user.id != self._requester_id:
            await refuse(
                interaction,
                "⛔ Only the person who ran the command can confirm it.",
                what=describe(interaction, button),
            )
            return

        # Claimed and closed as the press is accepted, so a reply that fails later cannot leave
        # a view to lapse with "Nothing was restored." over a staged restore, nor let a second
        # press stage it again.
        if not await self.claim(interaction):
            return
        await self.close(interaction, "♻️ Staging the restore…")
        bot = self._cog.bot
        what = describe(interaction, button)
        try:
            outcome = await restore_staging.stage_standing_still(
                bot.standstill, bot.db_path, bot.scheduler_service.jobstore_path
            )
        except Exception as exc:  # noqa: BLE001 — undone and raised again, to be worded here
            log.exception("backup restore: staging failed")
            # Undone, the bot carries on; where a staged file could not be removed, it stays still.
            await report_failure(
                interaction,
                exc,
                what=what,
                outcome=_STAYS_STILL if bot.standstill.active else _CARRIES_ON,
            )
            return

        match outcome.kind:
            case restore_staging.RestoreKind.REFUSED:
                # Something the maintainer can act on (no backup, an unreadable one).
                await refuse(interaction, f"⛔ {outcome.reason}", what=what)
                return
            case restore_staging.RestoreKind.NOT_STILL:
                await refuse(interaction, f"⛔ {_NOT_STILL}", what=what)
                return
            case restore_staging.RestoreKind.FAILED_RESUMED:
                # A copy or write that failed. Staging undid itself, so nothing stands.
                await report_failure(
                    interaction, _fault_of(outcome), what=what, outcome=_CARRIES_ON
                )
                return
            case restore_staging.RestoreKind.FAILED_STILL:
                await report_failure(
                    interaction, _fault_of(outcome), what=what, outcome=_STAYS_STILL
                )
                return

        await interaction.followup.send(
            "✅ The backup is staged. **Restart the bot** and it will come back on the "
            "restored database — under a service it will restart itself; from a terminal, "
            "stop it and run it again. Once it is back, reload Discord (Ctrl+R on desktop) "
            f"before using {COMMANDS_NAMED}, which the restart may change.\n"
            f"{_TAKES_NOTHING}\n"
            "The database being replaced was copied to `bot.prerestore.db` first, so this "
            "can be walked back by hand if it was not what you wanted.",
            ephemeral=True,
        )
        await bot.output_router.post_log(
            f"{interaction.user.display_name} (<@{interaction.user.id}>) | "
            "/test-mode backup restore | Success\n"
            "  restore: staged; the bot must be restarted to come back on it",
        )
        log.info("backup restore: staged by %s", interaction.user)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await self.claim(interaction):
            return
        await self.close(interaction, "Nothing has been changed.")
        await record_abandoned(
            interaction.client,
            interaction.user,
            what=_BACKUP_RESTORE,
            lapsed=False,
            detail=self._not_restored,
        )


class _ConfirmPurgeView(OneShotView):
    """The confirmation on a purge, and the change asked behind it.

    Only the member who ran the command may confirm. It closes in place, with no buttons, on a
    confirm, a cancel and a lapse (`OneShotView`); the cancel is recorded here and the lapse by
    the base, once each.
    """

    def __init__(
        self,
        *,
        cog: "TestModeCog",
        member: discord.abc.User,
        change_queue: ChangeQueue,
        output_router: OutputRouter,
        channel_ids: list[int],
        channel: int | str,
    ) -> None:
        self._not_purged = f"Nothing was deleted. Run {_PURGE} again to clear the bot's old posts."
        super().__init__(
            change_queue=change_queue,
            output_router=output_router,
            member=member,
            what=_PURGE,
            lapse_detail=self._not_purged,
        )
        self._cog = cog
        self._requester_id = member.id
        self._channel_ids = channel_ids
        self._channel = channel

    @discord.ui.button(label="✅ Confirm", style=discord.ButtonStyle.danger)
    async def confirm(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if interaction.user.id != self._requester_id:
            await refuse(
                interaction,
                "⛔ Only the person who ran the command can confirm it.",
                what=_PURGE,
            )
            return
        if not await self.claim(interaction):
            return
        await self.close(interaction, "✅ Confirmed. The outcome follows.")
        await self._cog.bot.change_queue.ask(
            _PURGE_KIND,
            {
                "channel_ids": self._channel_ids,
                "channel": self._channel,
                # Judged at the press, by the queue's clock: what was posted before it is taken.
                "before": self._cog.bot.change_queue.now().isoformat(),
            },
            interaction=interaction,
            what="/test-mode purge",
            refusal_what=describe(interaction, button),
        )

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await self.claim(interaction):
            return
        await self.close(interaction, "Nothing has been deleted.")
        await record_abandoned(
            interaction.client,
            interaction.user,
            what=_PURGE,
            lapsed=False,
            detail=self._not_purged,
        )
