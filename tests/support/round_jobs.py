"""Core's round jobs (`RoundJobs`) as the builder leaves them: every module's round kinds signed up.

Each module that sets timers for a round signs its round kinds up with `RoundJobs` at build, each
with the phase `/test-mode advance` numbers it by, results' with none (#544). Weather signs none up:
what it does of a round falls due without a timer (#1206). `RoundJobs` reads that register to
know a job is a round's and which phase it is, so a test reading a round's jobs back (a cancel, the
pending read, the queued read) builds it here rather than bare.
"""
from __future__ import annotations

from typing import Any

#: Every round kind and its advance phase, as the two modules sign them up: attendance's call, last
#: notice, deadline and clean-up, and results' submission with no phase, which test mode reads from
#: the round's state instead.
ROUND_KINDS: dict[str, int | None] = {
    "rsvp_notice": 5, "rsvp_last_notice": 6, "rsvp_deadline": 7, "rsvp_cleanup": 9,
    "results": None,
}

#: The round kinds a round called off keeps, as the two modules mark them when they sign them up:
#: attendance's call and results' submission. Each, falling due for a round called off, posts its module's cancellation notice in
#: place of its usual post (#757).
KEPT_WHEN_CALLED_OFF: frozenset[str] = frozenset({"rsvp_notice", "results"})


def round_jobs_over(scheduler: Any, db_path: str) -> Any:
    """Core's round jobs over *scheduler* and the league database *db_path*, every round kind
    signed up (`ROUND_KINDS`)."""
    from leaguebot.core.services.rounds.round_jobs import RoundJobs

    round_jobs = RoundJobs(scheduler, db_path)
    round_jobs.sign_up_kinds(ROUND_KINDS)
    return round_jobs


def forecast_leads(phase_1_days: int = 5, phase_2_days: int = 2, phase_3_hours: int = 2) -> tuple[Any, ...]:
    """Weather's leads for a round at the given horizons, as it hands core to arm them: its three
    phases before the round and its clean-up a day after, each marked as having no timer set. Without
    the date check's wording, which arming does not read."""
    from datetime import timedelta

    from leaguebot.core.models.round import RoundLead
    from leaguebot.core.services.rounds.round_moments import POST_RACE_CLEANUP_DELAY

    return (
        RoundLead(kind="weather_p1", offset=-timedelta(days=phase_1_days), label="Weather P1",
                  without_timer=True),
        RoundLead(kind="weather_p2", offset=-timedelta(days=phase_2_days), label="Weather P2",
                  without_timer=True),
        RoundLead(kind="weather_p3", offset=-timedelta(hours=phase_3_hours), label="Weather P3",
                  without_timer=True),
        RoundLead(kind="cleanup", offset=POST_RACE_CLEANUP_DELAY, label="Forecast cleanup",
                  clean_up=True, without_timer=True),
    )


def check_in_leads(notice_days: int = 5, last_notice_hours: int = 24,
                   deadline_hours: int = 2) -> tuple[Any, ...]:
    """Attendance's leads for a round at the given lead times, as it hands core to arm them: its
    call, its last notice (none where its hours are 0) and its deadline before the round (at the
    round where its hours are 0), and its clean-up a day after, each armed only while still ahead.
    Without the date check's wording, which arming does not read."""
    from datetime import timedelta

    from leaguebot.core.models.round import RoundLead
    from leaguebot.core.services.rounds.round_moments import POST_RACE_CLEANUP_DELAY

    leads = [RoundLead(kind="rsvp_notice", offset=-timedelta(days=notice_days),
                       label="RSVP notice", ahead_only=True)]
    if last_notice_hours > 0:
        leads.append(RoundLead(kind="rsvp_last_notice", offset=-timedelta(hours=last_notice_hours),
                               label="RSVP last-notice", ahead_only=True))
    leads.append(RoundLead(kind="rsvp_deadline", offset=-timedelta(hours=max(deadline_hours, 0)),
                           label="RSVP deadline", ahead_only=True))
    leads.append(RoundLead(kind="rsvp_cleanup", offset=POST_RACE_CLEANUP_DELAY,
                           label="RSVP cleanup", ahead_only=True, clean_up=True))
    return tuple(leads)


def submission_lead() -> Any:
    """Results' lead for a round's submission, at the round's moment, run at once where that has
    passed and left to `/test-mode advance` where core says so."""
    from datetime import timedelta

    from leaguebot.core.models.round import RoundLead

    return RoundLead(kind="results", offset=timedelta(0), label="Result submission",
                     run_at_once=True, left_to_advance=True)
