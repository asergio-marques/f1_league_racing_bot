"""Weather's steps for `/test-mode advance`: what of each round it still has to post or take down,
and what advance passes over, read from its own state alone and handed to core through the
`pending_steps_read` hook."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from tests.support.weather_posts import (
    CANCELLATION_NOTE,
    FORECAST,
    MYSTERY_NOTICE,
    WITHDRAWN_NOTICE,
    one_round,
    round_handed,
)

#: Noon on 12 October 2026: the moment each step is judged at.
NOW = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)

#: A round still to race, and one raced.
AHEAD = NOW + timedelta(days=7)
RACED = NOW - timedelta(hours=1)

NOTICE, CLEAN_UP = (0, "weather_p1"), (8, "cleanup")
PHASE_1, PHASE_2, PHASE_3 = (1, "weather_p1"), (2, "weather_p2"), (3, "weather_p3")


@pytest.mark.parametrize("race, state, pending, passed_over", [
    pytest.param(AHEAD, {}, [PHASE_1, PHASE_2, PHASE_3], [],
                 id="a round still to race with nothing posted"),
    pytest.param(AHEAD, {"channel": False}, [PHASE_1, PHASE_2, PHASE_3], [],
                 id="a round whose division has no forecast channel"),
    pytest.param(AHEAD, {"done": (1,), "posts": {FORECAST: "UP"}}, [PHASE_2, PHASE_3, CLEAN_UP], [],
                 id="phase 1 posted"),
    pytest.param(AHEAD, {"done": (1,), "posts": {FORECAST: "DISCARDED"}}, [PHASE_2, PHASE_3], [],
                 id="phase 1 drawn and its forecast discarded"),
    pytest.param(AHEAD, {"format": "MYSTERY"}, [NOTICE], [],
                 id="a mystery round's notice still to post"),
    pytest.param(AHEAD, {"format": "MYSTERY", "posts": {MYSTERY_NOTICE: "UP"}}, [CLEAN_UP], [],
                 id="a mystery round's notice posted and still up"),
    pytest.param(AHEAD, {"format": "MYSTERY", "posts": {MYSTERY_NOTICE: "CLOSED"},
                         "taken_down_early": True}, [], [],
                 id="a mystery round's notice posted and taken down"),
    pytest.param(AHEAD, {"format": "MYSTERY", "posts": {MYSTERY_NOTICE: "CLOSED"}}, [NOTICE], [],
                 id="a mystery round again after another format"),
    pytest.param(AHEAD, {"format": "MYSTERY", "posts": {MYSTERY_NOTICE: "DISCARDED"}}, [], [],
                 id="a mystery round's notice discarded"),
    pytest.param(AHEAD, {"format": "MYSTERY", "posts": {MYSTERY_NOTICE: "WAITING"}}, [], [],
                 id="a mystery round's notice given and stuck"),
    pytest.param(AHEAD, {"format": "MYSTERY", "channel": False}, [], [],
                 id="a mystery round whose division has no forecast channel"),
    pytest.param(AHEAD, {"reached": (1,)}, [PHASE_2, PHASE_3], [],
                 id="phase 1 called already and not drawn yet"),
    pytest.param(RACED, {}, [], [PHASE_1, PHASE_2, PHASE_3],
                 id="a raced round with nothing posted"),
    pytest.param(RACED, {"format": "MYSTERY"}, [], [NOTICE],
                 id="a raced mystery round with no notice"),
    pytest.param(RACED, {"done": (1,), "posts": {FORECAST: "UP"}}, [CLEAN_UP], [PHASE_2, PHASE_3],
                 id="a raced round with phase 1 still posted"),
    pytest.param(RACED, {"posts": {WITHDRAWN_NOTICE: "UP"}}, [CLEAN_UP],
                 [PHASE_1, PHASE_2, PHASE_3],
                 id="a raced round with only the notice that its forecasts no longer stand"),
    pytest.param(AHEAD, {"done": (1, 2, 3), "posts": {FORECAST: "UP"}}, [CLEAN_UP], [],
                 id="every phase posted, phase 3 still up"),
    pytest.param(AHEAD, {"done": (1, 2, 3), "posts": {FORECAST: "COMING_DOWN"}}, [], [],
                 id="every phase posted, phase 3 coming down already"),
    pytest.param(AHEAD, {"done": (1, 2, 3), "posts": {FORECAST: "CLOSED"}}, [], [],
                 id="every phase posted and taken down"),
    pytest.param(AHEAD, {"weather_on": False}, [], [], id="weather off"),
    pytest.param(AHEAD, {"called_off": True}, [PHASE_1], [],
                 id="a called-off round with nothing posted"),
    pytest.param(AHEAD, {"called_off": True, "format": "MYSTERY"}, [NOTICE], [],
                 id="a called-off mystery round with nothing posted"),
    pytest.param(AHEAD, {"called_off": True, "channel": False}, [], [],
                 id="a called-off round whose division has no forecast channel"),
    pytest.param(AHEAD, {"called_off": True, "posts": {CANCELLATION_NOTE: "UP"}}, [CLEAN_UP], [],
                 id="a called-off round with its note up"),
    pytest.param(AHEAD, {"called_off": True, "posts": {CANCELLATION_NOTE: "DISCARDED"}}, [], [],
                 id="a called-off round with its note discarded"),
    pytest.param(AHEAD, {"called_off": True, "posts": {CANCELLATION_NOTE: "WAITING"}}, [], [],
                 id="a called-off round with its note given and stuck"),
])
async def test_weather_hands_back_its_own_pending_steps_and_those_passed_over(
    tmp_path, race, state, pending, passed_over,
) -> None:
    """It is noon on 12 October 2026, and round 1 (Bahrain) races in a week, or raced an hour ago.
    Weather hands back each of Phases 1 to 3 not yet drawn (a mystery round's notice in their place),
    and the clean-up while a forecast, a mystery round's notice, the notice that its forecasts no
    longer stand or a cancelled round's note is up. It hands back no step called already, no notice
    or note given and still stuck, and no post coming down already. It hands back no notice or note
    that was discarded, or whose division has no forecast channel, as giving it would do nothing; a
    phase is drawn all the same. A mystery round's notice that came down as the round was given
    another format is handed back once the round is a mystery round again, as it is owed again; one
    the advance command took down before its time is not. Of a raced round,
    the phases not drawn are passed over instead, though its clean-up is still to come. Of a round
    cancelled on its own, it hands back its first step alone, in whose place its note goes, until the
    note is given (#757). While weather is off, it hands back nothing."""
    from leaguebot.weather.services.test_mode_steps import pending_steps

    db_path = str(tmp_path / "weather_steps.db")
    await one_round(db_path, race, **state)
    handed = round_handed(race, format=state.get("format", "NORMAL"),
                          called_off=state.get("called_off", False))

    steps = await pending_steps(db_path, [handed], now=NOW)

    assert sorted((s.round_id, s.phase_number, s.kind) for s in steps.pending) == [
        (1, *step) for step in pending
    ]
    assert sorted((s.round_id, s.phase_number, s.kind) for s in steps.passed_over) == [
        (1, *step) for step in passed_over
    ]


@pytest.mark.parametrize("became", ["DISCARDED", "DONE"])
async def test_advance_goes_on_past_a_draw_discarded_or_blocked(tmp_path, became) -> None:
    """Phase 1's moment was reached and its draw discarded, or was blocked, so that nothing of it is
    drawn. Weather offers Phases 2 and 3, never Phase 1 again."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.weather.services.test_mode_steps import pending_steps
    from tests.support.weather_posts import DRAW, phase_subject

    db_path = str(tmp_path / "weather_steps.db")
    await one_round(db_path, AHEAD)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO timed_steps (kind, subject, due_at, state) VALUES (?, ?, ?, ?)",
            (DRAW, phase_subject(1, 1), (AHEAD - timedelta(days=5)).isoformat(), became))
        await db.commit()

    steps = await pending_steps(db_path, [round_handed(AHEAD)], now=NOW)

    assert sorted(step.phase_number for step in steps.pending) == [2, 3]


async def test_advance_offers_the_note_of_a_called_off_round_whose_phase_1_was_drawn(tmp_path) -> None:
    """Phase 1 was drawn early and its forecast discarded, and the round is then called off, nothing of
    it up. Weather offers the step in whose place its note goes."""
    from leaguebot.weather.services.test_mode_steps import pending_steps

    db_path = str(tmp_path / "weather_steps.db")
    await one_round(db_path, AHEAD, done=(1,), posts={FORECAST: "DISCARDED"}, called_off=True)

    steps = await pending_steps(db_path, [round_handed(AHEAD, called_off=True)], now=NOW)

    assert [(step.phase_number, step.kind) for step in steps.pending] == [PHASE_1]


async def test_advance_does_not_offer_a_note_again_while_it_waits_to_go_up(tmp_path) -> None:
    """A round is called off with nothing of it posted, and the advance gives its note, which waits
    behind a stuck forecast of its division: its moment is marked as reached and it has no record
    yet. Weather offers nothing of the round."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.weather.services.test_mode_steps import pending_steps
    from tests.support.weather_posts import round_subject

    db_path = str(tmp_path / "weather_steps.db")
    await one_round(db_path, AHEAD, called_off=True)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO timed_steps (kind, subject, due_at, state) VALUES (?, ?, ?, 'DONE')",
            (CANCELLATION_NOTE, round_subject(1), (AHEAD - timedelta(days=5)).isoformat()))
        await db.commit()

    steps = await pending_steps(db_path, [round_handed(AHEAD, called_off=True)], now=NOW)

    assert steps.pending == []
    assert steps.passed_over == []
