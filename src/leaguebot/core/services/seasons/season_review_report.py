"""What a season review says: its report, its pictures and what withholds its button.

A review is computed here whole, with no Discord interaction, and handed back to the command that
was run (`/season placements-review`, `/season config-review`), which tells the reviewer what is
theirs alone and asks the change queue to post the rest. Each function is handed the services and
the hooks it reads as keywords, named as the bot carries them [ARC-LAY-035].
"""
from __future__ import annotations

import logging

from leaguebot.core.services.modules.image_drawing import Held, ImageDrawing
from leaguebot.core.services.seasons import approval_checks
from leaguebot.core.services.seasons.approval_window_service import CalendarFault
from leaguebot.core.services.seasons.season_service import SeasonCapacityCounts, SeasonService
from leaguebot.framework.services.switches.module_service import SwitchNotSignedUp
from leaguebot.utils.messages import discord_ts

log = logging.getLogger(__name__)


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
