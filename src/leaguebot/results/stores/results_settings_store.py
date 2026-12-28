"""Every write to what the league sets of results: its one row (`results_module_config`), and each division's
channels and whether its standings show reserves (`division_results_config`).

Each write names its one column, never replacing the row: the league's row holds the switch beside the standings
setting, and a division's holds three channels, so that setting one leaves the others as they stand.
"""
from __future__ import annotations

from collections.abc import Sequence

import aiosqlite

from leaguebot.results.models.standings_kept import StandingsKept

# ── The league's ────────────────────────────────────────────────────────────────────────────────


async def set_enabled(db: aiosqlite.Connection, enabled: bool) -> None:
    """Raise or lower the module's switch. The standings setting beside it is kept while results is off, so
    that switching results on again finds it as it stood."""
    await db.execute(
        "INSERT INTO results_module_config (id, module_enabled) VALUES (1, ?) "
        "ON CONFLICT (id) DO UPDATE SET module_enabled = excluded.module_enabled",
        (int(enabled),),
    )


async def set_standings_kept(db: aiosqlite.Connection, kept: StandingsKept) -> None:
    """Set how many rounds' standings a channel keeps. The row is made, results off, if there is none."""
    await db.execute(
        """
        INSERT INTO results_module_config (id, standings_kept) VALUES (1, ?)
        ON CONFLICT (id) DO UPDATE SET standings_kept = excluded.standings_kept
        """,
        (kept.value,),
    )


# ── Each division's ─────────────────────────────────────────────────────────────────────────────


async def set_results_channel(
    db: aiosqlite.Connection, division_id: int, channel_id: int | None
) -> None:
    """Set the channel a division's results are posted in, None clearing it."""
    await db.execute(
        "INSERT INTO division_results_config (division_id, results_channel_id) "
        "VALUES (?, ?) "
        "ON CONFLICT(division_id) DO UPDATE SET results_channel_id = excluded.results_channel_id",
        (division_id, channel_id),
    )


async def set_standings_channel(
    db: aiosqlite.Connection, division_id: int, channel_id: int | None
) -> None:
    """Set the channel a division's standings are posted in, None clearing it."""
    await db.execute(
        "INSERT INTO division_results_config (division_id, standings_channel_id) "
        "VALUES (?, ?) "
        "ON CONFLICT(division_id) DO UPDATE SET standings_channel_id = excluded.standings_channel_id",
        (division_id, channel_id),
    )


async def set_verdicts_channel(
    db: aiosqlite.Connection, division_id: int, channel_id: int | None
) -> None:
    """Set the channel a division's verdicts are posted in, None clearing it."""
    await db.execute(
        "INSERT INTO division_results_config (division_id, penalty_channel_id) "
        "VALUES (?, ?) "
        "ON CONFLICT(division_id) DO UPDATE SET penalty_channel_id = excluded.penalty_channel_id",
        (division_id, channel_id),
    )


async def set_reserves_shown(db: aiosqlite.Connection, division_id: int, shown: bool) -> None:
    """Set whether a division's standings show its reserves. Its row is made if it has none."""
    await db.execute(
        """
        INSERT INTO division_results_config (division_id, reserves_in_standings)
        VALUES (?, ?)
        ON CONFLICT (division_id) DO UPDATE
            SET reserves_in_standings = excluded.reserves_in_standings
        """,
        (division_id, 1 if shown else 0),
    )


async def delete_divisions(db: aiosqlite.Connection, division_ids: Sequence[int]) -> None:
    """Delete the settings of *division_ids*."""
    marks = ",".join("?" * len(division_ids))
    await db.execute(
        f"DELETE FROM division_results_config WHERE division_id IN ({marks})",  # noqa: S608
        tuple(division_ids),
    )
