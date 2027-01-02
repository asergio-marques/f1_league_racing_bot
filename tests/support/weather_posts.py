"""Weather's kinds of post and its timed step, as the shared part records them, and a league whose one
round's weather falls due as the test moves the clock (#1206).

Each is named as `posts` and `timed_steps` record it. A forecast, a mystery notice, the notice that
the forecasts no longer stand and a cancelled round's note are each of a round, one of a kind for a
round at a time, and their subject is `round_subject`. The draw is of one phase of a round, and its
subject is `phase_subject`. All go through the queue of the round's division, `division_queue`. A
subject names the rounds by their ids, never by their numbers, which an amendment may change.

Weather's wiring adds the kinds to the queue's register where it registers its kinds of change
(`leaguebot.weather.wiring.register_change_types`), so that a queue made afresh has them.

`weather_league` is `ongoing_league`'s with weather on and the other modules off: Pro's round 3
(`ROUND`) at Silverstone Circuit, with a qualifying and a race, is the one round whose weather falls
due, every other round still to come being more than a year away. `env.pro` and `env.am` are the
divisions' forecast channels, as `bulletin_channel` makes them, so that the helpers of
`tests/support/posts.py` read the league as they read the bulletins'. Pictures are off unless
`pictures_due` turns them on.

`one_round` is a league of one round and no bot, its weather as the records give it, for the tests of
what weather reads from them, and `round_handed` that round as core hands it to weather.

`come_to` moves the clock to a time before the race and runs what can run, and `fall_due` to the
moment of each phase in turn. `amend`, `call_off`, `rearmed`, `race_too`, `set_channel`,
`switch_off` and `change` change the league. `drawn`, `calculations`, `said` and `showing` are what came of it.
"""
from __future__ import annotations

import io
import json
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import discord

from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.change_queue import queued_log_lines, register, run_queue
from tests.support.posts import bulletin_channel, save_rows, write_kind
from tests.support.season_league import (
    AM,
    DIVISIONS,
    PRO,
    PRO_ROLE,
    SEASON_ID,
    amend_round,
    cancel_round,
    ongoing_league,
    round_id,
    run_division_channel_command,
)
from tests.support.settings_league import interaction

FORECAST = "weather.forecast"
MYSTERY_NOTICE = "weather.mystery_notice"
WITHDRAWN_NOTICE = "weather.withdrawn_notice"
CANCELLATION_NOTE = "weather.cancellation_note"
DRAW = "weather.draw"

ROUND = round_id(PRO, 3)
#: Am's round 3, a year and more away until a test brings it nearer.
AM_ROUND = round_id(AM, 3)
TRACK = "Silverstone Circuit"
MENTION = f"<@&{PRO_ROLE}>"
#: What the text of each forecast, of a mystery round's notice and of the notice that the forecasts
#: no longer stand is known by.
TITLES = {1: "Initial chance of rain", 2: "Initial session forecast", 3: "Final session forecast",
          "mystery": "Conditions are unknown to all", "withdrawn": "Weather Forecast Invalidated",
          "note": "Round 3 Cancelled: Pro"}
#: What makes every round not cancelled final and every division finished, so that the season can be
#: completed: each statement with its values.
ALL_RACED = (
    ("UPDATE rounds SET status = 'FINAL' WHERE status <> 'CANCELLED'", ()),
    ("UPDATE divisions SET status = 'FINISHED' WHERE season_id = ?", (SEASON_ID,)),
    ("UPDATE seasons SET stage = 'PENDING_COMPLETION' WHERE id = ?", (SEASON_ID,)),
)


def round_subject(round_id: int) -> str:
    """What weather's posts of the round *round_id* are about."""
    return f"round:{round_id}"


def phase_subject(round_id: int, phase: int) -> str:
    """What the draw of *phase* of the round *round_id* is about."""
    return f"round:{round_id}:phase:{phase}"


def division_queue(division_id: int) -> str:
    """The queue the posts and draws of the division *division_id* go through."""
    return f"division:{division_id}"


# ---------------------------------------------------------------------------
# The league
# ---------------------------------------------------------------------------


