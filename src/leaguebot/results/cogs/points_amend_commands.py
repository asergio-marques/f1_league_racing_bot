"""`PointsAmendCommands`: the `/results amend` subgroup, the season's points mid-season.

The commands that switch amendment mode on and off, stage a change to a session's points, the
fastest-lap bonus or its position limit, revert the staged changes and review them for approval,
with the form and the review panel they post (`BulkAmendSessionModal`, the amend review).
"""
from __future__ import annotations

import discord
from discord import app_commands

from leaguebot.core.models.season import Season
from leaguebot.results.models.switch import SWITCH_KEY
from leaguebot.results.cogs.results_group import (
    MODULE_OFF,
    RACE_SESSION_CHOICES,
    AMEND_GROUP,
    SESSION_CHOICES,
    ResultsSubgroup,
)
from leaguebot.results.services.points.amendment_settings import (
    AMEND_FASTEST_LAP,
    AMEND_MODE,
    AMEND_POINTS,
    AMEND_REVERT,
)
from leaguebot.results.services.points.amendment_mode_service import review_about, review_panel
from leaguebot.results.services.points.points_amendment_change import (
    KIND as POINTS_AMENDMENT,
    already_approving_refusal,
    approval_in_hand,
    refuse_while_approval_in_hand,
)
from leaguebot.results.services.points.points_paste import bulk_refusal, parse_bulk_lines
from leaguebot.core.utils.channel_guard import league_admin_only, league_manager_only
from leaguebot.framework.utils.interaction_errors import describe
from leaguebot.framework.services.posting.one_shot_view import AskOnConfirmView
from leaguebot.framework.services.posting.output_router import OutputRouter
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.framework.utils.league_bot import bot_of
from leaguebot.framework.utils.league_server import LeagueModal
from leaguebot.framework.utils.log_lines import refuse
from leaguebot.framework.utils.member_names import interaction_member
from leaguebot.core.utils.season_gate import season_for_command
from leaguebot.utils.messages import chunk_message
from leaguebot.image.services.render.image_drawing import as_image_drawing

#: What Keep it, and the amend review panel's lapse, leave beneath their line in the log channel.
_NOTHING_APPROVED = (
    "Nothing has been approved. The staged changes and amendment mode remain. "
    "Run /results amend review again."
)

#: How long the amend review panel waits for an answer before it lapses.
_AMEND_REVIEW_LAPSE_SECONDS = 300
#: What the amend review panel reads once Keep it is pressed.
_AMEND_REVIEW_KEPT = "\u21a9\ufe0f Kept. Modification store and amendment mode remain active."
#: What the lapsed amend review panel tells the admin who ran it.
_AMEND_REVIEW_LAPSED = (
    "\u231b This review lapsed after five minutes. Nothing has been approved. The staged "
    "changes and amendment mode remain. Run `/results amend review` again."
)


class _AmendReviewView(AskOnConfirmView):
    """The amend review's panel: approve the staged changes, or keep them staged.

    The shared confirm-or-keep panel that asks the queue the one change (`AskOnConfirmView`):
    **📝 Approve the changes** closes the panel and asks the season's approval of the changes the
    panel listed (*listed*), and **Keep it** and a lapse change nothing, are recorded and close it
    in place.

    **A league admin's**, as the command that posts it is, and sent only to them. The panel is
    bound to the follow-up that carries it, so that its own text is what is replaced: the
    command's token lasts fifteen minutes, and the lapse comes after five, in its own words
    (`_AMEND_REVIEW_LAPSED`). The approval is the change's from the press on: every check, the
    approval and its replies are the queue's (#439).
    """

    def __init__(
        self,
        *,
        member: discord.abc.User,
        change_queue: ChangeQueue,
        output_router: OutputRouter,
        what: str,
        season: Season,
        listed: tuple[str, ...],
    ) -> None:
        super().__init__(
            change_queue=change_queue,
            output_router=output_router,
            member=member,
            what=what,
            question_kind=POINTS_AMENDMENT,
            payload={
                "season_id": season.id,
                "season_number": season.season_number,
                "listed": list(listed),
            },
            about=review_about(season.id),
            confirm_label="\U0001f4dd Approve the changes",
            kept_text=_AMEND_REVIEW_KEPT,
            not_done_detail=_NOTHING_APPROVED,
            lapse_text=_AMEND_REVIEW_LAPSED,
            timeout=_AMEND_REVIEW_LAPSE_SECONDS,
        )


