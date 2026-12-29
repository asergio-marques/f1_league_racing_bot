"""Which resubmission of a round a request left on the queue belongs to (#792).

A request can wait behind a stopped job while its resubmission ends and another starts on the same
round. The round's submission row names the change that started the resubmission in hand
(``resubmission_change``); the swap, the Cancel button's request for the review and the request
for it after a failure carry that id, and each is due only while the round is being resubmitted
under it (`in_hand`). A request that names none, one the bot makes at a restart or a replaced
channel, or one saved before the update, is judged by the round's flag alone.
"""
from __future__ import annotations

from typing import Any

__all__ = ["in_hand"]


def in_hand(payload: dict[str, Any], resubmitting: int | None, change: int | None) -> bool:
    """Whether the resubmission *payload* belongs to is the one in hand, *resubmitting* and
    *change* being the round's row's flag and ``resubmission_change``."""
    asked = payload.get("resubmission_change")
    return bool(resubmitting) and (asked is None or asked == change)
