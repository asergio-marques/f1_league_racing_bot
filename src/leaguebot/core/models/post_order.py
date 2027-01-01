"""The one fixed order in which posts due at one moment go up, whatever caused them.

Each kind of post takes its place from this list, whichever module it belongs to, so that no module
says for itself where it falls beside another's.
"""
from __future__ import annotations

from enum import IntEnum


class PostPlace(IntEnum):
    """Where a kind of post falls among those due at one moment, the lowest first."""

    CANCELLATION_NOTE = 1
    VERDICT = 2
    ATTENDANCE_AND_LINEUP = 3
    RESULTS_AND_STANDINGS = 4
    CALENDAR = 5
    FORECAST_AND_CHECK_IN = 6
    REVIEW = 7
