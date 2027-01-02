"""The forecast a division holds for a round, as a kind of post: that of the latest phase whose draw
stands, one at a time [WTH-STD-001].

Comparing does the rest. A phase drawn puts its forecast up, and the one before it comes down after
it [WTH-STD-002]; a phase withdrawn leaves the latest one still drawn as the forecast to hold, which
goes up again with the figures it had. A new draw is a new forecast, even where it reads as the one
before did, so what needs a new post is the phase and the draw's own record.

Of several phases due at once each is drawn, and the latest alone is posted: while a later phase is
due and not drawn yet, what is up stays.

Nothing should be up for a round called off, for a division cancelled, once the season is over, while
weather is off, or from a day after the round [WTH-STD-005]. From the race's start, and for a round
ended because none of its sessions was held, what is up stays and nothing new goes up
[WTH-PST-029].
"""
from __future__ import annotations

import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.core.models.post_order import PostPlace
from leaguebot.core.models.queues import division_queue
from leaguebot.core.models.round import RoundStatus
from leaguebot.core.services.modules.image_drawing import with_host_remedy
from leaguebot.core.services.rounds.round_moments import clean_up_moment
from leaguebot.framework.db.database import tuple_rows_in
from leaguebot.framework.models.posts import LEAVE, NOTHING, Moment, NoPost, PostRecord, Wanted
from leaguebot.framework.services.posting.post_kinds import PostKind
from leaguebot.framework.services.posting.wake_up import awaited
from leaguebot.image.models.forecast_values import ForecastSession, ForecastValues
from leaguebot.weather.models.forecast_kinds import FORECAST_POST
from leaguebot.weather.services.draw_guard import WeatherRound
from leaguebot.weather.services.draw_step import DRAW_STEP, PHASES, phase_subject
from leaguebot.weather.services.forecast_leads import forecast_moments
from leaguebot.weather.services.weather_rounds import (
    FORECAST_CHANNEL,
    WeatherRounds,
    nothing_stands,
    round_of,
    round_subject,
    weather_rounds_on,
)
from leaguebot.weather.utils.message_builder import (
    PHASE_DESCRIPTIONS,
    forecast_text,
    format_rain_probability,
    format_session_weather_type,
    format_slot_sequence,
    session_type_label,
)

if TYPE_CHECKING:
    from leaguebot.image.services.render.image_drawing import ImageDrawing


def forecast_values(
    phase: int, payload: Mapping[str, Any] | None, first: Mapping[str, Any] | None
) -> ForecastValues:
    """The words of *phase*'s forecast, composed as the text composes them, for its picture.

    *payload* is the phase's own draw and *first* Phase 1's, whose likelihood of rain every phase
    carries. The picture draws these and reads nothing of weather's tables. A mystery round's
    notice (phase 0) is drawn from its template alone and carries none of them.
    """
    if phase == 0 or payload is None:
        return ForecastValues(description=PHASE_DESCRIPTIONS.get(phase, ""))
    rain = None if first is None or "rpc" not in first else format_rain_probability(first["rpc"])
    sessions: list[ForecastSession] = []
    for draw in payload.get("session_draws", ()) if phase >= 2 else ():
        slots = tuple(draw.get("slots", ())) if phase == 3 else ()
        sessions.append(ForecastSession(
            label=session_type_label(draw["session_type"]),
            weather_type=format_session_weather_type(draw["slot_type" if phase == 3 else "slot"]),
            slots=slots,
            summary=format_slot_sequence(list(slots)) if slots else None,
        ))
    return ForecastValues(
        description=PHASE_DESCRIPTIONS[phase], rain_probability=rain, sessions=tuple(sessions),
    )


@dataclass(frozen=True)
class ForecastRead:
    """The rounds in hand; by round and phase, each standing draw: its record's id and what it
    drew, as stored; and the draws due and not made yet."""

    weather: WeatherRounds
    draws: Mapping[tuple[int, int], tuple[int, str]]
    pending: frozenset[str]
    now: datetime


async def forecast_picture(
    drawing: ImageDrawing, round_id: int, phase: int, values: ForecastValues
) -> tuple[discord.File | None, Sequence[str]]:
    """The picture of *phase*'s forecast of the round *round_id* (0: a mystery round's notice),
    or None with the lines saying why it was not drawn, each with what the league can do."""
    file, lines = await drawing.attach_forecast(round_id, phase, values=values)
    return file, tuple(
        with_host_remedy(line, then="the next forecast is posted with its picture")
        for line in lines)


def _drawn(rnd: WeatherRound) -> int | None:
    """The latest phase of the round whose draw stands."""
    return next((phase for phase in (3, 2, 1) if rnd.drawn[phase]), None)


def _called(phase: int | None, number: int, division: str) -> str:
    forecast = "forecast" if phase is None else f"Phase {phase} forecast"
    return f"the {forecast} of round {number} in **{division}**"


