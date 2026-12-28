"""Attendance's settings, and the answers and messages of a round's check-in.

`AttendanceService` reads and writes `attendance_config` and `attendance_division_config`, a
round's rows in `driver_round_attendance` and its check-in messages in `rsvp_embed_messages`.
The rules of timing are here too: `validate_timing_invariant`, and `derive_checkin_deadline`,
the moment a round's check-in closes, which the image module also reads. What the module hands
core's hooks is in `attendance_hooks`, the points a round confers in `attendance_scoring`,
the sheet in `attendance_sheet` and the sanctions in `attendance_sanctions`.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from datetime import datetime, timedelta
from typing import Any

import aiosqlite

from leaguebot.attendance.models.attendance import (
    AttendanceConfig,
    AttendanceDivisionConfig,
    CheckInAnswer,
    DriverRoundAttendance,
    NO_ANSWER,
    RsvpEmbedMessage,
    SeatKind,
)
from leaguebot.attendance.services.check_in.check_in_withdrawn import check_in_withdrawn_follow_on
from leaguebot.attendance.services.settings.config_defaults import config_defaults_on
from leaguebot.attendance.services.settings.module_switch_settings import attendance_enabled_on
from leaguebot.framework.models.change import FollowOn
from leaguebot.framework.db.database import get_connection
from leaguebot.attendance.models.attendance import AttendanceWindows
from leaguebot.core.services.drivers.driver_service import profile_id_of_current_account
from leaguebot.core.services.rounds.round_moments import hours_before
from leaguebot.core.services.seasons.season_service import division_rounds_in_order_on

log = logging.getLogger(__name__)


def validate_timing_invariant(
    notice_days: int,
    last_notice_hours: int,
    deadline_hours: int,
) -> str | None:
    """The words refusing the three timings where they are out of order, or None.

    Each setting is named in words, with its hours before the race [ATT-SET-019].

    Invariants:
    - notice_days * 24 > last_notice_hours > deadline_hours
    - notice_days * 24 > deadline_hours, where last_notice_hours is 0, the sentinel meaning
      "no last notice" [ATT-SET-020]
    """
    if last_notice_hours == 0:
        if notice_days * 24 <= deadline_hours:
            return (
                f"The check-in call ({hours_before(notice_days * 24)} the race) must come before "
                f"the deadline ({hours_before(deadline_hours)} the race)."
            )
        return None
    if notice_days * 24 <= last_notice_hours:
        return (
            f"The check-in call ({hours_before(notice_days * 24)} the race) must come before "
            f"the last notice ({hours_before(last_notice_hours)} the race)."
        )
    if last_notice_hours <= deadline_hours:
        return (
            f"The last notice ({hours_before(last_notice_hours)} the race) must come before "
            f"the deadline ({hours_before(deadline_hours)} the race)."
        )
    return None


def derive_checkin_deadline(
    scheduled_at: datetime,
    deadline_hours: int,
) -> datetime:
    """The moment beyond which a round's check-in can no longer be altered.

    The round's scheduled time less the hours configured via ``attendance config
    rsvp-deadline``; a configuration of ``0`` places it at the round's own start.

    **Why this lives here and not in the image utility.** The check-in graphic draws this
    value and the embed does not, which makes it a *derived presentation* under Constitution
    XIV.7 — arithmetic over figures the bot already holds, deciding nothing. The clause admits
    it on the condition that the derivation is written in the service owning the figures, so
    the textual path can adopt the column later without a second implementation. A graphic
    that subtracted its own hours would be that second implementation.

    It is a measurement and not a decision: the module already *enforces* this deadline when
    it schedules the deadline job, and the graphic reads the result of that rule rather than
    applying one.

    This is the deadline held against **full-time** drivers. The later deadline a reserve is
    held to is carried by neither the graphic nor the embed, and is not this function's.
    """
    return scheduled_at - timedelta(hours=deadline_hours)


class RsvpOutcome(Enum):
    """What `AttendanceService.answer_rsvp_on` did with one press of a check-in button."""

    # a full-time driver, at the deadline (the round's start where it is 0)
    LOCKED_AT_DEADLINE = "locked at the deadline"
    LOCKED_ACCEPTED = "locked, accepted"  # a reserve who has accepted, at the deadline
    LOCKED_AT_START = "locked at the start"  # any other reserve, at the round's start
    UNCHANGED = "unchanged"  # the answer was already held
    RECORDED = "recorded"
    NOT_RECORDED = "not recorded"  # the write changed no row


@dataclass(frozen=True)
class RsvpAnswer:
    """The result of `AttendanceService.answer_rsvp_on`: the *outcome*, and *found*, the answer
    the driver held when it was decided (``NO_RSVP`` for a driver with no row)."""

    outcome: RsvpOutcome
    found: str


def lock_moment(
    found: str,
    *,
    is_reserve: bool,
    scheduled_at: datetime,
    deadline_hours: int,
) -> datetime:
    """The moment from which an answer is barred to a driver holding *found*: the deadline, or the
    round's start for a reserve who has not accepted. The one place the moment is chosen, so the
    lock (`rsvp_lock`) and the record of what a press was judged against can never differ."""
    deadline_at = derive_checkin_deadline(scheduled_at, deadline_hours)
    if is_reserve and found != CheckInAnswer.ACCEPTED:
        return deadline_at + timedelta(hours=deadline_hours)
    return deadline_at


def rsvp_lock(
    found: str,
    *,
    is_reserve: bool,
    now: datetime,
    scheduled_at: datetime,
    deadline_hours: int,
) -> RsvpOutcome | None:
    """The lock that bars an answer given at *now* to a call whose driver holds *found*, else None.

    The lock rules [ATT-ANS-010], in the order they are applied, each before
    the answer held is compared:

    - a full-time driver is locked at the deadline (``LOCKED_AT_DEADLINE``);
    - a reserve who has accepted is locked at the deadline (``LOCKED_ACCEPTED``);
    - any other reserve is locked at the round's start (``LOCKED_AT_START``);
    - a deadline of 0 puts the deadline at the round's start.
    """
    locks_at = lock_moment(
        found, is_reserve=is_reserve, scheduled_at=scheduled_at, deadline_hours=deadline_hours
    )
    if now < locks_at:
        return None
    if not is_reserve:
        return RsvpOutcome.LOCKED_AT_DEADLINE
    return RsvpOutcome.LOCKED_ACCEPTED if found == CheckInAnswer.ACCEPTED else RsvpOutcome.LOCKED_AT_START


async def windows_on(db: aiosqlite.Connection) -> AttendanceWindows:
    """The check-in's three lead times as the league has them, read on *db*: the stored row's, or
    the schema's own column defaults where none is stored, writing nothing."""
    columns = ("rsvp_notice_days", "rsvp_last_notice_hours", "rsvp_deadline_hours")
    row = await (await db.execute(f"SELECT {', '.join(columns)} FROM attendance_config LIMIT 1")).fetchone()
    if row is not None:
        found = {column: int(row[column]) for column in columns}
    else:
        found = {name: int(value) for name, value in (await config_defaults_on(db, columns)).items()}
    return AttendanceWindows(
        notice_days=found["rsvp_notice_days"],
        last_notice_hours=found["rsvp_last_notice_hours"],
        deadline_hours=found["rsvp_deadline_hours"],
    )


