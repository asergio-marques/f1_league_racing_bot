"""What a season review says: its report, its pictures and what withholds its button.

A review is computed here whole, with no Discord interaction, and handed back to the command that
was run (`/season placements-review`, `/season config-review`), which tells the reviewer what is
theirs alone and asks the change queue to post the rest. Each function is handed the services and
the hooks it reads as keywords, named as the bot carries them [ARC-LAY-035].
"""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import discord

from leaguebot.core.models.season import Season
from leaguebot.core.models.server_config import ServerConfig
from leaguebot.core.services.drivers.placement_service import PlacementService
from leaguebot.core.services.drivers.team_role_service import TeamRoleService
from leaguebot.core.services.drivers.team_service import TeamService
from leaguebot.core.services.modules.image_drawing import Held, ImageDrawing
from leaguebot.core.services.rounds.round_moments import read_round_leads
from leaguebot.core.services.seasons import approval_checks, season_fingerprint_service
from leaguebot.core.services.seasons.approval_window_service import CalendarFault, calendar_faults
from leaguebot.core.services.seasons.confirmation_refusals import Confirmation, read_refusals
from leaguebot.core.services.seasons.review_sections import (
    MODULE_ORDER,
    Review,
    module_review_lines,
    read_division_lines,
    read_review_sections,
)
from leaguebot.core.services.seasons.season_review_changes import REVIEW_WINDOW
from leaguebot.core.services.seasons.season_service import SeasonCapacityCounts, SeasonService
from leaguebot.core.services.settings.config_service import ConfigService
from leaguebot.framework.services.switches.module_service import ModuleService, SwitchNotSignedUp
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.utils.messages import discord_ts

log = logging.getLogger(__name__)

#: The review's five minutes, as its question says them.
REVIEW_MINUTES = REVIEW_WINDOW // timedelta(minutes=1)

PLACEMENTS_REVIEW = "/season placements-review"
CONFIGURATION_REVIEW = "/season config-review"


@dataclass(frozen=True)
class SeasonReview:
    """A review as it was computed: what the queue is asked to post, and what the reviewer alone
    is told.

    *report* is the public sections, in the order a manager reads them, each handed over whole.
    *pictures* are those the league will see in place of a section's text, which the queue draws:
    each carries the text that stands in for it and, as ``after_sections``, how many sections it
    follows. *faults* are the private messages, in order, each whole, saying what withholds the
    button. *view* names the button's family, as the builder's factory knows it.

    *question* and *evidence* are None where the button is withheld. The evidence is the season's
    fingerprint, taken once the report is complete, which a press compares the season against.
    """

    command: str
    season_id: int
    view: str
    report: list[str]
    pictures: list[dict[str, Any]]
    faults: list[str]
    question: str | None
    evidence: dict[str, str] | None


