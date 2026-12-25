"""ImageConfigService — CRUD over image_config and image_aspect_toggles.

Configuration retention (FR-004a): disabling the module clears only ``module_enabled``.
Nothing in this service deletes a configuration row or resets a toggle, as Principle X rule 6
asks of every module: a disabled module keeps its configuration. No value here names a Discord
channel, role or message. ``pfp_daily`` and ``pfp_daily_time`` govern a scheduled job
(the daily portrait update) but name none: the job itself is removed when the module is switched
off and armed again when it is switched on (``module_switch_settings``), while the stored values
stay.
"""
from __future__ import annotations

import dataclasses
from typing import Any
import logging

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import AuditRecord
from leaguebot.framework.services.queue.setting_change import Saved
from leaguebot.image.models.image_constants import ASPECTS, ASSET_DIRECTORIES, TEMPLATE_COLUMNS
from leaguebot.image.models.image_module import ImageConfig

log = logging.getLogger(__name__)


#: Columns a slash command may write. Anything outside this set is rejected, so a caller
#: cannot reach `module_enabled` or `id` through the generic setter.
SETTABLE_COLUMNS: frozenset[str] = frozenset(
    {"template_directory"}
    | set(TEMPLATE_COLUMNS)
    | set(ASSET_DIRECTORIES)
    | {"time_zone", "time_format", "date_format", "fastest_lap_colour"}
    | {"pfp_daily_time"}
)

#: The three portrait toggles. Booleans, so they are written through `set_flag_on` rather
#: than the string-valued `set_field_on`, and are deliberately absent from SETTABLE_COLUMNS.
PFP_FLAG_COLUMNS: frozenset[str] = frozenset({"use_pfp", "pfp_prerender", "pfp_daily"})

#: Every boolean column a command may write, portraits included. Booleans go through
#: `set_flag_on` for the same reason the portraits always did — `set_field_on` is string-valued —
#: and are likewise absent from SETTABLE_COLUMNS.
FLAG_COLUMNS: frozenset[str] = PFP_FLAG_COLUMNS | {"per_tier_colour_enabled", "nationality_accepted"}

#: Ordered column list used to build an ImageConfig from a row.
_CONFIG_COLUMNS: tuple[str, ...] = (
    ("module_enabled", "template_directory")
    + tuple(TEMPLATE_COLUMNS)
    + tuple(ASSET_DIRECTORIES)
    + ("use_pfp", "pfp_prerender", "pfp_daily", "pfp_daily_time")
    + ("time_zone", "time_format", "date_format", "fastest_lap_colour")
    + ("per_tier_colour_enabled", "nationality_accepted")
)


class UnknownConfigField(ValueError):
    """Raised when a write targets a column outside SETTABLE_COLUMNS."""


