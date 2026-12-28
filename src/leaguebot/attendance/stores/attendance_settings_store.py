"""Every write to what the league sets of attendance: its one row (`attendance_config`), and each division's
(`attendance_division_config`), which also holds where the division's live sheet stands.
"""
from __future__ import annotations

import json
from collections.abc import Sequence

import aiosqlite

#: The columns of `attendance_config` a manager sets: the only names `set_setting` writes.
SETTING_COLUMNS: frozenset[str] = frozenset({
    "rsvp_notice_days", "rsvp_last_notice_hours", "rsvp_deadline_hours", "no_rsvp_penalty",
    "absent_penalty", "no_show_penalty", "autoreserve_threshold", "autosack_threshold",
})


async def switch_on(db: aiosqlite.Connection) -> None:
    """Raise the module's flag. The packaged values are the column defaults of `attendance_config`, held once
    there: a first switch-on inserts the row naming only the flag, so the eight settings take the schema's
    defaults; a row already kept is left as it is and only its flag is raised."""
    await db.execute(
        "INSERT INTO attendance_config (id, module_enabled) VALUES (1, 1) "
        "ON CONFLICT(id) DO UPDATE SET module_enabled = 1"
    )


async def switch_off(db: aiosqlite.Connection) -> None:
    """Lower the module's flag, and nothing else."""
    await db.execute("UPDATE attendance_config SET module_enabled = 0")


async def set_setting(db: aiosqlite.Connection, column: str, value: int | None) -> None:
    """Write one of the eight settings, None where it is a limit switched off."""
    if column not in SETTING_COLUMNS:
        raise ValueError(f"{column!r} is not an attendance setting")
    await db.execute(f"UPDATE attendance_config SET {column} = ?", (value,))  # noqa: S608


async def set_check_in_channel(
    db: aiosqlite.Connection, division_id: int, channel_id: int | None
) -> None:
    """Set a division's check-in channel, None clearing it, naming only that column."""
    await db.execute(
        "INSERT INTO attendance_division_config (division_id, rsvp_channel_id) "
        "VALUES (?, ?) "
        "ON CONFLICT(division_id) DO UPDATE SET rsvp_channel_id = excluded.rsvp_channel_id",
        (division_id, None if channel_id is None else str(channel_id)),
    )


async def set_sheet_channel(
    db: aiosqlite.Connection, division_id: int, channel_id: int | None
) -> None:
    """Set the channel a division's sheet is posted in, None clearing it, naming only that column."""
    await db.execute(
        "INSERT INTO attendance_division_config (division_id, attendance_channel_id) "
        "VALUES (?, ?) "
        "ON CONFLICT(division_id) DO UPDATE SET "
        "attendance_channel_id = excluded.attendance_channel_id",
        (division_id, None if channel_id is None else str(channel_id)),
    )


async def record_sheet(
    db: aiosqlite.Connection, division_id: int, message_ids: Sequence[int], channel_id: int
) -> None:
    """Record every message of a division's live sheet, and the channel they were posted in."""
    await db.execute(
        "UPDATE attendance_division_config SET attendance_message_ids = ?, "
        "attendance_message_channel_id = ? WHERE division_id = ?",
        (json.dumps(list(message_ids)), str(channel_id), division_id),
    )


async def forget_sheets(db: aiosqlite.Connection) -> None:
    """Forget every division's live sheet, so that the next is posted afresh and replaces none. The channels
    are kept."""
    await db.execute("UPDATE attendance_division_config SET attendance_message_ids = NULL")


async def delete_divisions(db: aiosqlite.Connection, division_ids: Sequence[int]) -> None:
    """Delete the settings of *division_ids*."""
    marks = ",".join("?" * len(division_ids))
    await db.execute(
        f"DELETE FROM attendance_division_config WHERE division_id IN ({marks})",  # noqa: S608
        tuple(division_ids),
    )