async def placements_review(
    season: Season,
    guild: discord.Guild | None,
    reviewer_id: int,
    *,
    now: datetime,
    db_path: str,
    season_service: SeasonService,
    module_service: ModuleService,
    team_service: TeamService,
    placement_service: PlacementService,
    image_drawing: ImageDrawing,
    review_sections_read: AwaitedHook,
    division_lines_read: AwaitedHook,
    round_leads_read: AwaitedHook,
    confirmation_refused: AwaitedHook,
    driver_names_read: AwaitedHook,
    division_channel_faults_read: AwaitedHook,
    fingerprint_areas_read: AwaitedHook,
) -> SeasonReview:
    """The season about to have its placements confirmed for the first time: what is switched on
    and how each module is configured, every division with its channels, calendar and lineup, and
    every signup still unsettled.

    The dates are judged at *now*, the change queue's clock. The button is withheld where there
    is anything to tell the reviewer, each fault being one the confirmation refuses on, read
    through the gate the confirmation reads it by.
    """
    report: list[str] = []
    pictures: list[dict[str, Any]] = []
    faults: list[str] = []

    season_num = f" (Season #{season.season_number} — F1 {season.game_edition})" if season.season_number > 0 else (f" (F1 {season.game_edition})" if season.game_edition > 0 else "")
    # The review is sent as one message per subsection rather than as one block. With
    # every not-OK image output stating its cause and its remedy it outgrows Discord's
    # 2000-character limit, and an over-long send loses the whole review rather than its
    # tail. Splitting by subject also means a manager can scroll back to the part they
    # are working on instead of hunting through one wall of text.
    header_lines = [
        f"**Season Review{season_num}**",
        "",
    ]
    image_lines: list[str] = []

    # Why the approve button must be withheld, if it must. A list rather than a flag
    # because there is more than one cause and they read differently: a graphic that
    # could not be drawn is a template or an asset to fix, while an invalid portrait
    # configuration is a setting to change. A single flag reported the second as the
    # first, and sent a manager looking for artwork that was not the problem.
    #
    # Raised by every fault of the image configuration, and by any division whose lineup
    # or calendar graphic was wanted and could not be drawn. The section's text still
    # stands in, so the review is a complete picture of the season, but the approve
    # button is withheld: a season approved now would post that fault to the league's
    # own channels, and the manager reading this is the one person able to fix it.
    approval_blockers: list[str] = []

    # The divisions the review shows, read before the modules are asked for their sections
    # and for their lines of each division's configuration, which they hand for each of them.
    db_divisions = await season_service.get_divisions(season.id)
    shown_ids = [division.id for division in db_divisions if division.name]
    sections = await read_review_sections(
        review_sections_read,
        Review.PLACEMENTS,
        season_id=season.id,
        division_ids=shown_ids,
    )
    module_division_lines = await read_division_lines(
        division_lines_read, season_id=season.id, division_ids=shown_ids
    )

    # ── Modules ───────────────────────────────────────────────
    # Each module's line, with the note its section hands to show beside it where it is on.
    images_on = await module_service.is_enabled("images")
    header_lines += module_review_lines(
        await _module_states(module_service),
        {section.module: section.modules_note for section in sections},
    )

    # ── Image module ──────────────────────────────────────────
    # When disabled, the section states the nationality switch alone (it governs whatever
    # the module's switch says) and omits the detail. When enabled, render the
    # aspect section from the same AspectStatus list `/images config view`
    # uses, so the two surfaces cannot drift.
    image_lines += await image_section(
        image_drawing, images_on
    )
    if images_on:
        # Every fault of the image configuration the section above names as blocking
        # — the rasteriser, a template a switched-on output draws, a per-tier colour,
        # the portrait settings — withholds the button, read through the helper the
        # confirmation refuses on, not read from the section, which draws only the lineup
        # and the calendar: a broken results or weather template, or a missing rasteriser
        # with both of those off, would otherwise be named here as blocking and then
        # approved.
        approval_blockers += await approval_checks.image_configuration_faults(
            image_drawing
        )
        image_lines += await calendar_capacity_warning(
            season.id,
            season_service=season_service,
            image_drawing=image_drawing,
        )
        image_lines += await attendance_capacity_warning(
            season.id,
            season_service=season_service,
            image_drawing=image_drawing,
        )
        lineup_problems = await approval_checks.lineup_problems(
            season.id,
            season_service=season_service,
            team_service=team_service,
            image_drawing=image_drawing,
        )
        if lineup_problems:
            image_lines.append(
                "❌ **Lineup template** — these block approval:"
            )
            image_lines += [f"  ↳ {problem}" for problem in lineup_problems]
            image_lines.append("")
            # And they do: the confirmation refuses on the same helper.
            approval_blockers += [
                f"Lineup template: {problem}" for problem in lineup_problems
            ]

    # ── Team names ────────────────────────────────────────────
    # Outside the `images_on` branch deliberately: a team name is held to the naming rules
    # whether or not the league draws one today.
    name_problems = await approval_checks.team_name_problems(team_service, season.id)
    if name_problems:
        header_lines.append(
            "❌ **Team names** — these break the naming rules, and block approval:"
        )
        header_lines += [f"- {problem}" for problem in name_problems]
        header_lines.append("")

    # ── What the modules refuse the confirmation on ──────────
    # Read through the hook the approval and the configuration's faults read it by, so the
    # report and the refusal cannot drift. Each is a private reply, sent below.
    module_refusals = await read_refusals(
        confirmation_refused, season.id, Confirmation.REVIEW,
        guild=guild,
    )

    # Pre-fetch role configs so we can warn about teams missing a role
    teams_with_roles = await team_service.get_teams_with_roles(

    )
    roleless = {t["name"] for t in teams_with_roles if not t["role_id"] and not t["is_reserve"]}

    # ── One post per subsection ─────────────────────────────
    #
    # In the order a manager reads them: the season and what is switched on,
    # then each module's own configuration, then the image outputs.
    report += _posted(header_lines, *(section.lines for section in sections), image_lines)

    # ── Per-division blocks (4 messages each) ────────────────
    # The rounds are read once here, and the review's calendars are made from them.
    rounds_by_division = {}
    for _div in db_divisions:
        if _div.name:
            rounds_by_division[_div.id] = (
                await season_service.get_division_rounds(_div.id)
            )
    # The pictures the league will see in place of a section's text are asked of the
    # queue, which draws and posts each after the report sections queued before it
    # (`after_sections`), so a division's pictures stand under its own banner; the section
    # that stands in for each is carried with it (posted only where Discord refuses the file).
    draws_calendar = await image_drawing.calendar_wanted()
    draws_lineup = await image_drawing.lineup_wanted()

    # The leads both date faults are judged against, read once for the season and reused by
    # every division's calendar below: a league with eight divisions would otherwise pay
    # eight times over for settings that cannot have changed in between.
    _leads = await read_round_leads(round_leads_read)
    # Raised by any division whose calendar holds a round already run, or one already
    # inside a configured window. Collected rather than acted on in the loop, because
    # the Approve button is decided once for the whole season after it.
    calendar_faults_found: list[str] = []

    for div in db_divisions:
        if not div.name:
            continue
        tier_tag = f" (Tier {div.tier})" if div.tier > 0 else ""

        # ── Message 0: division banner ─────────────────────────
        sep = "\u2500" * 35
        report.append(f"{sep}\n# {div.name.upper()}{tier_tag}\n{sep}")

        # ── Message 1: config (role + channels) ──────────────
        cal_chan = f"<#{div.calendar_channel_id}>" if div.calendar_channel_id else "*(not set)*"
        lineup_chan = f"<#{div.lineup_channel_id}>" if div.lineup_channel_id else "*(not set)*"
        cfg_lines: list[str] = [
            "\U0001f4c2 **Configuration**",
            f"  Role: <@&{div.mention_role_id}>",
            f"  Calendar channel: {cal_chan}",
            f"  Lineup channel: {lineup_chan}",
        ]
        for lines_of_module in module_division_lines:
            cfg_lines += lines_of_module.get(div.id, [])
        report.append("\n".join(cfg_lines))

        # ── Message 2: calendar — the graphic, or the text ────
        #
        # Whichever form the league actually conveys. The review is what a
        # manager judges the season by, so showing them text a league will
        # never see would be showing them the wrong thing.
        rounds_db = rounds_by_division.get(div.id, [])
        # The division's date faults, which the graphic cannot show \u2014 a calendar
        # drawn from the same rounds says nothing about which of them have gone
        # by. Posted either way, on the roleless-team warning's reasoning below:
        # it is a review *finding*, and the form the calendar took does not
        # change whether the manager needs it.
        fault_lines = calendar_fault_lines(
            calendar_faults(
                rounds_db,
                now=now,
                leads=_leads,
            )
        )
        calendar_faults_found.extend(fault_lines)

        cal_lines: list[str] = ["\U0001f4c5 **Calendar**"]
        for r in rounds_db:
            cal_lines.append(
                f"  Round {r.round_number}: {r.format.label} "
                f"@ {r.track_name or 'Mystery'} \u2014 {discord_ts(r.scheduled_at)}"
            )
        if draws_calendar:
            # Named with its season as [IMG-PST-022] asks; the lineup
            # names its division alone.
            pictures.append({
                "name": f"Season {season.season_number} {div.name} calendar",
                "division_id": div.id,
                "kind": "calendar", "text": "\n".join(cal_lines),
                "season_number": season.season_number or None,
                "after_sections": len(report),
            })
            if fault_lines:
                report.append("\n".join(fault_lines))
        else:
            cal_lines.extend(fault_lines)
            report.append("\n".join(cal_lines))

        # ── Message 3: lineup — the graphic, or the text ──────
        #
        # As with the calendar above: whichever form the league conveys. The
        # roleless-team warning is a review *finding* the graphic cannot show,
        # so it is posted either way.
        teams = await team_service.get_division_teams(div.id)
        missing_roles = (
            [t["full_name"] for t in teams if t["name"] in roleless] if teams else []
        )
        role_warning = (
            "  \u26a0\ufe0f **No role assigned:** "
            + ", ".join(f'"{n}"' for n in missing_roles)
            + " \u2014 result submission will reject drivers in these teams."
            if missing_roles
            else None
        )

        lineup_lines: list[str] = ["\U0001f3ce\ufe0f **Lineup**"]
        if teams:
            lineup_lines.append(
                "  **Teams:** " + ", ".join(t["full_name"] for t in teams)
            )
            # Kept out of a picture's stand-in text, as the calendar's date faults are: the
            # warning is posted in a section of its own after the picture, and the text
            # stands in for that picture where it is refused or cannot be drawn.
            if role_warning is not None and not draws_lineup:
                lineup_lines.append(role_warning)
        assignment_rows = await placement_service.division_lineup(div.id)
        if assignment_rows:
            regular_teams: dict[str, list[str]] = {}
            reserve_teams: dict[str, list[str]] = {}
            for _row in assignment_rows:
                if _row["is_test_driver"] and _row["test_display_name"]:
                    label = f"<@{_row['discord_user_id']}> ({_row['test_display_name']})"
                else:
                    label = f"<@{_row['discord_user_id']}>"
                target = reserve_teams if _row["is_reserve"] else regular_teams
                target.setdefault(_row["team_name"], []).append(label)
            for t_name, mentions in regular_teams.items():
                lineup_lines.append(f"  **{t_name}**: {', '.join(mentions)}")
            if reserve_teams:
                lineup_lines.append("  ---")
                for t_name, mentions in reserve_teams.items():
                    lineup_lines.append(f"  **{t_name}**: {', '.join(mentions)}")
        else:
            lineup_lines.append("  *(no drivers assigned)*")
        if draws_lineup:
            pictures.append({
                "name": f"{div.name} lineup", "division_id": div.id,
                "kind": "lineup", "text": "\n".join(lineup_lines),
                "after_sections": len(report),
            })
            if role_warning is not None:
                report.append(role_warning.strip())
        else:
            report.append("\n".join(lineup_lines))

    # ── Server-level unsettled signups ──────────
    # Named in the public report, every one of them, so that whoever reads the review sees who
    # is still to be placed or turned down — not merely how many.
    unsettled, channel_faults, role_faults = await approval_checks.placement_confirmation_faults(
        db_path, season.id, guild,
        driver_names_read=driver_names_read,
        division_channel_faults_read=division_channel_faults_read,
    )
    if unsettled:
        report.append(unsettled_section(unsettled))
    # No season-wide report of rounds already inside a configured window: naming every
    # round against every window it had missed runs to sixty lines where two would do,
    # and past Discord's 2000-character limit for a season built wholly in the past,
    # which loses the whole message rather than its tail. Each division's calendar
    # carries its own two findings, above, where the manager is already looking at the
    # dates they would have to change.
    if calendar_faults_found:
        # Said once more at the end, briefly, because the per-division notes are
        # scattered through a review running to a dozen messages and the reason the
        # button is missing has to be findable from the bottom of it.
        faults.append(
            "⛔ **This season's calendar holds dates that have already gone by.**"
            "\nEach division's calendar above names the round. The season is "
            "**not** offered for approval while that stands — put the dates right "
            "with `/round amend`, then run `/season placements-review` again."
        )
    if approval_blockers:
        # De-duplicated: five divisions failing to draw is one thing to fix, and
        # saying it five times buries anything else in the list. Chunked, because
        # sixteen templates each with its reason can pass Discord's limit.
        reasons = list(dict.fromkeys(approval_blockers))
        body = "\n".join(f"- {reason}" for reason in reasons)
        faults.append(
            "\u26d4 **The image module is not correctly configured.**\n"
            f"{body}\n"
            "The season is **not** offered for approval while that stands. "
            "Put it right, then run `/season placements-review` again."
        )
    faults += [refusal.message for refusal in module_refusals]
    if name_problems:
        # Named in full at the head of the review. No command renames a team once
        # the configuration is confirmed, which fixes the team list (see
        # `TeamCog._team_list_lock`), so abandoning the season is the one remedy there
        # is — and the configuration review refuses these names, so a season reaching
        # here is rare.
        faults.append(
            "\u26d4 **Some team names break the naming rules.** Each is "
            "named at the head of the review. The season is **not** offered for "
            "approval while that stands. The team list is fixed once the "
            "configuration is confirmed, so the season must be cancelled with "
            "`/season cancel` and configured again."
        )
    if unsettled:
        faults.append(
            "\u26d4 **Every signup must be settled before placements are confirmed.** "
            f"{len(unsettled)} signup(s) are not, each named in the review above. "
            "Place each driver with `/driver assign`, turn them down with "
            "`/driver reject`, or finish reviewing their signup — then run "
            "`/season placements-review` again."
        )
    if role_faults:
        faults.append(role_faults_message(role_faults))
    if channel_faults:
        faults.append(channel_faults_message(channel_faults))
    no_divisions = not await approval_checks.season_has_divisions(
        season.id, season_service=season_service
    )
    if no_divisions:
        faults.append(
            approval_checks.NO_DIVISIONS_REFUSAL + " Then run `/season placements-review` again."
        )
    offered = not faults
    return SeasonReview(
        command=PLACEMENTS_REVIEW,
        season_id=season.id,
        view="approve",
        report=report,
        pictures=pictures,
        faults=faults,
        question=(
            f"\U0001f4cb **Do you accept this season configuration?**\n"
            f"Reviewed by <@{reviewer_id}>. Approval is open to them or to a "
            f"league admin for the next {REVIEW_MINUTES} minutes, "
            f"after which this review expires and must be run again."
        ) if offered else None,
        evidence=await _evidence(
            season.id,
            db_path=db_path,
            module_service=module_service,
            image_drawing=image_drawing,
            fingerprint_areas_read=fingerprint_areas_read,
        ) if offered else None,
    )


