"""Every write to a driver's attendance of a round (`driver_round_attendance`): their answer, the seat they
held, where the deadline placed them, whether they raced, what they were charged and what followed from it;
and to the history of the answers they gave (`check_in_answers`).
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime

import aiosqlite

from leaguebot.attendance.models.attendance import SanctionKind, SeatKind

# ── The rows a call opens, and the answers given to it ──────────────────────────────────────────


async def open_rows(
    db: aiosqlite.Connection, round_id: int, division_id: int, seats: Mapping[int, SeatKind]
) -> None:
    """Open a row, with no answer, for every driver in *seats*, each recording the seat it maps to. A row
    kept from an earlier call keeps the seat it was opened with; the check-in's deadline takes the seat
    again."""
    await db.executemany(
        """
        INSERT OR IGNORE INTO driver_round_attendance
            (round_id, division_id, driver_profile_id, seat_kind)
        VALUES (?, ?, ?, ?)
        """,
        [(round_id, division_id, dp_id, kind.value) for dp_id, kind in seats.items()],
    )


async def record_answer(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    driver_profile_id: int,
    status: str,
    accepted_at: str | None,
    *,
    answered_at: datetime,
    judged_against: datetime | None,
    seat_kind: SeatKind,
) -> bool:
    """Record one driver's answer, and say whether a row holds it.

    Where the write changed a row, the answer is appended to the row's history
    (`check_in_answers`) in the same save, so the standing answer and the record of it are
    never written apart: *answered_at* is the moment it was given, and *judged_against* the
    lock moment (`lock_moment`) the press was compared with, None for a test-mode form entry,
    which no lock judges. That moment is a record of the judgement made, not a copy to keep in
    step with the deadline. A write that changed no row appends nothing.

    *seat_kind* is written where the answer opens the row, the seat the driver holds as it is
    given; the update of a row already open sets the answer and `accepted_at` alone, so an
    answer never overwrites the seat a row records. A press that was
    refused is kept by `keep_refused_answer`, which this does not call.
    """
    cursor = await db.execute(
        """
        INSERT INTO driver_round_attendance
            (round_id, division_id, driver_profile_id, rsvp_status, accepted_at, seat_kind)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT (round_id, division_id, driver_profile_id) DO UPDATE
           SET rsvp_status = excluded.rsvp_status,
               accepted_at = excluded.accepted_at
        """,
        (round_id, division_id, driver_profile_id, status, accepted_at, seat_kind.value),
    )
    if cursor.rowcount <= 0:
        return False
    await db.execute(
        """
        INSERT INTO check_in_answers (attendance_id, answer, answered_at, judged_against)
        SELECT id, ?, ?, ? FROM driver_round_attendance
         WHERE round_id = ? AND division_id = ? AND driver_profile_id = ?
        """,
        (
            status,
            answered_at.isoformat(),
            judged_against.isoformat() if judged_against is not None else None,
            round_id, division_id, driver_profile_id,
        ),
    )
    return True


async def keep_refused_answer(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    driver_profile_id: int,
    status: str,
    *,
    answered_at: datetime,
    judged_against: datetime,
    refused: str,
) -> None:
    """Keep a press that was refused in the row's history, as *refused*: the outcome's name, the lock it met
    or ``UNCHANGED``.

    The answer the driver holds is not touched; only the record of the press is written, with
    the moment it was pressed and the lock moment it was judged against, so a manager can see
    what a driver pressed and why it did not count. A driver holding no attendance row (placed
    after the call went out, and refused at the lock) has no history to put it in, and nothing
    is kept: the specification gives that driver no record of the round.
    """
    await db.execute(
        """
        INSERT INTO check_in_answers (attendance_id, answer, answered_at, refused, judged_against)
        SELECT id, ?, ?, ?, ? FROM driver_round_attendance
         WHERE round_id = ? AND division_id = ? AND driver_profile_id = ?
        """,
        (
            status, answered_at.isoformat(), refused, judged_against.isoformat(),
            round_id, division_id, driver_profile_id,
        ),
    )


# ── The deadline: the seat held, and the reserves placed ────────────────────────────────────────


async def set_seat_kind(db: aiosqlite.Connection, attendance_id: int, kind: SeatKind) -> None:
    """Record on one row the seat its driver holds."""
    await db.execute(
        "UPDATE driver_round_attendance SET seat_kind = ? WHERE id = ?", (kind.value, attendance_id)
    )


async def clear_placements(
    db: aiosqlite.Connection, round_id: int, division_id: int | None = None
) -> None:
    """Take back every reserve's placement and standby place for a round, in one division where
    *division_id* names it."""
    await db.execute(
        "UPDATE driver_round_attendance SET assigned_team_id = NULL, is_standby = 0 "
        "WHERE round_id = ?" + ("" if division_id is None else " AND division_id = ?"),
        (round_id,) if division_id is None else (round_id, division_id),
    )


async def place_reserve(db: aiosqlite.Connection, attendance_id: int, team_id: int) -> None:
    """Place the reserve of one row in a team, off standby."""
    await db.execute(
        "UPDATE driver_round_attendance SET assigned_team_id = ?, is_standby = 0 WHERE id = ?",
        (team_id, attendance_id),
    )


async def put_on_standby(db: aiosqlite.Connection, attendance_id: int) -> None:
    """Put the reserve of one row on standby."""
    await db.execute(
        "UPDATE driver_round_attendance SET is_standby = 1 WHERE id = ?", (attendance_id,)
    )


# ── What a round charged, and what followed ─────────────────────────────────────────────────────


async def set_attended(db: aiosqlite.Connection, attendance_id: int, attended: bool) -> None:
    """Record on one row whether its driver raced the round."""
    await db.execute(
        "UPDATE driver_round_attendance SET attended = ? WHERE id = ?",
        (int(attended), attendance_id),
    )


async def set_points(
    db: aiosqlite.Connection, attendance_id: int, *, awarded: int, total: int
) -> None:
    """Record on one row the points its round charged, and the driver's total as at the round."""
    await db.execute(
        """
        UPDATE driver_round_attendance
        SET points_awarded = ?, total_points_after = ?
        WHERE id = ?
        """,
        (awarded, total, attendance_id),
    )


