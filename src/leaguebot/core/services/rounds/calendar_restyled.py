"""The calendars a restyle of the pictures' dates posts again (#829).

Core's part of the hook `picture_dates_restyled`: where the time zone, the clock format or the date
format the pictures draw their dates in has changed, or the calendar picture output has been
switched, it plans one `post_calendar` job (`calendar_post_service`) for each division of the live
season that is still racing and whose calendar is posted. A division cancelled or finished keeps its
calendar in the style it was posted in until `/division calendar-sync` posts it again.

**A restyle redraws only what draws a date, so only where the output is on.** A calendar posted as
text carries Discord timestamps, which every reader sees in their own zone [COR-CAL-002,
IMG-SHW-018], so a restyle gives it nothing new and is not posted again where the calendar output is
off (`ImageDrawing.calendar_wanted`). **A switch of the output is the opposite:** the calendars
already up are posted again in the form the switch gives them, a picture where it is now on and text
where it is now off, whatever the zone and the formats.

Each job is the one a division's approval plans and carries `only_if_posted`: it posts again only a
calendar still standing as it runs, and it is not a commanded posting, so a picture that cannot be
drawn falls back to the text, as every calendar not asked for by a member does.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from leaguebot.core.models.division import DivisionStatus
from leaguebot.core.models.season import ONGOING_STAGES
from leaguebot.core.services.modules.dated_pictures import RESTYLED
from leaguebot.core.services.rounds.calendar_post_service import POST_CALENDAR
from leaguebot.framework.models.change import PlannedStep

if TYPE_CHECKING:
    from leaguebot.core.services.modules.image_drawing import ImageDrawing
    from leaguebot.core.services.seasons.season_service import SeasonService


async def calendars_restyled(
    seasons: "SeasonService", drawing: "ImageDrawing", _db_path: str, cause: str
) -> list[PlannedStep]:
    """The `post_calendar` jobs of the calendars to post again for *cause*: none where the live
    season is not being raced, or where *cause* is a restyle and the league draws no calendar."""
    season = await seasons.get_setup_or_active_season()
    if season is None or season.stage not in ONGOING_STAGES:
        return []
    if cause == RESTYLED and not await drawing.calendar_wanted():
        return []
    return [
        PlannedStep(POST_CALENDAR, {
            "division_id": division.id,
            "division_name": division.name,
            "season_id": season.id,
            "season_number": season.season_number,
            "only_if_posted": True,
        })
        for division in await seasons.get_divisions(season.id)
        if division.status == DivisionStatus.ACTIVE.value and division.calendar_message_ids
    ]


__all__ = ["calendars_restyled"]