async def mid_season_review(
    season: Season,
    guild: discord.Guild | None,
    reviewer_id: int,
    *,
    db_path: str,
    season_service: SeasonService,
    module_service: ModuleService,
    team_service: TeamService,
    team_role_service: TeamRoleService,
    placement_service: PlacementService,
    image_drawing: ImageDrawing,
    driver_names_read: AwaitedHook,
    division_channel_faults_read: AwaitedHook,
    fingerprint_areas_read: AwaitedHook,
) -> SeasonReview:
    """The lineups as they will stand, and the question that confirms the new placements.

    Mid-season placements only affect lineups — no division or round can be added — so
    the review reports each division's lineup with the drivers of the window just closed in
    it, then those drivers, then every signup still unsettled. The title stands alone
    first, and the order is the first review's: divisions, then what is to be confirmed.

    **Every division's lineup is shown alike**: as a picture where the league conveys its
    lineups as pictures, as text otherwise, whether or not a new driver joins it. What
    confirming posts is another matter (only the divisions a new driver joins): the
    confirmation draws each lineup it posts again, the fingerprint proving nothing the
    lineup is drawn from has changed since the review, so the picture the review judged
    is the one the league receives.

    **It withholds its button on what would stop the confirmation**, as the first
    review does: an unsettled signup, a division's role the bot cannot give its drivers, a
    channel a division posts to that is not set or no longer on the server, a fault of the
    image configuration, and any lineup the review shows that will not draw.
    """
    report: list[str] = []
    pictures: list[dict[str, Any]] = []
    faults: list[str] = []
    placements = await placement_service.uncommitted_placements(season.id)
    report.append(f"**Placements Review (Season #{season.season_number}) — mid-season**")

    divisions = [
        division
        for division in await season_service.get_divisions(season.id)
        if division.status != "CANCELLED"
    ]
    draws_lineup = await image_drawing.lineup_wanted()
    # The lineup is shown as the league will receive it: without reserves, no Reserve team.
    reserves = await team_role_service.runs_reserves()
    for division in divisions:
        teams = await team_service.get_division_teams(division.id)
        if not reserves:
            teams = [team for team in teams if not team["is_reserve"]]
        block = [f"\U0001f4c2 **{division.name}** — lineup once confirmed"]
        for team in teams:
            # A fake driver is named as the posted lineup names it, its test name beside the
            # mention of an account no member holds (`LineupPoster._lineup_embed`).
            seated = [
                f"<@{seat['discord_user_id']}> ({seat['test_display_name']})"
                if seat.get("is_test_driver") and seat.get("test_display_name")
                else f"<@{seat['discord_user_id']}>"
                for seat in team["seats"]
                if seat["discord_user_id"] is not None
            ]
            block.append(f"  **{team['full_name']}**: {', '.join(seated) or '*(empty)*'}")
        if draws_lineup:
            # The picture stands in its division's place: under the division's heading, which
            # is a section of the report and so is not in the text that stands in for it.
            report.append(block[0])
            pictures.append({
                "name": f"{division.name} lineup", "division_id": division.id,
                "kind": "lineup", "text": "\n".join(block[1:]), "include_uncommitted": True,
                "after_sections": len(report),
            })
        else:
            report.append("\n".join(block))

    lines: list[str] = []
    if placements:
        lines.append("**Drivers to confirm**")
        for p in placements:
            who = p["test_display_name"] or f"<@{p['discord_user_id']}>"
            lines.append(
                f"  {who} → **{p['team_full_name'] or p['team_name']}** "
                f"in **{p['division_name']}**"
            )
    else:
        lines.append("*No new placement to confirm.*")
    lines.append("")
    report.append("\n".join(lines))

    unsettled, channel_faults, role_faults = await approval_checks.placement_confirmation_faults(
        db_path, season.id, guild,
        driver_names_read=driver_names_read,
        division_channel_faults_read=division_channel_faults_read,
    )
    configuration_faults = await approval_checks.mid_season_configuration_faults(
        module_service, image_drawing
    )
    if unsettled:
        report.append(unsettled_section(unsettled))
        faults.append(
            "⛔ **Every signup must be settled before placements are confirmed.** "
            f"{len(unsettled)} signup(s) are not, each named in the review above. "
            "Settle them, then run `/season placements-review` again."
        )
    if role_faults:
        faults.append(role_faults_message(role_faults))
    if channel_faults:
        faults.append(channel_faults_message(channel_faults))
    if configuration_faults:
        body = "\n".join(f"- {fault}" for fault in configuration_faults)
        faults.append(
            "⛔ **The image module is not correctly configured.**\n"
            f"{body}\n"
            "The placements are **not** offered for confirmation while that stands. "
            "Put it right, then run `/season placements-review` again."
        )

    offered = not faults
    return SeasonReview(
        command=PLACEMENTS_REVIEW,
        season_id=season.id,
        view="mid_season",
        report=report,
        pictures=pictures,
        faults=faults,
        question=(
            "\U0001f4cb **Do you confirm these placements?**\n"
            f"Reviewed by <@{reviewer_id}>. Confirmation is open to them or to a "
            f"league admin for the next {REVIEW_MINUTES} minutes. Confirming "
            "grants the new drivers their roles and posts each affected lineup."
        ) if offered else None,
        evidence=await _evidence(
            season.id,
            db_path=db_path,
            module_service=module_service,
            image_drawing=image_drawing,
            fingerprint_areas_read=fingerprint_areas_read,
        ) if offered else None,
    )