class ImageConfigService:
    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    # ── Reads ─────────────────────────────────────────────────────────────

    async def get_config(self) -> ImageConfig | None:
        async with get_connection(self._db_path) as db:
            return await read_config_on(db)

    async def get_toggles(self) -> dict[str, bool]:
        """Return every aspect's state. Aspects with no row read as disabled."""
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT aspect, enabled FROM image_aspect_toggles"
            )
            rows = await cursor.fetchall()
        stored = {row["aspect"]: bool(row["enabled"]) for row in rows}
        return {aspect: stored.get(aspect, False) for aspect in ASPECTS}

    async def is_aspect_enabled(self, aspect: str) -> bool:
        return (await self.get_toggles()).get(aspect, False)

    async def candidate_config(
        self, column: str, value: str
    ) -> ImageConfig | None:
        """The stored configuration with *column* overridden — **not** persisted.

        This is what makes validate-then-store possible (FR-005). The validity engine
        already takes an ``ImageConfig``, so evaluating a copy reuses it exactly and no
        second code path can drift from what ``/images config view`` reports.

        Writing first and rolling back on failure was rejected: a concurrent read could
        observe the bad value, and a crash between write and rollback would leave it
        stored — the outcome FR-005 exists to prevent.
        """
        if column not in SETTABLE_COLUMNS:
            raise UnknownConfigField(f"`{column}` is not a settable image config field.")

        current = await self.get_config()
        if current is None:
            return None
        # The column is named at run time, so what it takes is only known then.
        changes: dict[str, Any] = {column: value}
        return dataclasses.replace(current, **changes)

    # ── Per-tier colours (051) ────────────────────────────────────────────
    #
    # A table of their own rather than columns here, because the set of slots is the
    # league's to invent: a slot is whatever its own template marks. Keyed on the
    # division's normalised name so a tier's palette survives the season rollover that
    # replaces its `divisions` row — the same reasoning, and the same `normalise()`, that
    # makes a tier's logo `division_1.svg`.

    async def get_tier_palette(self, division_name: str) -> dict[str, str]:
        """Every slot this tier has a colour for. The render path's only reader."""
        from leaguebot.image.utils.asset_resolver import normalise

        key = normalise(division_name or "")
        if not key:
            return {}
        async with get_connection(self._db_path) as db:
            rows = await (
                await db.execute(
                    "SELECT slot, colour FROM image_tier_colour WHERE division_slug = ?",
                    (key,),
                )
            ).fetchall()
        return {row["slot"]: row["colour"] for row in rows}

    async def get_all_tier_colours(self) -> dict[str, dict[str, str]]:
        """Every tier's palette, keyed by division slug — for validation and the view.

        Ordered, so the configuration view and the season review list tiers and slots the
        same way on every run: a report whose lines move between two readings of one
        configuration is a report a manager cannot compare by eye.
        """
        async with get_connection(self._db_path) as db:
            rows = await (
                await db.execute(
                    "SELECT division_slug, slot, colour FROM image_tier_colour "
                    "ORDER BY division_slug, slot"
                )
            ).fetchall()
        palettes: dict[str, dict[str, str]] = {}
        for row in rows:
            palettes.setdefault(row["division_slug"], {})[row["slot"]] = row["colour"]
        return palettes



# ── Writes on a connection ────────────────────────────────────────────────
#
# The settings' saves (`image_settings`, and the module's switch in `module_switch_settings`)
# write through these, on the connection the change queue hands a step, never committing: the
# value and its audit entry stand or fall together. A setting's writer judges "held" on the
# connection that writes (a change ahead may have moved the value), keeps its own allow-list, and
# returns what `Saved` carries; `create_defaults_on` only creates what is missing, and returns
# nothing.


async def create_config_row_on(db: aiosqlite.Connection) -> None:
    """Create the config row on *db* where missing, every column at its default, committing nothing.

    The nationality switch is saved whatever the module's state, and a league that has never
    switched the module on has no row to write it to: its save creates the row first, so the
    switch stands as the default it reads as and the write has a row to land on. The module's
    first switch-on is told apart by the output rows, which only it creates.
    """
    await db.execute("INSERT OR IGNORE INTO image_config (id) VALUES (1)")


async def create_defaults_on(db: aiosqlite.Connection) -> None:
    """Create the config row and all nine toggle rows on *db*, where missing, committing nothing.

    Called by the switch-on's save (`module_switch_settings.py`), on the save's own connection, so
    that the module stays off until everything the switch-on writes has been written too.
    """
    await create_config_row_on(db)
    await db.executemany(
        "INSERT OR IGNORE INTO image_aspect_toggles (aspect, enabled) VALUES (?, 0)",
        [(aspect,) for aspect in ASPECTS],
    )


async def read_config_on(db: aiosqlite.Connection) -> ImageConfig | None:
    """The stored configuration read on *db*, or None before the module has one."""
    row = await (await db.execute("SELECT * FROM image_config")).fetchone()
    if row is None:
        return None
    return _row_to_config(row)


def nationality_accepted(config: ImageConfig | None) -> bool:
    """Whether a driver's nationality is accepted at all, given the stored configuration: the
    nationality switch as stored, and on where the league holds no image configuration (*config*
    None), its default.

    The one place that default is held. `ImageDrawing.nationality_accepted_on`,
    `ImageDrawing._nationality_review_line` and `season_config.configuration_confirmed_on` ask it,
    as does the configuration report's `nationality_switch_line`, so no reader restates it.
    """
    return True if config is None else config.nationality_accepted


