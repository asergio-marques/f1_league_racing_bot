"""SeasonCog — the /season command group.

Commands:
  /season setup    — start season configuration (admin only)
  /season placements-review   — view pending config with Approve/Amend actions
  (placements are confirmed from the button `/season placements-review` posts, and by no command)
  /season status   — read-only summary of active season
  /season abort    — delete a season in Configuration or Waiting, before its signup window first
                     opens (league admin only)
  /season cancel   — cancel a season from its signup window on: delete it where it is not yet
                     raced, archive it where it is (league admin only, irreversible)
  /season rearm    — arm every round's timed work of the season again (league admin only)
"""

from __future__ import annotations

import logging
from typing import Any, Literal

import discord
from discord import app_commands
from discord.ext import commands

from leaguebot.core.models.season import SeasonStage
from leaguebot.core.services.seasons import approval_checks, season_review_report
from leaguebot.core.services.cancellations.cancellation_changes import (
    SEASON_CANCEL,
    SEASON_NO_SEASON,
)
from leaguebot.core.services.rounds.round_moments import read_round_leads
from leaguebot.core.services.seasons.season_progress import build_season_status
from leaguebot.core.services.seasons.confirmation_refusals import Confirmation, read_refusals
from leaguebot.core.services.seasons.review_sections import (
    MODULE_ORDER,
    Review,
    module_review_lines,
    read_division_lines,
    read_review_sections,
)
from leaguebot.core.services.rounds.round_rearm_requests import (
    ROUNDS_REARM,
    SEASON_REARM_COMMAND,
    rearm_stage_refusal,
)
from leaguebot.core.services.seasons.season_setup_change import KIND as SEASON_SETUP
from leaguebot.core.services.seasons.season_review_report import REVIEW_MINUTES, SeasonReview
from leaguebot.core.services.seasons.season_review_changes import POST as SEASON_REVIEW_POST
from leaguebot.core.services.seasons.season_end_changes import (
    ABORT_NO_SEASON,
    ABORT_ONLY_BEFORE,
    ABORT_STAGES,
    BY_ABORT,
    BY_CANCEL,
    CANCEL_BEFORE_RACED_STAGES,
    CANCEL_ONLY_ONCE_OPEN,
    SEASON_ABORT,
    SEASON_COMPLETE,
    season_end_in_hand,
    season_end_refusal,
)
from leaguebot.framework.services.posting.one_shot_view import AskOnConfirmView
from leaguebot.core.utils.channel_guard import (
    league_admin_only,
    league_manager_only,
    changes_nothing,
)
from leaguebot.framework.utils.league_bot import LeagueBot
from leaguebot.utils.messages import chunk_message, discord_ts
from leaguebot.framework.utils.interaction_errors import describe
from leaguebot.framework.utils.log_lines import refuse

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Cog
# ---------------------------------------------------------------------------


class _ReviewPoster:
    """Sends a season review's private messages: the faults a manager has to put right.

    A review's public messages are not sent from the command at all: the change queue posts them
    (`season.review.post`), so a refused post stops the queue and the review comes down by
    its take-down. What the command still says itself is said to the reviewer alone, an ephemeral
    followup that cannot be deleted by id, and the fault reports among them are the reason a
    manager knows what to fix. Every one is handed this rather than the interaction, so the type
    check sees every send, and nothing in a review sends around it.
    """

    def __init__(self, interaction: discord.Interaction) -> None:
        self.interaction = interaction

    async def reply(self, content: str, *, ephemeral: Literal[True]) -> None:
        """Tell the reviewer *content*, privately."""
        await self.interaction.followup.send(content, ephemeral=True)