async def note_sanction(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    driver_profile_id: int,
    kind: SanctionKind,
) -> None:
    """Note a sanction on a driver's row. A row holds two kinds at most, `sanction` and `sanction_also`: the
    kind goes to the first of the two that is free, and is not written twice.

    Noting `AUTOSACK` also clears `sack_returned_at`, so that a sack noted on a row whose earlier
    sack was answered by a return stands open again, for the return that follows it
    (`answer_sacks`)."""
    await db.execute(
        "UPDATE driver_round_attendance SET "
        "sanction = CASE WHEN sanction IS NULL THEN ?1 ELSE sanction END, "
        "sanction_also = CASE WHEN sanction IS NULL OR sanction = ?1 THEN sanction_also "
        "ELSE ?1 END, "
        "sack_returned_at = CASE WHEN ?1 = 'AUTOSACK' THEN NULL ELSE sack_returned_at END "
        "WHERE round_id = ?2 AND division_id = ?3 AND driver_profile_id = ?4",
        (kind.value, round_id, division_id, driver_profile_id),
    )


async def answer_sacks(
    db: aiosqlite.Connection, division_id: int, driver_profile_id: int, *, returned_at: str
) -> bool:
    """Mark every auto-sack of a driver still open in a division as answered by their return, at
    *returned_at*; whether there was one."""
    cursor = await db.execute(
        "UPDATE driver_round_attendance SET sack_returned_at = ? "
        "WHERE division_id = ? AND driver_profile_id = ? AND sack_returned_at IS NULL "
        "AND (sanction IS 'AUTOSACK' OR sanction_also IS 'AUTOSACK')",
        (returned_at, division_id, driver_profile_id),
    )
    return bool(cursor.rowcount)


async def cap_totals(
    db: aiosqlite.Connection,
    division_id: int,
    driver_profile_id: int,
    round_ids: Sequence[int],
    cap: int,
) -> None:
    """Hold a driver's totals at *round_ids* to *cap*, or to a lower cap they already carry."""
    marks = ",".join("?" * len(round_ids))
    await db.execute(
        "UPDATE driver_round_attendance SET total_cap = MIN(COALESCE(total_cap, ?), ?) "
        f"WHERE division_id = ? AND driver_profile_id = ? AND round_id IN ({marks})",  # noqa: S608
        (cap, cap, division_id, driver_profile_id, *round_ids),
    )


# ── The rows that go, or change hands ───────────────────────────────────────────────────────────


async def clear_round(db: aiosqlite.Connection, round_id: int) -> None:
    """Delete a round's rows, and with them the answers and the reserve placements made on them.

    For a round whose call is given up, its deadline having passed with no call standing, at
    start-up or by an amendment that took the old call down (owner, 2026-10-09: "Clear the
    answers, keep the line true", "Yes, clear them"). Any answers left were given to a call that
    no longer stands, and any placements made from them, by a deadline run meanwhile, against
    it: left, the round would charge a driver with not answering, or a reserve with not racing,
    for a check-in the log channel has said opened no attendance rows and counts nothing against
    anyone. A placement is a column of its answer's row, so it goes with it.
    """
    await db.execute("DELETE FROM driver_round_attendance WHERE round_id = ?", (round_id,))


async def keep_only(
    db: aiosqlite.Connection, round_id: int, driver_profile_ids: Sequence[int]
) -> None:
    """Delete the rows of a round but those of *driver_profile_ids*: every one, where that is empty."""
    marks = ", ".join("?" for _ in driver_profile_ids)
    await db.execute(
        "DELETE FROM driver_round_attendance WHERE round_id = ?"
        + (f" AND driver_profile_id NOT IN ({marks})" if driver_profile_ids else ""),
        (round_id, *driver_profile_ids),
    )


async def delete_rounds(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Delete every row of *round_ids*, with the answers and the pardons that hang from each."""
    marks = ",".join("?" * len(round_ids))
    await db.execute(
        f"DELETE FROM driver_round_attendance WHERE round_id IN ({marks})",  # noqa: S608
        tuple(round_ids),
    )


async def delete_drivers(db: aiosqlite.Connection, driver_profile_ids: Sequence[int]) -> None:
    """Delete every row of *driver_profile_ids*, with the answers and the pardons that hang from each."""
    marks = ",".join("?" * len(driver_profile_ids))
    await db.execute(
        f"DELETE FROM driver_round_attendance WHERE driver_profile_id IN ({marks})",  # noqa: S608
        tuple(driver_profile_ids),
    )


async def hand_over(db: aiosqlite.Connection, kept_id: int, absorbed_id: int) -> None:
    """Hand every row of the driver *absorbed_id* to the driver *kept_id*, who holds none of the same
    rounds."""
    await db.execute(
        "UPDATE driver_round_attendance SET driver_profile_id = ? WHERE driver_profile_id = ?",
        (kept_id, absorbed_id),
    )
