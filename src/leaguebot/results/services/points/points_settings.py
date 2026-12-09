"""The points configurations as settings on the change queue (#439, slice 7).

Each `/results config …` command that changes the league's points configurations asks one
`results.setting.…` change, built from a `Setting` below by `setting_change`
(`framework/services/queue/setting_change.py`, which holds what every settings change does with a value
already held and with a fault). The check of each is the command's, in today's order and words,
run at the ask and again as the change starts, so a configuration removed, a module turned off or
a season taken up by a change ahead of it on the queue is taken into account. Every check refuses
first where the results module is off.

`results.setting.reserves` is `/results reserves toggle`: the payload names the division
(`division_id`, and `division` as typed) and the state asked for (`shown`), the flip having been
resolved when the command was asked.

A name typed is held to the rules every name is held to in the command, at once, before it is
asked (`NAME.check`); a change's check judges only the state.

**What a change carries.** Every payload is plain JSON, as the queue stores it. A session is its
`SessionType` value. The points of a paste are `pairs`, `[[position, points], …]` in the order
parsed, with the `notes` its repeated positions earned; the points of an import are `positions`,
`{session: [[position, points], …]}`, `fastest_laps`, `{session: [bonus, limit or None]}` and
the parser's `warnings`. A fastest-lap change carries the one column it sets, `fl_points` or
`fl_position_limit`, and is named by it.

`run_xml_import` is the XML import's flow: it reads and validates the payload, refuses what
cannot be read or is out of order in the standard refusal form, and asks the import as a change.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from leaguebot.results.models.switch import SWITCH_KEY
from leaguebot.framework.models.change import Verdict
from leaguebot.framework.services.queue.change_types import CheckContext
from leaguebot.core.models.season import SeasonStatus
from leaguebot.framework.services.queue.setting_change import NOTHING_SAVED, SAVE, Saved, Setting
from leaguebot.framework.utils.log_lines import NOT_SET, refuse, replaced
from leaguebot.core.utils.season_gate import stage_refusal
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.publishing import results_post_service
from leaguebot.results.services.points import points_config_service, season_points_service
from leaguebot.results.services.points.points_config_service import (
    BLOCKS_APPROVAL,
    STANDS_BLOCKS_APPROVAL,
    ordering_notice,
)
from leaguebot.results.utils.xml_import import XmlImportError, parse_xml_payload, validate_payload

if TYPE_CHECKING:
    import aiosqlite
    import discord

    from leaguebot.framework.services.queue.change_queue import ChangeQueue
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.core.services.seasons.season_service import SeasonService

CONFIG_ADD = "results.setting.config_add"
CONFIG_REMOVE = "results.setting.config_remove"
CONFIG_POINTS = "results.setting.config_points"
CONFIG_FASTEST_LAP = "results.setting.config_fastest_lap"
CONFIG_IMPORT = "results.setting.config_import"
CONFIG_ATTACH = "results.setting.config_attach"
CONFIG_DETACH = "results.setting.config_detach"
RESERVES = "results.setting.reserves"

MODULE_OFF = "❌ The Results & Standings module is not enabled on this server."

#: What a fault in a paste's save, or in an import's, tells its member: nothing was saved, and how
#: to retry. The other settings take the generic words.
_PASTE_NOT_SAVED = "Nothing from the paste was saved. Paste it again to retry."
_IMPORT_NOT_SAVED = "Nothing from the import was saved. Run the import again to retry."


def _not_found(name: str) -> str:
    return f"❌ Config **{name}** not found."


def _config_add(modules: "ModuleService") -> Setting:
    """`/results config add`: a configuration, every position at nought points."""

    async def check(ctx: CheckContext) -> Verdict:
        if not await modules.is_enabled(SWITCH_KEY):
            return Verdict.refuse(MODULE_OFF)
        name = str(ctx.payload["config"])
        if await points_config_service.config_exists(ctx.db_path, name):
            return Verdict.refuse(f"❌ A config named **{name}** already exists on this server.")
        return Verdict.go()

    async def save(db: "aiosqlite.Connection", payload: dict[str, Any]) -> Saved:
        return await points_config_service.create_config_on(db, str(payload["config"]))

    def reply(payload: dict[str, Any], _results: Any) -> str:
        return f"✅ Config **{payload['config']}** created. All positions default to 0 points."

    return Setting(
        kind=CONFIG_ADD,
        command=lambda _payload: "/results config add",
        doing=lambda payload: f"Adding points configuration **{payload['config']}**",
        check=check,
        save=save,
        reply=reply,
        writes=("points_config_store",),
    )


def _config_remove(modules: "ModuleService") -> Setting:
    """`/results config remove`, straight or by its confirmation button.

    The removal is refused, confirmed or not, while the running season holds the configuration:
    the check runs when the command is asked and again when it comes up to run, so a season
    approved while the confirmation was open is caught as well.

    A request not yet confirmed is refused where a season in setup now stands on the
    configuration: the command asks first when one does (`confirmed` False means none stood when
    it was asked), and a season that took the configuration up meanwhile has not been asked about.
    """

    async def check(ctx: CheckContext) -> Verdict:
        if not await modules.is_enabled(SWITCH_KEY):
            return Verdict.refuse(MODULE_OFF)
        name = str(ctx.payload["config"])
        if not await points_config_service.config_exists(ctx.db_path, name):
            return Verdict.refuse(_not_found(name))
        running = await points_config_service.running_season_holding(ctx.db_path, name)
        if running is not None:
            return Verdict.refuse(
                f"❌ **{name}** cannot be removed: Season #{running[1]} is under way and scores "
                "by it. It can be removed once that season has ended."
            )
        if not ctx.payload.get("confirmed"):
            standing = await points_config_service.setup_seasons_linking(ctx.db_path, name)
            if standing:
                seasons = ", ".join(f"Season #{number}" for _, number in standing)
                return Verdict.refuse(
                    f"❌ **{name}** was attached to {seasons} since you asked, so it was not "
                    "removed. Run `/results config remove` again to be asked first."
                )
        return Verdict.go()

    async def save(db: "aiosqlite.Connection", payload: dict[str, Any]) -> Saved:
        return await points_config_service.remove_config_on(db, str(payload["config"]))

    def reply(payload: dict[str, Any], _results: Any) -> str:
        return f"✅ Config **{payload['config']}** removed."

    return Setting(
        kind=CONFIG_REMOVE,
        command=lambda _payload: "/results config remove",
        doing=lambda payload: f"Removing points configuration **{payload['config']}**",
        check=check,
        save=save,
        reply=reply,
        # The deletion cascades to the configuration's positions and fastest laps, which the
        # queue's authoriser sees as writes.
        writes=(
            "points_config_store", "points_config_entries", "points_config_fl",
            "season_points_links",
        ),
    )


def _session(payload: dict[str, Any]) -> SessionType:
    return SessionType(str(payload["session"]))


def points_replaced(saved: Saved) -> dict[tuple[str, int], int | None]:
    """What each position a save changed paid before it, by session value and position.

    Read from the save's own audit entries, which record each position from what to what, so no
    service has to hand the old value back: `None` is a position that held no points. A position
    the save found already paying what was asked has no entry here and is logged alone. Shared by
    the configuration's save and the amendment store's, whose entries have the one shape.
    """
    return {
        (str(audit.old_value["session_type"]), int(audit.old_value["position"])):
            audit.old_value["points"]
        for audit in saved.audits
        if "position" in audit.old_value
    }


def fastest_lap_replaced(saved: Saved) -> dict[str, tuple[int | None, int | None]]:
    """The bonus and limit each session's fastest-lap row held before a save changed it, by
    session value; `(None, None)` is a session with no row. Read from the audit entries, as
    :func:`points_replaced` is."""
    return {
        str(audit.old_value["session_type"]):
            (audit.old_value["fl_points"], audit.old_value["fl_position_limit"])
        for audit in saved.audits
        if "fl_points" in audit.old_value
    }


def fastest_lap_stored(saved: Saved) -> dict[str, tuple[int | None, int | None]]:
    """The bonus and limit each session's fastest-lap row holds after a save changed it, by session
    value, read from the audit entries' new side. An import naming no limit keeps the one the row
    held, so this, not the payload, is what the row came to hold."""
    return {
        str(audit.new_value["session_type"]):
            (audit.new_value["fl_points"], audit.new_value["fl_position_limit"])
        for audit in saved.audits
        if "fl_points" in audit.new_value
    }


def points_given(
    value: str, was: Mapping[tuple[str, int], int | None], key: tuple[str, int], unit: str = ""
) -> str:
    """*value* for the position *key*, with the points it replaced where the save changed it
    ("not set" for a position that held none), or alone where it held them already."""
    if key not in was:
        return value
    old = was[key]
    return replaced(value, NOT_SET if old is None else f"{old}{unit}")


def fastest_lap_detail(
    session: SessionType,
    saved: Saved,
    *,
    fl_points: int | None = None,
    fl_position_limit: int | None = None,
) -> str:
    """The line of a fastest-lap setting, the bonus or the limit it set, with the one it replaced
    where the save changed it: a session with no row held a bonus of 0 and no limit."""
    before = fastest_lap_replaced(saved).get(session.value)
    if fl_points is not None:
        value = f"fastest-lap bonus: {fl_points} point(s)"
        was = None if before is None else f"{before[0] or 0} point(s)"
    else:
        value = f"fastest-lap position limit: top {fl_position_limit}"
        was = None if before is None else (
            "no limit" if before[1] is None else f"top {before[1]}"
        )
    line = f"session: {session.label()}, {value}"
    return line if was is None else replaced(line, was)


def _nothing_changed(reply: str) -> str:
    return f"\u2139\ufe0f {reply}"


def _config_points(modules: "ModuleService") -> Setting:
    """`/results config session` (one position) and `/results config bulk-session` (a paste).

    A single position held already is "Nothing changed". A paste is all or nothing, and its
    line counts the positions pasted, as the command's always has; a paste whose every
    position is held writes no audit entry.
    """

    async def check(ctx: CheckContext) -> Verdict:
        if not await modules.is_enabled(SWITCH_KEY):
            return Verdict.refuse(MODULE_OFF)
        name = str(ctx.payload["config"])
        if not await points_config_service.config_exists(ctx.db_path, name):
            return Verdict.refuse(_not_found(name))
        if not ctx.payload.get("bulk"):
            # A paste's values were ranged by the cog as it parsed them; a single one is held
            # to the same rule here.
            (position, points), = ctx.payload["pairs"]
            refusal = points_config_service.points_value_refusal(
                position=int(position), points=int(points)
            )
            if refusal is not None:
                return Verdict.refuse(refusal)
        return Verdict.go()

    async def save(db: "aiosqlite.Connection", payload: dict[str, Any]) -> Saved:
        session = _session(payload)
        name = str(payload["config"])
        pairs = [(int(position), int(points)) for position, points in payload["pairs"]]
        saved = await points_config_service.config_points_on(db, name, session, pairs)
        was = points_replaced(saved)
        if payload.get("bulk"):
            values = tuple(
                points_given(
                    f"P{position} \u2192 {points} pts", was, (session.value, position), " pts"
                )
                for position, points in pairs
            )
            return dataclasses.replace(
                saved,
                # A paste of values all held writes nothing, and is recorded as that.
                outcome=f"{len(pairs)} change(s)" if saved.changed else None,
                details=(f"config: {name}, session: {session.label()}", *values),
            )
        (position, points), = pairs
        return dataclasses.replace(
            saved,
            details=(
                f"config: {name}",
                points_given(
                    f"session: {session.label()}, position: {position}, points: {points}",
                    was, (session.value, position),
                ),
            ),
        )

    def reply(payload: dict[str, Any], results: Mapping[str, dict[str, Any]]) -> str:
        saved = results[SAVE]
        session = _session(payload)
        name = str(payload["config"])
        label = session.label()
        stands = not saved["changed"]
        if payload.get("bulk"):
            if stands:
                return _nothing_changed(
                    f"Nothing changed: every position pasted already stands in config **{name}**."
                )
            lines = [
                f"\u2705 Applied to config **{name}** ({label}):\n"
                + "\n".join(
                    f"  P{position} \u2192 {points} pts" for position, points in payload["pairs"]
                )
            ]
            if payload.get("notes"):
                lines.append(
                    "\u26a0\ufe0f Notes:\n" + "\n".join(f"  \u2022 {n}" for n in payload["notes"])
                )
            notice = ordering_notice(name, label, saved["warnings"])
            if notice:
                lines.append(notice.lstrip("\n"))
            return "\n".join(lines)
        (position, points), = payload["pairs"]
        notice = ordering_notice(
            name, label, saved["warnings"], STANDS_BLOCKS_APPROVAL if stands else BLOCKS_APPROVAL
        )
        if stands:
            return _nothing_changed(
                f"Nothing changed: **{label}** position {position} already awards "
                f"{points} pts in config **{name}**." + notice
            )
        return f"\u2705 Set **{label}** position {position} \u2192 {points} pts in config **{name}**." + notice

    def doing(payload: dict[str, Any]) -> str:
        name = str(payload["config"])
        label = _session(payload).label()
        if payload.get("bulk"):
            return f"Setting {len(payload['pairs'])} position(s) of **{label}** in config **{name}**"
        (position, points), = payload["pairs"]
        return f"Setting **{label}** position {position} to {points} pts in config **{name}**"

    return Setting(
        kind=CONFIG_POINTS,
        command=lambda payload: (
            "/results config bulk-session" if payload.get("bulk") else "/results config session"
        ),
        doing=doing,
        check=check,
        save=save,
        reply=reply,
        writes=("points_config_entries",),
        # A paste has its own words for a fault (the command's always had); a single position
        # takes the generic ones.
        not_saved=lambda payload: _PASTE_NOT_SAVED if payload.get("bulk") else NOTHING_SAVED,
    )


def _config_fastest_lap(modules: "ModuleService") -> Setting:
    """`/results config fl` (the bonus) and `/results config fl-plimit` (the position limit)."""

    def column(payload: dict[str, Any]) -> str:
        return "fl_points" if "fl_points" in payload else "fl_position_limit"

    async def check(ctx: CheckContext) -> Verdict:
        if not await modules.is_enabled(SWITCH_KEY):
            return Verdict.refuse(MODULE_OFF)
        name = str(ctx.payload["config"])
        if not await points_config_service.config_exists(ctx.db_path, name):
            return Verdict.refuse(_not_found(name))
        if _session(ctx.payload).is_qualifying:
            if column(ctx.payload) == "fl_points":
                return Verdict.refuse(
                    "\u274c Fastest-lap bonus cannot be set for qualifying sessions."
                )
            return Verdict.refuse("\u274c Position limit cannot be set for qualifying sessions.")
        refusal = (
            points_config_service.points_value_refusal(points=int(ctx.payload["fl_points"]))
            if column(ctx.payload) == "fl_points"
            else points_config_service.points_value_refusal(
                limit=int(ctx.payload["fl_position_limit"])
            )
        )
        if refusal is not None:
            return Verdict.refuse(refusal)
        return Verdict.go()

    async def save(db: "aiosqlite.Connection", payload: dict[str, Any]) -> Saved:
        session = _session(payload)
        name = str(payload["config"])
        if column(payload) == "fl_points":
            saved = await points_config_service.config_fastest_lap_on(
                db, name, session, fl_points=int(payload["fl_points"])
            )
            detail = fastest_lap_detail(session, saved, fl_points=int(payload["fl_points"]))
        else:
            saved = await points_config_service.config_fastest_lap_on(
                db, name, session, fl_position_limit=int(payload["fl_position_limit"])
            )
            detail = fastest_lap_detail(
                session, saved, fl_position_limit=int(payload["fl_position_limit"])
            )
        return dataclasses.replace(saved, details=(f"config: {name}", detail))

    def reply(payload: dict[str, Any], results: Mapping[str, dict[str, Any]]) -> str:
        label = _session(payload).label()
        name = str(payload["config"])
        stands = not results[SAVE]["changed"]
        if column(payload) == "fl_points":
            points = payload["fl_points"]
            if stands:
                return _nothing_changed(
                    f"Nothing changed: the fastest-lap bonus for **{label}** is already "
                    f"{points} pts in config **{name}**."
                )
            return (
                f"\u2705 Set fastest-lap bonus for **{label}** \u2192 {points} pts "
                f"in config **{name}**."
            )
        limit = payload["fl_position_limit"]
        if stands:
            return _nothing_changed(
                f"Nothing changed: the fastest-lap position limit for **{label}** is already "
                f"top {limit} in config **{name}**."
            )
        return (
            f"\u2705 Set fastest-lap position limit for **{label}** \u2192 top {limit} "
            f"eligible in config **{name}**."
        )

    def doing(payload: dict[str, Any]) -> str:
        label = _session(payload).label()
        name = str(payload["config"])
        if column(payload) == "fl_points":
            return (
                f"Setting the fastest-lap bonus for **{label}** to {payload['fl_points']} pts "
                f"in config **{name}**"
            )
        return (
            f"Setting the fastest-lap position limit for **{label}** to top "
            f"{payload['fl_position_limit']} in config **{name}**"
        )

    return Setting(
        kind=CONFIG_FASTEST_LAP,
        command=lambda payload: (
            "/results config fl" if column(payload) == "fl_points" else "/results config fl-plimit"
        ),
        doing=doing,
        check=check,
        save=save,
        reply=reply,
        writes=("points_config_fl",),
    )


def _config_import(modules: "ModuleService") -> Setting:
    """`/results config xml-import`, from the form or a file: positions and fastest laps.

    The payload is what the cog parsed and found in order; the change only writes it. An import
    naming no session writes nothing and says so.
    """

    async def check(ctx: CheckContext) -> Verdict:
        if not await modules.is_enabled(SWITCH_KEY):
            return Verdict.refuse(MODULE_OFF)
        name = str(ctx.payload["config"])
        if not await points_config_service.config_exists(ctx.db_path, name):
            return Verdict.refuse(_not_found(name))
        return Verdict.go()

    def fastest_lap_words(points: int | None, limit: int | None) -> str:
        return f"{points or 0} pts" + (f", limit P{limit}" if limit is not None else "")

    def value_lines(payload: dict[str, Any], saved: Saved) -> list[str]:
        """The values set, beneath the line, as "The record of what changed" asks, each with the
        one it replaced where the import changed it."""
        was = points_replaced(saved)
        was_fl = fastest_lap_replaced(saved)
        now_fl = fastest_lap_stored(saved)
        lines = []
        for session, pairs in payload["positions"].items():
            lines.append(
                f"{SessionType(session).label()}: "
                + ", ".join(
                    points_given(f"P{position} {points}", was, (session, int(position)))
                    for position, points in sorted(pairs)
                )
            )
        for session, (points, limit) in payload["fastest_laps"].items():
            if session in was_fl:
                points, limit = now_fl[session]
            line = f"{SessionType(session).label()} fastest lap: {fastest_lap_words(points, limit)}"
            if session in was_fl:
                line = replaced(line, fastest_lap_words(*was_fl[session]))
            lines.append(line)
        return lines

    async def save(db: "aiosqlite.Connection", payload: dict[str, Any]) -> Saved:
        name = str(payload["config"])
        positions = {
            SessionType(session): {int(position): int(points) for position, points in pairs}
            for session, pairs in payload["positions"].items()
        }
        fastest_laps = {
            SessionType(session): (int(points), None if limit is None else int(limit))
            for session, (points, limit) in payload["fastest_laps"].items()
        }
        saved = await points_config_service.xml_import_config_on(
            db, name, positions, fastest_laps
        )
        if not positions and not fastest_laps:
            # A file naming no session wrote nothing: recorded as that, never as a success.
            return dataclasses.replace(
                saved,
                outcome="Nothing changed",
                details=(f"config: {name}", "reason: the import named no session"),
            )
        return dataclasses.replace(
            saved,
            outcome="Success" if saved.changed else None,
            details=(f"config: {name}", *value_lines(payload, saved)),
            result={
                **saved.result,
                "fastest_laps": {
                    session: list(limits) for session, limits in fastest_lap_stored(saved).items()
                },
            },
        )

    def reply(payload: dict[str, Any], results: Mapping[str, dict[str, Any]]) -> str:
        if (payload["positions"] or payload["fastest_laps"]) and not results[SAVE]["changed"]:
            return _nothing_changed(
                "Nothing changed: every value imported already stands in config "
                f"**{payload['config']}**."
            )
        lines: list[str] = []
        for session, pairs in payload["positions"].items():
            lines.append(f"  **{SessionType(session).label()}**: {len(pairs)} position(s) updated")
        # An import naming no limit keeps the row's: the reply gives the limit the row holds.
        kept = results[SAVE].get("fastest_laps", {})
        for session, (points, limit) in payload["fastest_laps"].items():
            if session in kept:
                points, limit = kept[session]
            limit_text = f", limit P{limit}" if limit is not None else ""
            lines.append(f"  **{SessionType(session).label()}** FL: {points} pts{limit_text}")
        if payload["warnings"]:
            lines.append("\u26a0\ufe0f Warnings:")
            lines.extend(f"  \u2022 {w}" for w in payload["warnings"])
        summary = "\n".join(lines) or "No changes."
        return f"\u2705 Config **{payload['config']}** updated:\n{summary}"

    return Setting(
        kind=CONFIG_IMPORT,
        command=lambda _payload: "/results config xml-import",
        doing=lambda payload: f"Importing into config **{payload['config']}**",
        check=check,
        save=save,
        reply=reply,
        writes=("points_config_entries", "points_config_fl"),
        not_saved=_IMPORT_NOT_SAVED,
    )


async def _setup_season_refusal(
    ctx: CheckContext, seasons: "SeasonService", *, attaching: bool
) -> str | None:
    """Why the season the request named cannot take its points configurations changed, or None.

    The season is the server's latest, as the commands have always found it; one that is no
    longer the one asked about (a newer season began meanwhile) is not in setup either. Only a
    season in setup takes an attachment or a detachment.
    """
    season = await seasons.get_season_for_server()
    if season is None:
        return "\u274c No season found for this server."
    if season.id != int(ctx.payload["season_id"]) or season.status is not SeasonStatus.SETUP:
        return (
            "\u274c Config attachment is only allowed for seasons in SETUP."
            if attaching
            else "\u274c Config detachment is only allowed for seasons in SETUP."
        )
    return None


def _config_attach(modules: "ModuleService", seasons: "SeasonService") -> Setting:
    """`/results config append`: a configuration the server holds, attached to the season in setup.

    The season's status is judged before the name, so a season under way is refused for being
    under way whatever was typed (#132: a name the store does not hold is refused, naming the
    way out, since nothing below the check can tell a typo from a configuration).
    """

    async def check(ctx: CheckContext) -> Verdict:
        if not await modules.is_enabled(SWITCH_KEY):
            return Verdict.refuse(MODULE_OFF)
        refusal = await _setup_season_refusal(ctx, seasons, attaching=True)
        if refusal is not None:
            return Verdict.refuse(refusal)
        name = str(ctx.payload["config"])
        if not await points_config_service.config_exists(ctx.db_path, name):
            return Verdict.refuse(
                f"\u274c Config **{name}** does not exist on this server, so nothing was "
                "attached. Check the spelling, or create it with `/results config add`."
            )
        return Verdict.go()

    async def save(db: "aiosqlite.Connection", payload: dict[str, Any]) -> Saved:
        saved = await season_points_service.attach_config_on(
            db, int(payload["season_id"]), str(payload["config"])
        )
        return dataclasses.replace(saved, details=(f"config: {payload['config']}",))

    def reply(payload: dict[str, Any], results: Mapping[str, dict[str, Any]]) -> str:
        if not results[SAVE]["changed"]:
            return _nothing_changed(
                f"Nothing changed: config **{payload['config']}** is already attached to the "
                "current season."
            )
        return f"\u2705 Config **{payload['config']}** attached to the current season."

    return Setting(
        kind=CONFIG_ATTACH,
        command=lambda _payload: "/results config append",
        doing=lambda payload: f"Attaching config **{payload['config']}** to the current season",
        check=check,
        save=save,
        reply=reply,
        writes=("season_points_links",),
    )


def _config_detach(modules: "ModuleService", seasons: "SeasonService") -> Setting:
    """`/results config detach`: a configuration taken off the season in setup.

    A name the season does not hold is "Nothing changed", not a refusal.
    """

    async def check(ctx: CheckContext) -> Verdict:
        if not await modules.is_enabled(SWITCH_KEY):
            return Verdict.refuse(MODULE_OFF)
        refusal = await _setup_season_refusal(ctx, seasons, attaching=False)
        if refusal is not None:
            return Verdict.refuse(refusal)
        return Verdict.go()

    async def save(db: "aiosqlite.Connection", payload: dict[str, Any]) -> Saved:
        name = str(payload["config"])
        saved = await season_points_service.detach_config_on(db, int(payload["season_id"]), name)
        if not saved.changed:
            return dataclasses.replace(
                saved, details=(f"config: {name}", "reason: it was not attached")
            )
        return dataclasses.replace(saved, details=(f"config: {name}",))

    def reply(payload: dict[str, Any], results: Mapping[str, dict[str, Any]]) -> str:
        name = payload["config"]
        if not results[SAVE]["changed"]:
            return _nothing_changed(f"Config **{name}** is not attached to this season.")
        return f"\u2705 Config **{name}** detached from the current season."

    return Setting(
        kind=CONFIG_DETACH,
        command=lambda _payload: "/results config detach",
        doing=lambda payload: f"Detaching config **{payload['config']}** from the current season",
        check=check,
        save=save,
        reply=reply,
        writes=("season_points_links",),
    )


async def reserves_toggle_request(db_path: str, division_id: int, division: str) -> dict[str, Any]:
    """The payload of a `RESERVES` change that flips the division's reserve visibility.

    The flip is resolved here, from the state the member saw when they pressed, so that `shown`
    names the state asked for and not "the other one": a second press while the first waits asks
    the same thing, and the queue refuses it as a repeat. *division* is the name as typed, kept
    for the log and the reply.
    """
    shown = not await results_post_service.reserves_in_standings(db_path, division_id)
    return {"division_id": division_id, "division": division, "shown": shown}


def _reserves(modules: "ModuleService", seasons: "SeasonService") -> Setting:
    """`/results reserves toggle`: whether a division of the live season shows its reserves.

    The flip was resolved when the command was asked (`shown` is the state asked for), so a
    division found already in that state when the change runs, two presses having raced,
    changes nothing and says so.
    """

    async def check(ctx: CheckContext) -> Verdict:
        if not await modules.is_enabled(SWITCH_KEY):
            return Verdict.refuse(MODULE_OFF)
        season = await seasons.get_setup_or_active_season()
        if season is None:
            return Verdict.refuse(str(stage_refusal(None, "results reserves toggle")))
        refusal = stage_refusal(season.stage, "results reserves toggle")
        if refusal is not None:
            return Verdict.refuse(refusal)
        division_id = int(ctx.payload["division_id"])
        if not any(d.id == division_id for d in await seasons.get_divisions(season.id)):
            return Verdict.refuse(f"\u274c Division '{ctx.payload['division']}' not found.")
        return Verdict.go()

    async def save(db: "aiosqlite.Connection", payload: dict[str, Any]) -> Saved:
        shown = bool(payload["shown"])
        saved = await results_post_service.set_reserves_in_standings_on(
            db, int(payload["division_id"]), shown
        )
        # A division's flag is binary, so a change is a change from the other state.
        line = f"reserves in standings: {'visible' if shown else 'hidden'}"
        if saved.changed:
            line = replaced(line, "hidden" if shown else "visible")
        return dataclasses.replace(
            saved, details=(f"division: {payload['division']}", line)
        )

    def reply(payload: dict[str, Any], results: Mapping[str, dict[str, Any]]) -> str:
        state = "visible" if payload["shown"] else "hidden"
        if not results[SAVE]["changed"]:
            return _nothing_changed(
                f"Nothing changed: reserve visibility for **{payload['division']}** is "
                f"already **{state}**."
            )
        return f"\u2705 Reserve visibility for **{payload['division']}** set to **{state}**."

    return Setting(
        kind=RESERVES,
        command=lambda _payload: "/results reserves toggle",
        doing=lambda payload: (
            f"Setting reserve visibility for **{payload['division']}** to "
            f"**{'visible' if payload['shown'] else 'hidden'}**"
        ),
        check=check,
        save=save,
        reply=reply,
        writes=("division_results_config",),
    )


def points_settings(*, modules: "ModuleService", seasons: "SeasonService") -> tuple[Setting, ...]:
    """The points configurations' settings: the services are read through those handed in."""
    return (
        _config_add(modules),
        _config_remove(modules),
        _config_points(modules),
        _config_fastest_lap(modules),
        _config_import(modules),
        _config_attach(modules, seasons),
        _config_detach(modules, seasons),
        _reserves(modules, seasons),
    )


