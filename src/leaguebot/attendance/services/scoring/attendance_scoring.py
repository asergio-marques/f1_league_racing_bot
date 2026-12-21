"""A round's attendance and the points it confers.

`record_attendance_from_results_on` and `record_attendance_from_results_full_recompute` mark who
attended from the round's results, and `distribute_attendance_points` computes each charged
driver's `points_awarded` and `total_points_after` and saves them, on the connection of the save
that asks, which commits it. Who is charged is `scored_rows`': the drivers whose rows record the
seat they held for the round, never the seats they hold now. `_shared_or_own` lends a read the
connection it was handed, or opens one where it was handed none. Carrying the running total through the rounds after is
`attendance_recompute`'s.

A total is the running sum of the driver's rounds, held at a row's ``total_cap`` where a return
after an auto-sack set one (`carried_total`): the cap is a recorded fact, written by
`sack_return` on every row from the driver's latest scored row through the last round raced
before the return, so a re-score never writes the raw sum over a total set at a return, and a
round raced before it never takes the driver past it.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from collections.abc import Iterable, Mapping
from typing import Any, NamedTuple

import aiosqlite

from leaguebot.attendance.models.attendance import NO_ANSWER, CheckInAnswer, PardonType, SeatKind
from leaguebot.framework.db.database import get_connection
from leaguebot.core.models.round import RoundStatus
from leaguebot.core.services.seasons.season_service import (
    division_round_states_on,
    division_rounds_in_order_on,
)
from leaguebot.results.services.standings.standings_service import profiles_with_a_result_in_round_on


log = logging.getLogger(__name__)


@asynccontextmanager
async def _shared_or_own(db_path: str, db):
    """Yield *db* where a caller supplied one, else a new connection, for a read.

    A function handed a connection is one step of somebody else's transaction and must not
    commit it, or the atomicity the caller opened it for is lost a step at a time; so a write
    is handed its connection and never opens one, and only a read borrows this.

    **Why a write is never handed one of its own** (#187). ``_recalculate_forward`` recomputes a
    round's attendance and propagates the running total through every finalised round after it,
    one call apiece. Each call used to open and commit its own connection, so a failure in the
    middle of that loop left the league's attendance points correct up to round four and stale
    from round five on, and no command re-runs the recalculation. Sharing the caller's one
    transaction makes the whole propagation succeed or none of it.
    """
    if db is not None:
        yield db
        return
    async with get_connection(db_path) as owned:
        yield owned


async def _is_a_live_round_of(db, round_id: int, division_id: int) -> bool:
    """Whether the round is one of the division's and not cancelled: a cancelled round, or one
    the division no longer holds, is scored no attendance. The rounds are core's to give."""
    states = await division_round_states_on(db, division_id)
    return round_id in states and states[round_id][1] != RoundStatus.CANCELLED.value


def scored_rows(rows: Iterable[aiosqlite.Row | Mapping[str, Any]]) -> dict[int, SeatKind]:
    """The rows of one round and division that the round charges, as row ``id`` to the seat rule
    that charges it: ``FULL_TIME`` for the full-time rule, ``RESERVE`` for the allocated
    reserve's. *rows* carry ``id``, ``seat_kind`` and ``assigned_team_id``.

    A row recorded ``FULL_TIME`` is charged by the full-time rule. A row recorded ``RESERVE`` is
    charged only where the reserve was distributed into a team's seat for the round
    (``assigned_team_id`` set), by the allocated reserve's rule; any other reserve row is
    ignored, as is a ``NOT_SEATED`` one (a driver called who held no seat by the deadline).

    It reads the rows alone and never the seats held now, so that every scoring of a round, the
    first included, and every recalculation of it, charges the same drivers by the seat recorded
    for the round: a driver moved to the reserve team, sacked or moved out since is corrected with
    everyone else, and a reserve promoted since is not charged for a round they sat out. It
    follows that a recalculation never adds a row to the scored ones or removes one, so the total
    a driver was judged on (`latest_totals_on`) is the figure the recalculation moves, never
    whether they have one.
    """
    scored: dict[int, SeatKind] = {}
    for row in rows:
        kind = SeatKind(row["seat_kind"])
        if kind is SeatKind.FULL_TIME or (
            kind is SeatKind.RESERVE and row["assigned_team_id"] is not None
        ):
            scored[int(row["id"])] = kind
    return scored


async def record_attendance_from_results_on(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
) -> None:
    """Populate attended flag for every full-time driver in the division (FR-001–FR-004).

    - drivers whose rows record a Reserve seat for this round are skipped unless distributed
      into a team (FR-002).
    - upgrade-only when called during progressive session submission (FR-003): a driver
      already marked attended=1 is never reverted.
    - during amendment recalculation this function is still called the same way but the
      caller is responsible for passing updated DriverSessionResult rows (FR-028).
    - cancelled rounds: skipped (no attendance recording for cancelled rounds).

    Written on *db*, the connection a change's save hands it, and commits nothing: the round's
    attendance lands with the penalties and points or not at all (#439).
    """
    # Guard: skip if round is cancelled.
    if not await _is_a_live_round_of(db, round_id, division_id):
        log.info("record_attendance_from_results_on: skipping cancelled round %s", round_id)
        return

    # Set of driver_profile_ids who have any result row for this round.
    # Outcome modifier is irrelevant — any row counts as attended (DSQ/DNS included).
    attended_ids = await profiles_with_a_result_in_round_on(db, round_id)

    # The rows the round charges: full-time rows, plus allocated reserve rows
    # (assigned_team_id IS NOT NULL); unallocated reserves are excluded (FR-002).
    cursor = await db.execute(
        """
        SELECT id, driver_profile_id, attended, assigned_team_id, seat_kind
        FROM driver_round_attendance
        WHERE round_id = ?
          AND division_id = ?
        """,
        (round_id, division_id),
    )
    all_rows = await cursor.fetchall()
    scored = scored_rows(all_rows)
    dra_rows = [r for r in all_rows if r["id"] in scored]

    for row in dra_rows:
        dra_id = row["id"]
        profile_id = row["driver_profile_id"]
        current_attended = row["attended"]

        if profile_id in attended_ids:
            # Only write if upgrading NULL → 1 or 0 → 1 (FR-003).
            if current_attended != 1:
                await db.execute(
                    "UPDATE driver_round_attendance SET attended = 1 WHERE id = ?",
                    (dra_id,),
                )
        else:
            # Only write if currently NULL — never revert 1 → 0 (FR-003).
            if current_attended is None:
                await db.execute(
                    "UPDATE driver_round_attendance SET attended = 0 WHERE id = ?",
                    (dra_id,),
                )


async def record_attendance_from_results_full_recompute(
    db_path: str,
    round_id: int,
    division_id: int,
    *,
    db,
) -> None:
    """Recompute attended flags without the upgrade-only constraint (FR-028/amendment).

    Used by ``_recalculate_forward`` so that a deliberate result
    correction can flip attended in either direction. Skipped for cancelled rounds.

    *db* is the caller's transaction, which it commits: this opens and commits no connection of
    its own (#439). *db_path* names the league database *db* is a connection to.
    """
    # Guard: skip if round is cancelled.
    if not await _is_a_live_round_of(db, round_id, division_id):
        log.info("record_attendance_from_results_full_recompute: skipping cancelled round %s", round_id)
        return

    attended_ids = await profiles_with_a_result_in_round_on(db, round_id)

    cursor = await db.execute(
        """
        SELECT id, driver_profile_id, assigned_team_id, seat_kind
        FROM driver_round_attendance
        WHERE round_id = ?
          AND division_id = ?
        """,
        (round_id, division_id),
    )
    all_rows = await cursor.fetchall()
    scored = scored_rows(all_rows)
    dra_rows = [r for r in all_rows if r["id"] in scored]

    for row in dra_rows:
        new_val = 1 if row["driver_profile_id"] in attended_ids else 0
        await db.execute(
            "UPDATE driver_round_attendance SET attended = ? WHERE id = ?",
            (new_val, row["id"]),
        )


def _net_points(
    rsvp: str,
    attended: bool,
    pardon_types: set[str],
    penalties: tuple[int, int, int],
    *,
    allocated_reserve: bool = False,
) -> int:
    """The points a driver is given for one round: the penalties their RSVP and attendance owe,
    less each one a pardon waives, and never below nought (FR-012-FR-015).

    *penalties* is the no-RSVP, absent and no-show penalty, in that order. An allocated reserve
    owes the no-show penalty alone, and only the no-show pardon waives it. Pure: the writer of a
    round's points and the read-only projection of the sanction warnings both call it, so the two
    cannot differ.
    """
    no_rsvp_pen, absent_pen, no_show_pen = penalties
    if allocated_reserve:
        net = no_show_pen if not attended else 0
        if PardonType.NO_SHOW in pardon_types:
            net -= no_show_pen
        return max(0, net)

    # Base points before pardons (US3 rules table). "Checked-in" is any RSVP response
    # (ACCEPTED/TENTATIVE/DECLINED); "failure to check-in" is NO_RSVP.
    base = 0
    if rsvp == NO_ANSWER:
        base = no_rsvp_pen + (absent_pen if not attended else 0)
    elif rsvp == CheckInAnswer.ACCEPTED and not attended:
        base = no_show_pen
    elif rsvp in {CheckInAnswer.TENTATIVE, CheckInAnswer.DECLINED} and not attended:
        base = absent_pen

    # Each pardon waives its matching component.
    net = base
    if PardonType.NO_RSVP in pardon_types:
        net -= no_rsvp_pen
    if PardonType.ABSENT in pardon_types:
        net -= absent_pen
    if PardonType.NO_SHOW in pardon_types:
        net -= no_show_pen
    return max(0, net)  # never negative


def carried_total(prior: int, points: int, cap: int | None) -> int:
    """A driver's total after a round: *prior* (their total before it) plus its *points*, held
    to the round's *cap* where its row carries one (``total_cap``, set at a return after an
    auto-sack). Points are never negative, so holding every row from the latest scored one at the
    return through the last round raced before it is taking the lower of the running total and the
    cap at each of them. The one fold of a total: the stored totals and the warnings' projection
    both go through it."""
    total = prior + points
    return total if cap is None else min(total, cap)


async def _prior_totals_on(db, division_id: int, finalised_before: list[int]) -> dict[int, int]:
    """What each driver's total stood at after the *finalised_before* rounds of the division: the
    running total a round is scored on top of, the rounds' points folded in round order through
    `carried_total`, a row's ``total_cap`` holding the total where one was set. The rounds' order
    is core's to give. Reads only."""
    if not finalised_before:
        return {}
    states = await division_round_states_on(db, division_id)
    number_of = {round_id: number for round_id, (number, _status) in states.items()}
    marks = ",".join("?" * len(finalised_before))
    cursor = await db.execute(
        f"""
        SELECT round_id, driver_profile_id, points_awarded, total_cap
        FROM driver_round_attendance
        WHERE division_id = ?
          AND round_id IN ({marks})
          AND points_awarded IS NOT NULL
        """,  # noqa: S608
        (division_id, *finalised_before),
    )
    rows = sorted(await cursor.fetchall(), key=lambda r: number_of.get(int(r["round_id"]), 0))
    totals: dict[int, int] = {}
    for row in rows:
        profile_id = int(row["driver_profile_id"])
        totals[profile_id] = carried_total(
            totals.get(profile_id, 0), int(row["points_awarded"]), row["total_cap"]
        )
    return totals


async def distribute_attendance_points(
    db_path: str,
    round_id: int,
    division_id: int,
    *,
    db: aiosqlite.Connection,
) -> None:
    """Compute and persist points_awarded and total_points_after for every driver the round
    charges in the division (FR-012–FR-015): the drivers whose rows record a full-time seat, and
    the reserves whose rows record a reserve seat and were distributed into a team for the round
    and accepted (`scored_rows`). A driver is charged by the seat recorded for the round, never
    the seat held now, so the first scoring and every recalculation charge the same drivers.

    ``total_points_after`` is the driver's total **as at this round**: the points of every
    earlier finalised round of the division, plus this round's. It is not the season's total
    (#238). The distinction only shows once a round is scored a second time — the sum used to
    be taken over every *other* finalised round, with nothing to hold it to the ones before
    this, so recomputing round 3 of ten wrote the whole season's figure onto round 3 and every
    round the cascade then touched read the same. Each round's copy is kept precisely so a
    figure that looks wrong can be traced round by round, which a flattened one cannot be.

    A row carrying a ``total_cap`` (a return after an auto-sack set one) holds the total to it:
    the figure written is `carried_total`, so a recalculation keeps a total set at a return, a
    correction to an earlier round moving it within the cap and never above it.

    It follows that the latest round is where a division's current total stands, and that is
    the round a sheet is drawn against and the sanctions enforced upon — see
    :func:`_recalculate_forward` and the sync's change.

    *db* is the caller's transaction, which it commits: this opens and commits no connection of
    its own, so a call handed none is a call the type check refuses, not one whose points are
    lost on close. *db_path* names the league database *db* is a connection to.
    """
    # Guard: skip if round is cancelled (no penalties for cancelled rounds). The division's
    # rounds are core's to give; the round's number and the rounds before it come off them.
    states = await division_round_states_on(db, division_id)
    if round_id not in states or states[round_id][1] == RoundStatus.CANCELLED.value:
        log.info("distribute_attendance_points: skipping cancelled round %s", round_id)
        return
    this_round_number: int = states[round_id][0]
    finalised_before = [
        earlier_id
        for earlier_id, (number, status) in states.items()
        if number < this_round_number
        and earlier_id != round_id
        and status in (RoundStatus.AWAITING_APPEAL_VERDICTS.value, RoundStatus.FINAL.value)
    ]

    # Load penalty config for this division's server.
    cursor = await db.execute(
        """
        SELECT no_rsvp_penalty, absent_penalty, no_show_penalty
        FROM attendance_config
        """,
    )
    cfg_row = await cursor.fetchone()
    if cfg_row is None:
        log.warning("distribute_attendance_points: no attendance_config for division %s", division_id)
        return

    penalties = (
        int(cfg_row["no_rsvp_penalty"] or 0),
        int(cfg_row["absent_penalty"] or 0),
        int(cfg_row["no_show_penalty"] or 0),
    )

    # The round's rows are attendance's, read once and sorted by the seat each records.
    cursor = await db.execute(
        """
        SELECT id, driver_profile_id, rsvp_status, attended, assigned_team_id, seat_kind, total_cap
        FROM driver_round_attendance
        WHERE round_id = ?
          AND division_id = ?
          AND attended IS NOT NULL
        """,
        (round_id, division_id),
    )
    round_rows = await cursor.fetchall()
    scored = scored_rows(round_rows)
    dra_rows = [r for r in round_rows if scored.get(r["id"]) is SeatKind.FULL_TIME]

    # What each driver was given in the finalised rounds before this one. Those rounds are not
    # this one's, so what this one writes below cannot move it.
    prior_totals = await _prior_totals_on(db, division_id, finalised_before)

    for row in dra_rows:
        dra_id = row["id"]
        rsvp = row["rsvp_status"]
        attended = bool(row["attended"])

        c2 = await db.execute(
            "SELECT pardon_type FROM attendance_pardons WHERE attendance_id = ?",
            (dra_id,),
        )
        pardons = {r["pardon_type"] for r in await c2.fetchall()}
        net = _net_points(rsvp, attended, pardons, penalties)

        # Compute cumulative total across all finalized rounds in division.
        prior_total = prior_totals.get(row["driver_profile_id"], 0)
        total_after = carried_total(prior_total, net, row["total_cap"])

        await db.execute(
            """
            UPDATE driver_round_attendance
            SET points_awarded = ?, total_points_after = ?
            WHERE id = ?
            """,
            (net, total_after, dra_id),
        )

    # Allocated-reserve rows: reserves recorded for the round that were distributed into a
    # full-time seat for it (assigned_team_id IS NOT NULL) and RSVP'd ACCEPTED. Only
    # no_show_penalty applies; non-allocated or non-ACCEPTED reserves remain excluded from
    # attendance scoring.
    reserve_dra_rows = [
        r
        for r in round_rows
        if scored.get(r["id"]) is SeatKind.RESERVE and r["rsvp_status"] == CheckInAnswer.ACCEPTED
    ]

    for row in reserve_dra_rows:
        dra_id = row["id"]
        attended = bool(row["attended"])

        c2 = await db.execute(
            "SELECT pardon_type FROM attendance_pardons WHERE attendance_id = ?",
            (dra_id,),
        )
        pardons = {r["pardon_type"] for r in await c2.fetchall()}
        net = _net_points(row["rsvp_status"], attended, pardons, penalties, allocated_reserve=True)

        prior_total = prior_totals.get(row["driver_profile_id"], 0)
        total_after = carried_total(prior_total, net, row["total_cap"])

        await db.execute(
            """
            UPDATE driver_round_attendance
            SET points_awarded = ?, total_points_after = ?
            WHERE id = ?
            """,
            (net, total_after, dra_id),
        )



async def attendance_row_of(
    db, round_id: int, division_id: int, profile_id: int
) -> dict[str, Any] | None:
    """The driver's attendance row of the round: its ``id`` and ``rsvp_status``; None where the
    driver has none. What the review's pardon form stages a pardon against
    (`AttendanceAfterReview.attendance_row_of`). Reads only."""
    cursor = await db.execute(
        "SELECT id, rsvp_status FROM driver_round_attendance "
        "WHERE round_id = ? AND division_id = ? AND driver_profile_id = ?",
        (round_id, division_id, profile_id),
    )
    row = await cursor.fetchone()
    return None if row is None else {"id": row["id"], "rsvp_status": row["rsvp_status"]}


async def called_to_check_in(
    db_path: str, round_id: int, division_id: int
) -> list[dict[str, Any]]:
    """The drivers the round's check-in holds an attendance record for in the division: each
    row's ``driver_profile_id``, their current Discord account (``discord_user_id``) and
    ``test_display_name``, a test driver's test name, None for any other. Those two core names
    (`driver_names_for_profiles`), so that only attendance's own rows are read here. Ordered by
    profile id; a round nobody has been called to gives none. What the review's pardon form lists
    (`AttendanceAfterReview.called_to_check_in`). Reads only."""
    from leaguebot.core.services.drivers.driver_service import driver_names_for_profiles

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT DISTINCT driver_profile_id FROM driver_round_attendance "
            "WHERE round_id = ? AND division_id = ? ORDER BY driver_profile_id",
            (round_id, division_id),
        )
        profile_ids = [row["driver_profile_id"] for row in await cursor.fetchall()]
    names = await driver_names_for_profiles(db_path, profile_ids)
    return [
        {
            "driver_profile_id": profile_id,
            "discord_user_id": names[profile_id][0],
            "test_display_name": names[profile_id][1],
        }
        for profile_id in profile_ids
        if profile_id in names
    ]


