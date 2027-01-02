"""The one read weather's posts and its draws share: the rounds of the season being raced, each with
its division, what has been drawn of it and its forecast channel, beside whether weather is on and
the league's horizons.

Core's half is asked of core's readers and weather's of weather's own [ARC-DAT-009]. The moments of
a round's phases come from `forecast_moments`, as the date check's do, so the two cannot drift.
"""
from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import datetime

import aiosqlite

from leaguebot.core.models.division import DivisionStatus
from leaguebot.core.models.queues import division_of, division_queue
from leaguebot.core.models.round import RoundStatus
from leaguebot.core.models.season import SeasonStatus
from leaguebot.core.services.rounds.round_moments import clean_up_moment
from leaguebot.core.services.seasons.season_service import (
    active_season_rounds_on,
    division_on,
    round_facts_among_on,
    round_number_on,
)
from leaguebot.framework.services.posting.post_kinds import ChannelOf
from leaguebot.framework.services.posting.wake_up import marked_times
from leaguebot.weather.models.forecast_kinds import TAKEN_DOWN_EARLY
from leaguebot.weather.models.forecast import Withdrawal
from leaguebot.weather.models.weather_config import WeatherWindows
from leaguebot.weather.services.draw_guard import WeatherRound, weather_enabled_on
from leaguebot.weather.services.forecast_channel import forecast_channels_on
from leaguebot.weather.services.round_phases import phases_drawn_on
from leaguebot.weather.services.weather_config_service import read_config_on, windows_of
from leaguebot.weather.stores import withdrawal_store


def round_subject(round_id: int) -> str:
    """What weather's posts of the round *round_id* are about."""
    return f"round:{round_id}"


def round_of(subject: str) -> int:
    """The round whose post *subject* is."""
    return int(subject.removeprefix("round:"))


async def _forecast_channel(db: aiosqlite.Connection, queue: str) -> int | None:
    division_id = division_of(queue)
    return (await forecast_channels_on(db, [division_id])).get(division_id)


#: Where a division's weather is posted.
FORECAST_CHANNEL = ChannelOf("weather channel", "/weather channel", _forecast_channel)


@dataclass(frozen=True)
class UnreadableRound:
    """A round whose stored moment cannot be read, as far as it can be named."""

    division_id: int
    round_number: int
    division_name: str


@dataclass(frozen=True)
class WeatherRounds:
    """What weather read of the queues in hand: whether it is on, the league's horizons, and each
    round by its id."""

    weather_on: bool
    windows: WeatherWindows
    rounds: Mapping[int, WeatherRound]
    #: Those whose stored moment cannot be read, by id: nothing of theirs is drawn, posted or
    #: taken down, and the forecast's own answer for one is a bug, so that the log channel names
    #: it once [WTH-RST-007].
    unreadable: Mapping[int, UnreadableRound] = field(default_factory=dict)
    #: What an amendment withdrew of each round that has had a forecast withdrawn.
    withdrawals: Mapping[int, Withdrawal] = field(default_factory=dict)
    #: Those whose taking down a day after the round has been reached, as the advance command
    #: reaches it before its time.
    cleaned: frozenset[int] = frozenset()


def over(weather: WeatherRounds, rnd: WeatherRound, now: datetime) -> bool:
    """Whether nothing of weather's is to be up for *rnd* at *now*: weather is off, its division is
    cancelled or its season over, or a day has passed since its start [WTH-STD-005], or the advance
    command has taken it down as though one had."""
    facts = rnd.facts
    return (
        not weather.weather_on
        or facts.division_status == DivisionStatus.CANCELLED
        or facts.season_status in (SeasonStatus.COMPLETED, SeasonStatus.CANCELLED)
        or clean_up_moment(facts.scheduled_at) <= now
        or facts.round_id in weather.cleaned
    )


def nothing_stands(weather: WeatherRounds, rnd: WeatherRound, now: datetime) -> bool:
    """Whether no forecast or mystery round's notice of *rnd* is to be up at *now*: weather has
    nothing up for it (`over`), or the round is called off. A round ended cancelled because none of
    its sessions was held keeps its posts until the day after [WTH-STD-006]."""
    facts = rnd.facts
    return over(weather, rnd, now) or (
        facts.status == RoundStatus.CANCELLED and not facts.not_held)


async def taken_down_early_of(
    db: aiosqlite.Connection, scheduled: Mapping[int, datetime]
) -> frozenset[int]:
    """Those rounds of *scheduled*, each id with its start, whose posts the advance command has
    taken down before their time, read on *db*. One since moved later than that taking down
    reached is not among them."""
    marked = await marked_times(db, TAKEN_DOWN_EARLY)
    return frozenset(
        round_id for round_id, start in scheduled.items()
        if (at := marked.get(round_subject(round_id))) is not None
        and at >= clean_up_moment(start)
    )


async def weather_rounds_on(
    db: aiosqlite.Connection, queues: Collection[str] | None
) -> WeatherRounds:
    """The rounds of the season being raced whose division's queue is among *queues* (None: every
    queue), read on *db*. A round whose stored moment cannot be read is left out, and costs no
    other its reading."""
    weather_on = await weather_enabled_on(db)
    windows = windows_of(await read_config_on(db))
    in_hand = {
        round_id: division_id for round_id, division_id in await active_season_rounds_on(db)
        if queues is None or division_queue(division_id) in queues
    }
    facts, cannot_read = await round_facts_among_on(db, in_hand)
    unreadable: dict[int, UnreadableRound] = {}
    for round_id in cannot_read:
        number = await round_number_on(db, round_id)
        named = await division_on(db, in_hand[round_id])
        if number is not None and named is not None:
            unreadable[round_id] = UnreadableRound(named.id, number, named.name)
    division_ids = sorted({each.division_id for each in facts.values()})
    divisions = {each: await division_on(db, each) for each in division_ids}
    channels = await forecast_channels_on(db, division_ids)
    drawn = await phases_drawn_on(db, sorted(facts))
    rounds: dict[int, WeatherRound] = {}
    for round_id, each in facts.items():
        division = divisions[each.division_id]
        if division is None:
            continue
        rounds[round_id] = WeatherRound(
            each, division, drawn[round_id], channels[each.division_id])
    cleaned = await taken_down_early_of(
        db, {round_id: rnd.facts.scheduled_at for round_id, rnd in rounds.items()})
    return WeatherRounds(
        weather_on, windows, rounds, unreadable,
        await withdrawal_store.of_rounds(db, sorted(rounds)), cleaned,
    )
