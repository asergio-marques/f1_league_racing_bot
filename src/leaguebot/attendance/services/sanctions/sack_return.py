"""A driver the auto-sack removed and a save seats again: their total set under the limit (#840).

A driver removed by an auto-sack and seated again in the division the sack came through has their
total there set, by the save that commits the seat that seats them again, to the lower of their
total as the sheet shows it (`attendance_scoring.latest_totals_on`) and the auto-sack limit then
set, less one. `seats_committed_on` is attendance's subscriber to the bot's `seats_committed` hook,
which core calls inside the four saves that commit a seat for a driver holding none in a division
(a confirmation of placements mid-season, `/driver assign` confirmed at once, a confirmed line of
`/driver assign-bulk`, a `/driver move` into another division). It gives the save its part: the
`ATTENDANCE_TOTAL_SET` audit entry, and the line stating the figure that the placement's log line
carries beneath its own. It stops where attendance is off. The season's approval is no caller:
nobody has been sanctioned in a season not yet approved, so it commits no seat of a sacked driver.

**Why a hook, called in the placement's save.** The return is a moment core owns and no state of
attendance's marks. Judged lazily, at the next scoring, it would let the sheet and the warning
read the old total until then, and the next approval sack the driver again; set in the save, the
total, the sheet, the warning and the sanctions agree from the placement on, or not at all
(architecture.md, "How a change is carried out").

**What marks a sack, and its answer.** An auto-sack notes ``AUTOSACK`` on the driver's latest
scored row of the division it was judged in (`attendance_sanctions._record_kind_on`), and a
`/driver sack` notes nothing, so a driver sacked by the command, or through another division, has
no unanswered note here and nothing is set. A return answers every unanswered note of the driver
in the division by writing the moment of the return, the queue's clock, to ``sack_returned_at``,
even where the limit is off and nothing is set: the sack is answered either way. A second
auto-sack opens the note again.

**Why the cap goes on rows L through B.** The cap is written as ``total_cap`` on every row of
the driver in the division from their latest scored row, ``L``, through the last round raced
before the return, ``B``. The total through each is held at it (`carried_total`), whatever
re-scores it, so a round raced before the return and approved after it can never take the driver
past the figure set; only the rounds raced after it add fresh. A cap on ``L`` alone would let
such a round carry them past it. A cap is never raised: a row already capped lower keeps it.

**"Raced before the return."** The complement of core's "next round" (core specification,
`/season status`): a round not called off whose moment is at or before the return's, or whose
results have begun. Round numbers follow the rounds' moments, so it is a boundary in the round
numbers, read off core's `division_rounds_in_order_on`. It is fixed at the return: a round
re-dated later keeps its cap. The one recompute, `_recalculate_forward` from ``L`` with
``recompute="none"``, then writes the totals through the capped rows, on the save's connection.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

import aiosqlite

from leaguebot.attendance.models.switch import SWITCH_KEY
from leaguebot.attendance.services.sanctions import attendance_sanctions
from leaguebot.attendance.services.scoring import attendance_scoring
from leaguebot.attendance.services.scoring.attendance_recompute import _recalculate_forward
from leaguebot.core.models.placement import CommittedSeat, SeatsCommittedPart
from leaguebot.core.models.round import RoundStatus
from leaguebot.core.models.team import SeatHolder
from leaguebot.core.services.drivers.driver_service import driver_test_names_on
from leaguebot.core.services.drivers.team_service import TeamService
from leaguebot.core.services.seasons.season_service import division_on, division_rounds_in_order_on
from leaguebot.framework.models.change import AuditRecord
from leaguebot.framework.services.switches.module_service import ModuleService
from leaguebot.framework.utils.member_names import member_named

log = logging.getLogger(__name__)

#: The kind of the audit entry a total set at a return writes.
AUDIT_TOTAL_SET = "ATTENDANCE_TOTAL_SET"


async def seats_committed_on(
    modules: ModuleService,
    db_path: str,
    db: aiosqlite.Connection,
    season_id: int,
    seats: tuple[CommittedSeat, ...],
    *,
    now: datetime,
) -> SeatsCommittedPart:
    """Set the total of each driver of *seats* the auto-sack removed and the save has seated again
    in the division, on the save's connection *db* and at *now*, the queue's clock; give the
    audit entries and the lines of the totals that moved. It commits nothing, and gives an empty
    part where attendance is off or no driver is concerned. *season_id* is handed by the hook and
    unused: a seat names its division."""
    if not await modules.is_enabled_on(db, SWITCH_KEY):
        return SeatsCommittedPart()
    audits: list[AuditRecord] = []
    details: list[str] = []
    for seat in dict.fromkeys(seats):
        set_ = await _set_total_on(db, db_path, seat, now)
        if set_ is not None:
            audit, detail = set_
            audits.append(audit)
            details.append(detail)
            log.info("ATTENDANCE_TOTAL_SET | %s", detail)
    return SeatsCommittedPart(tuple(audits), tuple(details))


async def _set_total_on(
    db: aiosqlite.Connection, db_path: str, seat: CommittedSeat, now: datetime
) -> tuple[AuditRecord, str] | None:
    """Answer the driver's open auto-sacks in the seat's division and set their total under the
    limit: the audit entry and the line of the total that moved, None where it did not or where
    there was nothing to set (see the module docstring)."""
    division_id = seat.division_id
    cursor = await db.execute(
        "UPDATE driver_round_attendance SET sack_returned_at = ? "
        "WHERE division_id = ? AND driver_profile_id = ? AND sack_returned_at IS NULL "
        "AND (sanction IS 'AUTOSACK' OR sanction_also IS 'AUTOSACK')",
        (now.astimezone(timezone.utc).isoformat(), division_id, seat.profile_id),
    )
    if not cursor.rowcount:
        return None
    _autoreserve, limit = await attendance_sanctions._thresholds_on(db)
    if limit is None:
        return None

    rounds = await division_rounds_in_order_on(db, division_id)
    raced = [
        rnd.round_number
        for rnd in rounds
        if rnd.status != RoundStatus.CANCELLED.value
        and (rnd.scheduled_at <= now or rnd.status != RoundStatus.NOT_RUN.value)
    ]
    latest = (
        await attendance_scoring.latest_totals_on(
            db, division_id, max(rnd.round_number for rnd in rounds)
        )
    ).get(seat.profile_id)
    if latest is None:
        return None
    number_of = {rnd.id: rnd.round_number for rnd in rounds}
    first = number_of[latest.round_id]
    last = max([first, *raced])
    capped = [rid for rid, number in number_of.items() if first <= number <= last]
    cap = limit - 1
    marks = ",".join("?" * len(capped))
    await db.execute(
        "UPDATE driver_round_attendance SET total_cap = MIN(COALESCE(total_cap, ?), ?) "
        f"WHERE division_id = ? AND driver_profile_id = ? AND round_id IN ({marks})",  # noqa: S608
        (cap, cap, division_id, seat.profile_id, *capped),
    )
    await _recalculate_forward(db_path, latest.round_id, division_id, recompute="none", db=db)

    after = (
        await attendance_scoring.latest_totals_on(
            db, division_id, max(rnd.round_number for rnd in rounds)
        )
    )[seat.profile_id]
    if after.total == latest.total:
        return None
    return (
        AuditRecord(
            AUDIT_TOTAL_SET, {"total": latest.total},
            {"total": after.total, "autosack_threshold": limit}, division_id,
        ),
        await _line_on(db, seat, after.total, latest.total, limit),
    )


async def _line_on(
    db: aiosqlite.Connection, seat: CommittedSeat, total: int, was: int, limit: int
) -> str:
    """The line stating a total set: ``attendance total in Pro: <@id> set to 5 (was 7), the
    auto-sack limit being 6``. The driver holds the seat the save just committed, so they are among
    the division's seat holders. A fake driver is named as every log line names one, "`Tester`
    (<@id>)" (`member_named`, with their test name); the mention of a real driver is named as the
    log channel names a member by the change's closing step (`log_lines.name_mentions`), the save
    holding no guild to ask."""
    division = await division_on(db, seat.division_id)
    holders: dict[int, SeatHolder] = {
        holder.profile_id: holder
        for holder in await TeamService.seat_holders_on(db, seat.division_id)
    }
    user_id = holders[seat.profile_id].discord_user_id
    driver = member_named((await driver_test_names_on(db, [user_id])).get(user_id), user_id)
    division_name = division.name if division is not None else str(seat.division_id)
    return (
        f"attendance total in {division_name}: {driver} set to {total} (was {was}), "
        f"the auto-sack limit being {limit}"
    )
