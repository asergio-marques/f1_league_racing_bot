"""Dataclasses for the Attendance Module."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Final

#: The kinds of attendance's four check-in changes. Core names none of them: attendance asks for
#: each itself and reads what is still unfinished of each for its own steps of `/test-mode
#: advance`.
CHECK_IN_CALL = "attendance.check_in.call"
CHECK_IN_LAST_NOTICE = "attendance.check_in.last_notice"
CHECK_IN_DEADLINE = "attendance.check_in.deadline"
CHECK_IN_CLEAN_UP = "attendance.check_in.clean_up"


class CheckInAnswer(str, Enum):
    """The three answers a driver gives a check-in call, as `rsvp_status` and
    `check_in_answers.answer` record them.

    Written twice, in the history column's CHECK list and here; a test ties the two. A driver
    who has not answered holds `NO_ANSWER` instead, which is no answer and so no member. The
    `str` mixin keeps a member equal to, and hashing as, the plain word the row holds.
    """

    ACCEPTED = "ACCEPTED"
    TENTATIVE = "TENTATIVE"
    DECLINED = "DECLINED"


#: What `rsvp_status` holds before a driver has answered. Kept apart from `CheckInAnswer`, which
#: is the three answers a driver can give.
NO_ANSWER: Final = "NO_RSVP"


class SanctionKind(str, Enum):
    """The two sanctions the points limits apply, as `driver_round_attendance.sanction` records them.

    Written twice, in the column's CHECK list and here; a test ties the two. The value is what
    the row keeps, and the sheet marks a driver by it (`attendance_sheet`).
    """

    AUTORESERVE = "AUTORESERVE"
    AUTOSACK = "AUTOSACK"


class SeatKind(str, Enum):
    """The seat a driver held in the division for a round, as `driver_round_attendance.seat_kind`
    records it.

    Written twice, in the column's CHECK list and here; a test ties the two. The row records it
    when it is opened (by the call's roster, or by the driver's own answer for one placed after the
    call) and takes it once more at the check-in's deadline, so it is a record of the seat as
    settled there, never a copy kept in step with the seats. `FULL_TIME` is a seat in a named
    team, `RESERVE` one in the division's Reserve team, and `NOT_SEATED` is for a driver called to
    the round who held no seat in it by the deadline. Scoring goes by it, never by the seats held
    now.
    """

    FULL_TIME = "FULL_TIME"
    RESERVE = "RESERVE"
    NOT_SEATED = "NOT_SEATED"


class PardonType(str, Enum):
    """The three penalties a pardon can waive, as `attendance_pardons.pardon_type` records them.

    Written twice, in the column's CHECK list and here; a test ties the two. Results keeps its
    own copy of the three words, and the label a manager reads for each (it may not import
    attendance's models); a test ties its copy to the column's list.
    """

    NO_RSVP = "NO_RSVP"
    ABSENT = "ABSENT"
    NO_SHOW = "NO_SHOW"


@dataclass(frozen=True)
class AttendanceWindows:
    """The three check-in lead times, as `attendance_config` stores them."""

    notice_days: int
    last_notice_hours: int
    deadline_hours: int


@dataclass
class AttendanceConfig:
    module_enabled: bool
    rsvp_notice_days: int
    rsvp_last_notice_hours: int
    rsvp_deadline_hours: int
    no_rsvp_penalty: int
    absent_penalty: int
    no_show_penalty: int
    autoreserve_threshold: int | None
    autosack_threshold: int | None


@dataclass
class AttendanceDivisionConfig:
    division_id: int
    rsvp_channel_id: str | None
    attendance_channel_id: str | None
    #: Every message the live sheet stands in, in order.
    attendance_message_ids: list[int] | None


@dataclass
class DriverRoundAttendance:
    id: int
    round_id: int
    division_id: int
    driver_profile_id: int
    seat_kind: SeatKind     # The seat held for the round, as settled at the deadline
    rsvp_status: str        # `NO_ANSWER`, or a `CheckInAnswer`'s value
    accepted_at: str | None
    assigned_team_id: int | None
    is_standby: bool
    attended: bool | None   # None until results submitted
    points_awarded: int | None      # Net points after pardons; set at finalization
    total_points_after: int | None  # The driver's division total as at this round (#238)


@dataclass
class RsvpEmbedMessage:
    id: int
    round_id: int
    division_id: int
    message_id: str
    channel_id: str
    posted_at: str
    #: Every message the last notice and the reserve announcement each stand in, in order.
    last_notice_msg_ids: list[int] | None = None
    distribution_msg_ids: list[int] | None = None
    #: The channel each of the two was posted in, which may not be the call's: the division's
    #: check-in channel is read when they are posted, and may have moved since the call.
    last_notice_channel_id: str | None = None
    distribution_channel_id: str | None = None
    #: When the call's deadline ran (its distribution was written), apart from the announcement it
    #: posts: a deadline whose announcement was discarded has still run, and is not run again.
    deadline_run_at: str | None = None
