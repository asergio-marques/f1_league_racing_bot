"""Weather's kinds of post and its timed step, as the shared part records them (#1206).

Each is named as `posts` and `timed_steps` record it. A forecast, a mystery notice, the notice that
the forecasts no longer stand and a cancelled round's note are each of a round, one of a kind for a
round at a time, and their subject is `round_subject`. The draw is of one phase of a round, and its
subject is `phase_subject`. All go through the queue of the round's division, `division_queue`. A
subject names the rounds by their ids, never by their numbers, which an amendment may change.
"""
from __future__ import annotations

FORECAST = "weather.forecast"
MYSTERY_NOTICE = "weather.mystery_notice"
WITHDRAWN_NOTICE = "weather.withdrawn_notice"
CANCELLATION_NOTE = "weather.cancellation_note"
DRAW = "weather.draw"


def round_subject(round_id: int) -> str:
    """What weather's posts of the round *round_id* are about."""
    return f"round:{round_id}"


def phase_subject(round_id: int, phase: int) -> str:
    """What the draw of *phase* of the round *round_id* is about."""
    return f"round:{round_id}:phase:{phase}"


def division_queue(division_id: int) -> str:
    """The queue the posts and draws of the division *division_id* go through."""
    return f"division:{division_id}"
