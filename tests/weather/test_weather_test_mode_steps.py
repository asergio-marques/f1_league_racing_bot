"""Weather's steps for `/test-mode advance`: what of each round it still has to post or take down,
and what advance passes over, read from its own state alone and handed to core through the
`pending_steps_read` hook."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations

#: Noon on 12 October 2026: the moment each step is judged at.
NOW = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)

#: A week ahead, and an hour ago: a round still to race, and one raced.
AHEAD = "2026-10-19T12:00:00+00:00"
RACED = "2026-10-12T11:00:00+00:00"

CALLED_OFF_STEPS = "#757: weather offers a called-off round's Phases 2 and 3"
NO_NOTE_COLUMN = "#757: rounds has no cancellation_note_given column"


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
    called_off: bool = False,
    note_given: bool = False,
) -> None:
    """Round 1 (Bahrain, Division A) of the active season, with weather on or off: the phases in
    *done* marked done, a mystery round's notice marked given where *notice*, a forecast of each phase in *standing* still posted, and a forecast of each
    phase in *forecasts_in_hand*, or its clean-up, asked of the change queue and not yet run. The
    round is called off on its own where *called_off* is set, and its cancellation note marked
    given where *note_given* is."""
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs "
            "(server_id, interaction_role_id, interaction_channel_id, log_channel_id, "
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
            " phase1_done, phase2_done, phase3_done) VALUES (1, 1, 1, ?, 'Bahrain', ?, ?, ?, ?)",
            (format, scheduled_at, *(int(n in done) for n in (1, 2, 3))),
        )
        if notice:
            await db.execute("UPDATE rounds SET mystery_notice_given = 1 WHERE id = 1")
        if called_off:
            await db.execute("UPDATE rounds SET status = 'CANCELLED', not_held = 0 WHERE id = 1")
        if note_given:
            await db.execute("UPDATE rounds SET cancellation_note_given = 1 WHERE id = 1")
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


def _round(*, format: str, scheduled_at: str, status: str = "NOT_RUN"):
    """Round 1 as core reads it and hands it to each module, in *status*."""
    from leaguebot.core.models.round import read_scheduled_at
    from leaguebot.core.services.test_mode.test_mode_service import ActiveRound

    return ActiveRound(
        round_id=1, round_number=1, division_id=1, division_name="Division A", format=format,
        track_name="Bahrain", scheduled_at=read_scheduled_at(scheduled_at), status=status,
    )


@pytest.mark.parametrize("state, pending, passed_over", [
    pytest.param({}, [(1, "weather_p1"), (2, "weather_p2"), (3, "weather_p3")], [],
                 id="a round still to race with nothing posted"),
    pytest.param({"done": (1,), "standing": (1,)}, [(2, "weather_p2"), (3, "weather_p3"),
                 (8, "cleanup")], [], id="phase 1 posted"),
    pytest.param({"format": "MYSTERY"}, [(0, "weather_p1")], [],
                 id="a mystery round's notice still to post"),
    pytest.param({"format": "MYSTERY", "notice": True, "standing": (0,)}, [(8, "cleanup")], [],
                 id="a mystery round's notice posted and still up"),
    pytest.param({"format": "MYSTERY", "notice": True}, [], [],
                 id="a mystery round's notice posted and taken down"),
    pytest.param({"forecasts_in_hand": (1,)}, [(2, "weather_p2"), (3, "weather_p3")], [],
                 id="phase 1 in hand on the change queue"),
    pytest.param({"scheduled_at": RACED}, [],
                 [(1, "weather_p1"), (2, "weather_p2"), (3, "weather_p3")],
                 id="a raced round with nothing posted"),
    pytest.param({"scheduled_at": RACED, "format": "MYSTERY"}, [], [(0, "weather_p1")],
                 id="a raced mystery round with no notice"),
    pytest.param({"scheduled_at": RACED, "forecasts_in_hand": (1,)}, [],
                 [(2, "weather_p2"), (3, "weather_p3")],
                 id="a raced round with phase 1 in hand on the change queue"),
    pytest.param({"scheduled_at": RACED, "done": (1,), "standing": (1,)}, [(8, "cleanup")],
                 [(2, "weather_p2"), (3, "weather_p3")],
                 id="a raced round with phase 1 still posted"),
    pytest.param({"done": (1, 2, 3), "standing": (3,)}, [(8, "cleanup")], [],
                 id="every phase posted, phase 3 still up"),
    pytest.param({"done": (1, 2, 3), "standing": (3,), "clean_up_in_hand": True}, [], [],
                 id="the clean-up in hand on the change queue"),
    pytest.param({"done": (1, 2, 3)}, [], [], id="every phase posted and taken down"),
    pytest.param({"weather_on": False}, [], [], id="weather off"),
    pytest.param({"weather_on": False, "scheduled_at": RACED, "done": (1,), "standing": (1,)},
                 [], [], id="weather off, with a raced round's forecast still up"),
    pytest.param({"called_off": True}, [(1, "weather_p1")], [],
                 marks=pytest.mark.xfail(strict=True, reason=CALLED_OFF_STEPS),
                 id="a called-off round with nothing posted"),
    pytest.param({"called_off": True, "format": "MYSTERY"}, [(0, "weather_p1")], [],
                 id="a called-off mystery round with nothing posted"),
    pytest.param({"called_off": True, "note_given": True}, [], [],
                 marks=pytest.mark.xfail(strict=True, reason=NO_NOTE_COLUMN),
                 id="a called-off round with its note given"),
])
async def test_weather_hands_back_its_own_pending_steps_and_those_passed_over(
    tmp_path, state, pending, passed_over,
) -> None:
    """It is noon on 12 October 2026, and round 1 (Bahrain) races in a week, or raced an hour ago.
    Weather hands back each of Phases 1 to 3 not yet posted (a mystery round's notice in their
    place, under `weather_p1`), and the forecast clean-up while a forecast of Phases 1 to 3, or
    a mystery round's notice, is still up; never a step already asked of the change queue, nor a
    notice given and taken down. Of a raced round, the phases not
    posted are passed over instead, as the change queue would drop them as not due, though its
    clean-up is still pending. Of a round called off on its own, it hands back Phase 1, or a
    mystery round's notice, alone, while nothing is drawn and its cancellation note is not given
    (#757). While weather is off, it hands back nothing."""
    from leaguebot.weather.services.test_mode_steps import pending_steps

    db_path = str(tmp_path / "weather_steps.db")
    await _seed(db_path, **state)
    handed = _round(
        format=state.get("format", "NORMAL"), scheduled_at=state.get("scheduled_at", AHEAD),
        status="CANCELLED" if state.get("called_off") else "NOT_RUN",
    )

    steps = await pending_steps(db_path, [handed], now=NOW)

    assert sorted((s.round_id, s.phase_number, s.kind) for s in steps.pending) == [
        (1, phase, kind) for phase, kind in pending
    ]
    assert sorted((s.round_id, s.phase_number, s.kind) for s in steps.passed_over) == [
        (1, phase, kind) for phase, kind in passed_over
    ]


#: The jobs the scheduler holds of round 1, as (round, the event each is armed under).
P2_QUEUED = {(1, "weather_p2")}


@pytest.mark.parametrize("state, queued, marks", [
    pytest.param({}, None, [("P1", "⏳"), ("P2", "⏳"), ("P3", "⏳"), ("Cleanup", "⏳")],
                 id="a round still to race, with no scheduler"),
    pytest.param({"done": (1,), "standing": (1,)}, set(),
                 [("P1", "✅"), ("P2", "⚠️"), ("P3", "⚠️"), ("Cleanup", "⚠️")],
                 id="phase 1 posted, with no job queued"),
    pytest.param({"done": (1,), "standing": (1,)}, P2_QUEUED,
                 [("P1", "✅"), ("P2", "⏳"), ("P3", "⚠️"), ("Cleanup", "⚠️")],
                 id="phase 1 posted, with phase 2's job queued"),
    pytest.param({"format": "MYSTERY"}, None, [("Notice", "⏳"), ("Cleanup", "⏳")],
                 id="a mystery round's notice still to post"),
    pytest.param({"format": "MYSTERY", "notice": True, "standing": (0,)}, set(),
                 [("Notice", "✅"), ("Cleanup", "⚠️")], id="a mystery round's notice posted"),
    pytest.param({"scheduled_at": RACED}, set(),
                 [("P1", "⏭️"), ("P2", "⏭️"), ("P3", "⏭️"), ("Cleanup", "✅")],
                 id="a raced round with nothing posted"),
    pytest.param({"scheduled_at": RACED, "done": (1, 2), "standing": (2,)}, set(),
                 [("P1", "✅"), ("P2", "✅"), ("P3", "⏭️"), ("Cleanup", "⚠️")],
                 id="a raced round with phase 2 still posted"),
    pytest.param({"scheduled_at": RACED, "format": "MYSTERY"}, None,
                 [("Notice", "⏭️"), ("Cleanup", "✅")],
                 id="a raced mystery round with no notice, with no scheduler"),
    pytest.param({"scheduled_at": RACED, "format": "MYSTERY", "notice": True}, set(),
                 [("Notice", "✅"), ("Cleanup", "✅")],
                 id="a raced mystery round with its notice taken down"),
    pytest.param({"done": (1, 2, 3), "standing": (3,)}, None,
                 [("P1", "✅"), ("P2", "✅"), ("P3", "✅"), ("Cleanup", "⏳")],
                 id="every phase posted, phase 3 still up"),
    pytest.param({"done": (1, 2, 3)}, set(),
                 [("P1", "✅"), ("P2", "✅"), ("P3", "✅"), ("Cleanup", "✅")],
                 id="every phase posted and taken down"),
    pytest.param({"weather_on": False}, set(), None, id="weather off"),
])
async def test_weather_hands_the_review_its_own_marks(tmp_path, state, queued, marks) -> None:
    """It is noon on 12 October 2026, and round 1 (Bahrain) races in a week, or raced an hour ago.
    Weather marks each of Phases 1 to 3 and the forecast clean-up of the round, or a mystery
    round's notice and its clean-up: ✅ once done, the clean-up once nothing of Phases 1 to 3
    stands and Phase 3 has run or the race has, or of a mystery round once its notice no longer
    stands and was given or the race has run; a phase not done on a raced round ⏭️, passed over; any other
    step not done ⏳ where its job is queued or there is no scheduler to ask, and ⚠️ where the
    scheduler holds no job for it. While weather is off, it hands back nothing."""
    from leaguebot.weather.services.test_mode_steps import review_marks

    db_path = str(tmp_path / "weather_marks.db")
    await _seed(db_path, **state)
    handed = _round(
        format=state.get("format", "NORMAL"), scheduled_at=state.get("scheduled_at", AHEAD)
    )

    handed_back = await review_marks(db_path, [handed], now=NOW, queued=queued)

    assert handed_back == ({} if marks is None else {1: marks})