def xml_import_named(config_name: str) -> str:
    """`/results config xml-import` as its log lines name it: with the configuration it writes."""
    return f"`/results config xml-import` into configuration {config_name}"


async def run_xml_import(
    interaction: discord.Interaction,
    queue: ChangeQueue,
    xml_text: str,
    config_name: str,
) -> None:
    """Shared logic for modal and file-attachment XML import paths.

    Parses and validates the payload, then asks the import as a change. What cannot be read, or
    is out of order, is refused here at once, in the standard refusal form with its detail as the
    reason; the configuration and the module are judged by the change's check, at the ask and as
    it starts. The change writes the values, records them and replies; a fault in its save is the
    setting's, saves nothing and says to run the import again.
    """
    what = xml_import_named(config_name)

    # --- parse ------------------------------------------------------------
    try:
        payload, warnings = parse_xml_payload(xml_text)
    except XmlImportError as exc:
        error_text = "\n".join(f"  • {e}" for e in exc.errors)
        await refuse(
            interaction,
            f"❌ XML parse/validation failed:\n{error_text}",
            what=what,
            reason=f"XML parse/validation failed: {'; '.join(exc.errors)}",
        )
        return

    # --- semantic validation (monotonic ordering) -------------------------
    mono_errors = validate_payload(payload, config_name)
    if mono_errors:
        error_text = "\n".join(f"  • {e}" for e in mono_errors)
        await refuse(
            interaction,
            f"❌ Points ordering validation failed:\n{error_text}",
            what=what,
            reason=f"points ordering validation failed: {'; '.join(mono_errors)}",
        )
        return

    # --- ask --------------------------------------------------------------
    await queue.ask(
        CONFIG_IMPORT,
        {
            "config": config_name,
            "positions": {
                session.value: [[position, points] for position, points in pairs.items()]
                for session, pairs in payload.positions.items()
            },
            "fastest_laps": {
                session.value: [points, limit]
                for session, (points, limit) in payload.fastest_laps.items()
            },
            "warnings": list(warnings),
        },
        interaction=interaction,
        what=what,
    )


__all__ = [
    "CONFIG_ADD", "CONFIG_ATTACH", "CONFIG_DETACH", "CONFIG_FASTEST_LAP", "CONFIG_IMPORT",
    "CONFIG_POINTS", "CONFIG_REMOVE", "MODULE_OFF", "RESERVES", "points_settings",
    "reserves_toggle_request", "run_xml_import", "xml_import_named",
]