async def configuration_review(
    season: Season,
    guild: discord.Guild | None,
    reviewer_id: int,
    *,
    db_path: str,
    config_service: ConfigService,
    module_service: ModuleService,
    team_service: TeamService,
    image_drawing: ImageDrawing,
    review_sections_read: AwaitedHook,
    configuration_faults: Callable[[int, discord.Guild | None], Awaitable[list[str]]],
    fingerprint_areas_read: AwaitedHook,
) -> SeasonReview:
    """The configuration of the season in Configuration, and the question that confirms it.

    Every module's configuration is shown subsection by subsection, in the words and the order of
    the placements review, save the divisions, which do not exist yet. **Every fault is named in
    the report itself**, at its end, so the reviewer is told nothing privately.

    *configuration_faults* is the reader the builder makes
    (`approval_checks.configuration_faults`), which the confirmation refuses on too.
    """
    sections = await read_review_sections(
        review_sections_read,
        Review.CONFIGURATION,
        season_id=season.id,
        division_ids=[],
    )
    server_config = await config_service.get_server_config()
    test_mode = bool(server_config is not None and server_config.test_mode_active)
    lines = [
        f"**Configuration Review (Season #{season.season_number} — F1 {season.game_edition})**",
        "",
        f"  Test mode: {'✅ On' if test_mode else '❌ Off'}",
        "",
        *module_review_lines(
            await _module_states(module_service),
            {section.module: section.modules_note for section in sections},
        ),
        *_league_roles_lines(server_config),
        "**Teams**",
    ]
    for team in await team_service.get_teams_with_roles():
        role = f"<@&{team['role_id']}>" if team["role_id"] else "no role"
        lines.append(f"  {team['full_name']} — `{team['name']}` → {role}")
    lines.append("")

    images_on = await module_service.is_enabled("images")
    report = _posted(
        lines,
        *(section.lines for section in sections),
        await image_section(image_drawing, images_on),
    )

    faults = await configuration_faults(season.id, guild)
    if faults:
        body = "\n".join(f"- {fault}" for fault in faults)
        report.append(
            "⛔ **The configuration cannot be confirmed yet.**\n"
            f"{body}\n"
            "Put these right, then run `/season config-review` again."
        )
    offered = not faults
    return SeasonReview(
        command=CONFIGURATION_REVIEW,
        season_id=season.id,
        view="configuration",
        report=report,
        pictures=[],
        faults=[],
        question=(
            "📋 **Do you confirm this season's configuration?**\n"
            f"Reviewed by <@{reviewer_id}>. Confirmation is open to them or to a "
            f"league admin for the next {REVIEW_MINUTES} minutes. Once "
            "confirmed, the team list, the game edition, test mode and the signup module, "
            "save its time slots, are fixed for this season."
        ) if offered else None,
        evidence=await _evidence(
            season.id,
            db_path=db_path,
            module_service=module_service,
            image_drawing=image_drawing,
            fingerprint_areas_read=fingerprint_areas_read,
        ) if offered else None,
    )