async def weather_league(tmp_path: Any, *, days: float = 10, mystery: bool = False,
                         horizons: tuple[int, int, int] = (5, 2, 2), **more: Any) -> Any:
    """The league of the module docstring, its round *days* away and a mystery round where *mystery*
    is set. *horizons* are how many days before a round Phases 1 and 2 are given, and how many hours
    before it Phase 3; *more* is `ongoing_league`'s. `env.race` is the round's moment."""
    league = await ongoing_league(
        tmp_path, weather=True, results=False, horizons=horizons, **more)
    env = SimpleNamespace(
        league=league, db_path=league.db_path, bot=league.bot, clock=league.clock, events=[],
        cog=None, hearing=[], race=league.clock.now + timedelta(days=days),
        before={1: timedelta(days=horizons[0]), 2: timedelta(days=horizons[1]),
                3: timedelta(hours=horizons[2])})
    await league.write("UPDATE rounds SET track_name = ?", TRACK)
    for number in range(1, 5):
        await league.write(
            "UPDATE rounds SET scheduled_at = ? WHERE round_number = ? AND status = 'NOT_RUN'",
            (env.clock.now + timedelta(days=400 + number)).astimezone(timezone.utc).isoformat(),
            number)
    await league.write("UPDATE rounds SET scheduled_at = ?, format = ?, track_name = ? "
                       "WHERE id = ?", env.race.astimezone(timezone.utc).isoformat(),
                       "MYSTERY" if mystery else "NORMAL", None if mystery else TRACK, ROUND)
    for each in (ROUND, AM_ROUND):
        for session in ("SHORT_QUALIFYING", "LONG_RACE"):
            await league.write(
                "INSERT INTO sessions (round_id, session_type) VALUES (?, ?)", each, session)
    env.pro = league_channel(env, DIVISIONS[PRO][3].forecast)
    env.am = league_channel(env, DIVISIONS[AM][3].forecast)
    register(env.bot, write_kind(env))
    return env


def league_channel(env: Any, channel_id: int) -> Any:
    """A channel of the league's server, as `bulletin_channel` makes one, under the id *channel_id*."""
    channel = bulletin_channel(env, channel_id)
    channel.name, channel.guild = f"channel-{channel_id}", env.league.guild
    env.league.channels[channel_id] = channel
    return channel


async def one_round(
    db_path: str, race: datetime, *, weather_on: bool = True, format: str = "NORMAL",
    done: tuple[int, ...] = (), reached: tuple[int, ...] = (), posts: dict[str, str] | None = None,
    called_off: bool = False, channel: bool = True, taken_down_early: bool = False,
) -> None:
    """A league with one round, round 1 (Bahrain) of Division A in the season being raced, its race at
    *race*, with weather on or off. The phases in *done* are drawn and those in *reached* due and not
    drawn yet; *posts* is the round's posts, each kind's with its state, and one that waits
    has no message. The round is cancelled on its own where *called_off*, and the division's forecast
    channel is set where *channel*. Where *taken_down_early*, the advance command gave the taking down
    of the round's posts, which is otherwise due a day after the race."""
    before = {1: timedelta(days=5), 2: timedelta(days=2), 3: timedelta(hours=2)}
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, interaction_channel_id, "
            "log_channel_id, weather_module_enabled) VALUES (1, 100, 200, 300, ?)", (int(weather_on),))
        await db.execute(
            "INSERT INTO seasons (id, start_date, status) VALUES (1, '2026-01-01', 'ACTIVE')")
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, mention_role_id, forecast_channel_id) "
            "VALUES (1, 1, 'Division A', 11, ?)", (21 if channel else None,))
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, scheduled_at, "
            "phase1_done, phase2_done, phase3_done, status, not_held) "
            "VALUES (1, 1, 1, ?, 'Bahrain', ?, ?, ?, ?, ?, 0)",
            (format, race.isoformat(), *(int(phase in done) for phase in (1, 2, 3)),
             "CANCELLED" if called_off else "NOT_RUN"))
        for phase in (*done, *reached):
            await db.execute(
                "INSERT INTO timed_steps (kind, subject, due_at, state) VALUES (?, ?, ?, ?)",
                (DRAW, phase_subject(1, phase), (race - before[phase]).isoformat(),
                 "DONE" if phase in done else "REACHED"))
        if taken_down_early:
            await db.execute(
                "INSERT INTO timed_steps (kind, subject, due_at, state) VALUES (?, ?, ?, 'DONE')",
                ("weather.taken_down_early", round_subject(1),
                 (race + timedelta(days=1)).isoformat()))
        for message_id, (kind, state) in enumerate((posts or {}).items(), start=801):
            await db.execute(
                "INSERT INTO posts (kind, subject, queue, channel_id, message_ids, facts, state) "
                "VALUES (?, ?, ?, 21, ?, '{}', ?)",
                (kind, round_subject(1), division_queue(1),
                 "[]" if state == "WAITING" else f"[{message_id}]", state))
        await db.commit()


