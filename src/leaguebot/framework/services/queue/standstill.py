"""The standstill: the bot takes nothing while a restore waits for its restart.

A staged restore swaps the league database in at the next start, wiping what was done before it,
so from staging until then the scheduler runs no job and the change queue takes no change
(`docs/design/framework.md`, "The standstill"). This service holds the two together and lets them
go together, for the staging that comes to nothing. The builder makes it over the scheduler and the
change queue, and attaches it as `bot.standstill`, where `admits` reads `active` and `reason` to
refuse every command, button and form meanwhile (`leaguebot.framework.utils.league_server`).

It is a service of the framework, handed what it drives, and never reaches either through the bot.
What each does while still is pinned in their own tests; the service's, in `test_standstill.py`.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from leaguebot.framework.services.jobs.scheduler import SchedulerService
    from leaguebot.framework.services.queue.change_queue import ChangeQueue


class Standstill:
    """Holds the scheduler and the change queue still together, and lets both go together."""

    def __init__(self, scheduler: "SchedulerService", change_queue: "ChangeQueue") -> None:
        self._jobs = scheduler
        self._queue = change_queue
        self._reason: str | None = None

    @property
    def reason(self) -> str | None:
        """What every refusal meanwhile says; None while the bot is not still."""
        return self._reason

    @property
    def active(self) -> bool:
        """Whether the bot stands still now."""
        return self._reason is not None

    async def stand_still(self, reason: str, *, limit: float) -> bool:
        """Stand still with *reason*: hold the scheduler, then stand the queue still, waiting up
        to *limit* seconds for the change in hand, and say whether it finished in time.

        The bot stands still either way, so that a caller that gives up on a late finish calls
        :meth:`resume`; nothing is cut off."""
        self._reason = reason
        self._jobs.hold()
        return await self._queue.stand_still(reason, limit=limit)

    def restate(self, reason: str) -> None:
        """Say *reason* from now on, the bot staying still as it is: what every refusal meanwhile
        gives changes, nothing is held or let go. Does nothing where the bot is not still."""
        if self._reason is not None:
            self._reason = reason
            self._queue.restate(reason)

    def resume(self) -> None:
        """Go on as before: the queue takes changes, the scheduler's jobs run (those that fell due
        under its usual grace), and the bot is no longer still."""
        self._queue.resume()
        self._jobs.release()
        self._reason = None
