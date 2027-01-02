"""Weather's notes that something is called off: that of a round called off or not held, as a kind
of post, and those of a cancelled division and season, said once.

**A round's note** is owed in place of what the round has up, and comes before it comes down: the
deletions wait until the note is up or discarded [WTH-CAN-008]. With a forecast or notice up it is
owed at once; with nothing up, at the moment the first forecast was due, and at once where that has
passed. With nothing of its round to replace it is never posted once the race has started
[WTH-CAN-006, WTH-CAN-009]. A round not held keeps its forecast, and its note goes up beside it as
the round ends. No round's note is up from a day after the round [WTH-CAN-019], and none while
weather is off, once the division is cancelled or once the season is over [WTH-CAN-012,
WTH-CAN-013]. It mentions nobody and notifies nobody; the round's number needs an edit.

**A division's and a season's notes** are said in the save of the cancellation (`notices_on`,
weather's subscriber to core's `cancellation_notices` hook), and stay. *Rejected:* working them
out as a kind of post does, which would need a guard against a season cancelled long ago.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import aiosqlite
import discord

from leaguebot.core.models.cancellation import SCOPE_DIVISION, SCOPE_ROUND, CancellationNotices
from leaguebot.core.models.post_order import PostPlace
from leaguebot.core.models.queues import division_queue
from leaguebot.core.models.round import RoundStatus
from leaguebot.core.services.cancellations.cancellation_notice_service import round_label
from leaguebot.core.services.rounds.round_moments import clean_up_moment
from leaguebot.framework.models.posts import LEAVE, NOTHING, Moment, NoPost, PostRecord, Wanted
from leaguebot.framework.services.posting.comparer import stands
from leaguebot.framework.services.posting.post_kinds import PostKind
from leaguebot.framework.services.posting.poster import held, issued
from leaguebot.framework.services.posting.say import SaidPost, say
from leaguebot.framework.services.posting.wake_up import marked_times
from leaguebot.weather.models.forecast_kinds import (
    CANCELLATION_NOTE_POST,
    CANCELLED_SCOPE_NOTE,
    FORECAST_POST,
    MYSTERY_NOTICE_POST,
    WITHDRAWN_NOTICE_POST,
)
from leaguebot.weather.services.draw_guard import WeatherRound, weather_enabled_on
from leaguebot.weather.services.forecast_channel import forecast_channels_on
from leaguebot.weather.services.forecast_leads import forecast_moments
from leaguebot.weather.services.weather_rounds import (
    FORECAST_CHANNEL,
    WeatherRounds,
    over,
    round_of,
    round_subject,
    weather_rounds_on,
)


def weather_note(
    scope: str, division_name: str, round_number: int | None = None, track_name: str | None = None
) -> str:
    """The forecast channel's note of *scope*'s cancellation, word for word."""
    if scope == SCOPE_ROUND:
        assert round_number is not None  # a round's note is of a round
        return (
            f"\U0001f4e2 **Round {round_number} Cancelled: {division_name}**\n"
            f"{round_label(round_number, track_name)} has been cancelled. "
            "No weather forecast will be posted for it."
        )
    if scope == SCOPE_DIVISION:
        return (
            f"\U0001f4e2 **Division Cancelled: {division_name}**\n"
            "No further weather forecasts will be posted for this division."
        )
    return (
        "\U0001f4e2 **Season Cancelled**\n"
        "No further weather forecasts will be posted this season."
    )


@dataclass(frozen=True)
class NoteRead:
    """The rounds in hand; the subjects that have a forecast or notice still standing; those
    whose note is up or was given up; and the latest time marked of each."""

    weather: WeatherRounds
    replaces: frozenset[str]
    held: frozenset[str]
    marked: Mapping[str, datetime]
    now: datetime


def _first_due(read: NoteRead, rnd: WeatherRound) -> datetime:
    """The moment the round's first forecast, or a mystery round's notice, is due."""
    return forecast_moments(rnd.facts.scheduled_at, read.weather.windows)["weather_p1"]


def _called(number: int, division: str) -> str:
    return f"the cancellation note of round {number} in **{division}**"


class CancellationNotePost(PostKind):
    """The note of a round called off or not held; see the module."""

    kind = CANCELLATION_NOTE_POST
    all_called = "the cancellation notes"
    place = PostPlace.CANCELLATION_NOTE
    channel = FORECAST_CHANNEL
    #: The note of a cancelled division or season, which `notices_on` says: not sent where
    #: weather has been switched off before it went up [COR-MOD-021].
    says = (SaidPost(FORECAST_CHANNEL, kind=CANCELLED_SCOPE_NOTE, sent_while=weather_enabled_on),)

    async def read(
        self, db: aiosqlite.Connection, queues: Collection[str] | None, now: datetime
    ) -> NoteRead:
        replaces: set[str] = set()
        for kind in (FORECAST_POST, MYSTERY_NOTICE_POST, WITHDRAWN_NOTICE_POST):
            replaces.update(
                subject for subject, records in (await issued(db, kind)).items()
                if any(stands(record) for record in records))
        return NoteRead(
            await weather_rounds_on(db, queues), frozenset(replaces), await held(db, self.kind),
            await marked_times(db, self.kind), now)

    def subjects(self, read: NoteRead) -> Mapping[str, str]:
        return {
            round_subject(round_id): division_queue(rnd.division.id)
            for round_id, rnd in read.weather.rounds.items()
        }

    def wanted(self, read: NoteRead, subject: str) -> Wanted | NoPost:
        round_id = round_of(subject)
        if round_id in read.weather.unreadable:
            return LEAVE
        rnd = read.weather.rounds.get(round_id)
        if (rnd is None or over(read.weather, rnd, read.now)
                or rnd.facts.status != RoundStatus.CANCELLED):
            return NOTHING
        facts = rnd.facts
        due_at: datetime | None = None
        if not facts.not_held:
            first = _first_due(read, rnd)
            # One the advance command reached before that moment is due from then.
            reached = subject in read.marked and read.marked[subject] >= first
            if subject not in read.held and subject not in read.replaces:
                if (first > read.now and not reached) or facts.scheduled_at <= read.now:
                    return NOTHING
            if first <= read.now:
                due_at = first
        return Wanted(
            new={},
            edit={"round_number": facts.round_number},
            shown={
                "round_id": round_id, "division": facts.division_name,
                "track": facts.track_name, "read_first": not facts.not_held,
            },
            due_at=due_at,
        )

    def called(self, read: NoteRead, subject: str) -> str:
        facts = read.weather.rounds[round_of(subject)].facts
        return _called(facts.round_number, facts.division_name)

    def called_of(self, read: NoteRead, record: PostRecord) -> str:
        facts = record.facts
        rnd = read.weather.rounds.get(round_of(record.subject))
        if rnd is None:
            return _called(facts["round_number"], facts["division"])
        return _called(rnd.facts.round_number, rnd.facts.division_name)

    def moments(self, read: NoteRead) -> Sequence[Moment]:
        """The moment the first forecast of each round called off was due, and a day after each
        round that has a note."""
        found: list[Moment] = []
        for round_id, rnd in read.weather.rounds.items():
            if rnd.facts.status != RoundStatus.CANCELLED:
                continue
            subject = round_subject(round_id)
            if not rnd.facts.not_held:
                found.append(Moment(subject, _first_due(read, rnd)))
            if subject in read.held:
                found.append(Moment(subject, clean_up_moment(rnd.facts.scheduled_at)))
        return found

    def caption(self, facts: Mapping[str, Any]) -> str:
        return ""

    def text(self, facts: Mapping[str, Any]) -> str:
        return weather_note(SCOPE_ROUND, facts["division"], facts["round_number"], facts["track"])

    async def picture(
        self, facts: Mapping[str, Any]
    ) -> tuple[discord.File | None, Sequence[str]]:
        """None: the note is text."""
        return None, ()


async def notices_on(
    db: aiosqlite.Connection,
    scope: str,
    target: dict[str, Any],
    *,
    now: datetime,
    log_line: Callable[[aiosqlite.Connection, str], Awaitable[object]],
) -> CancellationNotices:
    """Weather's part of `cancellation_notices`: the note of a cancelled division or season, said
    once in the forecast channel of the division *target* names, on the save's *db*, with the
    deletions of that save waiting for it [WTH-CAN-015]. Where the division has no channel set no
    note is said, and *log_line* writes the command that sets one [WTH-CAN-011]. Nothing is said
    while weather is off. A round's note is a kind of post and is not said here. Plans no step."""
    if scope == SCOPE_ROUND or not await weather_enabled_on(db):
        return CancellationNotices()
    division_id, name = int(target["division_id"]), str(target["division_name"])
    if not (await forecast_channels_on(db, [division_id])).get(division_id):
        await log_line(
            db, f"\u26a0\ufe0f Not notified: **{name}** forecast channel. No channel is set; set one "
            f"with `{FORECAST_CHANNEL.command}`.")
        return CancellationNotices()
    await say(
        db, kind=CANCELLED_SCOPE_NOTE, channel=FORECAST_CHANNEL, queue=division_queue(division_id),
        words=weather_note(scope, name),
        called=f"the {scope} cancellation note of **{name}**", read_first=True,
    )
    return CancellationNotices()
