"""One sample of every kind of post the bot's modules have, for the tests that hold every kind to the same
rules (#1206, `tests/framework/test_every_post_kind.py`).

A sample is a league in which one post of its kind is about to fall due, and what makes it fall due.
`SAMPLES` names each kind as `posts` records it. A kind in the bot's register with no sample fails
`test_every_kind_of_post_has_a_sample`, so that a new kind is held to the rules from the day it
exists. `PostRegister.posts` is every kind of post the modules added, by its name; the messages a
save says (`say`) are of none of them.

Weather's are of round 3 of `weather_league`.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from unittest.mock import AsyncMock

from tests.support.posts import post_rows
from tests.support.season_league import PRO
from tests.support.weather_posts import (
    CANCELLATION_NOTE,
    FORECAST,
    MYSTERY_NOTICE,
    TITLES,
    WITHDRAWN_NOTICE,
    amend,
    call_off,
    change,
    come_to,
    division_queue,
    fall_due,
    set_channel,
    weather_league,
)


@dataclass(frozen=True)
class PostSample:
    """One post of a kind: `league(tmp_path)` is the league it is of, whose `env.pro` is the channel it
    goes to, and `falls_due(env)` has it fall due, the bot doing what it can. `words` are in its text
    and in no other post's. `named`, in lower case, is what every log line about it calls it: what the
    message shows, whatever of the round is due by then. `queue` is the queue it goes through, and
    `is_over(env)` has it due to come down. Its channel is set with `command`; `no_channel(env)` leaves it without one and
    `send_to(env, channel_id)` runs the command. `drawn_by(env, monkeypatch, draw)` has its picture be
    what *draw*, called with nothing, gives or raises: None for a kind that is text alone."""

    league: Callable[[Any], Awaitable[Any]]
    falls_due: Callable[[Any], Awaitable[None]]
    words: str
    named: str
    queue: str
    command: str
    is_over: Callable[[Any], Awaitable[None]]
    no_channel: Callable[[Any], Awaitable[None]]
    send_to: Callable[[Any, int], Awaitable[Any]]
    drawn_by: Callable[[Any, Any, Callable[[], Any]], None] | None = None


def shown(sample: PostSample, channel: Any) -> int:
    """How many copies of the sample's post stand in *channel*."""
    return len([message for message in channel.posted if sample.words in message.content])


def tried(sample: PostSample, channel: Any) -> int:
    """How often the sample's post was sent to *channel*, refused tries included."""
    return len([this for this in channel.tries if sample.words in this.content])


async def recorded(env: Any, kind: str) -> list[str]:
    """The state of each post of *kind* the bot has a record of, oldest first."""
    return [row["state"] for row in await post_rows(env) if row["kind"] == kind]


# ---------------------------------------------------------------------------
# Weather
# ---------------------------------------------------------------------------


async def _mystery_round(tmp_path: Any) -> Any:
    return await weather_league(tmp_path, mystery=True)


async def _forecast_up(tmp_path: Any) -> Any:
    """Phase 1's forecast is up, four days before the race."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1)
    await come_to(env, days=4)
    return env


async def _called_off(tmp_path: Any) -> Any:
    """The round was called off six days before it, with nothing up."""
    env = await weather_league(tmp_path)
    await come_to(env, days=6)
    await call_off(env)
    return env


async def _phase_1(env: Any) -> None:
    await fall_due(env, 1)


async def _moved_later(env: Any) -> None:
    await amend(env, days=8)


async def _no_forecast_channel(env: Any) -> None:
    await change(env, "UPDATE divisions SET forecast_channel_id = NULL WHERE id = ?", PRO)


async def _a_day_after(env: Any) -> None:
    await come_to(env, hours=-24)


def _weather(
    league: Any, falls_due: Any, words: str, called: str, drawn_by: Any = None,
) -> PostSample:
    return PostSample(
        league=league, falls_due=falls_due, words=words, named=f"{called} of round 3",
        queue=division_queue(PRO), command="/weather channel", is_over=_a_day_after,
        no_channel=_no_forecast_channel, send_to=set_channel, drawn_by=drawn_by)


def _forecast_drawn_by(env: Any, monkeypatch: Any, draw: Callable[[], Any]) -> None:
    monkeypatch.setattr(env.bot.image_drawing, "attach_forecast", AsyncMock(
        side_effect=lambda *_args, **_kwargs: (draw(), ())))


SAMPLES: dict[str, PostSample] = {
    FORECAST: _weather(weather_league, _phase_1, TITLES[1], "phase 1 forecast",
                       _forecast_drawn_by),
    MYSTERY_NOTICE: _weather(_mystery_round, _phase_1, TITLES["mystery"],
                             "mystery round notice", _forecast_drawn_by),
    WITHDRAWN_NOTICE: _weather(_forecast_up, _moved_later, TITLES["withdrawn"],
                               "invalidation notice"),
    CANCELLATION_NOTE: _weather(_called_off, _phase_1, TITLES["note"], "cancellation note"),
}
