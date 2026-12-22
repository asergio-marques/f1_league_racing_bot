"""What the modules answer core when a save commits a seat: the plain data of its hook, with no
Discord and no database.

`CommittedSeat` is a seat a save committed for a driver in a division, which core hands the modules
(`seats_committed`) as the driver's profile id and the division's id.

`SeatsCommittedPart` is a module's answer to the seats committed: the audit entries its writes
recorded, which the save writes after its own, and the lines stating what it did, which the
change's log line carries beneath its own.
"""

from __future__ import annotations

from dataclasses import dataclass

from leaguebot.framework.models.change import AuditRecord


@dataclass(frozen=True)
class CommittedSeat:
    """A seat a save committed: the driver's *profile_id* and the *division_id* it is in."""

    profile_id: int
    division_id: int


@dataclass(frozen=True)
class SeatsCommittedPart:
    """A module's part of a save that commits seats: the *audits* of what it wrote, in the order it
    wrote them, and the *details* it states beneath the change's log line, one for each thing it
    did; both empty where it did nothing."""

    audits: tuple[AuditRecord, ...] = ()
    details: tuple[str, ...] = ()