async def windows_if_on(db: aiosqlite.Connection) -> AttendanceWindows | None:
    """`windows_on`, or None where attendance is off: a league without it has no check-in to lose
    or to be inside the window of."""
    return await windows_on(db) if await attendance_enabled_on(db) else None


#: The name attendance keeps its lead times under in what its part of an amendment's judgement
#: keeps, which core stores as it is given and hands back (`amendment_judged`, `round_armed`).
WINDOWS_KEPT = "attendance_windows"


def windows_kept(kept: Mapping[str, Any]) -> AttendanceWindows | None:
    """The lead times attendance's part of an amendment's judgement kept, in what core hands back
    as *kept*, or None where it kept none: attendance off, or a record made before they were kept."""
    stored = kept.get(WINDOWS_KEPT)
    return AttendanceWindows(**stored) if stored is not None else None


class AttendanceService:
    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    # ── League-level config ────────────────────────────────────────────────

    async def get_config(self) -> AttendanceConfig | None:
        async with get_connection(self._db_path) as db:
            cursor = await db.execute("SELECT * FROM attendance_config")
            row = await cursor.fetchone()
        if row is None:
            return None
        return AttendanceConfig(
            module_enabled=bool(row["module_enabled"]),
            rsvp_notice_days=row["rsvp_notice_days"],
            rsvp_last_notice_hours=row["rsvp_last_notice_hours"],
            rsvp_deadline_hours=row["rsvp_deadline_hours"],
            no_rsvp_penalty=row["no_rsvp_penalty"],
            absent_penalty=row["absent_penalty"],
            no_show_penalty=row["no_show_penalty"],
            autoreserve_threshold=row["autoreserve_threshold"],
            autosack_threshold=row["autosack_threshold"],
        )

    async def get_config_or_defaults(self) -> AttendanceConfig:
        """The stored configuration, or the packaged defaults where none is stored, writing nothing.

        The defaults are the schema's own column defaults, read from it, so that the module
        keeps one copy of them: the row the module's switch-on writes leaves them to the schema.
        A read hook uses this, so that a read never creates the row.
        """
        existing = await self.get_config()
        if existing is not None:
            return existing
        async with get_connection(self._db_path) as db:
            defaults = await config_defaults_on(db)

        def _int(column: str) -> int:
            return int(defaults[column])

        def _nullable(column: str) -> int | None:
            value = defaults[column]
            return None if value is None else int(value)

        return AttendanceConfig(
            module_enabled=bool(_int("module_enabled")),
            rsvp_notice_days=_int("rsvp_notice_days"),
            rsvp_last_notice_hours=_int("rsvp_last_notice_hours"),
            rsvp_deadline_hours=_int("rsvp_deadline_hours"),
            no_rsvp_penalty=_int("no_rsvp_penalty"),
            absent_penalty=_int("absent_penalty"),
            no_show_penalty=_int("no_show_penalty"),
            autoreserve_threshold=_nullable("autoreserve_threshold"),
            autosack_threshold=_nullable("autosack_threshold"),
        )

    async def switch_off_on(self, db: aiosqlite.Connection) -> tuple[bool, FollowOn | None]:
        """Turn the module off on *db* without committing, and say whether it was on, with the
        follow-on to ask once the save is through where it was: the withdrawal of the check-in
        calls still standing (`check_in_withdrawn_follow_on`), naming the cascade's command in
        its log line. The cascade has results ask it as given; the plain switch-off asks one of
        its own in a step, naming its own command, and drops this one.

        The flag goes down; the settings row, with its timings, penalties and thresholds, and
        every division's check-in and attendance channels are kept for the switch-on (Principle
        X.6). Only each division's attendance-sheet message id is cleared: it names a message
        the module posted, which is not configuration (Principle X rule 6), so a sheet is
        posted afresh once the module is back rather than replacing one from before. It writes on the
        caller's connection so that a change which turns attendance off along with something
        else saves both in one go: the plain `/module disable attendance` and the cascade from
        turning Results & Standings off both use it.
        """
        was_on = await attendance_enabled_on(db)
        await db.execute("UPDATE attendance_config SET module_enabled = 0")
        await db.execute("UPDATE attendance_division_config SET attendance_message_ids = NULL")
        return was_on, (check_in_withdrawn_follow_on() if was_on else None)

    # ── Division-level config ──────────────────────────────────────────────

    async def get_division_config(self, division_id: int) -> AttendanceDivisionConfig | None:
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT * FROM attendance_division_config WHERE division_id = ?",
                (division_id,),
            )
            row = await cursor.fetchone()
        if row is None:
            return None
        return AttendanceDivisionConfig(
            division_id=row["division_id"],
            rsvp_channel_id=row["rsvp_channel_id"],
            attendance_channel_id=row["attendance_channel_id"],
            attendance_message_ids=(
                json.loads(row["attendance_message_ids"])
                if row["attendance_message_ids"] else None
            ),
        )

    # ── driver_round_attendance CRUD ───────────────────────────────────────

    @staticmethod
    async def bulk_insert_attendance_rows_on(
        db: aiosqlite.Connection,
        round_id: int,
        division_id: int,
        seats: Mapping[int, SeatKind],
    ) -> None:
        """Insert NO_RSVP rows for every driver in *seats*, each recording the seat it maps to
        (ignore if already exists) on *db*, committing nothing: the call's record writes its rows
        in the save that marks the posting job done. A row kept from an earlier call keeps the
        seat it was opened with; the check-in's deadline takes the seat again."""
        await db.executemany(
            """
            INSERT OR IGNORE INTO driver_round_attendance
                (round_id, division_id, driver_profile_id, seat_kind)
            VALUES (?, ?, ?, ?)
            """,
            [(round_id, division_id, dp_id, kind.value) for dp_id, kind in seats.items()],
        )

    @staticmethod
    async def upsert_rsvp_status_on(
        db: aiosqlite.Connection,
        round_id: int,
        division_id: int,
        driver_profile_id: int,
        status: str,
        *,
        now: datetime,
        is_reserve: bool,
    ) -> bool:
        """Record *status* for one driver of one round on *db*, and manage accepted_at with it.

        Nothing is committed: the bulk-set change's save writes every entry of a paste and commits
        them once.

        - Transitioning TO 'ACCEPTED': set accepted_at to *now*.
        - Re-accepting after a non-ACCEPTED status: reset accepted_at to *now*.
        - Transitioning AWAY from 'ACCEPTED': set accepted_at to NULL.

        Returns whether a row now carries the answer, so that the bulk-set form lists as applied
        only what was saved, rather than assume the write landed.

        **It inserts, and that is the point** (issue #209). This was two bare ``UPDATE``
        statements despite its name, so a driver holding no ``driver_round_attendance`` row
        had their answer discarded in silence while the button handler thanked them for it.
        Only ``bulk_insert_attendance_rows_on`` creates those rows and only the check-in call's
        record calls it, against the roster as it stood when the call was posted — so a driver
        assigned, moved or confirmed into the division afterwards has none, and pressing a
        button was the one way they could ever get one.

        The insert belongs here rather than on the paths that place a driver. A press reaches the
        same write through ``answer_rsvp_on`` (by way of ``_write_answer``), which has established
        everything the row needs — the driver holds a confirmed placement in this division, the
        round exists, and the answer is inside the lock — so the fact arrives at the press and
        nowhere earlier; the test-mode bulk-set form is this method's caller.
        Seeding rows from ``assign_on``, ``move_on`` and the mid-season confirmation
        instead would put the same work in three places, each having to decide for itself which
        of the division's rounds have a call standing, and any placement route added later would
        reopen the hole.

        A row created here is written carrying the answered status in one statement, never
        created as NO_RSVP and then updated: the intermediate state has no reader, and
        ``accepted_at`` follows the ordinary rule above rather than a special case of it.
        Every other column takes the same default ``bulk_insert_attendance_rows_on`` gives it, and
        the seat the row records is the one *is_reserve* names, the seat the driver holds as the
        answer is written: a row this opens is a record of the seat at the press, which the
        check-in's deadline takes again, and an answer to a row already open leaves its kind.
        """
        accepted_at = now.isoformat() if status == CheckInAnswer.ACCEPTED else None
        return await AttendanceService._write_answer(
            db, round_id, division_id, driver_profile_id, status, accepted_at,
            answered_at=now, judged_against=None, seat_kind=_seat_kind_of(is_reserve),
        )

    @staticmethod
    async def _write_answer(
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
        """Write one driver's answer on *db* without committing, and say whether a row holds it.

        The one statement `upsert_rsvp_status_on` and `answer_rsvp_on` share, so the row an answer
        opens and the `accepted_at` it carries are decided in one place. The caller commits.

        Where the write changed a row, the answer is appended to the row's history
        (`check_in_answers`) in the same save, so the standing answer and the record of it are
        never written apart: *answered_at* is the moment it was given, and *judged_against* the
        lock moment (`lock_moment`) the press was compared with, None for a test-mode form entry,
        which no lock judges. That moment is a record of the judgement made, not a copy to keep in
        step with the deadline. A write that changed no row appends nothing.

        *seat_kind* is written where the answer opens the row, the seat the driver holds as it is
        given; the update of a row already open sets the answer and `accepted_at` alone, so an
        answer never overwrites the seat a row records. A press that was
        refused is kept by `_keep_refused_on`, which this does not call.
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

    @staticmethod
    async def _keep_refused_on(
        db: aiosqlite.Connection,
        round_id: int,
        division_id: int,
        driver_profile_id: int,
        status: str,
        *,
        answered_at: datetime,
        judged_against: datetime,
        refused: RsvpOutcome,
    ) -> None:
        """Keep a press that was refused in the row's history on *db* without committing, as
        *refused*: the outcome's name, the lock it met or ``UNCHANGED``.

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
                status, answered_at.isoformat(), refused.name, judged_against.isoformat(),
                round_id, division_id, driver_profile_id,
            ),
        )

    @staticmethod
    async def answer_rsvp_on(
        db: aiosqlite.Connection,
        round_id: int,
        division_id: int,
        driver_profile_id: int,
        status: str,
        *,
        now: datetime,
        scheduled_at: datetime,
        deadline_hours: int,
        is_reserve: bool,
    ) -> RsvpAnswer:
        """Decide one press of a check-in button and, where it stands, write it, on *db*.

        The answer the driver holds is read, the lock rules (`rsvp_lock`) applied against *now*,
        the moment the button was pressed and not the moment the answer's turn comes (Constitution
        XIII), and the new answer written, all on the caller's connection and commit: the answer's
        job runs this in its save, one change at a time, so a second press waits for the first and
        decides on the answer the first left (#482, F1). That is what keeps an accepted reserve
        locked at the deadline whatever presses follow (F2).

        Past the locks, an answer equal to *status* is ``UNCHANGED`` and the answer is not
        written, so a reserve's ``accepted_at`` stays as it was. Otherwise it is written, with
        ``accepted_at`` set from *now* by `upsert_rsvp_status_on`'s rule, and ``RECORDED`` or,
        where the write changed no row, ``NOT_RECORDED``. Nothing is committed; every Discord call
        is the job's after, so the lock is held for the database alone.

        **A press refused here is kept**, a lock and an ``UNCHANGED`` alike, in the history
        (`_keep_refused_on`) with the moment pressed and the lock moment judged against, whatever
        the answer held. This is the one place the lock is judged, and the change's check does not
        judge it before: a press the check refused would never reach here to be kept.
        """
        cursor = await db.execute(
            """
            SELECT rsvp_status FROM driver_round_attendance
             WHERE round_id = ? AND division_id = ? AND driver_profile_id = ?
            """,
            (round_id, division_id, driver_profile_id),
        )
        row = await cursor.fetchone()
        found: str = row["rsvp_status"] if row is not None else NO_ANSWER
        judged = lock_moment(
            found, is_reserve=is_reserve, scheduled_at=scheduled_at, deadline_hours=deadline_hours
        )
        locked = rsvp_lock(
            found, is_reserve=is_reserve, now=now, scheduled_at=scheduled_at,
            deadline_hours=deadline_hours,
        )
        refused = locked if locked is not None else (
            RsvpOutcome.UNCHANGED if found == status else None
        )
        if refused is not None:
            await AttendanceService._keep_refused_on(
                db, round_id, division_id, driver_profile_id, status,
                answered_at=now, judged_against=judged, refused=refused,
            )
            return RsvpAnswer(refused, found)
        accepted_at = now.isoformat() if status == CheckInAnswer.ACCEPTED else None
        recorded = await AttendanceService._write_answer(
            db, round_id, division_id, driver_profile_id, status, accepted_at,
            answered_at=now, judged_against=judged, seat_kind=_seat_kind_of(is_reserve),
        )
        return RsvpAnswer(RsvpOutcome.RECORDED if recorded else RsvpOutcome.NOT_RECORDED, found)

    async def get_attendance_rows(
        self,
        round_id: int,
        division_id: int,
    ) -> list[DriverRoundAttendance]:
        """Return all DRA rows for a (round, division) pair."""
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT * FROM driver_round_attendance WHERE round_id = ? AND division_id = ?",
                (round_id, division_id),
            )
            rows = await cursor.fetchall()
        return [_dra_from_row(r) for r in rows]

    async def driver_profile_id_for_account(self, discord_user_id: int) -> int | None:
        """The id of the driver profile whose current account is *discord_user_id*, or None.

        What the test-mode bulk-set form reads an entry's id by; a profile is matched on its
        number so that an id stored as text still finds it.
        """
        return await profile_id_of_current_account(self._db_path, discord_user_id)

    async def get_attendance_row_for_driver(
        self,
        round_id: int,
        division_id: int,
        driver_profile_id: int,
    ) -> DriverRoundAttendance | None:
        """Return the DRA row for a specific driver, or None if not found."""
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                """
                SELECT * FROM driver_round_attendance
                 WHERE round_id = ? AND division_id = ? AND driver_profile_id = ?
                """,
                (round_id, division_id, driver_profile_id),
            )
            row = await cursor.fetchone()
        return _dra_from_row(row) if row is not None else None

    # ── rsvp_embed_messages CRUD ───────────────────────────────────────────

    @staticmethod
    async def insert_embed_message_on(
        db: aiosqlite.Connection,
        round_id: int,
        division_id: int,
        message_id: str,
        channel_id: str,
        *,
        posted_at: datetime,
    ) -> None:
        """Store (or replace) the RSVP embed message IDs for a (round, division) pair on *db*,
        committing nothing, the call posted at *posted_at*: the call's record is saved with the
        mark of the job that posted it. A call replacing one recorded for the pair takes its record
        in this one statement, its last notice and distribution announcement cleared: they were
        the earlier call's, and the new one has none yet."""
        await db.execute(
            """
            INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id, posted_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(round_id, division_id)
            DO UPDATE SET message_id = excluded.message_id,
                          channel_id = excluded.channel_id,
                          posted_at  = excluded.posted_at,
                          last_notice_msg_ids = NULL,
                          last_notice_channel_id = NULL,
                          distribution_msg_ids = NULL,
                          distribution_channel_id = NULL,
                          deadline_run_at = NULL
            """,
            (round_id, division_id, message_id, channel_id,
             posted_at.isoformat()),
        )

    async def get_embed_message(
        self,
        round_id: int,
        division_id: int,
    ) -> RsvpEmbedMessage | None:
        """Return the embed message row for a (round, division) pair, or None."""
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT * FROM rsvp_embed_messages WHERE round_id = ? AND division_id = ?",
                (round_id, division_id),
            )
            row = await cursor.fetchone()
        return _rem_from_row(row) if row is not None else None

    async def get_all_embed_messages(self) -> list[RsvpEmbedMessage]:
        """Return all rsvp_embed_messages rows unconditionally.

        Locking is enforced at interaction time, not at view re-arm time.
        """
        async with get_connection(self._db_path) as db:
            cursor = await db.execute("SELECT * FROM rsvp_embed_messages")
            rows = await cursor.fetchall()
        return [_rem_from_row(r) for r in rows]

    async def get_current_embed_message(self, division_id: int) -> RsvpEmbedMessage | None:
        """The call *division_id*'s check-in is at: the earliest whose deadline has not run.

        Where every standing call's deadline has run, the latest of them; where none stands,
        None. A deadline marks its call (`deadline_run_at`) when it writes its distribution, whatever
        becomes of its announcement; the restart's catch-up of a missed deadline reads the same
        mark (#429), and the two must agree.

        A division can hold more than one call. Each stands until 24 hours after its own round
        (#425), so two rounds close together — a double-header — stand side by side, and "the
        division's call" is no longer the only row it holds.
        """
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT * FROM rsvp_embed_messages WHERE division_id = ?", (division_id,)
            )
            held = [_rem_from_row(r) for r in await cursor.fetchall()]
            scheduled = {
                each.id: each.scheduled_at for each in await division_rounds_in_order_on(db, division_id)
            }
        calls = sorted(
            (call for call in held if call.round_id in scheduled),
            key=lambda call: (scheduled[call.round_id], call.round_id),
        )
        still_open = [call for call in calls if call.deadline_run_at is None]
        if still_open:
            return still_open[0]
        return calls[-1] if calls else None

    @staticmethod
    async def update_embed_last_notice_msg_on(
        db: aiosqlite.Connection,
        round_id: int,
        division_id: int,
        msg_ids: list[int],
        channel_id: str | None = None,
    ) -> None:
        """Store every message of this round's last-notice ping on *db*, committing nothing:
        the last notice's record is saved with the mark of the job that posted it."""
        await db.execute(
            "UPDATE rsvp_embed_messages SET last_notice_msg_ids = ?, last_notice_channel_id = ?"
            " WHERE round_id = ? AND division_id = ?",
            (json.dumps(msg_ids), channel_id, round_id, division_id),
        )

    @staticmethod
    async def update_embed_distribution_msg_on(
        db: aiosqlite.Connection,
        round_id: int,
        division_id: int,
        msg_ids: list[int],
        channel_id: str | None = None,
    ) -> None:
        """Store every message of the reserve distribution announcement on *db*, committing nothing:
        the announcement's record is saved with the mark of the job that posted it."""
        await db.execute(
            "UPDATE rsvp_embed_messages SET distribution_msg_ids = ?, distribution_channel_id = ?"
            " WHERE round_id = ? AND division_id = ?",
            (json.dumps(msg_ids), channel_id, round_id, division_id),
        )


