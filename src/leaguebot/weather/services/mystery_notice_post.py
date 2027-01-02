"""A mystery round's notice, as a kind of post: the fixed words given at the Phase 1 horizon in the
place of a forecast [WTH-MYS-002]. It mentions no role and notifies nobody [WTH-MYS-003], and
nothing is drawn or logged for it [WTH-MYS-001].

It is due once the horizon is reached, and is then kept while the round stays a mystery round: one
moved later keeps the notice it has, up or given up, and is posted none again [WTH-AMD-035,
WTH-MYS-008, WTH-MYS-009]. It comes down once the round has another format [WTH-MYS-012], and is
owed again where it is later made a mystery round once more [WTH-MYS-015]. Otherwise it stands and
comes down as a forecast does (`forecast_post`): nothing new goes up from the race's start
[WTH-PST-029], and nothing is up from a day after the round [WTH-STD-005].

Only the round's number needs an edit, which the picture shows.
"""
from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.core.models.post_order import PostPlace
from leaguebot.core.models.queues import division_queue
from leaguebot.core.models.round import RoundFormat, RoundStatus
from leaguebot.core.services.rounds.round_moments import clean_up_moment
from leaguebot.framework.models.posts import LEAVE, NOTHING, Moment, NoPost, PostRecord, Wanted
from leaguebot.framework.services.posting.post_kinds import PostKind
from leaguebot.framework.services.posting.poster import held
from leaguebot.framework.services.posting.wake_up import marked_times
from leaguebot.weather.models.forecast_kinds import MYSTERY_NOTICE_POST
from leaguebot.weather.services.draw_guard import WeatherRound
from leaguebot.weather.services.forecast_leads import forecast_moments
from leaguebot.weather.services.forecast_post import forecast_picture, forecast_values
from leaguebot.weather.services.weather_rounds import (
    FORECAST_CHANNEL,
    WeatherRounds,
    nothing_stands,
    round_of,
    round_subject,
    weather_rounds_on,
)
from leaguebot.weather.utils.message_builder import mystery_notice_message

if TYPE_CHECKING:
    from leaguebot.image.services.render.image_drawing import ImageDrawing


@dataclass(frozen=True)
class NoticeRead:
    """The rounds in hand, the subjects whose notice is up or was given up, and the latest time
    marked of each."""

    weather: WeatherRounds
    held: frozenset[str]
    marked: Mapping[str, datetime]
    now: datetime


def _due_at(read: NoticeRead, rnd: WeatherRound) -> datetime:
    return forecast_moments(rnd.facts.scheduled_at, read.weather.windows)["weather_p1"]


def _called(number: int, division: str) -> str:
    return f"the mystery round notice of round {number} in **{division}**"


class MysteryNoticePost(PostKind):
    """A mystery round's notice; see the module."""

    kind = MYSTERY_NOTICE_POST
    all_called = "the mystery round notices"
    place = PostPlace.FORECAST_AND_CHECK_IN
    channel = FORECAST_CHANNEL

    def __init__(self, drawing: ImageDrawing) -> None:
        self._drawing = drawing

    async def read(
        self, db: aiosqlite.Connection, queues: Collection[str] | None, now: datetime
    ) -> NoticeRead:
        return NoticeRead(
            await weather_rounds_on(db, queues), await held(db, self.kind),
            await marked_times(db, self.kind), now)

    def subjects(self, read: NoticeRead) -> Mapping[str, str]:
        return {
            round_subject(round_id): division_queue(rnd.division.id)
            for round_id, rnd in read.weather.rounds.items()
        }

    def wanted(self, read: NoticeRead, subject: str) -> Wanted | NoPost:
        round_id = round_of(subject)
        if round_id in read.weather.unreadable:
            return LEAVE
        rnd = read.weather.rounds.get(round_id)
        if (rnd is None or nothing_stands(read.weather, rnd, read.now)
                or rnd.facts.format != RoundFormat.MYSTERY):
            return NOTHING
        facts = rnd.facts
        if facts.scheduled_at <= read.now or facts.status == RoundStatus.CANCELLED:
            return LEAVE
        due_at = _due_at(read, rnd)
        # One the advance command reached before its horizon is due from then.
        reached = subject in read.marked and read.marked[subject] >= due_at
        if due_at > read.now and not reached and subject not in read.held:
            return NOTHING
        # A round made a mystery round inside its horizon is owed the notice from the amendment,
        # whose own notice goes up before it.
        amendment = read.weather.withdrawals.get(round_id)
        if amendment is not None:
            due_at = max(due_at, amendment.amended_at)
        return Wanted(
            new={},
            edit={"round_number": facts.round_number},
            shown={"round_id": round_id, "division": facts.division_name},
            due_at=due_at,
        )

    def called(self, read: NoticeRead, subject: str) -> str:
        facts = read.weather.rounds[round_of(subject)].facts
        return _called(facts.round_number, facts.division_name)

    def called_of(self, read: NoticeRead, record: PostRecord) -> str:
        facts = record.facts
        rnd = read.weather.rounds.get(round_of(record.subject))
        if rnd is None:
            return _called(facts["round_number"], facts["division"])
        return _called(rnd.facts.round_number, rnd.facts.division_name)

    def moments(self, read: NoticeRead) -> Sequence[Moment]:
        """Phase 1's horizon of each mystery round, and a day after each round that has a notice."""
        found: list[Moment] = []
        for round_id, rnd in read.weather.rounds.items():
            subject = round_subject(round_id)
            if rnd.facts.format == RoundFormat.MYSTERY:
                found.append(Moment(subject, _due_at(read, rnd)))
            if subject in read.held:
                found.append(Moment(subject, clean_up_moment(rnd.facts.scheduled_at)))
        return found

    def caption(self, facts: Mapping[str, Any]) -> str:
        return ""

    def text(self, facts: Mapping[str, Any]) -> str:
        return mystery_notice_message()

    async def picture(
        self, facts: Mapping[str, Any]
    ) -> tuple[discord.File | None, Sequence[str]]:
        return await forecast_picture(
            self._drawing, facts["round_id"], 0, forecast_values(0, None, None))

    def discard(self, picture: discord.File) -> None:
        self._drawing.discard_attachment(picture)
