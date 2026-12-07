"""What the test-mode purge spares and takes: the messages the bot holds a record of.

A purge deletes only the bot's own messages and leaves every one the bot still relies on, in any
season. Each part's message columns are its own (architecture.md, "Each table is read and written
by its owner alone"), so the purge asks every part, through the hook `held_messages_read`, for the
ids of the messages it holds a record of: core's here (`core_held_messages`), each module's in
its own service. Each answers whatever its module's switch, as the factory reset's channels do.
"""
from __future__ import annotations

import json

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.services.queue.queue_records import notice_message_ids_on


def _ids(raw: object) -> set[int]:
    """The ids in a column holding one, or none, where it is empty."""
    return set() if raw in (None, "") else {int(str(raw))}


async def core_held_messages(db_path: str) -> frozenset[int]:
    """The ids of the messages core holds a record of, in any season: the hub panel, each
    division's lineup and calendar, a review prompt and the reports posted beneath it, and the
    stop notices still standing (`notice_message_ids_on`)."""
    held: set[int] = set()
    async with get_connection(db_path) as db:
        for sql in (
            "SELECT hub_message_id FROM server_configs",
            "SELECT lineup_message_id FROM divisions",
            "SELECT calendar_message_id FROM divisions",
            "SELECT message_id FROM season_review_prompts",
        ):
            cursor = await db.execute(sql)
            for row in await cursor.fetchall():
                held |= _ids(row[0])
        cursor = await db.execute("SELECT report_message_ids FROM season_review_prompts")
        for row in await cursor.fetchall():
            held |= {int(item) for item in json.loads(row[0] or "[]")}
        held |= await notice_message_ids_on(db)
    return frozenset(held)
