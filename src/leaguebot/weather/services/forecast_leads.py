"""When each of a round's forecast events falls: its three forecast phases and the clean-up a day
after it that takes what they posted down, as the plain records core reads (`RoundLead`).

One function builds them from the league's horizons, so that the approval's date check and the
module's own reads of the same moments take them from one place and cannot drift apart (#544).
Every lead is marked as having no timer set [ARC-TIM-008]: the phases are a timed step
(`draw_step`) and the posts come down by what should be up, both woken by the queue. The horizons
are the league's own, never the packaged 5 days, 2 days and 2 hours (weather specification
[WTH-AMD-009]).
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone

from leaguebot.core.models.round import RoundLead
from leaguebot.weather.models.weather_config import WeatherWindows
from leaguebot.core.services.rounds.round_moments import (
    POST_RACE_CLEANUP_DELAY,
    days_before,
    hours_before,
)

def forecast_leads(windows: WeatherWindows) -> tuple[RoundLead, ...]:
    """The three phases and the clean-up a round's forecasts want, for the horizons *windows*, in
    that order. The phases are quoted by the approval's date check; the clean-up is never judged.
    """
    phases = (
        (1, timedelta(days=windows.phase_1_days), days_before(windows.phase_1_days)),
        (2, timedelta(days=windows.phase_2_days), days_before(windows.phase_2_days)),
        (3, timedelta(hours=windows.phase_3_hours), hours_before(windows.phase_3_hours)),
    )
    leads = [
        RoundLead(
            kind=f"weather_p{number}", offset=-lead, label=f"Weather P{number}",
            check_label=f"Weather Phase {number}", check_wording=wording, without_timer=True,
        )
        for number, lead, wording in phases
    ]
    leads.append(RoundLead(
        kind="cleanup", offset=POST_RACE_CLEANUP_DELAY, label="Forecast cleanup", clean_up=True,
        without_timer=True,
    ))
    return tuple(leads)


def forecast_moments(scheduled_at: datetime, windows: WeatherWindows) -> Mapping[str, datetime]:
    """When each of a round's forecast events falls, by the kind of its lead, in UTC:
    the leads `forecast_leads` gives for *windows*, placed at *scheduled_at*. No moment is judged,
    neither past nor ahead: whether one still falls ahead is the caller's to ask of the `now` it
    holds."""
    at = scheduled_at.astimezone(timezone.utc)
    return {lead.kind: at + lead.offset for lead in forecast_leads(windows)}