def _league_roles_lines(server_config: ServerConfig | None) -> list[str]:
    """The league's base role and driver role, as the configuration review reports them.

    Shown whatever modules are enabled, the roles being the league's rather than the
    signup module's. Whether their absence is a fault is the signup module's to say; see
    `approval_checks.configuration_faults`.

    **The configuration review alone.** Confirming the configuration fixes both roles
    until the season ends, so the placements review has nothing to say of them that the
    confirmed configuration did not.
    """

    def _role(role_id: int | None) -> str:
        return f"<@&{role_id}>" if role_id else "*(not configured)*"

    return [
        "**Roles**",
        f"  Base role: {_role(server_config.base_role_id if server_config else None)}",
        f"  Driver role: {_role(server_config.driver_role_id if server_config else None)}",
        "",
    ]


def _posted(*blocks: list[str]) -> list[str]:
    """The report's sections made of *blocks*, one post each. One holding nothing is left out: a
    module that is off has no configuration to review, and an empty heading is only noise.

    Each is handed over whole: one past Discord's limit (the image section alone can be) is
    divided by the posting handler, an output staying with the reasons beneath it.
    """
    bodies = ("\n".join(block).strip() for block in blocks)
    return [body for body in bodies if body]


async def _module_states(module_service: ModuleService) -> list[tuple[str, bool]]:
    """Each module's switch by its key, in the reviews' one order (`MODULE_ORDER`), as both
    reviews' Modules section is written from."""
    return [(key, await module_service.is_enabled(key)) for key in MODULE_ORDER]


