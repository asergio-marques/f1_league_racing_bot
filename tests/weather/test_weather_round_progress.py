"""Weather's part of `/season status` (#717): where each round stands in its forecasts, read from
weather's own state alone and handed to core through the `round_progress_read` hook.

Weather hands back, for each round, its heading and its steps: Phases 1 to 3, or a mystery round's
notice, and the forecast clean-up, each done, still to come or passed over, keyed by the kind of lead
it has. It has no word of its own for the round. That a step still to come reads with the moment it
is due, and never as having no timer, is in `tests/core/test_season_progress.py`.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from tests.support.season_status import FORECASTS
from tests.support.weather_posts import FORECAST, MYSTERY_NOTICE, one_round, round_handed

#: Noon on 12 October 2026: the moment the status is judged at.
NOW = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)

#: A round still to race, and one raced.
AHEAD = NOW + timedelta(days=7)
RACED = NOW - timedelta(hours=1)


def _phases(p1: str, p2: str, p3: str, clean_up: str) -> list[tuple[str, str, str]]:
    """A round's steps as (label, kind, the name of its state): Phases 1 to 3, then the
    clean-up."""
    return [
        ("Phase 1", "weather_p1", p1), ("Phase 2", "weather_p2", p2),
        ("Phase 3", "weather_p3", p3), ("Clean-up", "cleanup", clean_up),
    ]


def _mystery(notice: str, clean_up: str) -> list[tuple[str, str, str]]:
    """A mystery round's steps: its notice, whose lead is `weather_p1`, then the clean-up."""
    return [("Mystery notice", "weather_p1", notice), ("Clean-up", "cleanup", clean_up)]


@pytest.mark.parametrize("race, state, steps", [
    pytest.param(AHEAD, {}, _phases("PENDING", "PENDING", "PENDING", "PENDING"),
                 id="a round still to race with nothing posted"),
    pytest.param(AHEAD, {"done": (1,), "posts": {FORECAST: "UP"}},
                 _phases("DONE", "PENDING", "PENDING", "PENDING"), id="phase 1 posted"),
    pytest.param(AHEAD, {"format": "MYSTERY"}, _mystery("PENDING", "PENDING"),
                 id="a mystery round's notice still to post"),
    pytest.param(AHEAD, {"format": "MYSTERY", "posts": {MYSTERY_NOTICE: "UP"}},
                 _mystery("DONE", "PENDING"), id="a mystery round's notice posted"),
    pytest.param(AHEAD, {"format": "MYSTERY", "posts": {MYSTERY_NOTICE: "CLOSED"}},
                 _mystery("PENDING", "PENDING"), id="a mystery round again after another format"),
    pytest.param(RACED, {}, _phases("PASSED_OVER", "PASSED_OVER", "PASSED_OVER", "DONE"),
                 id="a raced round with nothing posted"),
    pytest.param(RACED, {"done": (1, 2), "posts": {FORECAST: "UP"}},
                 _phases("DONE", "DONE", "PASSED_OVER", "PENDING"),
                 id="a raced round with phase 2 still posted"),
    pytest.param(RACED, {"format": "MYSTERY"}, _mystery("PASSED_OVER", "DONE"),
                 id="a raced mystery round with no notice"),
    pytest.param(RACED, {"format": "MYSTERY", "posts": {MYSTERY_NOTICE: "CLOSED"}},
                 _mystery("DONE", "DONE"), id="a raced mystery round with its notice taken down"),
    pytest.param(AHEAD, {"format": "MYSTERY", "posts": {MYSTERY_NOTICE: "CLOSED"},
                         "taken_down_early": True}, _mystery("DONE", "DONE"),
                 id="a mystery round's notice taken down early by the advance"),
    pytest.param(AHEAD, {"done": (1, 2, 3), "posts": {FORECAST: "UP"}},
                 _phases("DONE", "DONE", "DONE", "PENDING"),
                 id="every phase posted, phase 3 still up"),
    pytest.param(AHEAD, {"done": (1, 2, 3), "posts": {FORECAST: "CLOSED"}},
                 _phases("DONE", "DONE", "DONE", "DONE"), id="every phase posted and taken down"),
    pytest.param(AHEAD, {"weather_on": False}, None, id="weather off"),
])
async def test_weather_hands_the_status_its_own_progress(tmp_path, race, state, steps) -> None:
    """It is noon on 12 October 2026, and round 1 (Bahrain) races in a week, or raced an hour ago.
    Weather hands back its progress of the round headed Forecasts, with no word of its own: Phases
    1 to 3 (kinds `weather_p1` to `weather_p3`) and the clean-up (`cleanup`), or a mystery round's
    notice (`weather_p1`) and its clean-up. A phase is done once drawn and the notice once given, the
    clean-up once no forecast is up and Phase 3 is drawn or the race run, or of a mystery round once
    its notice is no longer up and was given or the race has run; a phase not done on a raced
    round is passed over; any other step is still to come. A notice that came down as its round was
    given another format is still to come once the round is a mystery round again, and the clean-up
    with it. While weather is off, it hands back nothing."""
    from leaguebot.weather.services.round_progress import round_progress

    db_path = str(tmp_path / "weather_progress.db")
    await one_round(db_path, race, **state)
    handed = round_handed(race, format=state.get("format", "NORMAL"))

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
