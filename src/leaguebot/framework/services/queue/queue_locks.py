"""The change queue's locks, their one order, and which job is in hand (#1206).

`ChangeQueue` and the parts it is made of share one `QueueLocks`, made by `make_change_queue`, so
that no part reaches into another's state for a lock.

**The lock order is a lane's `working` lock, then `asking`, then `taking_saves`, then `writing`,**
and never the other way. A lane's worker holds `working(lane)` while it drains the lane. `asking`
is held while a change is asked for, while a change with a chain of steps is acknowledged, and
while a lane's worker chooses one and takes it in hand. `writing` is taken around each save and for
no longer.

**The save worker never takes `asking`,** which is held across calls to Discord, so that it waits
for none of them. It chooses its next save under `taking_saves`, which no one holds across such a
call: an ask holds it while it saves the request and holds its reply, and a Retry or a Discard
while it saves the press on a save. Pinned by
`test_a_save_waiting_to_be_done_goes_through_while_a_change_s_acknowledgement_is_slow`,
`test_a_save_goes_through_while_discord_is_slow_to_take_an_acknowledgement` and
`test_a_save_goes_through_while_discord_is_slow_to_take_a_retry_s_line`
(`tests/framework/test_queue_saves.py`).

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

from leaguebot.framework.services.queue.queue_order import SAVES


class QueueLocks:
    """The queue's locks and the job in hand; see the module for the order the locks are
    taken in."""

    def __init__(self) -> None:
        # One lock per lane, made on first use: held by the lane's worker while it drains it.
        self._working: dict[str, asyncio.Lock] = {}
        self.asking = asyncio.Lock()
        # The save worker's own, which no one holds across a call to Discord; see the module.
        self.taking_saves = asyncio.Lock()
        # Taken around each save, so that two lanes never write at once.
        self.writing = asyncio.Lock()
        # The change each lane's worker is carrying out a unit of, by lane, which a Retry or a
        # Discard must not meet under it. Set under the lock the worker chooses under (`choosing`)
        # and read under it, so a press and that choice are in one order: either the press is saved
        # before the choice, or it is refused. A lane trying a job refuses only its own presses.
        self._trying: dict[str, int] = {}

    def working(self, lane: str) -> asyncio.Lock:
        """The lock of *lane*."""
        return self._working.setdefault(lane, asyncio.Lock())

    def choosing(self, worker: str) -> asyncio.Lock:
        """The lock *worker* chooses its next change under: `taking_saves` for the save worker,
        `asking` for every lane's."""
        return self.taking_saves if worker == SAVES else self.asking

    def take_in_hand(self, lane: str, change_id: int) -> None:
        """Mark *change_id* as the change *lane*'s worker is carrying out."""
        self._trying[lane] = change_id

    def let_go(self, lane: str) -> None:
        """*lane*'s worker carries out nothing now."""
        self._trying.pop(lane, None)

    def in_hand(self, lane: str, change_id: int) -> bool:
        """Whether *lane*'s worker is carrying out a unit of *change_id*."""
        return self._trying.get(lane) == change_id