class ForecastPost(PostKind):
    """A round's forecast; see the module."""

    kind = FORECAST_POST
    all_called = "the forecasts"
    place = PostPlace.FORECAST_AND_CHECK_IN
    channel = FORECAST_CHANNEL

    def __init__(self, drawing: ImageDrawing) -> None:
        self._drawing = drawing

    async def read(
        self, db: aiosqlite.Connection, queues: Collection[str] | None, now: datetime
    ) -> ForecastRead:
        weather = await weather_rounds_on(db, queues)
        rows = await tuple_rows_in(
            db,
            "SELECT round_id, phase_number, id, payload FROM phase_results "
            "WHERE status = 'ACTIVE' AND round_id IN ({marks})",
            list(weather.rounds),
        )
        draws = {(int(row[0]), int(row[1])): (int(row[2]), str(row[3])) for row in rows}
        return ForecastRead(weather, draws, await awaited(db, DRAW_STEP), now)

    def subjects(self, read: ForecastRead) -> Mapping[str, str]:
        divisions = {
            **{round_id: rnd.division.id for round_id, rnd in read.weather.rounds.items()},
            **{round_id: each.division_id for round_id, each in read.weather.unreadable.items()},
        }
        return {
            round_subject(round_id): division_queue(division_id)
            for round_id, division_id in divisions.items()
        }

    def wanted(self, read: ForecastRead, subject: str) -> Wanted | NoPost:
        round_id = round_of(subject)
        if round_id in read.weather.unreadable:
            # The one kind of weather's that reports such a round, so that it is named once.
            if not read.weather.weather_on:
                return LEAVE
            raise ValueError(f"the stored moment of round {round_id} cannot be read")
        rnd = read.weather.rounds.get(round_id)
        # A round the read does not hold is of no season being raced.
        if rnd is None or nothing_stands(read.weather, rnd, read.now):
            return NOTHING
        facts = rnd.facts
        if facts.scheduled_at <= read.now or facts.status == RoundStatus.CANCELLED:
            return LEAVE
        phase = _drawn(rnd)
        if phase is None:
            return NOTHING
        if any(phase_subject(round_id, each) in read.pending for each in PHASES if each > phase):
            return LEAVE
        draw, payload = read.draws[(round_id, phase)]
        first = read.draws.get((round_id, 1))
        role = rnd.division.mention_role_id
        due_at = forecast_moments(facts.scheduled_at, read.weather.windows)[f"weather_p{phase}"]
        amendment = read.weather.withdrawals.get(round_id)
        # One drawn since an amendment is due no sooner than it, so that the amendment's notice
        # goes up before it.
        if amendment is not None and draw > amendment.draw_mark:
            due_at = max(due_at, amendment.amended_at)
        return Wanted(
            new={"phase": phase, "draw": draw},
            edit={"round_number": facts.round_number, "role": role},
            shown={
                "round_id": round_id, "division": facts.division_name,
                "payload": json.loads(payload),
                "first": None if first is None else json.loads(first[1]),
            },
            notify=(role,) if role else (),
            due_at=due_at,
        )

    def called(self, read: ForecastRead, subject: str) -> str:
        unread = read.weather.unreadable.get(round_of(subject))
        if unread is not None:
            return _called(None, unread.round_number, unread.division_name)
        rnd = read.weather.rounds[round_of(subject)]
        return _called(_drawn(rnd), rnd.facts.round_number, rnd.facts.division_name)

    def called_of(self, read: ForecastRead, record: PostRecord) -> str:
        facts = record.facts
        rnd = read.weather.rounds.get(round_of(record.subject))
        number = facts["round_number"] if rnd is None else rnd.facts.round_number
        division = facts["division"] if rnd is None else rnd.facts.division_name
        return _called(facts.get("phase"), number, division)

    def moments(self, read: ForecastRead) -> Sequence[Moment]:
        """A day after each round that may have a forecast up, when what is up comes down."""
        return [
            Moment(round_subject(round_id), clean_up_moment(rnd.facts.scheduled_at))
            for round_id, rnd in read.weather.rounds.items() if _drawn(rnd) is not None
        ]

    def caption(self, facts: Mapping[str, Any]) -> str:
        return f"<@&{facts['role']}>" if facts["role"] else ""

    def text(self, facts: Mapping[str, Any]) -> str:
        return forecast_text(facts["phase"], facts["role"], facts["payload"])

    async def picture(
        self, facts: Mapping[str, Any]
    ) -> tuple[discord.File | None, Sequence[str]]:
        phase = facts["phase"]
        return await forecast_picture(
            self._drawing, facts["round_id"], phase,
            forecast_values(
                phase, facts["payload"], facts["payload"] if phase == 1 else facts["first"]))

    def discard(self, picture: discord.File) -> None:
        self._drawing.discard_attachment(picture)
