"""Every write to what the league sets of signups, and to the copy a season keeps of it: the module's switch
(`server_configs.signup_module_enabled`), the two question settings (`signup_module_settings`), the time
slots (`signup_availability_slots`) and the season's copy (`season_signup_config`).

The signup channel is set beside the window's state, in `signup_window_store`.
"""
from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime

import aiosqlite

from leaguebot.signup.models.signup_module import AvailabilitySlot, SignupModuleSettings


async def set_module_enabled(db: aiosqlite.Connection, enabled: bool) -> None:
    """Raise or lower the module's switch, and nothing else."""
    await db.execute("UPDATE server_configs SET signup_module_enabled = ?", (int(enabled),))


async def save_settings(db: aiosqlite.Connection, settings: SignupModuleSettings) -> None:
    """Save the two question settings, whether or not the league had saved any."""
    await db.execute(
        "INSERT INTO signup_module_settings "
        "(id, time_type, time_image_required) VALUES (1, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET "
        "time_type = excluded.time_type, "
        "time_image_required = excluded.time_image_required",
        (settings.time_type, int(settings.time_image_required)),
    )


async def add_slot(db: aiosqlite.Connection, day_of_week: int, time_hhmm: str) -> None:
    """Add a time slot."""
    await db.execute(
        "INSERT INTO signup_availability_slots (day_of_week, time_hhmm) VALUES (?, ?)",
        (day_of_week, time_hhmm),
    )


async def remove_slot(db: aiosqlite.Connection, day_of_week: int, time_hhmm: str) -> bool:
    """Remove a time slot; whether it was there to remove."""
    removed = await db.execute(
        "DELETE FROM signup_availability_slots WHERE day_of_week = ? AND time_hhmm = ?",
        (day_of_week, time_hhmm),
    )
    return removed.rowcount != 0


async def keep_season_settings(
    db: aiosqlite.Connection, season_id: int, settings: SignupModuleSettings, *, now: datetime
) -> None:
    """Keep *settings* with *season_id*, stamped *now*, in place of those it had. Its time slots, which are
    kept apart (`keep_season_slots`), are left as they stand."""
    await db.execute(
        "INSERT INTO season_signup_config "
        "(season_id, time_type, time_image_required, captured_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(season_id) DO UPDATE SET "
        "time_type = excluded.time_type, "
        "time_image_required = excluded.time_image_required, "
        "captured_at = excluded.captured_at",
        (season_id, settings.time_type, int(settings.time_image_required), now.isoformat()),
    )


async def keep_season_slots(
    db: aiosqlite.Connection, season_id: int, slots: Iterable[AvailabilitySlot]
) -> None:
    """Keep *slots* with *season_id*'s copy of its signup configuration. The copy was made as the
    configuration was confirmed (`keep_season_settings`); a season that holds none is left without one."""
    kept = [
        {"slot_id": slot.slot_id, "day_of_week": slot.day_of_week, "time_hhmm": slot.time_hhmm}
        for slot in slots
    ]
    await db.execute(
        "UPDATE season_signup_config SET slots_json = ? WHERE season_id = ?",
        (json.dumps(kept), season_id),
    )


async def delete_season_settings(db: aiosqlite.Connection, season_id: int) -> None:
    """Delete the copy *season_id* keeps."""
    await db.execute("DELETE FROM season_signup_config WHERE season_id = ?", (season_id,))