def _seat_kind_of(is_reserve: bool) -> SeatKind:
    """The seat a row an answer opens records: the Reserve team's, or a named team's."""
    return SeatKind.RESERVE if is_reserve else SeatKind.FULL_TIME


def _dra_from_row(row: aiosqlite.Row) -> DriverRoundAttendance:
    return DriverRoundAttendance(
        id=row["id"],
        round_id=row["round_id"],
        division_id=row["division_id"],
        driver_profile_id=row["driver_profile_id"],
        seat_kind=SeatKind(row["seat_kind"]),
        rsvp_status=row["rsvp_status"],
        accepted_at=row["accepted_at"],
        assigned_team_id=row["assigned_team_id"],
        is_standby=bool(row["is_standby"]),
        attended=bool(row["attended"]) if row["attended"] is not None else None,
        points_awarded=row["points_awarded"],
        total_points_after=row["total_points_after"],
    )


def _rem_from_row(row: aiosqlite.Row) -> RsvpEmbedMessage:
    return RsvpEmbedMessage(
        id=row["id"],
        round_id=row["round_id"],
        division_id=row["division_id"],
        message_id=row["message_id"],
        channel_id=row["channel_id"],
        posted_at=row["posted_at"],
        last_notice_msg_ids=(
            json.loads(row["last_notice_msg_ids"]) if row["last_notice_msg_ids"] else None
        ),
        distribution_msg_ids=(
            json.loads(row["distribution_msg_ids"]) if row["distribution_msg_ids"] else None
        ),
        last_notice_channel_id=row["last_notice_channel_id"],
        distribution_channel_id=row["distribution_channel_id"],
        deadline_run_at=row["deadline_run_at"],
    )
