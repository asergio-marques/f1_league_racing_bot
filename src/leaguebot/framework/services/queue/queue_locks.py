"""The change queue's three locks, their one order, and which job is in hand (#1206).

`ChangeQueue` and the parts it is made of share one `QueueLocks`, made by `make_change_queue`, so
that no part reaches into another's state for a lock.

**The lock order is a lane's `working` lock, then `asking`, then `writing`,** and never the other
way. A lane's worker holds `working(lane)` while it drains the lane. `asking` is held while a
change is asked for and acknowledged, and while the worker chooses one and takes it in hand.
`writing` is taken around each save and for no longer.

**One save at a time, across lanes.** SQLite has one writer, so every save the queue makes (the
request's, its acknowledgement's mark, the restart's, a start, an end, a `SAVE` step's, a mark, a
stop, the notice's id, a Retry, a Discard, a finish) holds `writing`, an in-process lock, for the
length of the save and no longer. *Rejected:* one worker for every lane, which holds a
conversation behind the league's Discord calls; and SQLite's own busy wait, which gives up after
`_BUSY_TIMEOUT_SECONDS` where a save is held longer. No Discord call is made under the lock: a
save is handed the connection and waits on nothing else. Pinned by
`test_two_lanes_saves_never_overlap`.
"""

from __future__ import annotations

import asyncio


class QueueLocks:
    """The queue's three locks and the job in hand; see the module for the order the locks are
    taken in."""

    def __init__(self) -> None:
        # One lock per lane, made on first use: held by the lane's worker while it drains it.
        self._working: dict[str, asyncio.Lock] = {}
        self.asking = asyncio.Lock()
        # Taken around each save, so that two lanes never write at once.
        self.writing = asyncio.Lock()
        # The change each lane's worker is carrying out a unit of, by lane, which a Retry or a
        # Discard must not meet under it. Set and read only under `asking`, so a press and the
        # worker's choice of a change are in one order: either the press is saved before the
        # choice, or it is refused. A lane trying a job refuses only its own presses.
        self._trying: dict[str, int] = {}

    def working(self, lane: str) -> asyncio.Lock:
        """The lock of *lane*."""
        return self._working.setdefault(lane, asyncio.Lock())

    def take_in_hand(self, lane: str, change_id: int) -> None:
        """Mark *change_id* as the change *lane*'s worker is carrying out."""
        self._trying[lane] = change_id

    def let_go(self, lane: str) -> None:
        """*lane*'s worker carries out nothing now."""
        self._trying.pop(lane, None)

    def in_hand(self, lane: str, change_id: int) -> bool:
        """Whether *lane*'s worker is carrying out a unit of *change_id*."""
        return self._trying.get(lane) == change_id
