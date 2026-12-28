"""Every write to the record of what was changed, by whom and when (`audit_entries`). An entry is written
once, and never changed or deleted.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import aiosqlite


async def record_entry(
    db: aiosqlite.Connection,
    *,
    actor_id: int,
    actor_name: str,
    division_id: int | None,
    change_type: str,
    old_value: Any,
    new_value: Any,
    now: datetime,
) -> None:
    """Record a change made at *now*, its values before and after written as JSON with sorted keys."""
    await db.execute(
        "INSERT INTO audit_entries "
        "(actor_id, actor_name, division_id, change_type, old_value, new_value, timestamp) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            actor_id,
            actor_name,
            division_id,
            change_type,
            json.dumps(old_value, sort_keys=True),
            json.dumps(new_value, sort_keys=True),
            now.isoformat(),
        ),
    )