class LatestTotal(NamedTuple):
    """A driver's total and the round it was recorded at, as `latest_totals_on` gives them."""

    round_id: int
    total: int


async def latest_totals_on(db, division_id: int, up_to_number: int) -> dict[int, LatestTotal]:
    """Each driver's total at their latest scored round of the division numbered at most
    *up_to_number*, by profile id; a driver with no scored round up to it is absent.

    A round is scored where its row carries a ``total_points_after``. The total is the driver's
    **latest** up to the round, whether or not they raced it: a full-time driver is scored at
    every round, a reserve only at the rounds they were placed into a seat for. The one reader of
    a driver's total as the sheet shows it: the sheet (`attendance_sheet`), the sanctions owed
    (`attendance_sanctions`) and the warnings' projection (`sanction_warnings`) all read it here,
    so that all three agree. A total set at a return (`carried_total`) is read as it stands, the
    latest row's. The division's rounds, in order, are core's to give. Reads only.
    """
    number_of = {
        rnd.id: rnd.round_number for rnd in await division_rounds_in_order_on(db, division_id)
    }
    cursor = await db.execute(
        """
        SELECT round_id, driver_profile_id, total_points_after FROM driver_round_attendance
        WHERE division_id = ? AND total_points_after IS NOT NULL
        """,
        (division_id,),
    )
    latest: dict[int, tuple[int, LatestTotal]] = {}
    for row in await cursor.fetchall():
        round_id = int(row["round_id"])
        number = number_of.get(round_id)
        if number is None or number > up_to_number:
            continue
        profile_id = int(row["driver_profile_id"])
        if profile_id not in latest or number > latest[profile_id][0]:
            latest[profile_id] = (number, LatestTotal(round_id, row["total_points_after"]))
    return {profile_id: found for profile_id, (_number, found) in latest.items()}


async def latest_scored_round(db, division_id: int) -> int | None:
    """The division's latest round with a recorded attendance total, which is where its current
    sheet stands; None where it has none (`AttendanceAfterReview.latest_scored_round`). Reads
    only. The division's rounds, newest first, are core's to give (`division_rounds_on`), and
    the first of them carrying a total is attendance's to pick."""
    from leaguebot.core.services.seasons.season_service import division_rounds_on

    for round_id in await division_rounds_on(db, division_id):
        cursor = await db.execute(
            "SELECT 1 FROM driver_round_attendance "
            "WHERE round_id = ? AND total_points_after IS NOT NULL LIMIT 1",
            (round_id,),
        )
        if await cursor.fetchone() is not None:
            return round_id
    return None