class SeasonCog(commands.Cog):
    def __init__(self, bot: LeagueBot) -> None:
        self.bot = bot

    # ------------------------------------------------------------------
    # /season group
    # ------------------------------------------------------------------

    season = app_commands.Group(
        name="season",
        description="Season management commands",
        guild_only=True,
        default_permissions=None,
    )

    @season.command(
        name="setup",
        description="Start season configuration (admin only).",
    )
    @app_commands.describe(
        game_edition="Game edition year (e.g. 25 for F1 25). Required.",
    )
    @league_manager_only
    async def season_setup(
        self,
        interaction: discord.Interaction,
        game_edition: app_commands.Range[int, 1, 9999],
    ) -> None:
        """Begin season setup: ask the change queue for the season, which refuses a setup in
        progress or a season being raced at the ask and again as it starts
        (`core/services/seasons/season_setup_change.py`)."""
        await self.bot.change_queue.ask(
            SEASON_SETUP, {"game_edition": game_edition}, interaction=interaction,
            what=describe(interaction),
        )

    async def _module_states(self) -> list[tuple[str, bool]]:
        """Each module's switch by its key, in the reviews' one order (`MODULE_ORDER`), as both
        reviews' Modules section is written from."""
        return [
            (key, await self.bot.module_service.is_enabled(key)) for key in MODULE_ORDER
        ]

    async def _put_review(self, interaction: discord.Interaction, review: SeasonReview) -> None:
        """Tell the reviewer, privately, what withholds the button of *review*, then ask the
        change queue to post it (`season.review.post`).

        The command posts nothing public itself: the queue posts a notice that the pictures are
        being drawn, then the report's sections, each picture slotted in after the sections its
        ``after_sections`` counts, then the question where the review offers it, in the channel
        the command was run in. The reply is the queue's acknowledgement, updated with the
        outcome, and a stopped queue holds the review whole.
        """
        for fault in review.faults:
            for chunk in chunk_message(fault):
                await interaction.followup.send(chunk, ephemeral=True)
        await self.bot.change_queue.ask(
            SEASON_REVIEW_POST,
            {
                "channel_id": interaction.channel_id,
                "season_id": review.season_id,
                "reviewer_id": interaction.user.id,
                "review": review.command,
                "pictures": review.pictures,
                "report": review.report,
                "question": review.question,
                "evidence": review.evidence,
                "view": review.view,
            },
            interaction=interaction,
            what=describe(interaction),
        )

    async def _ask_review(
        self,
        interaction: discord.Interaction,
        command: str,
        season_id: int,
        report: list[str],
        pictures: list[dict[str, Any]],
        *,
        offered: bool,
        view: str,
        question: str | None = None,
    ) -> None:
        """Ask the change queue to post the review the command has computed (`season.review.post`).

        The command posts nothing public itself: the queue posts a notice that the pictures are
        being drawn, then the *report*'s sections, each picture slotted in after the sections its
        ``after_sections`` counts, then the question where the review *offered* it, in the
        channel the command was run in. The reply is the queue's
        acknowledgement, updated with the outcome, and a stopped queue holds the review whole.

        *question* is the text of the question (the placements review's by default); *view*
        names the button's family, as the builder's factory knows it. The evidence the report
        was computed from is taken here, now that the report is complete, and kept with the
        question for the press to compare the season against.
        """
        from leaguebot.core.services.seasons.season_fingerprint_service import take_fingerprint

        evidence = None
        if offered:
            evidence = (
                await take_fingerprint(
                    self.bot.db_path,
                    season_id,
                    drawing=self.bot.image_drawing,
                    module_service=self.bot.module_service,
                    fingerprint_areas_read=self.bot.fingerprint_areas_read,
                )
            ).areas
            if question is None:
                question = (
                    f"\U0001f4cb **Do you accept this season configuration?**\n"
                    f"Reviewed by <@{interaction.user.id}>. Approval is open to them or to a "
                    f"league admin for the next {REVIEW_MINUTES} minutes, "
                    f"after which this review expires and must be run again."
                )
        await self.bot.change_queue.ask(
            SEASON_REVIEW_POST,
            {
                "channel_id": interaction.channel_id,
                "season_id": season_id,
                "reviewer_id": interaction.user.id,
                "review": command,
                "pictures": pictures,
                "report": report,
                "question": question if offered else None,
                "evidence": evidence,
                "view": view,
            },
            interaction=interaction,
            what=describe(interaction),
        )

    @season.command(
        name="placements-review",
        description="Review the season's divisions, calendar and lineups before confirming placements.",
    )
    # A league manager's, deliberately. Reading what a season is configured to
    # be is not an administrative act: the report is what the review is for. Approving it is
    # the narrower right, and `ApproveView` is where that is enforced.
    @league_manager_only
    async def season_review(self, interaction: discord.Interaction) -> None:
        confirmed = await self.bot.season_service.get_confirmed_season()
        if confirmed is not None:
            # Mid-season, the review covers the drivers of the window just closed.
            if confirmed.stage is SeasonStage.ONGOING_PLACEMENTS:
                await interaction.response.defer(ephemeral=True)
                bot = self.bot
                await self._put_review(interaction, await season_review_report.mid_season_review(
                    confirmed,
                    interaction.guild,
                    interaction.user.id,
                    db_path=bot.db_path,
                    season_service=bot.season_service,
                    module_service=bot.module_service,
                    team_service=bot.team_service,
                    team_role_service=bot.team_role_service,
                    placement_service=bot.placement_service,
                    image_drawing=bot.image_drawing,
                    driver_names_read=bot.driver_names_read,
                    division_channel_faults_read=bot.division_channel_faults_read,
                    fingerprint_areas_read=bot.fingerprint_areas_read,
                ))
            else:
                await refuse(
                    interaction,
                    "\u26d4 Placements can only be reviewed while the season is in placements, "
                    "or mid-season while the drivers of a closed signup window are placed.",
                    what=describe(interaction),
                )
            return

        season = await self.bot.season_service.get_setup_season()
        if season is None:
            await refuse(
                interaction,
                "\u274c There is no season being set up. `/season setup` begins one.",
                what=describe(interaction),
            )
            return

        # Placements are reviewed only once the season is in Placements.
        if (
            await self.bot.season_service.get_stage(season.id)
        ) is not SeasonStage.PLACEMENTS:
            await refuse(
                interaction,
                "\u26d4 Placements can only be reviewed while the season is in placements. "
                "A season in configuration is reviewed with `/season config-review`.",
                what=describe(interaction),
            )
            return

        await interaction.response.defer(ephemeral=True)

        bot = self.bot
        await self._put_review(interaction, await season_review_report.placements_review(
            season,
            interaction.guild,
            interaction.user.id,
            now=bot.change_queue.now(),
            db_path=bot.db_path,
            season_service=bot.season_service,
            module_service=bot.module_service,
            team_service=bot.team_service,
            placement_service=bot.placement_service,
            image_drawing=bot.image_drawing,
            review_sections_read=bot.review_sections_read,
            division_lines_read=bot.division_lines_read,
            round_leads_read=bot.round_leads_read,
            confirmation_refused=bot.confirmation_refused,
            driver_names_read=bot.driver_names_read,
            division_channel_faults_read=bot.division_channel_faults_read,
            fingerprint_areas_read=bot.fingerprint_areas_read,
        ))

    # ------------------------------------------------------------------
    # /season config-review — confirming the configuration
    # ------------------------------------------------------------------

    async def _league_roles_review_lines(self) -> list[str]:
        """The league's base role and driver role, as the configuration review reports them.

        Shown whatever modules are enabled, the roles being the league's rather than the
        signup module's. Whether their absence is a fault is the signup module's to say; see
        `approval_checks.configuration_faults`.

        **The configuration review alone.** Confirming the configuration fixes both roles
        until the season ends, so the placements review has nothing to say of them that the
        confirmed configuration did not.
        """
        server_cfg = await self.bot.config_service.get_server_config()

        def _role(role_id: int | None) -> str:
            return f"<@&{role_id}>" if role_id else "*(not configured)*"

        return [
            "**Roles**",
            f"  Base role: {_role(server_cfg.base_role_id if server_cfg else None)}",
            f"  Driver role: {_role(server_cfg.driver_role_id if server_cfg else None)}",
            "",
        ]

    @season.command(
        name="config-review",
        description="Review the season's configuration and confirm it.",
    )
    @league_manager_only
    async def season_config_review(self, interaction: discord.Interaction) -> None:
        """Report the configuration of the season in Configuration, and offer to confirm it.

        The report is public and ends with a confirm button, governed exactly as the
        placements review's approve button is: the reviewer or a league admin may press it,
        it stands for five minutes, and it refuses where the season changed since the report.
        """
        season = await self.bot.season_service.get_setup_season()
        stage = (
            await self.bot.season_service.get_stage(season.id) if season is not None else None
        )
        if season is None or stage is not SeasonStage.CONFIGURATION:
            await refuse(
                interaction,
                "⛔ There is no season in configuration. `/season setup` begins one; a "
                "season whose configuration is confirmed is reviewed with `/season placements-review`.",
                what=describe(interaction),
            )
            return

        await interaction.response.defer(ephemeral=True)
        module = self.bot.module_service
        # Every module's configuration, subsection by subsection, in the words and the
        # order of the placements review — save the divisions, which do not exist yet.
        sections = await read_review_sections(
            self.bot.review_sections_read,
            Review.CONFIGURATION,
            season_id=season.id,
            division_ids=[],
        )
        server_config = await self.bot.config_service.get_server_config()
        test_mode = bool(server_config is not None and server_config.test_mode_active)
        lines = [
            f"**Configuration Review (Season #{season.season_number} — F1 {season.game_edition})**",
            "",
            f"  Test mode: {'✅ On' if test_mode else '❌ Off'}",
            "",
            *module_review_lines(
                await self._module_states(),
                {section.module: section.modules_note for section in sections},
            ),
        ]
        lines += await self._league_roles_review_lines()
        teams = await self.bot.team_service.get_teams_with_roles()
        lines.append("**Teams**")
        for team in teams:
            role = f"<@&{team['role_id']}>" if team["role_id"] else "no role"
            lines.append(f"  {team['full_name']} — `{team['name']}` → {role}")
        lines.append("")

        section_lines: list[list[str]] = [lines, *[section.lines for section in sections]]
        images_on = await module.is_enabled("images")
        section_lines.append(await season_review_report.image_section(
            self.bot.image_drawing, images_on
        ))
        report: list[str] = []
        for block in section_lines:
            body = "\n".join(block).strip()
            if body:
                report.append(body)

        faults = await self.bot.configuration_faults(season.id, interaction.guild)
        if faults:
            body = "\n".join(f"- {fault}" for fault in faults)
            report.append(
                "⛔ **The configuration cannot be confirmed yet.**\n"
                f"{body}\n"
                "Put these right, then run `/season config-review` again."
            )
        await self._ask_review(
            interaction, "/season config-review", season.id, report, [],
            offered=not faults, view="configuration",
            question=(
                "📋 **Do you confirm this season's configuration?**\n"
                f"Reviewed by <@{interaction.user.id}>. Confirmation is open to them or to a "
                f"league admin for the next {REVIEW_MINUTES} minutes. Once "
                "confirmed, the team list, the game edition, test mode and the signup module, "
                "save its time slots, are fixed for this season."
            ),
        )

    # No command confirms placements. They are confirmed from the button `/season placements-review`
    # posts and from nowhere else: the review is the evidence the confirmation rests on, and a
    # command that could be run without one would let a manager commit a season they had not looked
    # at. The button carries its own five-minute window, so what is confirmed is always a season
    # someone has just read.

    @season.command(
        name="status",
        description="View a summary of the season being raced.",
    )
    @league_manager_only
    @changes_nothing
    async def season_status(self, interaction: discord.Interaction) -> None:
        status = await build_season_status(
            self.bot.db_path,
            self.bot.round_jobs,
            now=self.bot.change_queue.now(),
            round_progress_read=self.bot.round_progress_read,
            round_leads_read=self.bot.round_leads_read,
            module_service=self.bot.module_service,
        )
        # Split between rounds, so that no round is parted from its steps; private throughout.
        first, *rest = chunk_message(status, records=True)
        await interaction.response.send_message(first, ephemeral=True)
        for part in rest:
            await interaction.followup.send(part, ephemeral=True)

    @season.command(
        name="cancel",
        description="Cancel the season from signups on (league admin only, irreversible).",
    )
    @league_admin_only
    async def season_cancel(self, interaction: discord.Interaction) -> None:
        season = await self.bot.season_service.get_setup_or_active_season()
        if season is None:
            await refuse(interaction, SEASON_NO_SEASON, what=describe(interaction))
            return

        # A season being set up is ended by this command from its signup window on, as an abort
        # ends it before; the stage sets are the change's, which judges them again as it runs.
        if season.stage in ABORT_STAGES | CANCEL_BEFORE_RACED_STAGES:
            hand = await season_end_in_hand(self.bot.db_path, season.id)
            if hand is not None:
                await refuse(
                    interaction,
                    season_end_refusal(SEASON_ABORT, hand, season.season_number),
                    what=describe(interaction),
                )
                return
            if season.stage in ABORT_STAGES:
                await refuse(interaction, CANCEL_ONLY_ONCE_OPEN, what=describe(interaction))
                return
            await self._offer_the_season_end(
                interaction,
                SEASON_ABORT,
                {"season_id": season.id, "command": BY_CANCEL},
                season_number=season.season_number,
                confirm_label="\U0001f5d1\ufe0f Cancel the season",
                question=(
                    "Its signups are cancelled with their wizards, and the season and every "
                    "record belonging to it are deleted; it takes no number."
                ),
                act="cancel",
            )
            return

        # Every other gate (a season pending completion, a round being amended, a submission
        # holding accepted results) is the change type's check, made when the command is run, so
        # that a refusal comes at once with no panel to press, and again when the admin presses
        # the act's button and as the cancellation comes up to run, in the words this command
        # used.
        await self._offer_the_season_end(
            interaction,
            SEASON_CANCEL,
            {"season_id": season.id, "season_number": season.season_number},
            season_number=season.season_number,
            confirm_label="\U0001f5d1\ufe0f Cancel the season",
            question=(
                "Its scheduled work is removed, its divisions and rounds that may still be "
                "cancelled are, and the cancellation is announced. The season stays in the "
                "archive, cancelled."
            ),
            act="cancel",
        )

    async def _offer_the_season_end(
        self,
        interaction: discord.Interaction,
        kind: str,
        payload: dict[str, Any],
        *,
        season_number: int,
        confirm_label: str,
        act: Literal["cancel", "abort"],
        question: str,
    ) -> None:
        """Offer the admin a private panel whose act's button asks the queue to end the season.

        The change is judged now, and a refusal comes at once with no panel to press; the panel
        is the command's response, and the queue's acknowledgement is the press's. "Keep it"
        asks nothing and records the cancel. *act* is the command that was run.
        """
        what = describe(interaction)
        if await self.bot.change_queue.refused_now(
            kind, payload, interaction=interaction, what=what
        ):
            return
        view = AskOnConfirmView(
            change_queue=self.bot.change_queue,
            output_router=self.bot.output_router,
            member=interaction.user,
            what=what,
            question_kind=kind,
            payload=payload,
            confirm_label=confirm_label,
            again=f"Run `/season {act}` again",
            about=f"{kind}:{payload['season_id']}",
        )
        await interaction.response.send_message(
            f"\u26a0\ufe0f {act.capitalize()} **season {season_number}**? {question} "
            "**This cannot be undone.**",
            view=view,
            ephemeral=True,
        )
        view.bind(interaction.edit_original_response)

    @season.command(
        name="rearm",
        description="Arm the timed work of every round of the season again (league admin only).",
    )
    @league_admin_only
    async def season_rearm(self, interaction: discord.Interaction) -> None:
        """Ask the change queue to arm each round of the season's timed work again.

        What each round owes is judged when it runs, and the season's gates are the change's
        check (`round_rearm_requests`); this command only finds the season and asks. A division,
        or one round, is a league manager's `/round rearm`."""
        season = await self.bot.season_service.get_confirmed_season()
        if season is None:
            await refuse(
                interaction,
                await rearm_stage_refusal(self.bot.season_service, SEASON_REARM_COMMAND),
                what=describe(interaction),
            )
            return

        await self.bot.change_queue.ask(
            ROUNDS_REARM,
            {
                "season_id": season.id,
                "season_number": season.season_number,
                "division_id": None,
                "division_name": None,
            },
            interaction=interaction,
            what=describe(interaction),
        )

    @season.command(
        name="abort",
        description="Abandon a season in configuration or waiting, leaving nothing of it.",
    )
    @league_admin_only
    async def season_abort(self, interaction: discord.Interaction) -> None:
        """Abort the season being set up, before its signup window first opens.

        The season is deleted with every record of it, its signups included, and takes no
        number. Its drivers go through the driver pass — no history is written, the season
        having none — and test mode is switched off. The way out of a test-mode rehearsal or a
        wrong setting while the season is in Configuration or Waiting; from the opening of its
        signup window the season is cancelled with `/season cancel`, which the same change
        carries out. The season is checked here, and a refusal comes at once; otherwise a private
        panel asks, and the act's button asks the change queue
        (`season_end_changes.season_abort_change`), which judges again, acknowledges at once and
        updates the reply, so nothing is deferred.
        """
        season = await self.bot.season_service.get_setup_or_active_season()
        if season is None:
            await refuse(interaction, ABORT_NO_SEASON, what=describe(interaction))
            return

        # Another end of the season in hand is named before the stage is judged, whatever stage
        # the season is in: a cancellation stopped over an ongoing season is told so, not that an
        # ongoing season is cancelled.
        hand = await season_end_in_hand(self.bot.db_path, season.id)
        if hand is not None:
            await refuse(
                interaction,
                season_end_refusal(SEASON_ABORT, hand, season.season_number),
                what=describe(interaction),
            )
            return
        if season.stage not in ABORT_STAGES:
            await refuse(interaction, ABORT_ONLY_BEFORE, what=describe(interaction))
            return

        await self._offer_the_season_end(
            interaction,
            SEASON_ABORT,
            {"season_id": season.id, "command": BY_ABORT},
            season_number=season.season_number,
            confirm_label="\u26d4 Abort the season",
            question=(
                "The season and every record belonging to it are deleted, its signups "
                "included; it takes no number and leaves nothing in the archive."
            ),
            act="abort",
        )

    @season.command(
        name="complete",
        description="Mark the current season as complete (every round must be finalised).",
    )
    @league_admin_only
    async def season_complete(
        self,
        interaction: discord.Interaction,
    ) -> None:
        season = await self.bot.season_service.get_confirmed_season()
        if season is None:
            await refuse(
                interaction,
                "\u274c No season is being raced, so there is none to complete.",
                what=describe(interaction),
            )
            return

        # Every other gate (a round being amended, rounds outstanding, a division unfinished) is
        # the change type's check, made now and again as the completion comes up to run. The
        # queue's acknowledgement is this command's response, so nothing is deferred.
        await self.bot.change_queue.ask(
            SEASON_COMPLETE,
            {"season_id": season.id, "season_number": season.season_number},
            interaction=interaction,
            what=describe(interaction),
        )