async def enabled_aspects_on(db: aiosqlite.Connection) -> frozenset[str]:
    """The outputs switched on, read on *db*: the pictures the bot is drawing now. An output with
    no row reads as off."""
    cursor = await db.execute("SELECT aspect FROM image_aspect_toggles WHERE enabled = 1")
    return frozenset(row["aspect"] for row in await cursor.fetchall())


async def set_field_on(db: aiosqlite.Connection, column: str, value: str) -> Saved:
    """Write one text configuration column on *db*, guarded by the allow-list.

    A value already held writes nothing and comes back unchanged; otherwise one
    `IMAGE_CONFIG_SET` entry records `{column: old}` → `{column: value}`.
    """
    if column not in SETTABLE_COLUMNS:
        raise UnknownConfigField(f"`{column}` is not a settable image config field.")

    # Column name is interpolated because SQLite cannot parameterise identifiers;
    # it is safe only because it was checked against the allow-list above.
    row = await (await db.execute(f"SELECT {column} FROM image_config")).fetchone()
    old = None if row is None else row[0]
    if row is not None and old == value:
        return Saved(changed=False)
    await db.execute(f"UPDATE image_config SET {column} = ?", (value,))
    return Saved(
        changed=True, audits=(AuditRecord("IMAGE_CONFIG_SET", {column: old}, {column: value}),)
    )


async def set_flag_on(db: aiosqlite.Connection, column: str, enabled: bool) -> Saved:
    """Write one boolean configuration column on *db*, guarded by its own allow-list.

    Held means standing as *enabled* already: nothing is written. Otherwise one
    `IMAGE_CONFIG_SET` entry records `{column: old}` → `{column: enabled}`, as booleans.
    """
    if column not in FLAG_COLUMNS:
        raise UnknownConfigField(f"`{column}` is not a settable image config flag.")

    row = await (await db.execute(f"SELECT {column} FROM image_config")).fetchone()
    old = None if row is None else bool(row[0])
    if old is not None and old == enabled:
        return Saved(changed=False)
    await db.execute(f"UPDATE image_config SET {column} = ?", (1 if enabled else 0,))
    return Saved(
        changed=True,
        audits=(AuditRecord("IMAGE_CONFIG_SET", {column: old}, {column: enabled}),),
    )


async def set_aspect_on(db: aiosqlite.Connection, aspect: str, enabled: bool) -> Saved:
    """Switch one image output on or off on *db*.

    An output with no row reads as off. Held writes nothing; otherwise one `IMAGE_ASPECT_SET`
    entry records `{"aspect", "enabled": old}` → `{"aspect", "enabled": new}`.
    """
    if aspect not in ASPECTS:
        raise UnknownConfigField(f"`{aspect}` is not a known image aspect.")
    row = await (
        await db.execute("SELECT enabled FROM image_aspect_toggles WHERE aspect = ?", (aspect,))
    ).fetchone()
    old = False if row is None else bool(row[0])
    if old == enabled:
        return Saved(changed=False)
    await db.execute(
        "INSERT INTO image_aspect_toggles (aspect, enabled) VALUES (?, ?) "
        "ON CONFLICT(aspect) DO UPDATE SET enabled = excluded.enabled",
        (aspect, int(enabled)),
    )
    return Saved(
        changed=True,
        audits=(
            AuditRecord(
                "IMAGE_ASPECT_SET",
                {"aspect": aspect, "enabled": old},
                {"aspect": aspect, "enabled": enabled},
            ),
        ),
    )