def round_handed(race: datetime, *, format: str = "NORMAL", called_off: bool = False) -> Any:
    """The round of `one_round`, as core reads it and hands it to each module."""
    from leaguebot.core.services.rounds.active_rounds import ActiveRound

    return ActiveRound(
        round_id=1, round_number=1, division_id=1, division_name="Division A", format=format,
        track_name="Bahrain", scheduled_at=race, status="CANCELLED" if called_off else "NOT_RUN")


async def come_to(env: Any, **before: float) -> None:
    """The time is *before* the race (`days=5`, `hours=2`; negative for after it), and the bot does
    what it can."""
    env.clock.now = env.race - timedelta(**before)
    await run_queue(env.bot)


async def fall_due(env: Any, *phases: int) -> None:
    """The moment of each of *phases* comes, in turn, and the bot does what it can at each."""
    for phase in phases:
        env.clock.now = env.race - env.before[phase]
        await run_queue(env.bot)


async def amend(env: Any, *, track: str = "", format: str = "", **away: float) -> None:
    """A league admin amends the round with `/round amend`, to *track* and *format* where given, and
    to be *away* from now (`days=4`) where that is given; the bot does what it can."""
    when = ""
    if away:
        env.race = env.clock.now + timedelta(**away)
        when = env.race.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    press = await amend_round(env.league, "Pro", 3, track=track, scheduled_at=when, format=format)
    assert press is not None, "the amendment was refused before its confirmation"
    assert not env.league.errors, env.league.errors
    await run_queue(env.bot)


async def call_off(env: Any, division: str = "Pro", number: int = 3) -> None:
    """A league admin calls round *number* of *division* off with `/round cancel`; the bot does what it
    can."""
    await cancel_round(env.league, division, number)
    assert not env.league.errors, env.league.errors
    await run_queue(env.bot)
    [round_] = await env.league.rows(
        "SELECT status FROM rounds WHERE id = ?", round_id(PRO if division == "Pro" else AM, number))
    assert round_["status"] == "CANCELLED", "the round was not called off"


async def rearmed(env: Any) -> None:
    """What was discarded of the round may come back, as a re-arming has it; the bot does what it
    can."""
    await save_rows(env, brings_back=[
        round_subject(ROUND), *(phase_subject(ROUND, phase) for phase in (1, 2, 3))])
    await run_queue(env.bot)


async def change(env: Any, sql: str, *values: Any) -> None:
    """One save writes *sql*, as a command of the league's would; the bot does what it can."""
    await save_rows(env, (sql, values))
    await run_queue(env.bot)


async def race_too(env: Any, round_: int) -> None:
    """Another round, *round_*, is raced when the league's is: one save gives it that date, and the bot
    does what it can."""
    await change(env, "UPDATE rounds SET scheduled_at = ? WHERE id = ?",
                 env.race.astimezone(timezone.utc).isoformat(), round_)


async def set_channel(env: Any, channel_id: int) -> Any:
    """The league manager runs `/weather channel` for Pro with the channel *channel_id*; the bot does
    what it can. Gives their interaction."""
    from leaguebot.weather.cogs.weather_cog import WeatherCog

    asking = await run_division_channel_command(
        env.league, WeatherCog, WeatherCog.channel, "weather channel", channel_id)
    await run_queue(env.bot)
    return asking