class BulkAmendSessionModal(LeagueModal, title="Bulk Amend Session Points"):
    """Modal for bulk-amending session points in the modification store.

    All or nothing, on the same terms as `BulkConfigSessionModal`: every line is parsed, and
    the module, the season and amendment mode checked, before anything is staged, and the
    paste is staged in one transaction.
    """

    entries: discord.ui.TextInput = discord.ui.TextInput(
        label="position, points — one per line",
        style=discord.TextStyle.paragraph,
        placeholder="1, 25\n2, 18\n3, 15",
        required=True,
        max_length=2000,
    )

    def __init__(
        self,
        config_name: str,
        session: app_commands.Choice,
        db_path: str,
    ) -> None:
        super().__init__()
        self._config_name = config_name
        self._session = session
        self._db_path = db_path

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        bot = bot_of(interaction)
        what = "`/results amend bulk-session`"

        if not await bot.module_service.is_enabled(SWITCH_KEY):
            await refuse(interaction, MODULE_OFF, what=what)
            return

        # Gated here as well as on the command that opened it (issue #224). A modal can be
        # submitted long after it was shown, and the season can reach Pending completion in
        # between; the change's check judges it again as it starts.
        season = await season_for_command(
            interaction, bot.season_service, "results amend bulk-session"
        )
        if season is None:
            return

        valid, errors, overrides = parse_bulk_lines(self.entries.value)
        if not valid and not errors:
            await refuse(interaction, "\u274c No entries provided.", what=what)
            return
        if errors:
            reply, reason = bulk_refusal(errors)
            await refuse(interaction, reply, what=what, reason=reason)
            return

        # The mode, the configuration and any approval in hand are the change's to judge.
        await bot.change_queue.ask(
            AMEND_POINTS,
            {
                "season_id": season.id,
                "config": self._config_name,
                "session": self._session.value,
                "pairs": [[position, points] for position, points in valid],
                "bulk": True,
                "notes": overrides,
            },
            interaction=interaction,
            what=what,
        )


