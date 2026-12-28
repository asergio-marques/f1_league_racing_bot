"""Every write to the confirmations standing open (`open_confirmations`), one row to each: what the next start
records as lapsed.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from typing import Any

import aiosqlite

_CLEAR = "DELETE FROM open_confirmations"


async def record_open(db: aiosqlite.Connection, confirmation: Mapping[str, Any]) -> None:
    """Record a confirmation as open: its token, the member it names, what it asks and the detail beneath."""
    await db.execute(
        "INSERT OR REPLACE INTO open_confirmations "
        "(token, member_named, member_id, what, detail) VALUES (?, ?, ?, ?, ?)",
        (
            confirmation["token"],
            confirmation["member_named"],
            int(confirmation["member_id"]),
            confirmation["what"],
            confirmation["detail"],
        ),
    )


async def forget(db: aiosqlite.Connection, token: str) -> None:
    """Forget the confirmation *token*, which has ended."""
    await db.execute("DELETE FROM open_confirmations WHERE token = ?", (token,))


async def clear(db: aiosqlite.Connection) -> int:
    """Forget every confirmation; how many there were."""
    return (await db.execute(_CLEAR)).rowcount


def clear_sync(db: sqlite3.Connection) -> None:
    """`clear`, for a database being put in place before the bot has started."""
    db.execute(_CLEAR)