async def _evidence(
    season_id: int,
    *,
    db_path: str,
    module_service: ModuleService,
    image_drawing: ImageDrawing,
    fingerprint_areas_read: AwaitedHook,
) -> dict[str, str]:
    """The areas of the season as the report has just described it, kept with the question for
    the press to compare the season against."""
    fingerprint = await season_fingerprint_service.take_fingerprint(
        db_path,
        season_id,
        drawing=image_drawing,
        module_service=module_service,
        fingerprint_areas_read=fingerprint_areas_read,
    )
    return fingerprint.areas


# ── What both placements reviews say in the same words ──────────────────────────────


def unsettled_section(unsettled: list[str]) -> str:
    """The report's section naming every signup still unsettled, so that whoever reads the review
    sees who is still to be placed or turned down, not merely how many."""
    return (
        "\u26a0\ufe0f **Unsettled signups** — each is to be placed with "
        "`/driver assign`, turned down with `/driver reject`, or reviewed:\n"
        + "\n".join(f"- {line}" for line in unsettled)
    )


def role_faults_message(role_faults: list[str]) -> str:
    """Which division roles withhold the button, each fault saying what puts it right."""
    body = "\n".join(f"- {line}" for line in role_faults)
    return (
        "⛔ **Every division needs a role the bot can give its drivers.**\n"
        f"{body}\n"
        "Put each right, then run `/season placements-review` again."
    )


