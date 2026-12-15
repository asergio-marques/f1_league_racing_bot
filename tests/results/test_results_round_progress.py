"""Results' part of `/season status` (#717): where each round stands in its results, read from
results' own state alone and handed to core through the `round_progress_read` hook.

Results hands back, for each round, its heading, the round's stage in words, its result
submission while the submission is still to open, and from the opening on each of the round's
sessions by name: in where its results stand, not held where entered as not held, pending where
not yet entered. While results is off it hands back each round's start alone, the round's one way
off Not run, whose timer is armed whatever the modules (decided 2026-12-15)."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.season_status import (
    FINAL,
    IN_APPEALS,
    IN_REPORTS,
    NOT_HELD,
    NOT_OPEN_YET,
    RESULTS,
    ROUND_START,
    TO_ENTER,
)

#: Noon on 12 October 2026: the moment the status is judged at; round 1 raced an hour before.
NOW = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)
RACED = "2026-10-12T11:00:00+00:00"

_NOT_BUILT = "#717: results' round_progress, its part of the season status, does not exist yet"


async def _seed(
    db_path: str,
    *,
    results_on: bool = True,
    format: str = "NORMAL",
    status: str = "NOT_RUN",
    not_held: bool = False,
    sessions: dict[str, str] | None = None,
    in_hand: bool = False,
) -> None:
    """Round 1 (Bahrain, Division A) of the active season, in *status*, with results on or off:
    each of *sessions* ({session type, as results stores it: stored status}) entered, ACTIVE where
    its results stand and CANCELLED where entered as not held, and its submission asked of the
    change queue and not yet opened where *in_hand* is."""
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs "
            "(server_id, manager_role_id, interaction_channel_id, log_channel_id) "
            "VALUES (1, 100, 200, 300)"
        )
        await db.execute(
            "INSERT INTO results_module_config (id, module_enabled) VALUES (1, ?)",
            (int(results_on),),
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
            " status, not_held) VALUES (1, 1, 1, ?, 'Bahrain', ?, ?, ?)",
            (format, RACED, status, int(not_held)),
        )
        for session_type, stored in (sessions or {}).items():
            await db.execute(
                "INSERT INTO session_results (round_id, division_id, session_type, status) "
                "VALUES (1, 1, ?, ?)",
                (session_type, stored),
            )
        if in_hand:
            await db.execute(
                "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, what) "
                "VALUES ('results.submission.open', 'results.submission.open:1', ?, 'BOT', "
                "'QUEUED', 'opening a submission')",
                (json.dumps({"round_id": 1}),),
            )
        await db.commit()


def _round(*, format: str, status: str, not_held: bool):
    """Round 1 as core reads it and hands it to each module."""
    from leaguebot.core.models.round import read_scheduled_at
    from leaguebot.core.services.rounds.active_rounds import ActiveRound

    return ActiveRound(
        round_id=1, round_number=1, division_id=1, division_name="Division A", format=format,
        track_name="Bahrain", scheduled_at=read_scheduled_at(RACED), status=status,
        not_held=not_held,
    )


_BOTH_IN = {"FEATURE_QUALIFYING": "ACTIVE", "FEATURE_RACE": "ACTIVE"}


@pytest.mark.xfail(strict=True, reason=_NOT_BUILT)
@pytest.mark.parametrize("state, word, steps, sessions", [
    pytest.param({}, NOT_OPEN_YET, [("Submission", "results", "PENDING")], [],
                 id="not yet run"),
    pytest.param({"in_hand": True}, NOT_OPEN_YET, [("Submission", "results", "IN_HAND")], [],
                 id="its submission in hand on the change queue"),
    pytest.param({"status": "AWAITING_RESULTS", "sessions": {"FEATURE_QUALIFYING": "ACTIVE"}},
                 TO_ENTER, [], [("Qualifying", "IN"), ("Race", "PENDING")],
                 id="results to enter, one of two sessions in"),
    pytest.param({"status": "AWAITING_RESULTS", "sessions": {"FEATURE_QUALIFYING": "CANCELLED"}},
                 TO_ENTER, [], [("Qualifying", "NOT_HELD"), ("Race", "PENDING")],
                 id="results to enter, a session entered as not held"),
    pytest.param({"status": "AWAITING_REPORT_VERDICTS", "sessions": _BOTH_IN}, IN_REPORTS, [],
                 [("Qualifying", "IN"), ("Race", "IN")], id="in reports"),
    pytest.param({"status": "AWAITING_APPEAL_VERDICTS", "sessions": _BOTH_IN}, IN_APPEALS, [],
                 [("Qualifying", "IN"), ("Race", "IN")], id="in appeals"),
    pytest.param({"status": "FINAL", "sessions": _BOTH_IN}, FINAL, [],
                 [("Qualifying", "IN"), ("Race", "IN")], id="final"),
    pytest.param({"format": "SPRINT", "status": "AWAITING_RESULTS",
                  "sessions": {"SPRINT_QUALIFYING": "ACTIVE"}}, TO_ENTER, [],
                 [("Sprint Qualifying", "IN"), ("Sprint Race", "PENDING"),
                  ("Feature Qualifying", "PENDING"), ("Feature Race", "PENDING")],
                 id="a sprint round"),
    pytest.param({"status": "CANCELLED", "not_held": True,
                  "sessions": {"FEATURE_QUALIFYING": "CANCELLED", "FEATURE_RACE": "CANCELLED"}},
                 f"{NOT_HELD} not held", [], [("Qualifying", "NOT_HELD"), ("Race", "NOT_HELD")],
                 id="a round whose every session was entered as not held"),
    pytest.param({"results_on": False}, None, [("Start", "results", "PENDING")], [],
                 id="results off, the round not yet started"),
    pytest.param({"results_on": False, "in_hand": True}, None,
                 [("Start", "results", "IN_HAND")], [],
                 id="results off, its start in hand on the change queue"),
    pytest.param({"results_on": False, "status": "FINAL"}, None,
                 [("Start", "results", "DONE")], [],
                 id="results off, the round started"),
])
async def test_results_hands_the_status_its_own_progress(
    tmp_path, state, word, steps, sessions
) -> None:
    """It is noon on 12 October 2026, and round 1 (Bahrain) raced an hour ago. Results hands back
    its progress of the round headed Results: before the submission opens, the round's word "not
    open yet" and its submission (kind `results`) pending, or in hand where its opening is asked of
    the change queue; from the opening on, no step, the round's stage in words (results to enter,
    in reports, in appeals, final), and each of its sessions by name as results names it
    ("Qualifying" and "Race", a sprint round's four), in where its results stand, not held where
    entered as not held, and pending where not yet entered. A round ended because every session
    was entered as not held reads "not held", each session not held. While results is off, it
    hands back the round's start alone, headed Round start, with no word of its own and no
    session: its one step Start (kind `results`) pending, in hand where its opening is asked of
    the change queue, and done once the round has started (its stage no longer Not run)."""
    from leaguebot.results.services.module.round_progress import round_progress

    db_path = str(tmp_path / "results_progress.db")
    await _seed(db_path, **state)
    handed = _round(
        format=state.get("format", "NORMAL"), status=state.get("status", "NOT_RUN"),
        not_held=state.get("not_held", False),
    )

    handed_back = await round_progress(db_path, [handed], now=NOW, queued=set())

    progress = handed_back[1]
    assert list(handed_back) == [1]
    assert progress.heading == (RESULTS if state.get("results_on", True) else ROUND_START)
    assert progress.state == word
    assert [(s.label, s.kind, s.state.name) for s in progress.steps] == steps
    assert [(s.name, s.state.name) for s in progress.sessions] == sessions
