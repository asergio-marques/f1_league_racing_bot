"""A standstill double for restore staging and the restore's confirmation (#826).

It offers what `Standstill` offers its callers — `stand_still`, `restate`, `resume`, `active` and
`reason` — and records each call in `events`, in order. What the real service does to the scheduler and the
change queue is pinned in `tests/framework/test_standstill.py`.
"""
from __future__ import annotations

#: The reason restore staging stands the bot still with, which every refusal gives while it waits
#: for the change in hand and copies (owner, 2026-12-14).
PREPARING = "⛔ A restore is being prepared: try again in a minute."
#: The reason every refusal gives once the restore is staged, or a staged file is left that keeps
#: the bot still, until it is restarted.
STOOD = "⛔ A restore is waiting: the bot takes nothing until it is restarted."


class FakeStandstill:
    """Stands still at once, saying it did where *stands_still* is true, as a queue whose change
    in hand finished within the limit; and says it did not otherwise, as one that did not. Either
    way it is active from `stand_still` until `resume`, as the real one is."""

    def __init__(self, *, stands_still: bool = True) -> None:
        self.stands_still = stands_still
        self.reason: str | None = None
        self.events: list[tuple] = []

    @property
    def active(self) -> bool:
        return self.reason is not None

    async def stand_still(self, reason: str, *, limit: float) -> bool:
        self.events.append(("stand_still", reason, limit))
        self.reason = reason
        return self.stands_still

    def restate(self, reason: str) -> None:
        self.events.append(("restate", reason))
        self.reason = reason

    def resume(self) -> None:
        self.events.append(("resume",))
        self.reason = None