def channel_faults_message(channel_faults: list[str]) -> str:
    """Which division channels withhold the button, each fault naming the command that puts it
    right."""
    body = "\n".join(f"- {line}" for line in channel_faults)
    return (
        "⛔ **Every division needs every channel it posts to.**\n"
        f"{body}\n"
        "Set each with the command named, then run `/season placements-review` again."
    )


# ── The image module's part ─────────────────────────────────────────────────────────


async def calendar_capacity_warning(
    season_id: int, *, season_service: SeasonService, image_drawing: ImageDrawing
) -> list[str]:
    """Compare the calendar template against the season's most demanding division.

    A **warning**, never a refusal. Season review can only compare
    against the greatest round count any division holds; which division is actually
    drawn is decided later, and the same divergence is fatal at that moment. Reporting
    it here as a failure would refuse a season that may well draw perfectly.

    Counts in a core service and asks the drawing it is handed. A check that cannot run —
    its own count, or the drawing — lets the season through (`approval_checks.ask_drawing`'s stated
    exception, [ARC-ERR-021]).
    """
    async def longest() -> Held | None:
        counts = await season_service.capacity_counts(season_id)
        return counts.longest_calendar

    async def warning(longest: Held) -> list[str]:
        problem = await image_drawing.calendar_review_problem(longest)
        if problem is None:
            return []
        return [f"  ⚠️ {problem.problem}. {problem.remedy}", ""]

    return await approval_checks.ask_drawing(
        "season review: calendar", longest, warning, nothing=[]
    )


