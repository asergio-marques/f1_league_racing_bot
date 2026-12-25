"""A round's results and the league's member cache, as a press opening a review form reads them.

➕ Add Penalty and ➕ Add Correction open their form at once, its driver list read at the press
from the round's results and named from the member cache (#720). These give a press test that
round: Zoe and Marco qualified, Marco and Bea raced, and the cache names all three.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord

from leaguebot.framework.db.database import get_connection
from tests.support.teams import seed_team_instances

BEA, MARCO, ZOE = 4001, 4002, 4003

#: The round's drivers as the form lists them: by name, each valued by their user id.
ROUND_DRIVERS = [("Bea", str(BEA)), ("Marco", str(MARCO)), ("Zoe", str(ZOE))]

_TEAM = 9100


async def seed_round_results(db_path: str, round_id: int, division_id: int) -> None:
    """Round *round_id*'s active results in *division_id*: Zoe and Marco in its qualifying, Marco and
    Bea in its race. The round, its division and its season are the caller's to seed."""
    async with get_connection(db_path) as db:
        await seed_team_instances(db, division_id, _TEAM)
        for session_type, table, drivers in (
            ("FEATURE_QUALIFYING", "qualifying_session_results", (ZOE, MARCO)),
            ("FEATURE_RACE", "race_session_results", (MARCO, BEA)),
        ):
            cursor = await db.execute(
                "INSERT INTO session_results (round_id, division_id, session_type, status) "
                "VALUES (?, ?, ?, 'ACTIVE')",
                (round_id, division_id, session_type),
            )
            for position, driver in enumerate(drivers, start=1):
                await db.execute(
                    f"INSERT INTO {table} (session_result_id, driver_user_id, team_instance_id, "
                    f"finishing_position) VALUES (?, ?, ?, ?)",
                    (cursor.lastrowid, driver, _TEAM, position),
                )
        await db.commit()


def member_cache_guild() -> MagicMock:
    """The league's server, whose member cache names Bea, Marco and Zoe; a fetch from Discord is
    recorded, so that a test can say none was made."""
    members = {
        user_id: SimpleNamespace(id=user_id, display_name=name, name=name.lower())
        for name, user_id in (("Bea", BEA), ("Marco", MARCO), ("Zoe", ZOE))
    }
    guild = MagicMock(spec=discord.Guild)
    guild.get_member = MagicMock(side_effect=members.get)
    guild.fetch_member = AsyncMock()
    return guild
