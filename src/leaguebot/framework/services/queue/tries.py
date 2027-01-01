"""When a failed job is tried again, when its notice is due and when admins are mentioned (#1206).

`Tries` holds nothing and reads no database: it answers from the kind of the failure, the kind of
the failure before it, and the times it is given. `ChangeQueue` keeps them on the job.

A job is tried a minute after it first fails and then every five, for as long as it takes. *Rejected:*
giving up after an hour, which left a league's queue stopped long after the cause was put right. A
fault in the bot is the exception: tried once more, as the same code is likely to fail the same way,
then left for Retry or the next restart.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from leaguebot.framework.models.fault import FaultKind

#: How long after its first failure a job is tried again.
FIRST_TRY_AFTER = timedelta(minutes=1)
#: How long after each later failure.
TRY_EVERY = timedelta(minutes=5)
#: How long a temporary fault lasts before the admins are mentioned.
MENTION_AFTER = timedelta(hours=1)


class Tries:
    """The schedule of a failed job's tries and of what is told of it; see the module."""

    def next_try(
        self, kind: FaultKind, *, before: FaultKind | None, now: datetime
    ) -> datetime | None:
        """When a job failing *now* with *kind* is tried again, having last failed with *before*,
        None where it had not failed. None where the bot makes no further try of its own."""
        if kind is FaultKind.BOT_FAULT:
            return None if before is FaultKind.BOT_FAULT else now + FIRST_TRY_AFTER
        return now + (FIRST_TRY_AFTER if before is None else TRY_EVERY)

    def notice_due(self, kind: FaultKind, *, before: FaultKind | None) -> bool:
        """Whether the notice of a job failing with *kind* is due: at once, save for a temporary
        fault's first failure, so that a short network fault says nothing."""
        return kind is not FaultKind.TEMPORARY or before is not None

    def mention_due(
        self, kind: FaultKind, *, failing_since: datetime, now: datetime, mentioned: bool
    ) -> bool:
        """Whether the admins are mentioned *now* of a job failing since *failing_since*: once in
        all, at once where the fault is not temporary, else once it has lasted `MENTION_AFTER`."""
        if mentioned:
            return False
        return kind is not FaultKind.TEMPORARY or now - failing_since >= MENTION_AFTER

    def repost_due(self, *, failing_since: datetime, tried: datetime) -> datetime:
        """When a notice the log channel did not take, last posted at *tried*, is posted again: at
        the times a job failing since *failing_since* is tried."""
        first = failing_since + FIRST_TRY_AFTER
        return first if tried < first else tried + TRY_EVERY
