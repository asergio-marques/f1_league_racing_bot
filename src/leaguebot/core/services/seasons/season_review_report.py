"""What a season review says: its report, its pictures and what withholds its button.

A review is computed here whole, with no Discord interaction, and handed back to the command that
was run (`/season placements-review`, `/season config-review`), which tells the reviewer what is
theirs alone and asks the change queue to post the rest. Each function is handed the services and
the hooks it reads as keywords, named as the bot carries them [ARC-LAY-035].
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import discord

from leaguebot.core.models.season import Season
from leaguebot.core.services.drivers.placement_service import PlacementService
from leaguebot.core.services.drivers.team_role_service import TeamRoleService
from leaguebot.core.services.drivers.team_service import TeamService
from leaguebot.core.services.modules.image_drawing import Held, ImageDrawing
from leaguebot.core.services.seasons import approval_checks, season_fingerprint_service
from leaguebot.core.services.seasons.approval_window_service import CalendarFault
from leaguebot.core.services.seasons.season_review_changes import REVIEW_WINDOW
from leaguebot.core.services.seasons.season_service import SeasonCapacityCounts, SeasonService
from leaguebot.framework.services.switches.module_service import ModuleService, SwitchNotSignedUp
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.utils.messages import discord_ts

log = logging.getLogger(__name__)

#: The review's five minutes, as its question says them.
REVIEW_MINUTES = REVIEW_WINDOW // timedelta(minutes=1)

PLACEMENTS_REVIEW = "/season placements-review"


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
