"""The one read weather's posts and its draws share: the rounds of the season being raced, each with
its division, what has been drawn of it and its forecast channel, beside whether weather is on and
the league's horizons.

Core's half is asked of core's readers and weather's of weather's own [ARC-DAT-009]. The moments of
a round's phases come from `forecast_moments`, as the date check's do, so the two cannot drift.
"""
from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass

import aiosqlite

from leaguebot.core.models.queues import division_of, division_queue
from leaguebot.core.services.seasons.season_service import (
    active_season_rounds_on,
    division_on,
    round_facts_among_on,
)
from leaguebot.framework.services.posting.post_kinds import ChannelOf
from leaguebot.weather.models.weather_config import WeatherWindows
from leaguebot.weather.services.draw_guard import WeatherRound, weather_enabled_on
from leaguebot.weather.services.forecast_channel import forecast_channels_on
from leaguebot.weather.services.round_phases import phases_drawn_on
from leaguebot.weather.services.weather_config_service import read_config_on, windows_of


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
class WeatherRounds:
    """What weather read of the queues in hand: whether it is on, the league's horizons, and each
    round by its id."""

    weather_on: bool
    windows: WeatherWindows
    rounds: Mapping[int, WeatherRound]
    #: Those whose stored moment cannot be read.
    unreadable: frozenset[int] = frozenset()


async def weather_rounds_on(
    db: aiosqlite.Connection, queues: Collection[str] | None
) -> WeatherRounds:
    """The rounds of the season being raced whose division's queue is among *queues* (None: every
    queue), read on *db*. A round whose stored moment cannot be read is left out, and costs no
    other its reading."""
    weather_on = await weather_enabled_on(db)
    windows = windows_of(await read_config_on(db))
    ids = [
        round_id for round_id, division_id in await active_season_rounds_on(db)
        if queues is None or division_queue(division_id) in queues
    ]
    facts, unreadable = await round_facts_among_on(db, ids)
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
    return WeatherRounds(weather_on, windows, rounds, frozenset(unreadable))
