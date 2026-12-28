"""Every write to the league's teams: its list of them (`default_teams`), each division's copy of the list
(`team_instances`) and the role each team is known by (`team_role_configs`). The seats of a division's copy are
`seat_store`'s.
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

import aiosqlite

from leaguebot.core.models.team import DefaultTeam
from leaguebot.framework.db.database import inserted_id


async def insert_default_team(
    db: aiosqlite.Connection, *, name: str, full_name: str, max_seats: int
) -> int:
    """Add a team, never the Reserve one, to the league's list; its id."""
    cursor = await db.execute(
        "INSERT INTO default_teams (name, full_name, max_seats, is_reserve) "
        "VALUES (?, ?, ?, 0)",
        (name, full_name, max_seats),
    )
    return inserted_id(cursor)


async def rename_default_team(
    db: aiosqlite.Connection, team_id: int, *, name: str, full_name: str
) -> None:
    """Set both names of a team of the league's list."""
    await db.execute(
        "UPDATE default_teams SET name = ?, full_name = ? WHERE id = ?", (name, full_name, team_id)
    )


async def delete_default_team(db: aiosqlite.Connection, team_id: int) -> None:
    """Take a team off the league's list. A division's copy of it stands."""
    await db.execute("DELETE FROM default_teams WHERE id = ?", (team_id,))


async def insert_instance(db: aiosqlite.Connection, division_id: int, team: DefaultTeam) -> int:
    """Give a division its copy of *team*, with no seat yet; its id."""
    cursor = await db.execute(
        "INSERT INTO team_instances "
        "(division_id, name, full_name, max_seats, is_reserve) "
        "VALUES (?, ?, ?, ?, ?)",
        (division_id, team.name, team.full_name, team.max_seats, int(team.is_reserve)),
    )
    return inserted_id(cursor)


async def delete_divisions(db: aiosqlite.Connection, division_ids: Sequence[int]) -> None:
    """Delete every team of *division_ids*, their seats having gone."""
    marks = ",".join("?" * len(division_ids))
    await db.execute(
        f"DELETE FROM team_instances WHERE division_id IN ({marks})", tuple(division_ids)
    )


async def set_role(
    db: aiosqlite.Connection, team_name: str, role_id: int, *, now: datetime
) -> None:
    """Give a team its role, in place of any it had."""
    await db.execute(
        "INSERT INTO team_role_configs (team_name, role_id, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(team_name) DO UPDATE SET "
        "role_id = excluded.role_id, updated_at = excluded.updated_at",
        (team_name, role_id, now.isoformat()),
    )


async def rekey_role(
    db: aiosqlite.Connection, mapping_id: int, team_name: str, *, now: datetime
) -> None:
    """Have a role follow its team to the name *team_name*."""
    await db.execute(
        "UPDATE team_role_configs SET team_name = ?, updated_at = ? WHERE id = ?",
        (team_name, now.isoformat(), mapping_id),
    )


async def delete_role(db: aiosqlite.Connection, mapping_id: int) -> None:
    """Take a team's role from it."""
    await db.execute("DELETE FROM team_role_configs WHERE id = ?", (mapping_id,))


async def clear_roles(db: aiosqlite.Connection) -> int:
    """Take every team's role, as the bot leaves the server; how many there were."""
    return (await db.execute("DELETE FROM team_role_configs")).rowcount
