"""Every write to the signups drivers submitted (`signup_records`), each kept for good with its season.

An account may hold several, in one season or more: which one a caller means is the caller's to say, but
for the two that act on the latest, `set_lap_total` and `withdraw_approval`.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from typing import Any

import aiosqlite

from leaguebot.framework.db.database import inserted_id
from leaguebot.signup.models.signup_module import SignupRecord


def _answers(record: SignupRecord) -> tuple[Any, ...]:
    """What *record* answered, as the columns the two writes below set, in their order."""
    return (
        record.discord_username,
        record.server_display_name,
        record.nationality,
        record.platform,
        record.platform_id,
        json.dumps(record.availability_slot_ids),
        record.driver_type,
        json.dumps(record.preferred_teams),
        record.preferred_teammate,
        json.dumps(record.lap_times),
        record.notes,
    )


async def insert_record(
    db: aiosqlite.Connection,
    record: SignupRecord,
    *,
    season_id: int | None,
    window_id: int | None,
    now: datetime,
) -> int:
    """Keep *record* as a new signup of *season_id*, made at *now* through the window *window_id*; its id."""
    cursor = await db.execute(
        """
        INSERT INTO signup_records
            (season_id, window_id, discord_user_id, discord_username,
             server_display_name, nationality, platform, platform_id,
             availability_slot_ids, driver_type, preferred_teams,
             preferred_teammate, lap_times_json, notes, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (season_id, window_id, record.discord_user_id, *_answers(record), now.isoformat()),
    )
    return inserted_id(cursor)


async def update_record(db: aiosqlite.Connection, record: SignupRecord) -> None:
    """Correct the answers of the signup *record* is, by its id: its season, its window and whether it was
    approved stand."""
    await db.execute(
        """
        UPDATE signup_records SET
            discord_username = ?, server_display_name = ?, nationality = ?,
            platform = ?, platform_id = ?, availability_slot_ids = ?,
            driver_type = ?, preferred_teams = ?, preferred_teammate = ?,
            lap_times_json = ?, notes = ?
        WHERE id = ?
        """,
        (*_answers(record), record.id),
    )


async def approve_record(db: aiosqlite.Connection, record_id: int) -> None:
    """Mark one signup approved."""
    await db.execute("UPDATE signup_records SET approved = 1 WHERE id = ?", (record_id,))


async def withdraw_approval(db: aiosqlite.Connection, accounts: Sequence[str]) -> None:
    """Withdraw the approval of the latest approved signup made under any of *accounts*, which name one
    driver and are never empty. The signup is kept."""
    await db.execute(
        "UPDATE signup_records SET approved = 0 WHERE id = ("
        "  SELECT id FROM signup_records WHERE approved = 1"
        f"  AND discord_user_id IN ({', '.join('?' * len(accounts))})"
        "  ORDER BY id DESC LIMIT 1)",
        tuple(accounts),
    )


async def set_lap_total(
    db: aiosqlite.Connection, discord_user_id: str, total_ms: int | None
) -> None:
    """Store *total_ms*, the sum of a driver's signup lap times, on their latest signup. The seeding value
    a placement is made from."""
    await db.execute(
        "UPDATE signup_records SET total_lap_ms = ? WHERE id = ("
        "  SELECT id FROM signup_records WHERE discord_user_id = ?"
        "  ORDER BY id DESC LIMIT 1)",
        (total_ms, discord_user_id),
    )


async def delete_season_records(db: aiosqlite.Connection, season_id: int) -> None:
    """Delete every signup of *season_id*."""
    await db.execute("DELETE FROM signup_records WHERE season_id = ?", (season_id,))