class PointsAmendCommands(ResultsSubgroup):
    # ------------------------------------------------------------------
    # /results amend group — T025
    # ------------------------------------------------------------------
    #
    # Every command of this group, and of the reserves, standings and rounds groups,
    # asks `season_for_command` for its season rather than reading the most recent one
    # (issue #224). Two rules follow from that one call, and both were broken before it:
    #
    #   * A **completed or cancelled** season is an archive and is never changed. These
    #     commands read `get_season_for_server` — the highest season id, whatever its status
    #     — so amendment mode could be switched on against a finished season and its points
    #     rewritten, and the reserves toggle wrote to one outright.
    #   * A season **pending completion** has had every division finish or be cancelled.
    #     Nothing is raced, so a standings repost, a results repost and the reserves display
    #     describe nothing anyone will drive under, and the season's points are settled.
    #     What remains open there is repairing a division's channels, amending the results of
    #     a round already final, arming a finished round's next-day clean-ups again, and
    #     completing the season (decided 2026-09-20).
    #
    # Amendment mode left switched on when a season reaches Pending completion therefore
    # cannot be switched off again. That is accepted: nothing blocks `/season complete` on
    # it, so the season still ends and the modification store is simply never applied.

    amend_group = AMEND_GROUP

    @amend_group.command(name="toggle", description="Enable or disable amendment mode for the current season.")
    @league_manager_only
    async def amend_toggle(self, interaction: discord.Interaction) -> None:
        if not await self._module_gate(interaction):
            return

        from leaguebot.results.services.points.amendment_mode_service import (
            get_amendment_state,
        )

        season = await season_for_command(
            interaction, self.bot.season_service, "results amend toggle"
        )
        if season is None:
            return

        # The flip is resolved here, from the state the member saw: a second press while the first
        # waits asks the same thing, and is refused as a repeat. The approval in hand, and whether
        # staged changes forbid turning it off, are the change's to judge.
        state = await get_amendment_state(self.bot.db_path, season.id)
        currently_on = state is not None and state.amendment_active
        await self.bot.change_queue.ask(
            AMEND_MODE,
            {"season_id": season.id, "active": not currently_on},
            interaction=interaction,
            what=describe(interaction),
        )

    @amend_group.command(name="revert", description="Revert all modification store changes to the season points.")
    @league_manager_only
    async def amend_revert(self, interaction: discord.Interaction) -> None:
        if not await self._module_gate(interaction):
            return

        season = await season_for_command(
            interaction, self.bot.season_service, "results amend revert"
        )
        if season is None:
            return
        # The mode being on, and the approval in hand, are the change's to judge.
        await self.bot.change_queue.ask(
            AMEND_REVERT,
            {"season_id": season.id},
            interaction=interaction,
            what=describe(interaction),
        )

    @amend_group.command(name="session", description="Set points in the modification store for a session position.")
    @app_commands.describe(
        name="Config name",
        session="Session type",
        position="Finishing position",
        points="Points to award",
    )
    @app_commands.choices(session=SESSION_CHOICES)
    @league_manager_only
    async def amend_session(
        self,
        interaction: discord.Interaction,
        name: str,
        session: app_commands.Choice[str],
        position: int,
        points: int,
    ) -> None:
        if not await self._module_gate(interaction):
            return
        season = await season_for_command(
            interaction, self.bot.season_service, "results amend session"
        )
        if season is None:
            return
        # The mode, the configuration and any approval in hand are the change's to judge.
        await self.bot.change_queue.ask(
            AMEND_POINTS,
            {
                "season_id": season.id,
                "config": name,
                "session": session.value,
                "pairs": [[position, points]],
                "bulk": False,
            },
            interaction=interaction,
            what=describe(interaction),
        )

    @amend_group.command(name="fl", description="Set fastest-lap bonus in the modification store.")
    @app_commands.describe(
        name="Config name",
        session="Race session type",
        points="FL bonus points",
    )
    @app_commands.choices(session=RACE_SESSION_CHOICES)
    @league_manager_only
    async def amend_fl(
        self,
        interaction: discord.Interaction,
        name: str,
        session: app_commands.Choice[str],
        points: int,
    ) -> None:
        if not await self._module_gate(interaction):
            return
        season = await season_for_command(
            interaction, self.bot.season_service, "results amend fl"
        )
        if season is None:
            return
        await self.bot.change_queue.ask(
            AMEND_FASTEST_LAP,
            {
                "season_id": season.id,
                "config": name,
                "session": session.value,
                "fl_points": points,
            },
            interaction=interaction,
            what=describe(interaction),
        )

    @amend_group.command(name="fl-plimit", description="Set fastest-lap position limit in the modification store.")
    @app_commands.describe(
        name="Config name",
        session="Race session type",
        limit="Highest eligible position",
    )
    @app_commands.choices(session=RACE_SESSION_CHOICES)
    @league_manager_only
    async def amend_fl_plimit(
        self,
        interaction: discord.Interaction,
        name: str,
        session: app_commands.Choice[str],
        limit: int,
    ) -> None:
        if not await self._module_gate(interaction):
            return
        season = await season_for_command(
            interaction, self.bot.season_service, "results amend fl-plimit"
        )
        if season is None:
            return
        await self.bot.change_queue.ask(
            AMEND_FASTEST_LAP,
            {
                "season_id": season.id,
                "config": name,
                "session": session.value,
                "fl_position_limit": limit,
            },
            interaction=interaction,
            what=describe(interaction),
        )

    @amend_group.command(
        name="bulk-session",
        description="Bulk-update points in the modification store for multiple positions via a modal.",
    )
    @app_commands.describe(name="Config name", session="Session type")
    @app_commands.choices(session=SESSION_CHOICES)
    @league_manager_only
    async def bulk_amend_session(
        self,
        interaction: discord.Interaction,
        name: str,
        session: app_commands.Choice[str],
    ) -> None:
        if not await self._module_gate(interaction):
            return
        # Before the modal, not after: showing one and refusing its submission would have a
        # manager type a screenful of positions to no purpose. The submission asks the change,
        # whose check judges it again.
        season = await season_for_command(
            interaction, self.bot.season_service, "results amend bulk-session"
        )
        if season is None:
            return
        if await refuse_while_approval_in_hand(
            interaction, self.bot.db_path, season, what=describe(interaction)
        ):
            return
        await interaction.response.send_modal(
            BulkAmendSessionModal(name, session, self.bot.db_path)
        )

    @amend_group.command(
        name="review",
        description="Review the staged points changes and approve them or keep them staged.",
    )
    @league_admin_only
    async def amend_review(self, interaction: discord.Interaction) -> None:
        """Review the modification store and approve it or keep it staged.

        **A league admin's**, and the only command of `/results amend` that is. Approval
        overwrites the season's points entire and nothing undoes it; everything else in the
        group writes the modification store, which `/results amend revert` discards.

        A panel too long for one message is sent in as many as it needs, its buttons on the last
        (#722); attendance's warning of the sanctions approving would apply is part of it.

        The tier is asked of the whole command rather than of the 📝 Approve the changes button
        alone, which is where it naturally belongs. The panel below is sent `ephemeral=True`, so
        only the member who ran the command can see or press it — a button asking a higher
        tier than the command that posted it would show a league manager a button they
        cannot press, with no league admin able to see it either. Splitting the two would
        need the panel made public, on the model of the season-approval question, and that
        is a larger change than this one.

        **Refused while an approval of the season's points is in hand**, posting no panel. It is
        asked once the panel is drawn and before anything is posted, so that an approval pressed
        on an open review while this one was drawn is caught, and ahead of the amendment-mode
        refusal, so that an approval whose save has already turned the mode off is still named as
        in hand. A press between that check and the post is the moment left: that panel's approval
        is refused.
        """
        if not await self._module_gate(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        season = await season_for_command(
            interaction, self.bot.season_service, "results amend review"
        )
        if season is None:
            return

        panel = await review_panel(
            self.bot.db_path, season, bot=self.bot, module_service=self.bot.module_service,
            attendance=self.bot.attendance_after_review,
            drawing=as_image_drawing(self.bot.image_drawing),
        )
        job = await approval_in_hand(self.bot.db_path, season.id)
        if job is not None:
            await refuse(interaction, already_approving_refusal(job), what=describe(interaction))
            return
        if panel is None:
            await refuse(
                interaction, "\u274c Amendment mode is not active.", what=describe(interaction)
            )
            return

        view = _AmendReviewView(
            member=interaction.user,
            change_queue=self.bot.change_queue,
            output_router=self.bot.output_router,
            what=describe(interaction),
            season=season,
            listed=panel.listed,
        )
        # Nothing is cut (#722): a panel too long for one message goes in as many as it needs, the
        # buttons and the question on the last, which is the one the panel closes in place.
        *earlier, last = chunk_message(f"{panel.text}\n\nApprove these changes? **Keep it** leaves them staged, with amendment mode still on.")
        for part in earlier:
            await interaction.followup.send(part, ephemeral=True)
        posted = await interaction.followup.send(
            last,
            view=view,
            ephemeral=True,
            wait=True,
        )
        view.bind(posted.edit)
        await self.bot.output_router.post_log(
            f"{interaction_member(interaction)} | /results amend review | Review posted"
        )
