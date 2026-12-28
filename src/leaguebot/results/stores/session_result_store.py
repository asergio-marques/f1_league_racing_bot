"""Every write to a round's sessions (`session_results`) and to each driver's row in them, qualifying
(`qualifying_session_results`) or race (`race_session_results`).

A session's rows stand in one of the two tables, told by its type, and go with the session by cascade. A verdict
points at a driver's row with no cascade, so whoever deletes rows sees to `verdict_store` first.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import aiosqlite

from leaguebot.framework.db.database import inserted_id
from leaguebot.results.models.points_config import SessionType

# ── The sessions ────────────────────────────────────────────────────────────────────────────────


async def insert_session(
    db: aiosqlite.Connection, round_id: int, division_id: int, session_type: SessionType, *,
    status: str, config_name: str | None, submitted_by: int | None, submitted_at: str,
    fl_driver_override: int | None,
) -> int:
    """Record a session of a round as it was entered; its id."""
    cursor = await db.execute(
        """
        INSERT INTO session_results
            (round_id, division_id, session_type, status, config_name,
             submitted_by, submitted_at, fl_driver_override)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            round_id,
            division_id,
            session_type.value,
            status,
            config_name,
            submitted_by,
            submitted_at,
            fl_driver_override,
        ),
    )
    return inserted_id(cursor)


async def set_entry(
    db: aiosqlite.Connection, session_result_id: int, *, submitted_by: int | None,
    submitted_at: str | None, config_name: str | None, fl_driver_override: int | None,
) -> None:
    """Set who entered a session and when, and what it is scored by: as an amendment writes it, or as one undone
    puts it back."""
    await db.execute(
        "UPDATE session_results SET submitted_by = ?, submitted_at = ?, "
        "config_name = ?, fl_driver_override = ? WHERE id = ?",
        (submitted_by, submitted_at, config_name, fl_driver_override, session_result_id),
    )