async def attendance_capacity_warning(
    season_id: int, *, season_service: SeasonService, image_drawing: ImageDrawing
) -> list[str]:
    """Compare the attendance sheet, the standings and the check-in call against the
    season's most demanding data.

    Warnings, never refusals: the sheet's rounds against the
    division holding the most, the standings against the division seating the most
    drivers and the one fielding the most race teams, and the check-in call's sessions
    against the largest number any round of the season is run over. Which division and
    which round are actually drawn is decided later, and the same divergence is fatal
    at that moment.

    The sheet's **rows** are not compared here. They are guarded at the command that would
    overflow them — a driver assignment — which is the earlier moment
    [COR-PLC-014, COR-PLC-015], and where the change can still be left unapplied.

    One check, as `calendar_capacity_warning` is: a fault in the season's own counts or
    in asking the drawing drops the sheet, the standings and the check-in call together
    and lets the review through (`approval_checks.ask_drawing`'s stated exception,
    [ARC-ERR-021]).
    """
    async def counted() -> SeasonCapacityCounts:
        return await season_service.capacity_counts(season_id)

    async def warnings(counts: SeasonCapacityCounts) -> list[str]:
        lines: list[str] = []

        if counts.longest_calendar is not None:
            problem = await image_drawing.sheet_review_problem(
                counts.longest_calendar
            )
            if problem is not None:
                lines.append(f"  ⚠️ {problem.problem}. {problem.remedy}")

        if (
            counts.most_drivers is not None
            and counts.most_teams is not None
            and counts.longest_calendar is not None
        ):
            lines += await _standings_capacity_lines(
                image_drawing, counts.most_drivers, counts.most_teams, counts.longest_calendar
            )

        call_problem = await image_drawing.checkin_review_problem(
            counts.longest_sessions
        )
        if call_problem is not None:
            lines.append(f"  ⚠️ {call_problem.problem}. {call_problem.remedy}")

        if lines:
            lines.append("")
        return lines

    return await approval_checks.ask_drawing(
        "season review: attendance", counted, warnings, nothing=[]
    )


async def _standings_capacity_lines(
    image_drawing: ImageDrawing, drivers: Held, teams: Held, longest: Held
) -> list[str]:
    """What the two standings templates could not draw for this season, worded
    around the image module's answer.

    *drivers* is the division seating the most, *teams* the one fielding the most race
    teams, and *longest* the one holding the most rounds — each `Held`, from
    `SeasonService.capacity_counts`. The drivers **row** ceiling is also guarded at a
    driver assignment, which is the earlier moment [COR-PLC-014, COR-PLC-015]. This is the
    season-wide view of the same rule, and the only place the constructors ceiling can
    be caught at all: seating a driver adds no team.
    """
    problems = await image_drawing.standings_review_problems(
        drivers, teams, longest
    )
    return [f"  ⚠️ {problem.problem}. {problem.remedy}" for problem in problems]


async def image_section(image_drawing: ImageDrawing, images_on: bool) -> list[str]:
    """The image module's addendum to both reviews, beneath core's own heading.

    While the module is on, the drawing's own words (`ImageDrawing.review_section`,
    core/services/modules/image_drawing.py), which the image module builds from the same
    `AspectStatus` list `/images config view` renders, so a divergence between the two
    surfaces is impossible by construction. While it is off, the nationality switch's line
    alone (`ImageDrawing.nationality_review_lines`), because the switch governs whatever
    the module's switch says; the section then holds nothing else.

    A stated exception [ARC-ERR-021]: a review must never fail because of this section, so
    a fault reading the configuration is stated as such and the review goes on.
    """
    try:
        lines = (
            await image_drawing.review_section()
            if images_on
            else await image_drawing.nationality_review_lines()
        )
    except SwitchNotSignedUp:
        raise  # a module that never signed up is a fault in the bot's assembly, not a reading
    except Exception as exc:  # noqa: BLE001 — a stated exception, see the docstring
        log.error("season review: image section failed: %s", exc, exc_info=True)
        return ["**Image output**", "  ⚠️ Could not be read.", ""]
    return ["**Image output**", *lines, ""]


def calendar_fault_lines(fault: CalendarFault | None) -> list[str]:
    """One division's date faults, as the error lines posted with its calendar.

    At most two, and they are two different things to fix: a round already run is a
    calendar to move wholesale, while a round inside a window is one date to push out or
    one window to shorten. Both name the **latest** round of their kind, which is the one
    that bounds the remedy — clear that round and every earlier one is cleared with it.

    Takes the verdict rather than the rounds, because `/season placements-review` and the approval
    reach it by different routes and must not be able to reach different answers.
    """
    if fault is None:
        return []

    lines: list[str] = []
    if fault.latest_past is not None:
        rnd = fault.latest_past
        lines.append(
            f"⛔ **Round {rnd.round_number} has already run** "
            f"({discord_ts(rnd.scheduled_at)}), and so has every round before it. A "
            f"round in the past would have its result submission opened late, at once, "
            f"and not at its start. Move the calendar forward with `/round amend`."
        )
    if fault.latest_window is not None:
        window = fault.latest_window
        lines.append(
            f"⛔ **Round {window.round_number} is already inside its "
            f"{window.label.lower()}**, which fell due {discord_ts(window.fire_at)} "
            f"({window.lead}). Move the round out with `/round amend`, or shorten the "
            f"window."
        )
    return lines
