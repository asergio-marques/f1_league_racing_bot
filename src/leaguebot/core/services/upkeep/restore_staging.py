"""Staging a restore with the bot stood still: the whole order behind the restore's confirmation.

**Once a restore is staged, the bot takes nothing until it is restarted.** The restart swaps the
saved state in over whatever the bot did meanwhile, so everything done between the staging and the
restart (a result, a setting, a timed job) would be wiped, and the pre-restore copy taken at the
staging would miss it. So the bot stands still first, then keeps what is live, then stages.

**The order.**

1. The backup is checked (`backup_service.check_restorable`). One that nothing can restore is
   refused before the bot stops, so a refusal costs the league nothing.
2. The bot stands still, waiting at most `STANDSTILL_LIMIT_SECONDS` for the job in hand to
   finish, the rest of its change waiting, every refusal meanwhile saying a restore is being
   prepared (`PREPARING_REASON`). Past that nothing is restored and the bot carries on: a job in
   hand is never cut off to let a restore through.
3. The live databases are copied aside and the restore staged (`backup_service.stage_restore`),
   in a worker thread: the copy of a large database must not freeze the bot's loop, which still
   answers (with its refusals) while it runs.
4. Once the restore is staged, or a staged file that cannot be removed keeps the bot still, the
   reason is restated (`STANDSTILL_REASON`): no one is to expect the bot back before a restart.

**Every way out that leaves nothing staged lets the bot carry on.** A staging that fails is undone
(`backup_service.unstage`) and the bot resumes. Only where a staged file cannot be removed does
the bot stay still, for a staged file left behind would be swapped in at the next start whatever
the bot did meanwhile: it takes nothing until it is restarted, and says to restart. An error
nobody foresaw is undone the same way and then raised again, for the caller's catch-all to report.

**The limit is the owner's decision** (a minute), and one value both the wait and the reply
quote: a job in hand that outlasts it is no fault, so the outcome is a refusal's, not a
failure's.
"""

from __future__ import annotations

import asyncio
import enum
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from leaguebot.core.services.upkeep import backup_service

if TYPE_CHECKING:
    from leaguebot.framework.services.queue.standstill import Standstill

log = logging.getLogger(__name__)

#: How long staging waits for the job in hand before it gives up and the bot carries on.
STANDSTILL_LIMIT_SECONDS = 60

#: What every refusal says while staging waits for the job in hand and copies: the bot carries
#: on within a minute, or the restore is staged.
PREPARING_REASON = "⛔ A restore is being prepared: try again in a minute."

#: What every refusal says once the restore is staged, or a staged file left keeps the bot still.
STANDSTILL_REASON = "⛔ A restore is waiting: the bot takes nothing until it is restarted."


class RestoreKind(enum.Enum):
    """How a staging ended, which the confirmation words."""

    #: The restore is staged and the bot stands still until it is restarted.
    STAGED = enum.auto()
    #: The backup cannot be restored, and `reason` says why; the bot carries on.
    REFUSED = enum.auto()
    #: A job in hand did not finish within the limit; nothing was restored, the bot carries on.
    NOT_STILL = enum.auto()
    #: Staging failed and was undone, `fault` says how; nothing was restored, the bot carries on.
    FAILED_RESUMED = enum.auto()
    #: Staging failed and a staged file could not be removed: the bot stays still until it is
    #: restarted.
    FAILED_STILL = enum.auto()


@dataclass(frozen=True)
class RestoreOutcome:
    """How a staging ended: its *kind*, why a backup was refused, or the fault that stopped it."""

    kind: RestoreKind
    reason: str | None = None
    fault: backup_service.BackupFault | None = None


async def stage_standing_still(
    standstill: Standstill,
    db_path: str | Path,
    jobstore_path: str | Path,
    *,
    limit: float = STANDSTILL_LIMIT_SECONDS,
) -> RestoreOutcome:
    """Stage the restore of the saved backup with the bot stood still, as the module docstring
    orders it, and say how it ended.

    Never leaves the bot still with nothing staged: every outcome but `STAGED` and `FAILED_STILL`
    has resumed it, and those two leave it still with its reason restated. An error nobody
    foresaw is raised again once undone.
    """
    try:
        backup_service.check_restorable(db_path, jobstore_path)
    except backup_service.BackupError as exc:
        return RestoreOutcome(RestoreKind.REFUSED, reason=str(exc))

    if not await standstill.stand_still(PREPARING_REASON, limit=limit):
        standstill.resume()
        return RestoreOutcome(RestoreKind.NOT_STILL)

    try:
        await asyncio.to_thread(backup_service.stage_restore, db_path, jobstore_path)
    except backup_service.BackupFault as fault:
        # Staging undid its own copies; this removes what an earlier staging left, too.
        if _unstaged(db_path, jobstore_path):
            standstill.resume()
            return RestoreOutcome(RestoreKind.FAILED_RESUMED, fault=fault)
        standstill.restate(STANDSTILL_REASON)
        return RestoreOutcome(RestoreKind.FAILED_STILL, fault=fault)
    except backup_service.BackupError as exc:
        # The backup went bad after it was checked, while the bot waited for the job in hand.
        standstill.resume()
        return RestoreOutcome(RestoreKind.REFUSED, reason=str(exc))
    except BaseException:  # noqa: BLE001 — undone and raised again, even a cancellation
        if _unstaged(db_path, jobstore_path):
            standstill.resume()
        else:
            standstill.restate(STANDSTILL_REASON)
        raise
    standstill.restate(STANDSTILL_REASON)
    return RestoreOutcome(RestoreKind.STAGED)


def _unstaged(db_path: str | Path, jobstore_path: str | Path) -> bool:
    """Whether nothing is left staged once undone: where one is, the bot must stay still."""
    if backup_service.unstage(db_path, jobstore_path):
        return True
    log.error("backup: a staged file could not be removed; the bot stays still until restarted")
    return False
