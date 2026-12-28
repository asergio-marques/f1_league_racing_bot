"""Every write to what the league sets of the weather: the module's switch
(`server_configs.weather_module_enabled`), the three deadlines (`weather_pipeline_config`) and each division's
forecast channel (`divisions.forecast_channel_id`).
"""
from __future__ import annotations

import aiosqlite

from leaguebot.weather.models.weather_config import DEADLINE_COLUMNS, WeatherPipelineConfig


async def set_module_enabled(db: aiosqlite.Connection, enabled: bool) -> None:
    """Raise or lower the module's switch, and nothing else."""
    await db.execute("UPDATE server_configs SET weather_module_enabled = ?", (int(enabled),))


async def set_deadline(
    db: aiosqlite.Connection, column: str, value: int, *, others: WeatherPipelineConfig
) -> None:
    """Set the deadline *column* to *value*, leaving the two others as they are stored. Where the league has
    stored none, the row is made with *others*, those in force, beside it."""
    if column not in DEADLINE_COLUMNS:
        raise ValueError(f"{column!r} is not a weather deadline")
    await db.execute(
        f"""
        INSERT INTO weather_pipeline_config (id, phase_1_days, phase_2_days, phase_3_hours)
        VALUES (1, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET {column} = excluded.{column}
        """,
        tuple(value if name == column else getattr(others, name) for name in DEADLINE_COLUMNS),
    )


async def set_forecast_channel(
    db: aiosqlite.Connection, division_id: int, channel_id: int | None
) -> None:
    """Set a division's forecast channel, None clearing it."""
    await db.execute(
        "UPDATE divisions SET forecast_channel_id = ? WHERE id = ?", (channel_id, division_id)
    )
