"""Every write to the image module's configuration: the league's one row (`image_config`), the outputs switched
on (`image_aspect_toggles`), the tiers' colours (`image_tier_colour`) and what each season keeps of it
(`image_season_config`).

Whether a value is already held, and the audit entry of a change, are the services' to judge
(`image_config_service`, `season_config`).
"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

import aiosqlite

from leaguebot.image.models.image_constants import ASPECTS, ASSET_DIRECTORIES, TEMPLATE_COLUMNS

#: Columns a slash command may write. Anything outside this set is rejected, so a caller
#: cannot reach `module_enabled` or `id` through the generic setter.
SETTABLE_COLUMNS: frozenset[str] = frozenset(
    {"template_directory"}
    | set(TEMPLATE_COLUMNS)
    | set(ASSET_DIRECTORIES)
    | {"time_zone", "time_format", "date_format", "fastest_lap_colour"}
    | {"pfp_daily_time"}
)

#: The three portrait toggles. Booleans, so they are written through the service's `set_flag_on` rather
#: than the string-valued `set_field_on`, and are deliberately absent from SETTABLE_COLUMNS.
PFP_FLAG_COLUMNS: frozenset[str] = frozenset({"use_pfp", "pfp_prerender", "pfp_daily"})

#: Every boolean column a command may write, portraits included. Booleans go through
#: `set_flag_on` for the same reason the portraits always did — `set_field_on` is string-valued —
#: and are likewise absent from SETTABLE_COLUMNS.
FLAG_COLUMNS: frozenset[str] = PFP_FLAG_COLUMNS | {"per_tier_colour_enabled", "nationality_accepted"}


class UnknownConfigField(ValueError):
    """Raised when a write targets a column, or an output, outside those a command may write."""


async def create_config(db: aiosqlite.Connection) -> None:
    """Create the config row where missing, every column at its default.

    The nationality switch is saved whatever the module's state, and a league that has never
    switched the module on has no row to write it to: its save creates the row first, so the
    switch stands as the default it reads as and the write has a row to land on. The module's
    first switch-on is told apart by the output rows, which only it creates (`create_toggles`).
    """
    await db.execute("INSERT OR IGNORE INTO image_config (id) VALUES (1)")


async def create_toggles(db: aiosqlite.Connection) -> None:
    """Create the nine outputs' rows where missing, each off."""
    await db.executemany(
        "INSERT OR IGNORE INTO image_aspect_toggles (aspect, enabled) VALUES (?, 0)",
        [(aspect,) for aspect in ASPECTS],
    )


async def set_module_enabled(db: aiosqlite.Connection, enabled: bool) -> None:
    """Switch the module on or off, and nothing else: a switch-off keeps the whole configuration."""
    await db.execute("UPDATE image_config SET module_enabled = ?", (int(enabled),))


async def set_column(db: aiosqlite.Connection, column: str, value: str | int) -> None:
    """Write one column a command may write; any other raises `UnknownConfigField`."""
    if column not in SETTABLE_COLUMNS | FLAG_COLUMNS:
        raise UnknownConfigField(f"`{column}` is not a settable image config field.")
    # Column name is interpolated because SQLite cannot parameterise identifiers;
    # it is safe only because it was checked against the allow-lists above.
    await db.execute(f"UPDATE image_config SET {column} = ?", (value,))


async def set_daily_portraits(db: aiosqlite.Connection, time_of_day: str) -> None:
    """Turn daily portrait updates on at *time_of_day*, the time and the flag in one write."""
    await db.execute(
        "UPDATE image_config SET pfp_daily = 1, pfp_daily_time = ?", (time_of_day,)
    )


async def set_aspect(db: aiosqlite.Connection, aspect: str, enabled: bool) -> None:
    """Switch one output on or off, whether or not it has a row yet."""
    await db.execute(
        "INSERT INTO image_aspect_toggles (aspect, enabled) VALUES (?, ?) "
        "ON CONFLICT(aspect) DO UPDATE SET enabled = excluded.enabled",
        (aspect, int(enabled)),
    )


async def set_tier_colours(
    db: aiosqlite.Connection, division_slug: str, colours: Iterable[tuple[str, str]]
) -> None:
    """Set each slot of *colours*, ``(slot, colour)``, for one tier. A slot not named keeps its colour."""
    await db.executemany(
        "INSERT INTO image_tier_colour (division_slug, slot, colour) VALUES (?, ?, ?) "
        "ON CONFLICT(division_slug, slot) DO UPDATE SET colour = excluded.colour",
        [(division_slug, slot, colour) for slot, colour in colours],
    )


async def keep_season(
    db: aiosqlite.Connection, season_id: int, *, nationality_accepted: bool, now: datetime
) -> None:
    """Keep with *season_id* whether it accepts a nationality, stamped *now*, in place of any record it had."""
    await db.execute(
        "INSERT INTO image_season_config (season_id, nationality_accepted, captured_at) "
        "VALUES (?, ?, ?) "
        "ON CONFLICT(season_id) DO UPDATE SET "
        "nationality_accepted = excluded.nationality_accepted, "
        "captured_at = excluded.captured_at",
        (season_id, int(nationality_accepted), now.isoformat()),
    )


async def delete_season(db: aiosqlite.Connection, season_id: int) -> None:
    """Delete what is kept of *season_id*."""
    await db.execute("DELETE FROM image_season_config WHERE season_id = ?", (season_id,))
