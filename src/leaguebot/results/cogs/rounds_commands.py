"""`RoundsCommands`: the `/results rounds` subgroup, the rounds repost and the round amendment.

The session picker the amendment posts (`_AmendSessionsView`) is here with it.
"""
from __future__ import annotations

import discord
from discord import app_commands

from leaguebot.results.models.switch import SWITCH_KEY
from leaguebot.core.models.round import RoundFormat
from leaguebot.results.cogs.results_group import ROUNDS_GROUP, ResultsSubgroup
from leaguebot.results.models.points_config import SessionType
from leaguebot.core.utils.channel_guard import league_admin_only, league_manager_only
from leaguebot.framework.services.posting.one_shot_view import OneShotView
from leaguebot.framework.services.posting.output_router import OutputRouter
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.framework.utils.interaction_errors import describe
from leaguebot.framework.utils.league_server import (
    CallbackButton,
    CallbackSelect,
    guild_of,
)
from leaguebot.framework.utils.log_lines import record_abandoned, refuse
from leaguebot.core.utils.season_gate import season_for_command
from leaguebot.framework.utils.autocomplete import bounded_autocomplete


#: What a `/results rounds amend` left at its session picker leaves beneath its line. Like the
#: lapsed picker's text, it claims nothing of how the round stands, which may have been amended
#: by another command meanwhile.
_PICKER_ENDED = (
    "Nothing was amended from this choice. "
    "Run `/results rounds amend` again if it is still needed."
)
#: What the session picker reads once it lapses.
_PICKER_LAPSED = (
    "\u231b The choice of sessions lapsed. Nothing was amended from it. "
    "Run `/results rounds amend` again if it is still needed."
)

# ---------------------------------------------------------------------------
# /results rounds amend — what one amendment has opened, and the choice of its sessions
# ---------------------------------------------------------------------------


class _AmendSessionsView(OneShotView):
    """Choose which of a round's sessions an amendment re-enters (#345, decided 2026-09-21).

    Several at once, because a round's reports and appeals are reviewed together: amending the
    sessions one at a time would mean a review, and a division-wide repost, for each.

    Posted ephemerally to the member who ran the command, so nobody else can answer it. Times
    out with the paste, rather than holding the command open for ever.

    It closes in place, with no buttons, on a Continue, a Cancel and a lapse (`OneShotView`), and
    the Cancel and the lapse are recorded by the view, so that a lapse is recorded wherever the
    command is. *what* is the amendment as the log names it; a refused Continue is recorded
    against it. The command waits for the view, and asks the amendment once it is continued, and
    on that alone (`continued`).

    **One picker is open on a round** (*round_id*): a newer one closes it, and its command ends
    there, whatever sessions were ticked.
    """

    def __init__(
        self,
        sessions: list[tuple[str, str]],
        *,
        member: discord.abc.User,
        change_queue: ChangeQueue,
        output_router: OutputRouter,
        what: str,
        round_id: int,
    ) -> None:
        self._command = what
        super().__init__(
            change_queue=change_queue,
            output_router=output_router,
            member=member,
            what=what,
            lapse_detail=_PICKER_ENDED,
            lapse_text=_PICKER_LAPSED,
            timeout=300,
            about=f"results.rounds.amend.sessions:{round_id}",
        )
        #: Each session's value and label, in the racing order the round runs them in.
        self._sessions = sessions
        #: The session-type values chosen, in the order the select reports them.
        self.selected: list[str] = []
        #: Set by Continue alone; the view also stops on a Cancel, a lapse and a replacement.
        self.continued = False
        self._select = CallbackSelect(
            placeholder="Sessions to amend",
            min_values=1,
            max_values=len(sessions),
            options=[discord.SelectOption(label=label, value=value) for value, label in sessions],
            row=0,
            on_choose=self._chosen,
        )
        self.add_item(self._select)
        go = CallbackButton(
            label="Continue",
            style=discord.ButtonStyle.success,
            row=1,
            on_press=self._continue,
        )
        self.add_item(go)
        cancel = CallbackButton(
            label="\u274c Cancel",
            style=discord.ButtonStyle.secondary,
            row=1,
            on_press=self._cancel,
        )
        self.add_item(cancel)

    async def _chosen(self, interaction: discord.Interaction) -> None:
        self.selected = list(self._select.values)
        await interaction.response.defer()

    async def _continue(self, interaction: discord.Interaction) -> None:
        if not self.selected:
            await refuse(
                interaction,
                "Choose at least one session first.",
                what=f"the \u201cContinue\u201d button of {self._command}",
            )
            return
        if not await self.claim(interaction):
            return
        self.continued = True
        labels = [label for value, label in self._sessions if value in self.selected]
        await self.close(
            interaction, f"\U0001f4cb Amending {', '.join(labels)}. The outcome follows."
        )

    async def _cancel(self, interaction: discord.Interaction) -> None:
        if not await self.claim(interaction):
            return
        await self.close(interaction, "\u2139\ufe0f Amendment cancelled.")
        await record_abandoned(
            interaction.client,
            interaction.user,
            what=self._command,
            lapsed=False,
            detail=_PICKER_ENDED,
        )


