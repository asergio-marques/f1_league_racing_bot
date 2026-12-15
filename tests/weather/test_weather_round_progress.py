"""Weather's part of `/season status` (#717): where each round stands in its forecasts, read from
weather's own state alone and handed to core through the `round_progress_read` hook.

Weather hands back, for each round, its heading and its steps: Phases 1 to 3, or a mystery round's
notice, and the forecast clean-up, each done, pending, passed over or in hand on the change queue,
keyed by the kind of job it is armed under. It has no word of its own for the round."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.season_status import FORECASTS

#: Noon on 12 October 2026: the moment the status is judged at.
NOW = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)

#: A week ahead, and an hour ago: a round still to race, and one raced.
AHEAD = "2026-10-19T12:00:00+00:00"
RACED = "2026-10-12T11:00:00+00:00"

_NOT_BUILT = "#717: weather's round_progress, its part of the season status, does not exist yet"


async def _seed(
    db_path: str,
    *,
    weather_on: bool = True,
    format: str = "NORMAL",
    scheduled_at: str = AHEAD,
    done: tuple[int, ...] = (),
    notice: bool = False,
    standing: tuple[int, ...] = (),
    forecasts_in_hand: tuple[int, ...] = (),
    clean_up_in_hand: bool = False,
) -> None:
    """Round 1 (Bahrain, Division A) of the active season, with weather on or off: the phases in
    *done* marked done, a mystery round's notice marked given where *notice*, a forecast of each
    phase in *standing* still posted (0 for a mystery round's notice), and a forecast of each phase
    in *forecasts_in_hand*, or its clean-up, asked of the change queue and not yet run."""
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs "
            "(server_id, manager_role_id, interaction_channel_id, log_channel_id, "
            " weather_module_enabled) VALUES (1, 100, 200, 300, ?)",
            (int(weather_on),),
        )
        await db.execute(
            "INSERT INTO seasons (id, start_date, status) VALUES (1, '2026-01-01', 'ACTIVE')"
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, mention_role_id, forecast_channel_id) "
            "VALUES (1, 1, 'Division A', 11, 21)"
        )
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, scheduled_at, "
            " phase1_done, phase2_done, phase3_done, mystery_notice_given) "
            "VALUES (1, 1, 1, ?, 'Bahrain', ?, ?, ?, ?, ?)",
            (format, scheduled_at, *(int(n in done) for n in (1, 2, 3)), int(notice)),
        )
        for phase in standing:
            await db.execute(
                "INSERT INTO forecast_messages "
                "(round_id, division_id, phase_number, message_id, posted_at) "
                "VALUES (1, 1, ?, ?, '2026-10-01T00:00:00+00:00')",
                (phase, 800 + phase),
            )
        queued = [
            ("weather.forecast", f"weather.forecast:1:{phase}",
             {"round_id": 1, "phase": phase, "division_name": "Division A", "round_number": 1})
            for phase in forecasts_in_hand
        ]
        if clean_up_in_hand:
            queued.append(
                ("weather.forecast.clean_up", "weather.forecast.clean_up:1", {"round_id": 1})
            )
        for kind, key, payload in queued:
            await db.execute(
                "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, what) "
                "VALUES (?, ?, ?, 'BOT', 'QUEUED', 'a weather step')",
                (kind, key, json.dumps(payload)),
            )
        await db.commit()


def _round(*, format: str, scheduled_at: str):
    """Round 1 as core reads it and hands it to each module."""
    from leaguebot.core.models.round import read_scheduled_at
    from leaguebot.core.services.rounds.active_rounds import ActiveRound

    return ActiveRound(
        round_id=1, round_number=1, division_id=1, division_name="Division A", format=format,
        track_name="Bahrain", scheduled_at=read_scheduled_at(scheduled_at), status="NOT_RUN",
    )


def _phases(p1: str, p2: str, p3: str, clean_up: str) -> list[tuple[str, str, str]]:
    """A round's steps as (label, kind, the name of its state): Phases 1 to 3, then the
    clean-up."""
    return [
        ("Phase 1", "weather_p1", p1), ("Phase 2", "weather_p2", p2),
        ("Phase 3", "weather_p3", p3), ("Clean-up", "cleanup", clean_up),
    ]


def _mystery(notice: str, clean_up: str) -> list[tuple[str, str, str]]:
    """A mystery round's steps: its notice, armed as `weather_p1`, then the clean-up."""
    return [("Mystery notice", "weather_p1", notice), ("Clean-up", "cleanup", clean_up)]


@pytest.mark.xfail(strict=True, reason=_NOT_BUILT)
@pytest.mark.parametrize("state, steps", [
    pytest.param({}, _phases("PENDING", "PENDING", "PENDING", "PENDING"),
                 id="a round still to race with nothing posted"),
    pytest.param({"done": (1,), "standing": (1,)},
                 _phases("DONE", "PENDING", "PENDING", "PENDING"), id="phase 1 posted"),
    pytest.param({"forecasts_in_hand": (1,)},
                 _phases("IN_HAND", "PENDING", "PENDING", "PENDING"),
                 id="phase 1 in hand on the change queue"),
    pytest.param({"format": "MYSTERY"}, _mystery("PENDING", "PENDING"),
                 id="a mystery round's notice still to post"),
    pytest.param({"format": "MYSTERY", "notice": True, "standing": (0,)},
                 _mystery("DONE", "PENDING"), id="a mystery round's notice posted"),
    pytest.param({"scheduled_at": RACED},
                 _phases("PASSED_OVER", "PASSED_OVER", "PASSED_OVER", "DONE"),
                 id="a raced round with nothing posted"),
    pytest.param({"scheduled_at": RACED, "done": (1, 2), "standing": (2,)},
                 _phases("DONE", "DONE", "PASSED_OVER", "PENDING"),
                 id="a raced round with phase 2 still posted"),
    pytest.param({"scheduled_at": RACED, "format": "MYSTERY"},
                 _mystery("PASSED_OVER", "DONE"), id="a raced mystery round with no notice"),
    pytest.param({"scheduled_at": RACED, "format": "MYSTERY", "notice": True},
                 _mystery("DONE", "DONE"), id="a raced mystery round with its notice taken down"),
    pytest.param({"done": (1, 2, 3), "standing": (3,)},
                 _phases("DONE", "DONE", "DONE", "PENDING"),
                 id="every phase posted, phase 3 still up"),
    pytest.param({"done": (1, 2, 3), "standing": (3,), "clean_up_in_hand": True},
                 _phases("DONE", "DONE", "DONE", "IN_HAND"),
                 id="the clean-up in hand on the change queue"),
    pytest.param({"done": (1, 2, 3)}, _phases("DONE", "DONE", "DONE", "DONE"),
                 id="every phase posted and taken down"),
    pytest.param({"weather_on": False}, None, id="weather off"),
])
async def test_weather_hands_the_status_its_own_progress(tmp_path, state, steps) -> None:
    """It is noon on 12 October 2026, and round 1 (Bahrain) races in a week, or raced an hour ago.
    Weather hands back its progress of the round headed Forecasts, with no word of its own: Phases
    1 to 3 (kinds `weather_p1` to `weather_p3`) and the clean-up (`cleanup`), or a mystery round's
    notice (armed as `weather_p1`) and its clean-up. A step is done once run, the clean-up once
    nothing of Phases 1 to 3 stands and Phase 3 has run or the race has, or of a mystery round once
    its notice no longer stands and was given or the race has run; a phase not done on a raced
    round is passed over; a step asked of the change queue and not yet run is in hand; any other is
    pending. While weather is off, it hands back nothing."""
    from leaguebot.weather.services.round_progress import round_progress

    db_path = str(tmp_path / "weather_progress.db")
    await _seed(db_path, **state)
    handed = _round(
        format=state.get("format", "NORMAL"), scheduled_at=state.get("scheduled_at", AHEAD)
    )

    handed_back = await round_progress(db_path, [handed], now=NOW, queued=set())

    if steps is None:
        assert handed_back == {}
        return
    assert list(handed_back) == [1]
    progress = handed_back[1]
    assert progress.heading == FORECASTS
    assert progress.state is None
    assert [(s.label, s.kind, s.state.name) for s in progress.steps] == steps
    assert progress.sessions == ()