async def delete_rounds(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Delete every session of *round_ids*, their drivers' rows with them."""
    marks = ", ".join("?" for _ in round_ids)
    await db.execute(
        f"DELETE FROM session_results WHERE round_id IN ({marks})",  # noqa: S608
        tuple(round_ids),
    )


# ── The drivers' rows ───────────────────────────────────────────────────────────────────────────


async def insert_qualifying_row(
    db: aiosqlite.Connection, session_result_id: int, *, driver_user_id: int,
    driver_profile_id: int | None, team_instance_id: int, finishing_position: int, outcome: str,
    tyre: str | None, best_lap: str | None, points_awarded: int,
) -> None:
    """Record one driver of a qualifying session."""
    await db.execute(
        """
        INSERT INTO qualifying_session_results
            (session_result_id, driver_user_id, team_instance_id, finishing_position,
             outcome, tyre, best_lap, points_awarded, driver_profile_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session_result_id,
            driver_user_id,
            team_instance_id,
            finishing_position,
            outcome,
            tyre,
            best_lap,
            points_awarded,
            driver_profile_id,
        ),
    )


async def insert_race_row(
    db: aiosqlite.Connection, session_result_id: int, *, driver_user_id: int,
    driver_profile_id: int | None, team_instance_id: int, finishing_position: int, outcome: str,
    base_time_ms: int | None, laps_behind: int | None, ingame_time_penalties_ms: int,
    fastest_lap: str | None, fastest_lap_bonus: int, points_awarded: int,
) -> None:
    """Record one driver of a race session, with the game's own time penalties and none of a review's, which
    `add_time_penalty` adds."""
    await db.execute(
        """
        INSERT INTO race_session_results
            (session_result_id, driver_user_id, team_instance_id, finishing_position,
             outcome, base_time_ms, laps_behind,
             ingame_time_penalties_ms, postrace_time_penalties_ms, appeal_time_penalties_ms,
             fastest_lap, fastest_lap_bonus, points_awarded, driver_profile_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session_result_id,
            driver_user_id,
            team_instance_id,
            finishing_position,
            outcome,
            base_time_ms,
            laps_behind,
            ingame_time_penalties_ms,
            0,
            0,
            fastest_lap,
            fastest_lap_bonus,
            points_awarded,
            driver_profile_id,
        ),
    )


async def delete_rows(
    db: aiosqlite.Connection, session_result_id: int, session_type: SessionType
) -> None:
    """Delete every driver's row of a session, for its rows to be written again."""
    if session_type.is_qualifying:
        await db.execute(
            "DELETE FROM qualifying_session_results WHERE session_result_id = ?",
            (session_result_id,),
        )
    else:
        await db.execute(
            "DELETE FROM race_session_results WHERE session_result_id = ?",
            (session_result_id,),
        )


async def put_back_row(
    db: aiosqlite.Connection, session_type: SessionType, row: Mapping[str, Any]
) -> None:
    """Write a driver's row back whole, its id included, as it was read before an amendment."""
    columns, marks = ", ".join(row), ", ".join("?" for _ in row)
    if session_type.is_qualifying:
        await db.execute(
            f"INSERT INTO qualifying_session_results ({columns}) VALUES ({marks})",  # noqa: S608
            tuple(row.values()),
        )
    else:
        await db.execute(
            f"INSERT INTO race_session_results ({columns}) VALUES ({marks})",  # noqa: S608
            tuple(row.values()),
        )


async def set_qualifying_points(
    db: aiosqlite.Connection, session_result_id: int, driver_user_id: int, points: int
) -> None:
    """Set what a driver's qualifying row earns."""
    await db.execute(
        "UPDATE qualifying_session_results "
        "SET points_awarded = ? "
        "WHERE session_result_id = ? AND driver_user_id = ?",
        (points, session_result_id, driver_user_id),
    )


async def set_race_points(
    db: aiosqlite.Connection, session_result_id: int, driver_user_id: int, points: int,
    fastest_lap_bonus: int,
) -> None:
    """Set what a driver's race row earns, its fastest-lap bonus kept apart."""
    await db.execute(
        "UPDATE race_session_results "
        "SET points_awarded = ?, fastest_lap_bonus = ? "
        "WHERE session_result_id = ? AND driver_user_id = ?",
        (points, fastest_lap_bonus, session_result_id, driver_user_id),
    )


# ── What a review does to them ──────────────────────────────────────────────────────────────────


async def disqualify(
    db: aiosqlite.Connection, session_result_id: int, session_type: SessionType, driver_user_id: int
) -> None:
    """Disqualify a driver from a session. Their place is `set_position`'s."""
    if session_type.is_qualifying:
        await db.execute(
            "UPDATE qualifying_session_results SET outcome = 'DSQ' "
            "WHERE session_result_id = ? AND driver_user_id = ?",
            (session_result_id, driver_user_id),
        )
    else:
        await db.execute(
            "UPDATE race_session_results SET outcome = 'DSQ' "
            "WHERE session_result_id = ? AND driver_user_id = ?",
            (session_result_id, driver_user_id),
        )


async def add_time_penalty(
    db: aiosqlite.Connection, session_result_id: int, driver_user_id: int, penalty_ms: int, *,
    on_appeal: bool,
) -> None:
    """Add to a driver's time in a race, a penalty review's and an appeal's being kept apart. *penalty_ms* may be
    negative."""
    if on_appeal:
        await db.execute(
            "UPDATE race_session_results "
            "SET appeal_time_penalties_ms = appeal_time_penalties_ms + ? "
            "WHERE session_result_id = ? AND driver_user_id = ?",
            (penalty_ms, session_result_id, driver_user_id),
        )
    else:
        await db.execute(
            "UPDATE race_session_results "
            "SET postrace_time_penalties_ms = postrace_time_penalties_ms + ? "
            "WHERE session_result_id = ? AND driver_user_id = ?",
            (penalty_ms, session_result_id, driver_user_id),
        )


async def set_position(
    db: aiosqlite.Connection, session_type: SessionType, row_id: int, position: int
) -> None:
    """Set the place of a driver's row in its session."""
    if session_type.is_qualifying:
        await db.execute(
            "UPDATE qualifying_session_results SET finishing_position = ? WHERE id = ?",
            (position, row_id),
        )
    else:
        await db.execute(
            "UPDATE race_session_results SET finishing_position = ? WHERE id = ?",
            (position, row_id),
        )


# ── The drivers they name ───────────────────────────────────────────────────────────────────────


async def let_go_of_drivers(
    db: aiosqlite.Connection, driver_profile_ids: Sequence[int]
) -> None:
    """Take *driver_profile_ids* off the rows that name them, as the drivers are deleted. The rows keep naming
    them by account."""
    marks = ",".join("?" * len(driver_profile_ids))
    await db.execute(
        "UPDATE race_session_results SET driver_profile_id = NULL "
        f"WHERE driver_profile_id IN ({marks})",  # noqa: S608
        tuple(driver_profile_ids),
    )
    await db.execute(
        "UPDATE qualifying_session_results SET driver_profile_id = NULL "
        f"WHERE driver_profile_id IN ({marks})",  # noqa: S608
        tuple(driver_profile_ids),
    )


async def hand_over(db: aiosqlite.Connection, kept_id: int, absorbed_id: int) -> None:
    """Hand every row of the driver *absorbed_id* to the driver *kept_id*, as the two are merged."""
    await db.execute(
        "UPDATE race_session_results SET driver_profile_id = ? WHERE driver_profile_id = ?",
        (kept_id, absorbed_id),
    )
    await db.execute(
        "UPDATE qualifying_session_results SET driver_profile_id = ? WHERE driver_profile_id = ?",
        (kept_id, absorbed_id),
    )