async def set_tier_colours_on(
    db: aiosqlite.Connection, division_name: str, colours: dict[str, str]
) -> Saved:
    """Set one or several slots for one tier on *db*; one entry per slot changed.

    **Merged, not replaced** (decided 2026-09-08): a slot the caller does not name keeps the
    colour it had. A league pasting a partial palette is correcting part of a scheme, not
    declaring the whole of it, and losing the rest to an omission would be a silent cost.
    A slot already holding its colour is not changed and not written; where every slot named is
    held, nothing is written at all.

    *division_name* and each slot are normalised and validated here as well as at the command,
    because this is the last point before a CSS selector and a service is not entitled to assume
    its caller checked. Each colour is expected to have been through ``normalise_hex`` already.
    One `IMAGE_TIER_COLOUR_SET` entry per slot changed records the division as it was named,
    the canonical slot and the colour before and after; it carries no division id, a tier's
    colours outliving the season that holds its division.
    """
    from leaguebot.image.utils.asset_resolver import normalise
    from leaguebot.image.utils.svg_palette import normalise_slot

    key = normalise(division_name or "")
    if not key:
        raise UnknownConfigField("a division name is required.")
    if not colours:
        return Saved(changed=False)

    held = {
        row["slot"]: row["colour"]
        for row in await (
            await db.execute(
                "SELECT slot, colour FROM image_tier_colour WHERE division_slug = ?", (key,)
            )
        ).fetchall()
    }
    changes = [
        (canonical, colour)
        for canonical, colour in sorted(
            (normalise_slot(slot), colour) for slot, colour in colours.items()
        )
        if held.get(canonical) != colour
    ]
    if not changes:
        return Saved(changed=False)
    await db.executemany(
        "INSERT INTO image_tier_colour (division_slug, slot, colour) VALUES (?, ?, ?) "
        "ON CONFLICT(division_slug, slot) DO UPDATE SET colour = excluded.colour",
        [(key, canonical, colour) for canonical, colour in changes],
    )
    return Saved(
        changed=True,
        audits=tuple(
            AuditRecord(
                "IMAGE_TIER_COLOUR_SET",
                {"division": division_name, "slot": canonical, "colour": held.get(canonical)},
                {"division": division_name, "slot": canonical, "colour": colour},
            )
            for canonical, colour in changes
        ),
    )


async def set_daily_portraits_on(db: aiosqlite.Connection, time_of_day: str) -> Saved:
    """Turn daily portrait updates on at *time_of_day* on *db*: the time and the flag in one write.

    Held means both already stand so. Otherwise one `IMAGE_CONFIG_SET` entry holds both columns,
    `{"pfp_daily": old, "pfp_daily_time": old}` → `{True, new}`: the confirmation is one change.
    """
    row = await (
        await db.execute("SELECT pfp_daily, pfp_daily_time FROM image_config")
    ).fetchone()
    old_flag = None if row is None else bool(row["pfp_daily"])
    old_time = None if row is None else row["pfp_daily_time"]
    if old_flag is True and old_time == time_of_day:
        return Saved(changed=False)
    await db.execute(
        "UPDATE image_config SET pfp_daily = 1, pfp_daily_time = ?", (time_of_day,)
    )
    return Saved(
        changed=True,
        audits=(
            AuditRecord(
                "IMAGE_CONFIG_SET",
                {"pfp_daily": old_flag, "pfp_daily_time": old_time},
                {"pfp_daily": True, "pfp_daily_time": time_of_day},
            ),
        ),
    )


def portrait_configuration_fault(config) -> str | None:
    """Why this configuration's driver-portrait settings are invalid, or None.

    The standing form of the rule `pfp_change_refusal` enforces on each change. The commands
    make this state unreachable -- both sub-toggles refuse while portraits are disabled, and
    `pfp_prerender` defaults on -- so this is defence in depth against a hand-edited database
    or a future path that writes the columns directly, and is what both season reviews, their
    confirmations and `/images config view` read.

    Total, and tolerant of a configuration object without the portrait settings: a missing field
    reads as off, which is what its default says.
    """
    if config is None or not getattr(config, "use_pfp", False):
        return None
    if getattr(config, "pfp_prerender", False) or getattr(config, "pfp_daily", False):
        return None
    return (
        "Driver portraits are set to be obtained from Discord, but neither pre-render "
        "nor daily updates are enabled, so no portrait would ever be fetched. Enable "
        "`/images use-pfp prerender-toggle` or `/images use-pfp daily-toggle`, or turn "
        "off `/images use-pfp toggle`."
    )


