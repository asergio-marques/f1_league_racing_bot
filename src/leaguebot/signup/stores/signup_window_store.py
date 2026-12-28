"""Every write to the signup window: the league's one row of the signup channel and the window's state
(`signup_module_config`), and the record of each window a season opened (`signup_windows`).

The row says whether signups are open and which messages stand for it; the record is what a signup made
through the window is kept against. What opens or closes a window writes both, here.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime

import aiosqlite


async def create_config(db: aiosqlite.Connection) -> None:
    """Create the league's row where none stands: no channel, and signups closed."""
    await db.execute(
        "INSERT INTO signup_module_config "
        "(id, signup_channel_id, signups_open, signup_button_message_id, "
        "selected_tracks_json) "
        "VALUES (1, NULL, 0, NULL, '[]') "
        "ON CONFLICT(id) DO NOTHING"
    )


async def set_channel(db: aiosqlite.Connection, channel_id: int | None) -> None:
    """Set the signup channel, None clearing it, and nothing else of the row."""
    await db.execute("UPDATE signup_module_config SET signup_channel_id = ?", (channel_id,))


async def open_window(
    db: aiosqlite.Connection,
    *,
    season_id: int | None,
    message_ids: Sequence[int],
    channel_id: int | None,
    selected_tracks: Sequence[str],
    now: datetime,
) -> None:
    """Open the window for *selected_tracks*, and record it, opened at *now*, as one of *season_id*'s, or
    record none where that is None.

    *message_ids* is every part of the information message, in the order posted, the last carrying the Sign
    Up button, and *channel_id* the channel they stand in. The previous closed notice, with its channel, is
    forgotten: it is taken down by this opening."""
    await db.execute(
        "UPDATE signup_module_config "
        "SET signups_open = 1, signup_button_message_id = ?, selected_tracks_json = ?, "
        "    signup_button_message_channel_id = ?, signup_button_message_ids = ?, "
        "    signup_closed_message_id = NULL, "
        "    signup_closed_message_channel_id = NULL",
        (message_ids[-1], json.dumps(list(selected_tracks)), channel_id, json.dumps(list(message_ids))),
    )
    if season_id is not None:
        await db.execute(
            "INSERT INTO signup_windows (season_id, selected_tracks_json, opened_at) "
            "VALUES (?, ?, ?)",
            (season_id, json.dumps(list(selected_tracks)), now.isoformat()),
        )


async def close_window(db: aiosqlite.Connection, *, now: datetime) -> None:
    """Close the window: signups read closed, with no Sign Up button and no close time, and the open
    window's record is stamped closed at *now*, keeping the close time it carried.

    The closed notice is left as it stands (`record_closed_notice`), so that the next opening finds it to
    take down, even where the module is switched off between."""
    await db.execute(
        "UPDATE signup_module_config "
        "SET signups_open = 0, signup_button_message_id = NULL, "
        "    signup_button_message_ids = NULL, "
        "    signup_button_message_channel_id = NULL, close_at = NULL"
    )
    await db.execute(
        "UPDATE signup_windows SET closed_at = ? WHERE closed_at IS NULL", (now.isoformat(),)
    )


async def set_close_time(db: aiosqlite.Connection, close_at: str | None) -> None:
    """Set the moment the bot closes the open window itself, None clearing it."""
    await db.execute("UPDATE signup_module_config SET close_at = ?", (close_at,))
    await db.execute("UPDATE signup_windows SET close_at = ? WHERE closed_at IS NULL", (close_at,))


async def record_information(
    db: aiosqlite.Connection, message_ids: Sequence[int], channel_id: int
) -> None:
    """Record where the open window's information message stands, posted again: its parts, in the order
    posted, the last carrying the Sign Up button, and their channel."""
    await db.execute(
        "UPDATE signup_module_config SET signup_button_message_id = ?, "
        "signup_button_message_ids = ?, signup_button_message_channel_id = ?",
        (message_ids[-1], json.dumps(list(message_ids)), channel_id),
    )


async def record_closed_notice(
    db: aiosqlite.Connection, message_id: int | None, channel_id: int | None
) -> None:
    """Record where the closed notice stands, both None where none does."""
    await db.execute(
        "UPDATE signup_module_config SET signup_closed_message_id = ?, "
        "signup_closed_message_channel_id = ?",
        (message_id, channel_id),
    )


async def forget_channel_and_posts(db: aiosqlite.Connection) -> None:
    """Forget the signup channel and every message standing in it, as the bot leaves the server."""
    await db.execute(
        "UPDATE signup_module_config SET signup_channel_id = NULL, "
        "signup_button_message_id = NULL, signup_button_message_ids = NULL, "
        "signup_button_message_channel_id = NULL, "
        "signup_closed_message_id = NULL, signup_closed_message_channel_id = NULL"
    )


async def delete_season_windows(db: aiosqlite.Connection, season_id: int) -> None:
    """Delete the record of every window of *season_id*. The signups made through them point at them, and
    go first (`signup_records`)."""
    await db.execute("DELETE FROM signup_windows WHERE season_id = ?", (season_id,))