class RoundsCommands(ResultsSubgroup):
    rounds_group = ROUNDS_GROUP

    @rounds_group.command(name="sync", description="Force a results repost for all rounds in a division.")
    @app_commands.describe(division="Division name")
    @league_manager_only
    async def rounds_sync(self, interaction: discord.Interaction, division: str) -> None:
        if not await self._module_gate(interaction):
            return
        await interaction.response.defer(ephemeral=True)

        season = await season_for_command(
            interaction, self.bot.season_service, "results rounds sync"
        )
        if season is None:
            return

        divisions = await self.bot.season_service.get_divisions(season.id)
        div = next((d for d in divisions if d.name.lower() == division.lower()), None)
        if div is None:
            await refuse(
                interaction, f"\u274c Division '{division}' not found.", what=describe(interaction)
            )
            return
        if not await self._sync_gate(interaction, div, what=describe(interaction)):
            return

        from leaguebot.results.services.publishing.results_post_service import division_repost_status
        from leaguebot.results.services.publishing.rounds_sync_change import ROUNDS_SYNC

        # The channel and the rounds are read here to answer at once, as the command always has;
        # the repost itself is a change on the queue, which checks them again when it runs.
        status = await division_repost_status(self.bot.db_path, div.id, guild_of(interaction))

        if status == "ok":
            await self.bot.change_queue.ask(
                ROUNDS_SYNC, {"division_id": div.id, "division_name": div.name},
                interaction=interaction, what="`/results rounds sync`",
                refusal_what=describe(interaction),
            )
        elif status == "no_rounds":
            await self._answer_nothing_changed(
                interaction,
                "results rounds sync",
                f"No completed rounds found for **{division}**. No results to post.",
                f"division: {div.name}",
                "reason: no completed rounds, so nothing was posted",
            )
        else:  # no_channel
            await refuse(
                interaction,
                f"\u274c Division '{division}' has no results channel configured.",
                what=describe(interaction),
            )

    # ------------------------------------------------------------------
    # /results rounds amend
    # ------------------------------------------------------------------

    @rounds_group.command(
        name="amend",
        description="Re-submit results for one session of a completed round.",
    )
    @app_commands.describe(
        division_name="Division name",
        round_number="Round number",
        session="Session to amend (if omitted, bot will ask)",
    )
    @league_admin_only
    async def rounds_amend(
        self,
        interaction: discord.Interaction,
        division_name: str,
        round_number: int,
        session: str | None = None,
    ) -> None:
        """Amend the results of a round that has reached FINAL.

        **A league admin's**, unlike `/results rounds sync` beside it, and unlike what a
        reading of the name suggests. Once the last corrected paste is in, `results.amend.stage_one`
        supersedes what the league raced: `amend_round_results_on` snapshots the chosen sessions,
        then writes their corrected classifications over them, re-points their verdicts and
        rescores the standings. It sits with the other commands that rewrite what a league is
        built from.

        Adding, amending and importing rounds stay a league manager's; cancelling and
        deleting one are a league admin's for the same reason this is.

        **An amendment that ends before stage one lets the division go** (#345). From the moment
        its record is in, an amendment holds its division — no other amendment, paste, approval
        or sync — and until stage one writes, it carries no deadline for the sweep to act on.
        Nothing has been written by then, so no ending has anything to put back: each drops
        the drafts and closes the row. A refused paste does so through `end_amendment` and
        asks `results.amend.close` to delete the channel. The league's cancel and the lapse
        are `results.amend.cancel` and `results.amend.lapse`, which resolve the names, revert
        and delete the channel. The closed row stays until the round's next amendment
        replaces it, or until a restart forgets it, first deleting its channel where an
        earlier deletion failed.
        """
        from leaguebot.framework.models.change import VerdictKind
        from leaguebot.core.utils.season_gate import LIVE_STAGES, season_for_command
        from leaguebot.results.models.points_config import SessionType
        from leaguebot.results.services.round_amendment.amend_changes import (
            COMMAND,
            KIND,
            amendable_sessions,
            label_of,
            session_named,
        )

        if not await self.bot.module_service.is_enabled(SWITCH_KEY):
            await refuse(
                interaction,
                "\u274c The Results & Standings module is not enabled.",
                what=describe(interaction),
            )
            return

        # The live season, not the most recent one (issue #224): amending a completed or
        # cancelled season's results is what the archive rule forbids. Pending completion is
        # named deliberately: amending a final round's results is one of the three things still
        # open there (decided 2026-09-20).
        season = await season_for_command(
            interaction, self.bot.season_service, COMMAND, stages=LIVE_STAGES
        )
        if season is None:
            return
        divisions = await self.bot.season_service.get_divisions(season.id)
        div = next((d for d in divisions if d.name.lower() == division_name.lower()), None)
        if div is None:
            await refuse(
                interaction, f"\u274c Division `{division_name}` not found.",
                what=describe(interaction),
            )
            return
        rounds = await self.bot.season_service.get_division_rounds(div.id)
        rnd = next((r for r in rounds if r.round_number == round_number), None)
        if rnd is None:
            await refuse(
                interaction, f"\u274c Round {round_number} not found.", what=describe(interaction)
            )
            return

        # Everything else the command refuses is the change's check, judged here and again when
        # the change runs, so an amendment waiting behind a stopped queue is refused as it would
        # be now. A request asked with no sessions is refused for any reason but the choice.
        queue = self.bot.change_queue
        what = f"/results rounds amend {div.name} {rnd.round_number}"
        what_amended = f"`/results rounds amend` of round {rnd.round_number} ({div.name})"
        asked = {"round_id": rnd.id, "division_id": div.id}
        if session is not None:
            named = session_named(session, is_sprint=rnd.format is RoundFormat.SPRINT)
            if named is None:
                # The option is an autocomplete, so a manager may type past its suggestions.
                await refuse(
                    interaction,
                    f"\u274c `{session}` is not one of this round's sessions. Pick the "
                    "session from the list the option offers.",
                    what=what_amended,
                )
                return
            chosen = [named.value]
        else:
            probe = {**asked, "session_types": []}
            if (await queue.check(KIND, probe)).kind is not VerdictKind.GO:
                await queue.ask(
                    KIND, probe, interaction=interaction, what=what,
                    refusal_what=describe(interaction),
                )
                return
            await interaction.response.defer(ephemeral=True)
            order = list(SessionType)
            present = await amendable_sessions(self.bot.db_path, rnd.id)
            # **Several sessions in one amendment** (#345, decided 2026-09-21). A round's
            # reports and appeals are reviewed together, so the sessions being corrected are
            # re-entered one after another and their decisions reviewed in one pass, with the
            # division rebuilt once at the end.
            sv = _AmendSessionsView(
                [
                    (each.value, label_of(each, is_sprint=rnd.format is RoundFormat.SPRINT))
                    for each in present
                ],
                member=interaction.user,
                change_queue=queue,
                output_router=self.bot.output_router,
                what=what_amended,
                round_id=rnd.id,
            )
            posted = await interaction.followup.send(
                "\U0001f4cb Select the sessions to amend. Each is re-entered in turn, and their "
                "reports and appeals are then reviewed together.",
                view=sv,
                ephemeral=True,
                wait=True,
            )
            sv.bind(posted.edit)
            # A lapse, a cancel and a replacement are the view's: it has closed itself and
            # recorded them.
            if await sv.wait() or not sv.continued:
                return
            chosen = [
                each.value
                for each in sorted((SessionType(v) for v in sv.selected), key=order.index)
            ]
        await queue.ask(
            KIND, {**asked, "session_types": chosen}, interaction=interaction, what=what,
            refusal_what=describe(interaction),
        )

    @bounded_autocomplete()
    async def _amend_session_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        """The sessions of the round `/results rounds amend` names, under the round's own names
        (#720): "Qualifying" and "Race" on a normal round, the sprint's four on a sprint round.

        Each carries the round's own name as its value, which the command maps back through the
        round's format, and is offered in running order. Only the sessions whose results stand are
        offered, as the session chooser offers them. Nothing is offered until the division and
        the round are filled in and found, and a manager may type past the suggestions: the
        command refuses a value that names none of the round's sessions, a stored code included.
        Registered imperatively below, the way `/round`'s track autocomplete is.
        """
        from leaguebot.results.services.round_amendment.amend_changes import (
            amendable_sessions,
            label_of,
        )

        namespace = interaction.namespace
        division_name = getattr(namespace, "division_name", None)
        round_number = getattr(namespace, "round_number", None)
        if not division_name or round_number is None:
            return []
        season = await self.bot.season_service.get_setup_or_active_season()
        if season is None:
            return []
        divisions = await self.bot.season_service.get_divisions(season.id)
        div = next((d for d in divisions if d.name.lower() == str(division_name).lower()), None)
        if div is None:
            return []
        rounds = await self.bot.season_service.get_division_rounds(div.id)
        rnd = next((r for r in rounds if r.round_number == round_number), None)
        if rnd is None:
            return []
        suggested = []
        for each in await amendable_sessions(self.bot.db_path, rnd.id):
            name = label_of(each, is_sprint=rnd.format is RoundFormat.SPRINT)
            if current.lower() in name.lower():
                suggested.append(app_commands.Choice(name=name, value=name))
        return suggested

    rounds_amend.autocomplete("session")(_amend_session_autocomplete)
