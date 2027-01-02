"""Weather's three phases as one timed step: each phase of a round falls due at the league's horizon
for it, and its save draws it, records it and writes its calculation to the log channel.

The draw is never held up by a post: what is posted of it is the forecast's to say. A phase whose
earlier phase has not been drawn, as after a discard, draws the earlier first, in the same save, so
that its calculation is logged first [WTH-LOG-001]. Nothing is drawn once the race has started, or
for a mystery round; a draw's own guard answers for a round called off, for weather off and for a
phase already drawn (`draw_guard`). A discarded draw also comes back as the bot next starts
[WTH-PST-030].
"""
from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime

import aiosqlite

from leaguebot.core.models.queues import division_queue
from leaguebot.core.models.round import RoundFormat
from leaguebot.framework.models.change import StepResult
from leaguebot.framework.models.posts import Moment
from leaguebot.framework.services.posting.post_kinds import TimedStep
from leaguebot.weather.services import phase1_service, phase2_service, phase3_service
from leaguebot.weather.services.draw_guard import lapse, weather_round_on
from leaguebot.weather.services.forecast_leads import forecast_moments
from leaguebot.weather.services.weather_rounds import WeatherRounds, weather_rounds_on

DRAW_STEP = "weather.draw"
PHASES = (1, 2, 3)


def phase_subject(round_id: int, phase: int) -> str:
    """What the draw of *phase* of the round *round_id* is about."""
    return f"round:{round_id}:phase:{phase}"


def _parsed(subject: str) -> tuple[int, int]:
    _, round_id, _, phase = subject.split(":")
    return int(round_id), int(phase)


class DrawStep(TimedStep):
    """The draw of a phase, as a timed step; see the module."""

    kind = DRAW_STEP
    all_called = "the forecast draws"
    again_at_start = True

    async def read(
        self, db: aiosqlite.Connection, queues: Collection[str] | None, now: datetime
    ) -> WeatherRounds:
        return await weather_rounds_on(db, queues)

    def subjects(self, read: WeatherRounds) -> Mapping[str, str]:
        return {
            phase_subject(round_id, phase): division_queue(rnd.division.id)
            for round_id, rnd in read.rounds.items() for phase in PHASES
        }

    def called(self, read: WeatherRounds, subject: str) -> str:
        round_id, phase = _parsed(subject)
        facts = read.rounds[round_id].facts
        return (f"the Phase {phase} draw of round {facts.round_number} in "
                f"**{facts.division_name}**")

    def moments(self, read: WeatherRounds) -> Sequence[Moment]:
        found: list[Moment] = []
        for round_id, rnd in read.rounds.items():
            if lapse(rnd, read.weather_on) or rnd.facts.format == RoundFormat.MYSTERY:
                continue
            moments = forecast_moments(rnd.facts.scheduled_at, read.windows)
            found.extend(
                Moment(phase_subject(round_id, phase), moments[f"weather_p{phase}"])
                for phase in PHASES
            )
        return found

    async def save(
        self, db: aiosqlite.Connection, moment: Moment, now: datetime
    ) -> StepResult:
        round_id, phase = _parsed(moment.subject)
        rnd = await weather_round_on(db, round_id)
        if (rnd is None or rnd.facts.format == RoundFormat.MYSTERY
                or rnd.facts.scheduled_at <= now):
            return StepResult(touches=())
        draws = (
            phase1_service.draw_phase1_on, phase2_service.draw_phase2_on,
            phase3_service.draw_phase3_on,
        )
        lines: list[str] = []
        for number, draw in enumerate(draws[:phase], start=1):
            if rnd.drawn[number]:
                continue
            drawn = await draw(db, round_id, now=now)
            if drawn.line:
                lines.append(drawn.line)
            if drawn.blocked:
                break
        return StepResult(lines=tuple(lines), touches=(division_queue(rnd.division.id),))