async def switch_off(env: Any) -> Any:
    """The league manager runs `/module disable weather`; the bot does what it can. Gives their
    interaction, as `settings_league.said` reads it."""
    from leaguebot.core.cogs.module_cog import ModuleCog

    env.bot.round_jobs.cancel_live_rounds = AsyncMock(return_value={})
    asking = interaction(env.bot, "module disable")
    await ModuleCog(env.bot)._disable_weather(asking)
    await run_queue(env.bot)
    return asking


def breaking_draws(monkeypatch: Any) -> dict[int, BaseException]:
    """The faults that recording a draw ends in, by phase: each is raised once the draw has been
    written, by every draw of its phase while it is there."""
    from leaguebot.weather.stores import weather_draw_store

    fails: dict[int, BaseException] = {}
    record = weather_draw_store.record_draw

    async def _record(db: Any, round_: int, phase: int, *args: Any, **kwargs: Any) -> None:
        await record(db, round_, phase, *args, **kwargs)
        if phase in fails:
            raise fails[phase]

    monkeypatch.setattr(weather_draw_store, "record_draw", _record)
    return fails


def pictures_due(env: Any, monkeypatch: Any, *, line: str | None = None) -> list[dict[str, Any]]:
    """Every forecast and mystery notice has a picture from now on, its file named for its round and
    phase; or, with *line*, none that can be drawn, *line* saying why. Gives what each drawing was
    handed: its `round`, its `phase` (0 for a mystery notice) and its `values`."""
    handed: list[dict[str, Any]] = []

    async def _attach(round_: int, phase: int, *, values: Any) -> Any:
        handed.append({"round": round_, "phase": phase, "values": values})
        if line is not None:
            return None, (line,)
        return discord.File(io.BytesIO(b"png"), filename=f"{round_}-{phase}.png"), ()

    monkeypatch.setattr(env.bot.image_drawing, "attach_forecast", _attach)
    return handed


# ---------------------------------------------------------------------------
# What came of it
# ---------------------------------------------------------------------------


async def payload_of(env: Any, phase: int, round_: int = ROUND) -> dict[str, Any]:
    """What the draw of *phase* that stands for the round drew."""
    [row] = await env.league.rows(
        "SELECT payload FROM phase_results WHERE round_id = ? AND phase_number = ? AND status = "
        "'ACTIVE'", round_, phase)
    return dict(json.loads(row["payload"]))


async def drawn(env: Any, round_: int = ROUND) -> list[int]:
    """The phases of the round whose draw stands, which are those recorded as done."""
    standing = [row["phase_number"] for row in await env.league.rows(
        "SELECT phase_number FROM phase_results WHERE round_id = ? AND status = 'ACTIVE' "
        "ORDER BY phase_number", round_)]
    [marked] = await env.league.rows(
        "SELECT phase1_done, phase2_done, phase3_done FROM rounds WHERE id = ?", round_)
    assert standing == [phase for phase in (1, 2, 3) if marked[f"phase{phase}_done"]]
    return standing


async def said(env: Any) -> list[str]:
    """Every line written to the log channel, those it has not taken yet included."""
    return [*env.bot.log_channel.sent, *await queued_log_lines(env.db_path)]


async def calculations(env: Any, called: str = "Round 3 in **Pro**") -> list[int]:
    """The phase of each calculation logged for the round *called* so, in order."""
    found = (re.search(r"\*\*Phase (\d) Calculation Log\*\* \| (.+?) \| ", line)
             for line in await said(env))
    return [int(each[1]) for each in found if each is not None and each[2] == called]


def showing(channel: Any) -> list[Any]:
    """What stands in *channel*, oldest first: each message by the key of `TITLES` whose words it
    has, or, where it has none of them, by its picture's name or what it says."""
    return [next((key for key, title in TITLES.items() if title in message.content),
                 message.file or message.content) for message in channel.posted]
