"""RoundCog — the /round command group.

Commands:
  /round add      — add a round to pending setup (auto-numbered by date)
  /round add-bulk — add many rounds to one division from a pasted list
  /round add-xml  — add rounds to one or more divisions from XML
  /round amend    — amend a round's track, format or date
  /round delete   — remove a round and renumber (setup only)
  /round cancel   — cancel a round in the active season
  /round rearm    — arm a round's, or a division's, timed work again (league manager)
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any

import discord
from discord import app_commands
from discord.ext import commands

from leaguebot.framework.db.database import AUTOCOMPLETE_TIMEOUT_SECONDS
from leaguebot.core.models.round import Round as RoundModel
from leaguebot.core.models.round import RoundFormat
from leaguebot.core.services.cancellations.cancellation_changes import (
    ROUND_CANCEL,
    ROUND_REARM,
    cancellation_holding_amendment,
)
from leaguebot.core.services.rounds.round_amend_change import (
    ROUND_AMEND,
    field_name,
    payload_changes,
)
from leaguebot.core.services.rounds.round_add_changes import (
    ADD as ROUND_ADD,
    IMPORT as ROUND_IMPORT,
    add_payload,
    import_payload,
)
from leaguebot.core.services.rounds.round_delete_change import ROUND_DELETE
from leaguebot.core.services.rounds.round_rearm_requests import (
    REARM_COMMAND,
    ROUNDS_REARM,
    rearm_payload,
    rearm_stage_refusal,
)
from leaguebot.core.services.rounds.setup_round_amend_change import (
    ROUND_AMEND_SETUP,
    amend_payload as amend_setup_payload,
)
from leaguebot.core.services.seasons.season_end_changes import season_end_in_hand, season_end_refusal
from leaguebot.core.services.rounds.amendment_rules_service import (
    amendment_changes_nothing,
    as_saved,
)
import leaguebot.core.services.rounds.track_service as track_service
from leaguebot.core.services.seasons.season_service import SeasonImmutableError
from leaguebot.framework.utils.autocomplete import bounded_autocomplete
from leaguebot.core.utils.input_validator import parse_datetime
from leaguebot.core.utils.channel_guard import league_admin_only, league_manager_only
from leaguebot.framework.utils.league_bot import LeagueBot, bot_of
from leaguebot.framework.utils.interaction_errors import describe, describe_form, report_failure
from leaguebot.framework.services.posting.one_shot_view import AskOnConfirmView, OneShotView
from leaguebot.framework.utils.league_server import LeagueModal
from leaguebot.framework.utils.log_lines import record_abandoned, refuse
from leaguebot.utils.messages import discord_ts
from leaguebot.core.utils.round_import import (
    ParsedDivisionRounds,
    format_import_errors as _format_import_errors,
    parse_bulk_round_lines,
    parse_round_xml,
)

if TYPE_CHECKING:
    from leaguebot.framework.services.posting.output_router import OutputRouter
    from leaguebot.framework.services.queue.change_queue import ChangeQueue


# ---------------------------------------------------------------------------
# Bulk round import
# ---------------------------------------------------------------------------

class BulkRoundModal(LeagueModal, title="Add rounds in bulk"):
    """The pasted calendar of one division, a round per line.

    Times are stated in UTC, which is what a round is stored in — so unlike the XML
    import this format cannot meet a daylight-saving gap, and needs no zone.
    """

    entries: discord.ui.TextInput = discord.ui.TextInput(
        label="datetime UTC, format, track — one per line",
        style=discord.TextStyle.paragraph,
        placeholder=(
            "2026-06-14T18:00, Normal, 14\n"
            "2026-06-21T18:00, Sprint, Hungaroring\n"
            "2026-06-28T18:00, Mystery"
        ),
        required=True,
        max_length=2000,
    )

    def __init__(self, division_name: str) -> None:
        super().__init__()
        self._division_name = division_name

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        rounds, errors = parse_bulk_round_lines(self.entries.value)
        if errors:
            await refuse(
                interaction,
                _format_import_errors(errors),
                what=describe_form(self),
                reason="\n".join(errors),
            )
            return
        if not rounds:
            await refuse(
                interaction,
                "❌ Nothing to add — no rounds were given.",
                what=describe_form(self),
            )
            return

        await _run_round_import(
            interaction,
            [ParsedDivisionRounds(division_name=self._division_name, rounds=rounds)],
            source="/round add-bulk",
            what=describe_form(self),
        )


class XmlRoundModal(LeagueModal, title="Add rounds from XML"):
    """A calendar of one or more divisions, each round stated in its local time."""

    payload: discord.ui.TextInput = discord.ui.TextInput(
        label="XML payload",
        style=discord.TextStyle.paragraph,
        # A placeholder is capped at 100 characters, which the full schema does not fit
        # in — Discord refuses the whole modal with a 400 rather than truncating it. So
        # this names the elements rather than laying them out; the shape is in the
        # README and in `docs/how-to/configuring-the-core-bot.md`.
        placeholder=(
            '<config><division name="Pro"><round>'
            "<datetime><timezone><format><track>"
        ),
        required=True,
        max_length=4000,
    )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        divisions, errors = parse_round_xml(self.payload.value)
        if errors:
            await refuse(
                interaction,
                _format_import_errors(errors),
                what=describe_form(self),
                reason="\n".join(errors),
            )
            return
        if not any(entry.rounds for entry in divisions):
            await refuse(
                interaction,
                "❌ Nothing to add — no rounds were given.",
                what=describe_form(self),
            )
            return

        await _run_round_import(
            interaction, divisions, source="/round add-xml", what=describe_form(self)
        )


async def _run_round_import(
    interaction: discord.Interaction,
    parsed: list[ParsedDivisionRounds],
    *,
    source: str,
    what: str,
) -> None:
    """Ask the change queue for a parsed calendar. Shared by both import modals.

    The interaction is already deferred. The queue refuses what the import has always been refused
    for, at the ask and again as the change starts, and adds every round across its divisions in
    one save (`core/services/rounds/round_add_changes.py`). *what* names the form as the log channel
    should read a refusal of it, which the form passes in (`describe_form`), this function holding
    no form.
    """
    await bot_of(interaction).change_queue.ask(
        ROUND_IMPORT, import_payload(source, parsed), interaction=interaction, what=what,
    )


class RoundCog(commands.Cog):
    def __init__(self, bot: LeagueBot) -> None:
        self.bot = bot

    round = app_commands.Group(
        name="round",
        description="Round management commands",
        guild_only=True,
        default_permissions=None,
    )

    @round.command(
        name="add",
        description="Add a round to a division. Round number is auto-derived from scheduled date.",
    )
    @app_commands.describe(
        division_name="Name of the division this round belongs to",
        format="Round format (NORMAL, SPRINT, MYSTERY, ENDURANCE)",
        scheduled_at="Race date/time in ISO format (YYYY-MM-DDTHH:MM:SS UTC)",
        track="Track ID or name (e.g. 27 or United Kingdom). Leave blank for Mystery rounds.",
    )
    @league_manager_only
    async def round_add(
        self,
        interaction: discord.Interaction,
        division_name: str,
        format: str,
        scheduled_at: str,
        track: str = "",
    ) -> None:
        """Add a round: ask the change queue for it, which refuses what the command has always
        refused at the ask and again as the change starts, and adds the round, renumbers its
        division and records it in one save (`core/services/rounds/round_add_changes.py`).

        Deferred before anything else: the check loads and parses the calendar template, which
        can outlast Discord's three-second window, and the queue's acknowledgement then lands on
        an expired token (404 Unknown interaction).
        """
        await interaction.response.defer(ephemeral=True)
        await self.bot.change_queue.ask(
            ROUND_ADD, add_payload(division_name, format, scheduled_at, track),
            interaction=interaction, what=describe(interaction),
        )

    # ── /round add-bulk and /round add-xml ────────────────────────────────
    #
    # Flat siblings of `add` rather than `add bulk` and `add xml`: `/round add` is itself a
    # command, and Discord lets a name be a command or a group of them, never both. The
    # hyphenated shape follows `/results config bulk-session`.

    @round.command(
        name="add-bulk",
        description="Add many rounds to one division from a pasted list (setup only).",
    )
    @app_commands.describe(division_name="Division these rounds belong to")
    @league_manager_only
    async def round_add_bulk(
        self, interaction: discord.Interaction, division_name: str
    ) -> None:
        """Open the paste-a-calendar modal for one division.

        **Deliberately does not defer**, unlike every other command of this flow:
        `send_modal` must be the interaction's first response, and a deferred interaction
        cannot open one. The work — and the deferral — happens in the modal's `on_submit`.
        """
        await interaction.response.send_modal(BulkRoundModal(division_name))

    @round.command(
        name="add-xml",
        description="Add rounds to one or more divisions from XML (setup only).",
    )
    @league_manager_only
    async def round_add_xml(self, interaction: discord.Interaction) -> None:
        """Open the XML import modal.

        Does not defer, for the reason given on `round_add_bulk`.
        """
        await interaction.response.send_modal(XmlRoundModal())

    @bounded_autocomplete()
    async def _track_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        """The circuits, offered to both `/round add` and `/round amend`.

        One callback registered against both parameters \u2014 it was two byte-identical copies,
        which is one more place for the two to drift apart than is useful. Registered
        imperatively below, the way the `/images test` division autocomplete already is.

        The shorter lock wait matters here: an autocomplete has three seconds and cannot be
        deferred, so giving up early and offering nothing beats answering into an expired
        interaction token.
        """
        results: list[app_commands.Choice[str]] = []
        _tracks = await track_service.list_tracks(
            self.bot.db_path, timeout=AUTOCOMPLETE_TIMEOUT_SECONDS
        )
        for r in _tracks:
            label = f"{r['id']:02d} \u2013 {r['name']}"
            if current.lower() in label.lower():
                results.append(app_commands.Choice(name=label, value=r["name"]))
        return results[:25]

    async def _record_round_unchanged(
        self,
        interaction: discord.Interaction,
        command: str,
        division_name: str,
        round_number: int,
    ) -> None:
        """Answer and record a `/round amend` given only the values the round already holds.

        It changes nothing, writes no audit entry and offers no confirmation, and records that
        nothing was changed (the core specification's "The record of what changed").
        """
        await interaction.followup.send(
            f"\u2139\ufe0f Round {round_number} in **{division_name}** already holds those values. "
            "Nothing was changed.",
            ephemeral=True,
        )
        await self.bot.output_router.post_log(
            f"{interaction.user.display_name} (<@{interaction.user.id}>) | {command} | "
            "Nothing changed\n"
            f"  division: {division_name}\n"
            f"  round: {round_number}\n"
            "  reason: the values given are the ones it holds",
        )

    @round.command(
        name="amend",
        description="Amend a round's track, moment or format. Says what it costs before it does it.",
    )
    @app_commands.describe(
        division_name="Name of the division containing this round",
        round_number="The round number to amend",
        track="New track ID or name (leave blank to keep current)",
        scheduled_at="New race datetime in ISO format YYYY-MM-DDTHH:MM:SS (leave blank to keep current)",
        format="New format: NORMAL, SPRINT, MYSTERY, or ENDURANCE (leave blank to keep current)",
    )
    @league_manager_only
    async def round_amend(
        self,
        interaction: discord.Interaction,
        division_name: str,
        round_number: int,
        track: str = "",
        scheduled_at: str = "",
        format: str = "",
    ) -> None:
        # Deferred before any work: the reads below can outlast Discord's three-second window,
        # and the reply then lands on an expired token (404 Unknown interaction).
        await interaction.response.defer(ephemeral=True)

        if not any([track, scheduled_at, format]):
            await refuse(
                interaction,
                "\u274c Provide at least one field to amend: `track`, `scheduled_at`, or `format`.",
                what=describe(interaction),
            )
            return

        # A season being set up: the change queue judges and amends its round, at the ask and
        # again as the change starts (`core/services/rounds/setup_round_amend_change.py`).
        if await self.bot.season_service.get_setup_season() is not None:
            await self.bot.change_queue.ask(
                ROUND_AMEND_SETUP,
                amend_setup_payload(division_name, round_number, track, scheduled_at, format),
                interaction=interaction, what=describe(interaction),
            )
            return

        # Active-season DB path
        season = await self.bot.season_service.get_confirmed_season()
        if season is None:
            await refuse(
                interaction,
                "\u274c No season is being raced.",
                what=describe(interaction),
            )
            return

        divisions = await self.bot.season_service.get_divisions(season.id)
        div = next((d for d in divisions if d.name.lower() == division_name.lower()), None)
        if div is None:
            await refuse(
                interaction,
                f"\u274c Division `{division_name}` not found.",
                what=describe(interaction),
            )
            return

        rounds = await self.bot.season_service.get_division_rounds(div.id)
        rnd = next((r for r in rounds if r.round_number == round_number), None)
        if rnd is None:
            await refuse(
                interaction,
                f"\u274c Round {round_number} not found in division `{division_name}`.",
                what=describe(interaction),
            )
            return

        amendments: list[tuple[str, object]] = []

        if track:
            _resolved = await track_service.resolve_track(self.bot.db_path, track)
            if _resolved is None:
                await refuse(
                    interaction,
                    f"\u274c Unknown track `{track}`. Use autocomplete to pick a valid track.",
                    what=describe(interaction),
                )
                return
            amendments.append(("track_name", _resolved))

        if scheduled_at:
            new_dt = parse_datetime(scheduled_at)
            if new_dt is None:
                await refuse(
                    interaction,
                    "\u274c Invalid datetime. Use `YYYY-MM-DDTHH:MM:SS`.",
                    what=describe(interaction),
                )
                return
            amendments.append(("scheduled_at", new_dt))

        if format:
            try:
                new_fmt = RoundFormat(format.upper())
            except ValueError:
                await refuse(
                    interaction,
                    f"\u274c Invalid format `{format}`. Use NORMAL, SPRINT, MYSTERY, or ENDURANCE.",
                    what=describe(interaction),
                )
                return
            amendments.append(("format", new_fmt))

        # Judged before anything is offered, and judged again when it is confirmed. An
        # amendment the rules refuse never reaches a confirmation at all.
        _verdict = await _judge_round_amendment(
            self.bot, rnd, amendments,
            now=self.bot.change_queue.now(), held=rounds,
        )
        if not _verdict.allowed:
            await refuse(
                interaction,
                f"\u26d4 **Round {rnd.round_number}** in **{div.name}** cannot be amended:\n"
                + "\n".join(f"\u2022 {reason}" for reason in _verdict.refusals)
                + "\n\n**Nothing has been changed.**",
                what=_round_amend_named(rnd.round_number, div.name),
                reason="\n".join(_verdict.refusals),
            )
            return

        _held = await cancellation_holding_amendment(self.bot.db_path, rnd)
        if _held is not None:
            await refuse(
                interaction, _held, what=_round_amend_named(rnd.round_number, div.name),
            )
            return

        # The values that stand are no amendment: nothing is offered, and nothing changes. Asked
        # after the rules, so a round that cannot be amended at all is refused as such, whatever
        # was given.
        standing = {
            "track_name": rnd.track_name,
            "scheduled_at": rnd.scheduled_at,
            "format": rnd.format,
        }
        if amendment_changes_nothing(standing, dict(amendments)):
            await self._record_round_unchanged(
                interaction, "/round amend", div.name, rnd.round_number
            )
            return

        summary_lines = [f"**Amend Round {rnd.round_number}** in division **{div.name}**:"]
        for f_name, f_val in amendments:
            # Each field named in words (`field_name`, as the log names it), a moment as a
            # Discord timestamp and a format by its label.
            name = field_name(f_name)
            if isinstance(f_val, datetime):
                summary_lines.append(f"  \u2022 `{name}` \u2192 {discord_ts(f_val)}")
                continue
            shown: object = f_val
            if isinstance(f_val, RoundFormat):
                shown = f_val.label
            summary_lines.append(f"  \u2022 `{name}` \u2192 `{shown}`")

        # What the save adds to what was asked (`as_saved`): a round made a mystery round loses
        # its track, and the confirmation says so rather than leave it silent.
        asked = dict(amendments)
        for f_name in as_saved(rnd, asked):
            if f_name not in asked and f_name == "track_name":
                summary_lines.append(
                    "  \u2022 `track` \u2192 none \u2014 a Mystery round names no track"
                )

        # What the amendment costs, as the modules give it: the notes first (weather names the
        # forecasts it actually throws away rather than claiming all of them, a phase that would
        # still have run under the round's new moment being kept), then the warnings.
        for _note in _verdict.notes:
            summary_lines.append(f"\n\u26a0\ufe0f {_note}")

        for _warning in _verdict.warnings:
            summary_lines.append(f"\u26a0\ufe0f {_warning}")

        view = _ConfirmView(
            cog=self,
            member=interaction.user,
            round_id=rnd.id,
            amendments=amendments,
            round_number=rnd.round_number,
            change_queue=self.bot.change_queue,
            output_router=self.bot.output_router,
        )
        offer = await interaction.followup.send(
            "\n".join(summary_lines), view=view, ephemeral=True, wait=True
        )
        view.bind(offer.edit)

    # One callback, both parameters. Registered here rather than by decorator because
    # `round_amend` is only defined further up the class body than `_track_autocomplete`.
    round_add.autocomplete("track")(_track_autocomplete)
    round_amend.autocomplete("track")(_track_autocomplete)

    @round.command(
        name="delete",
        description="Remove a round from pending setup and renumber siblings.",
    )
    @app_commands.describe(
        division_name="Name of the division containing this round",
        round_number="Round number to delete",
    )
    @league_admin_only
    async def round_delete(
        self,
        interaction: discord.Interaction,
        division_name: str,
        round_number: int,
    ) -> None:
        """Delete a round: ask the change queue for it, which refuses what the command has
        always refused at the ask and again as the change starts, and deletes the round, renumbers
        its division and writes its audit entry in one save
        (`core/services/rounds/round_delete_change.py`)."""
        await self.bot.change_queue.ask(
            ROUND_DELETE, {"division_name": division_name, "round_number": round_number},
            interaction=interaction, what=describe(interaction),
        )

    @round.command(
        name="cancel",
        description="Cancel a round of the season being raced (irreversible).",
    )
    @app_commands.describe(
        division_name="Name of the division containing this round",
        round_number="The round number to cancel",
    )
    @league_admin_only
    async def round_cancel(
        self,
        interaction: discord.Interaction,
        division_name: str,
        round_number: int,
    ) -> None:
        season = await self.bot.season_service.get_confirmed_season()
        from leaguebot.core.models.season import ONGOING_STAGES

        # Not while the season's own end is in hand: refused at once, naming the job, ahead of
        # the stage gate.
        if season is not None:
            hand = await season_end_in_hand(self.bot.db_path, season.id)
            if hand is not None:
                await refuse(
                    interaction,
                    season_end_refusal(None, hand, season.season_number),
                    what=describe(interaction),
                )
                return

        # Available only while the season is ongoing.
        if season is None or season.stage not in ONGOING_STAGES:
            await refuse(
                interaction,
                "\u274c `/round cancel` is available only while the season is ongoing.",
                what=describe(interaction),
            )
            return

        try:
            await self.bot.season_service.assert_season_mutable(season)
        except SeasonImmutableError:
            await refuse(
                interaction,
                "\u274c This season is archived (COMPLETED) and cannot be modified.",
                what=describe(interaction),
            )
            return

        divisions = await self.bot.season_service.get_divisions(season.id)
        div = next((d for d in divisions if d.name.lower() == division_name.lower()), None)
        if div is None:
            await refuse(
                interaction,
                f"\u274c Division `{division_name}` not found.",
                what=describe(interaction),
            )
            return

        rounds = await self.bot.season_service.get_division_rounds(div.id)
        rnd = next((r for r in rounds if r.round_number == round_number), None)
        if rnd is None:
            await refuse(
                interaction,
                f"\u274c Round {round_number} not found in division `{div.name}`.",
                what=describe(interaction),
            )
            return

        # The rest of the gates (already cancelled, results entered, a submission open) are the
        # change type's check, made now, so that a refusal comes at once with no panel to press,
        # and again when the admin presses the act's button and as the cancellation comes up to
        # run. The panel is the command's response; the queue's
        # acknowledgement is the press's.
        what = describe(interaction)
        payload = {
            "round_id": rnd.id,
            "round_number": round_number,
            "track_name": rnd.track_name,
            "division_id": div.id,
            "division_name": div.name,
            "season_number": season.season_number,
        }
        if await self.bot.change_queue.refused_now(
            ROUND_CANCEL, payload, interaction=interaction, what=what
        ):
            return
        view = AskOnConfirmView(
            change_queue=self.bot.change_queue,
            output_router=self.bot.output_router,
            member=interaction.user,
            what=what,
            question_kind=ROUND_CANCEL,
            payload=payload,
            confirm_label=f"\U0001f5d1\ufe0f Cancel round {round_number}",
            kept_text=f"\u21a9\ufe0f Kept. Round {round_number} still stands.",
            not_done_detail=_CANCEL_NOT_DONE_DETAIL,
        )
        await interaction.response.send_message(
            f"\u26a0\ufe0f Cancel round {round_number} of **{div.name}**"
            f"{f' ({rnd.track_name})' if rnd.track_name else ''}? "
            "Its scheduled work is called off and the cancellation announced. "
            "**This cannot be undone.**",
            view=view,
            ephemeral=True,
        )
        view.bind(interaction.edit_original_response)

    @round.command(
        name="rearm",
        description="Arm the timed work of a round, or of every round of a division, again.",
    )
    @app_commands.describe(
        division_name="Name of the division containing the round",
        round_number="The round to arm again; leave blank for every round of the division",
    )
    @league_manager_only
    async def round_rearm(
        self,
        interaction: discord.Interaction,
        division_name: str,
        round_number: int | None = None,
    ) -> None:
        """Ask the change queue to arm a round's timed work again, or each round's of a division.

        The command resolves the names and asks; the season's gates (its end in hand, its stage,
        its archive) are the change's check, made now and again as the change runs, and what each
        round owes is judged when it runs (`round_rearm_requests`)."""
        season = await self.bot.season_service.get_confirmed_season()
        if season is None:
            await refuse(
                interaction,
                await rearm_stage_refusal(self.bot.season_service, REARM_COMMAND),
                what=describe(interaction),
            )
            return

        divisions = await self.bot.season_service.get_divisions(season.id)
        div = next((d for d in divisions if d.name.lower() == division_name.lower()), None)
        if div is None:
            await refuse(
                interaction,
                f"\u274c Division `{division_name}` not found.",
                what=describe(interaction),
            )
            return

        if round_number is None:
            await self.bot.change_queue.ask(
                ROUNDS_REARM,
                {
                    "season_id": season.id,
                    "season_number": season.season_number,
                    "division_id": div.id,
                    "division_name": div.name,
                },
                interaction=interaction,
                what=describe(interaction),
            )
            return

        rounds = await self.bot.season_service.get_division_rounds(div.id)
        rnd = next((r for r in rounds if r.round_number == round_number), None)
        if rnd is None:
            await refuse(
                interaction,
                f"\u274c Round {round_number} not found in division `{div.name}`.",
                what=describe(interaction),
            )
            return

        await self.bot.change_queue.ask(
            ROUND_REARM,
            rearm_payload(
                round_id=rnd.id, round_number=rnd.round_number,
                division_id=div.id, division_name=div.name,
            ),
            interaction=interaction,
            what=describe(interaction),
        )


# ---------------------------------------------------------------------------
# Round amendment confirm view
# ---------------------------------------------------------------------------


async def _judge_round_amendment(
    bot: Any,
    rnd: RoundModel,
    amendments: list[tuple[str, object]],
    *,
    now: datetime,
    held: Sequence[RoundModel],
):
    """Judge *amendments* against *rnd*, each module reading the league's own windows itself.

    Shared by `/round amend` and its confirmation so the two cannot disagree about a round, and
    judged afresh by each: a window can pass while the confirmation stands, and an amendment
    allowed on the strength of a window that has since closed is the silent loss the rules exist
    to prevent.

    A module that is switched off has nothing refused on its account — a league without
    attendance has no check-in to lose. *held* is the division's rounds, which the amendment may
    not take a moment from.
    """
    from leaguebot.core.services.rounds.amendment_rules_service import judged_with_the_modules

    # Each module's part of the judgement is asked through `LeagueBot.amendment_judged`, outside
    # any save, as the change on the queue asks it; each reads its own windows there.
    return await judged_with_the_modules(
        bot.amendment_judged, rnd, dict(amendments), now=now, db=None, held=held,
    )


def _round_amend_named(round_number: int | None, division_name: str | None = None) -> str:
    """`/round amend` as its log lines name it: with the round, where it is known."""
    if round_number is None:
        return "`/round amend`"
    where = f" in {division_name}" if division_name else ""
    return f"`/round amend` of round {round_number}{where}"


_AMEND_LAPSE_DETAIL = "Nothing was changed. Run `/round amend` again to start over."
_CANCEL_NOT_DONE_DETAIL = "Nothing was cancelled. Run `/round cancel` again to start over."


class _ConfirmView(OneShotView):
    """The confirmation `/round amend` offers, for two minutes, before it amends anything.

    It closes in place, with no buttons, on a confirm, a cancel and a lapse (`OneShotView`).
    Every outcome is recorded in the log channel: a confirmation the rules or the round refuse,
    a Cancel, a confirmation left to lapse, a failure, and the success with each field it
    changed from its old value to its new one.
    """

    def __init__(
        self,
        cog: RoundCog,
        member: discord.abc.User,
        round_id: int,
        amendments: list[tuple[str, object]],
        change_queue: ChangeQueue,
        output_router: OutputRouter,
        round_number: int | None = None,
    ) -> None:
        super().__init__(
            change_queue=change_queue,
            output_router=output_router,
            member=member,
            what=_round_amend_named(round_number),
            lapse_detail=_AMEND_LAPSE_DETAIL,
        )
        self._cog = cog
        self._user_id = member.id
        self._round_id = round_id
        self._amendments = amendments
        self._round_number = round_number

    @discord.ui.button(label="\u2705 Confirm", style=discord.ButtonStyle.danger)
    async def confirm(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        what = _round_amend_named(self._round_number)
        if interaction.user.id != self._user_id:
            await refuse(interaction, "\u26d4 Not your action.", what=what)
            return
        if not await self.claim(interaction):
            return

        # A fault anywhere in the press, the defer included, is reported here rather than left to
        # the view's failure path, so that the reply and the line name the round (see
        # `report_failure`). Every way out stops the buttons, a fault included: left running, the
        # view would lapse two minutes later and record that nothing was changed, beside the
        # failure already recorded for the same press, even where the round had been amended
        # before the fault.
        try:
            await self.close(interaction, "\u2705 Confirmed. The amendment's outcome follows.")
            # The round is read for its number and its division, and the rest is the change
            # type's: the amendment is judged as it is asked for, and again as it comes up to
            # run, since this view stands for two minutes and the queue may hold it longer, and a
            # window can pass in either. The queue's acknowledgement is this press's answer, and
            # the outcome updates it.
            _rnd_now = await self._cog.bot.season_service.get_round(self._round_id)
            if _rnd_now is None:
                await refuse(
                    interaction,
                    "\u26d4 That round no longer exists. **Nothing has been changed.**",
                    what=what,
                )
                return
            what = _round_amend_named(_rnd_now.round_number)
            _division = await self._cog.bot.season_service.get_division(_rnd_now.division_id)
            # One change carrying every field, not one per field: a change per field would run
            # the whole amendment twice for a track and a date together — two invalidation
            # notices, two cancels, two re-arms, two re-runs of every overdue phase.
            await self._cog.bot.change_queue.ask(
                ROUND_AMEND,
                {
                    "round_id": self._round_id,
                    "round_number": _rnd_now.round_number,
                    "division_id": _rnd_now.division_id,
                    "division_name": _division.name if _division is not None else "",
                    "changes": payload_changes(self._amendments),
                },
                interaction=interaction,
                what=what,
            )
        except Exception as exc:  # noqa: BLE001 — reported here, naming the round
            await report_failure(interaction, exc, what=what)
        finally:
            self.stop()

    @discord.ui.button(label="\u274c Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await self.claim(interaction):
            return
        # Closed first, which stops the view, so that a reply that cannot be sent is not followed
        # by a lapse too.
        await self.close(interaction, "\u274c Cancelled. Nothing was changed.")
        await record_abandoned(
            self._cog.bot,
            interaction.user,
            what=_round_amend_named(self._round_number),
            lapsed=False,
            detail=_AMEND_LAPSE_DETAIL,
        )