def portrait_setting_lines(config: ImageConfig | None) -> list[str]:
    """How driver portraits are being obtained, as both season reviews and `/images config
    view` state it.

    Always stated, including when the feature is off: a manager reading a review is
    deciding whether the season is configured, and "the bot is not obtaining portraits"
    is an answer to that rather than an absence of one. Off is also what a league holding no
    image configuration (*config* None) reads.

    Indented as an entry of a section, at two spaces, with the fault at six beneath it, so that a
    long message is never divided between the two.
    """
    if config is None or not getattr(config, "use_pfp", False):
        return ["  ❌ Driver portraits from Discord: disabled"]

    triggers = []
    if getattr(config, "pfp_prerender", False):
        triggers.append("before each render")
    if getattr(config, "pfp_daily", False):
        triggers.append(f"daily at {getattr(config, 'pfp_daily_time', '?')} UTC")

    lines = [
        "  ✅ Driver portraits from Discord: enabled"
        + (f" — updated {', and '.join(triggers)}" if triggers else "")
    ]
    fault = portrait_configuration_fault(config)
    if fault is not None:
        lines.append(f"      ⛔ {fault}")
    return lines


def pfp_change_refusal(config: ImageConfig, column: str, enabled: bool) -> str | None:
    """Why this change to a portrait toggle must be refused, or None where it may proceed.

    Where portraits are enabled at all, at least one of the two update triggers must be
    enabled too. A configuration with neither obtains a portrait at no moment whatever, which
    is precisely what disabling `use_pfp` already provides, so the module does not hold it: a
    change that would leave neither is refused and the configuration left as it stood.

    Pure and total, taking the configuration as it stands and the change proposed. The rule is
    therefore stated once and tested without a database, rather than restated in each of the
    three commands that must honour it.

    Only a change that *reduces* cover is ever refused. Enabling anything is always allowed,
    and disabling `use_pfp` is always allowed -- turning the feature off wholesale is the very
    thing the invalid configuration was an awkward spelling of.
    """
    if enabled:
        return None

    if column == "use_pfp":
        return None

    other = "pfp_daily" if column == "pfp_prerender" else "pfp_prerender"
    if not config.use_pfp or getattr(config, other):
        return None

    names = {
        "pfp_prerender": ("pre-render updates", "daily updates"),
        "pfp_daily": ("daily updates", "pre-render updates"),
    }
    this_one, other_one = names[column]
    return (
        f"Cannot disable {this_one}: {other_one} are off, so this is the only way "
        f"profile pictures would ever be fetched. Enable {other_one} first, or turn "
        f"off `/images use-pfp toggle` entirely."
    )


def tier_name_refusal(division_name: str) -> str | None:
    """Why colours cannot be stored under *division_name*, or None where they can.

    A tier's colours are keyed on the division's normalised name, as its logo's file name is,
    so a name with no letter or digit in it has no key to be stored under. That is the entry of
    whoever typed it, not a fault in the bot, and is said before anything is written: the setter
    and the pasted form refuse with it, the import passes the block over with it.

    Pure and total, as `pfp_change_refusal` is, and bare: the reason alone, for each caller to
    put its own words around.
    """
    from leaguebot.image.utils.asset_resolver import normalise

    if normalise(division_name or ""):
        return None
    return f"`{division_name}` is not a division name the bot can store colours under."


def _row_to_config(row) -> ImageConfig:
    values = {name: row[name] for name in _CONFIG_COLUMNS}
    values["module_enabled"] = bool(values["module_enabled"])
    for name in (
        "use_pfp", "pfp_prerender", "pfp_daily", "per_tier_colour_enabled", "nationality_accepted"
    ):
        values[name] = bool(values[name])
    return ImageConfig(**values)
