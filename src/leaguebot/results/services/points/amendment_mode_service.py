"""The amendment mode of a season's points, in results.

Results owns the mode's tables (`season_amendment_state`, `season_modification_entries`,
`season_modification_fl`), so it holds the readers of them here. A season in the mode edits a
modification store rather than the configurations it scores on. The readers say whether the
mode is on and whether it is modified, whether a staged table reads out of order
(`validate_modification_ordering`) and how it differs from the table in force
(`get_modification_store_diff`: every staged change, the fastest lap's bonus and limit
included). The writers (`set_amendment_mode_on`, `revert_on`, `stage_points_on`,
`stage_fastest_lap_on`) write on the connection a settings change
hands them, commit nothing, and answer what they did as a `Saved`: whether anything changed and
the audit entries the queue saves with it. A request for what the store already holds changes
nothing, leaves the modified flag as it stood and records nothing. That the mode is on, that the
season is the live one and that no approval is in hand are the settings' checks to judge, not the
writers'. `review_panel` composes `/results amend review`'s panel: the text (the change's diff,
attendance's warning of the sanctions approving would apply, what keeps it from being approved,
and the hold of an open round amendment) and the staged changes that diff lists, which are all an
approval of the panel may install.
"""
from __future__ import annotations

from itertools import groupby
from typing import TYPE_CHECKING, NamedTuple

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import AuditRecord
from leaguebot.core.models.round import RoundStatus
from leaguebot.core.models.season import Season
from leaguebot.core.services.seasons.season_service import (
    division_rounds_in_order_on,
    season_divisions_on,
)
from leaguebot.framework.services.queue.setting_change import Saved
from leaguebot.results.models.amendment_state import SeasonAmendmentState
from leaguebot.results.services.points.points_amendment_faults import (
    ApprovalFaultKind,
    approval_faults,
)
from leaguebot.results.services.points.season_points_service import staged_points_changes_on
from leaguebot.results.services.round_amendment.amendment_writes import open_amendment_in_season
from leaguebot.results.utils.points_ordering import (
    ordering_comparison,
    ordering_message,
    ordering_violations,
)

if TYPE_CHECKING:
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.framework.utils.league_bot import LeagueBot
    from leaguebot.image.services.render.image_drawing import ImageDrawing
    from leaguebot.results.services.module.attendance_hook import AttendanceAfterReview


async def get_amendment_state(db_path: str, season_id: int) -> SeasonAmendmentState | None:
    """Return SeasonAmendmentState or None if no record exists."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT season_id, amendment_active, modified_flag FROM season_amendment_state WHERE season_id = ?",
            (season_id,),
        )
        row = await cursor.fetchone()
    if row is None:
        return None
    return SeasonAmendmentState(
        season_id=row["season_id"],
        amendment_active=bool(row["amendment_active"]),
        modified_flag=bool(row["modified_flag"]),
    )


async def modification_ordering_warnings_on(
    db: aiosqlite.Connection,
    season_id: int,
    config_name: str,
    session_type: str,
) -> list[str]:
    """How one staged session's table now reads out of order, if it does, read on *db* so a save
    can judge the table it has just written.

    The modification store's answer to
    :func:`leaguebot.results.services.points.points_config_service.ordering_warnings_on`, and given on
    the same terms: a staged edit that breaks the ordering **warns and still applies**. A manager
    restructuring a table mid-season moves through the same transient states as one building it in
    the first place, and the refusal waits for the approval, which is where the table would stop
    being staged and start scoring a championship.
    """
    cursor = await db.execute(
        "SELECT position, points FROM season_modification_entries "
        "WHERE season_id = ? AND config_name = ? AND session_type = ?",
        (season_id, config_name, session_type),
    )
    rows = await cursor.fetchall()
    return [
        ordering_comparison(violation)
        for violation in ordering_violations([(r["position"], r["points"]) for r in rows])
    ]


_COPY_ENTRIES = """
    INSERT INTO season_modification_entries (season_id, config_name, session_type, position, points)
    SELECT season_id, config_name, session_type, position, points
    FROM season_points_entries WHERE season_id = ?
"""
_COPY_FL = """
    INSERT INTO season_modification_fl (season_id, config_name, session_type, fl_points, fl_position_limit)
    SELECT season_id, config_name, session_type, fl_points, fl_position_limit
    FROM season_points_fl WHERE season_id = ?
"""


async def validate_modification_ordering(db_path: str, season_id: int) -> list[str]:
    """Return ordering errors in the modification store, in approval's own words.

    The mid-season counterpart to the season approval's ordering gate. Both guard the
    same thing — the table a championship is scored on — and a rule that held only at
    approval would be a rule a league could step around by amending afterwards, with
    every round rescored against the bad table on the spot.
    """
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT config_name, session_type, position, points "
            "FROM season_modification_entries WHERE season_id = ? "
            "ORDER BY config_name, session_type, position",
            (season_id,),
        )
        rows = await cursor.fetchall()

    errors: list[str] = []
    for (config_name, session_type), group in groupby(
        rows, key=lambda r: (r["config_name"], r["session_type"])
    ):
        pairs = [(r["position"], r["points"]) for r in group]
        errors.extend(
            ordering_message(config_name, session_type, violation)
            for violation in ordering_violations(pairs)
        )
    return errors


async def get_modification_store_diff(db_path: str, season_id: int) -> str:
    """The diff the review shows: every staged change, each value from what to what.

    Built from `season_points_service.staged_points_changes_on`, the comparison an approval
    reports from, so the diff names each position's points and each session's fastest-lap
    bonus and position limit that ✅ Approve would install, and none that it would not.
    """
    async with get_connection(db_path) as db:
        changes = await staged_points_changes_on(db, season_id)
    return _diff_text(tuple(changes.lines()))


def _diff_text(listed: tuple[str, ...]) -> str:
    """The diff of the staged changes *listed*, one line each, as the review shows it."""
    if not listed:
        return "No changes in modification store."
    count = len(listed)
    header = f"**{count} change{'s' if count != 1 else ''} staged:**"
    return header + "\n" + "\n".join(listed)


class ApprovalDivision(NamedTuple):
    """One division of the season as the approval reads it."""

    id: int
    name: str
    #: The first round that was not cancelled, None where it has none.
    first_round_id: int | None
    #: The latest round awaiting appeal verdicts or final, None where it has none.
    latest_round_id: int | None


async def approval_divisions_on(
    db: aiosqlite.Connection, season_id: int
) -> list[ApprovalDivision]:
    """The season's divisions in tier order, a cancelled one included, each with its first round
    that was not cancelled and its latest round awaiting appeals or final (None where it has
    none), read through core's services. The one reading of them, for the approval of a points
    amendment judges its sanctions at the latest round that the review panel's warning names."""
    divisions: list[ApprovalDivision] = []
    for division in await season_divisions_on(db, season_id):
        rounds = await division_rounds_in_order_on(db, division.id)
        first = next((r.id for r in rounds if r.status != RoundStatus.CANCELLED), None)
        latest = next(
            (
                r.id for r in reversed(rounds)
                if r.status in (RoundStatus.AWAITING_APPEAL_VERDICTS, RoundStatus.FINAL)
            ),
            None,
        )
        divisions.append(ApprovalDivision(division.id, division.name, first, latest))
    return divisions


async def _sanction_warning_on(
    db_path: str, season_id: int, attendance: AttendanceAfterReview
) -> list[str]:
    """Attendance's warning of the sanctions approving would apply (#722), division by division:
    each division with a round awaiting appeal verdicts or final is asked as a points amendment is
    judged, at its latest such round, which is the subject and the latest alike. Attendance's own
    lines, which are none while attendance is off or nobody reaches a limit."""
    lines: list[str] = []
    async with get_connection(db_path) as db:
        latest = [
            (division.id, division.latest_round_id)
            for division in await approval_divisions_on(db, season_id)
            if division.latest_round_id is not None
        ]
    for division_id, round_id in latest:
        lines.extend(await attendance.sanction_warnings(
            division_id, subject_round_id=round_id, latest_round_id=round_id, mode="points",
        ))
    return lines


def review_about(season_id: int) -> str:
    """What the amend review panel of season *season_id* is about, one panel being open on it at
    a time (`OneShotView`)."""
    return f"results.amend.review:{season_id}"


class ReviewPanel(NamedTuple):
    """The amend review panel as drawn."""

    text: str
    #: The staged changes' lines, from the one read the text's diff is written from: all an
    #: approval of this panel may install (`points_amendment_change`).
    listed: tuple[str, ...]


async def review_panel(
    db_path: str, season: Season, *, bot: LeagueBot, module_service: ModuleService,
    attendance: AttendanceAfterReview, drawing: ImageDrawing,
) -> ReviewPanel | None:
    """The amend review panel, or None where the season is not in amendment mode.

    The staged changes' diff, attendance's warning of the sanctions approving would apply, then
    what would refuse an approval, each shown while a manager
    is deciding: the points out of order, the channels that could not publish, an amendment of
    a round still open. The same three are read again at the press, by the change that
    approves. *attendance* is
    attendance's share of a round's review, asked for its channels' faults, and *drawing* the
    image module's, which says whether a channel will be sent pictures.
    """
    state = await get_amendment_state(db_path, season.id)
    if state is None or not state.amendment_active:
        return None

    async with get_connection(db_path) as db:
        listed = tuple((await staged_points_changes_on(db, season.id)).lines())
    diff = _diff_text(listed)

    warning = await _sanction_warning_on(db_path, season.id, attendance)
    if warning:
        diff += "\n\n" + "\n".join(warning)

    # The ordering is shown in the panel, not saved for the press. A manager asked to
    # approve a change should be able to see what is wrong with it while deciding,
    # rather than press Approve and be refused — the diff is the whole basis for the
    # decision, and this is part of what the diff means.
    ordering_errors = await validate_modification_ordering(db_path, season.id)
    if ordering_errors:
        bullet_list = "\n- ".join(ordering_errors)
        diff += (
            f"\n\n\u26a0\ufe0f **These changes cannot be approved \u2014 the points would be "
            f"out of order:**\n- {bullet_list}\n"
            f"A lower position cannot be worth as much as the one above it. Repair the "
            f"staged table, or `/results amend revert` to start again from the season's own."
        )

    # Shown in the panel for the same reason the ordering is, and read again at the
    # press: an approval that cannot be published is refused entire rather than
    # half-made (#187), and a manager should meet that while deciding rather than
    # after pressing Approve.
    faults = await approval_faults(
        db_path, season.id, bot, module_service=module_service, attendance=attendance,
        drawing=drawing,
    )
    if faults.kind is ApprovalFaultKind.SEASON:
        diff += (
            "\n\n⛔ **These changes cannot be approved — the season could not be read.**\n"
            "Nothing would be changed."
        )
    elif faults.lines:
        bullet_list = "\n- ".join(faults.lines)
        diff += (
            f"\n\n⛔ **These changes cannot be approved — the result could not "
            f"be published:**\n- {bullet_list}\n"
            f"Approving rescores every round of every division and reposts each one, so "
            f"it is refused entire while any of that cannot be done — nothing would "
            f"be changed."
        )
        # Only a channel is repaired by a channel command: a fault of the bot's reach of the
        # server carries its own next step (#513).
        if faults.kind is ApprovalFaultKind.CHANNELS:
            diff += (
                " Repair the channels with `/results channel results`, "
                "`/results channel standings`, `/attendance channel attendance` or "
                "`/results channel verdicts`, then run `/results amend review` again."
            )

    # **Not while a round is being amended** (#345, decided 2026-09-21). An amendment's
    # first stage writes its corrections and recalculates its division, publishing nothing
    # until its last stage is approved; approving here reposts every round of every
    # division from the same database, and would publish them unapproved. Shown in the
    # panel and read again at the press, as the two refusals above are.
    # Imported here: the change that approves imports this module.
    from leaguebot.results.services.points.points_amendment_change import held_text

    held = await open_amendment_in_season(db_path, season.id)
    if held is not None:
        diff += (
            "\n\n\u23f8\ufe0f **These changes cannot be approved yet.** " + held_text(held)
        )

    return ReviewPanel(diff, listed)


async def _state_on(db: aiosqlite.Connection, season_id: int) -> tuple[bool, bool]:
    """``(amendment_active, modified_flag)`` of the season on *db*; both False with no record."""
    cursor = await db.execute(
        "SELECT amendment_active, modified_flag FROM season_amendment_state WHERE season_id = ?",
        (season_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        return False, False
    return bool(row["amendment_active"]), bool(row["modified_flag"])


async def _copy_season_points_on(db: aiosqlite.Connection, season_id: int) -> None:
    """Empty the season's modification store and fill it from the points the season scores on."""
    await db.execute("DELETE FROM season_modification_entries WHERE season_id = ?", (season_id,))
    await db.execute("DELETE FROM season_modification_fl WHERE season_id = ?", (season_id,))
    await db.execute(_COPY_ENTRIES, (season_id,))
    await db.execute(_COPY_FL, (season_id,))


async def set_amendment_mode_on(db: aiosqlite.Connection, season_id: int, active: bool) -> Saved:
    """Turn amendment mode on or off for *season_id* on *db*, committing nothing.

    On: the store is filled with a copy of the season's points and the modified flag is clear.
    Off: the store is emptied and the flag cleared; that nothing is staged is the setting's check
    to judge, so no staged change is thrown away here unrecorded. A season already in the state
    asked for changes nothing (turning it on again would throw away what is staged). One
    `POINTS_AMENDMENT_MODE_SET` entry, from the old state to the new.
    """
    was_active, _ = await _state_on(db, season_id)
    if was_active == active:
        return Saved(changed=False)
    if active:
        await db.execute(
            "INSERT OR REPLACE INTO season_amendment_state "
            "(season_id, amendment_active, modified_flag) VALUES (?, 1, 0)",
            (season_id,),
        )
        await _copy_season_points_on(db, season_id)
    else:
        await db.execute("DELETE FROM season_modification_entries WHERE season_id = ?", (season_id,))
        await db.execute("DELETE FROM season_modification_fl WHERE season_id = ?", (season_id,))
        await db.execute(
            "UPDATE season_amendment_state SET amendment_active = 0, modified_flag = 0 "
            "WHERE season_id = ?",
            (season_id,),
        )
    return Saved(
        changed=True,
        audits=(AuditRecord(
            "POINTS_AMENDMENT_MODE_SET",
            {"season_id": season_id, "amendment_active": was_active},
            {"season_id": season_id, "amendment_active": active},
        ),),
    )


async def _staged_rows_on(db: aiosqlite.Connection, season_id: int) -> list[dict[str, object]]:
    """Every row of the store that differs from the points the season scores on, as the store
    holds it: a position's points (None where the store holds none) or a session's fastest-lap
    bonus and limit."""
    rows: list[dict[str, object]] = []
    for table, key, value in (
        ("entries", ("config_name", "session_type", "position"), ("points",)),
        ("fl", ("config_name", "session_type"), ("fl_points", "fl_position_limit")),
    ):
        columns = ", ".join(key + value)
        live: dict[tuple[object, ...], tuple[object, ...]] = {}
        staged: dict[tuple[object, ...], tuple[object, ...]] = {}
        for name, held in (("season_points", live), ("season_modification", staged)):
            cursor = await db.execute(
                f"SELECT {columns} FROM {name}_{table} WHERE season_id = ?", (season_id,)
            )
            for row in await cursor.fetchall():
                held[tuple(row[c] for c in key)] = tuple(row[c] for c in value)
        for found in sorted(live.keys() | staged.keys(), key=repr):
            if live.get(found) == staged.get(found):
                continue
            held_values = staged.get(found, (None,) * len(value))
            rows.append({**dict(zip(key, found)), **dict(zip(value, held_values))})
    return rows


async def revert_on(db: aiosqlite.Connection, season_id: int) -> Saved:
    """Put the season's modification store back to its points on *db*, committing nothing.

    The store is emptied and refilled from the points the season scores on, and the modified
    flag cleared. Nothing staged (the flag clear) changes nothing. One `POINTS_AMENDMENT_REVERTED`
    entry whose old value lists each row of the store that differed from the season's points, as
    the store held it, and whose new value lists none.
    """
    _, modified = await _state_on(db, season_id)
    if not modified:
        return Saved(changed=False)
    staged = await _staged_rows_on(db, season_id)
    await _copy_season_points_on(db, season_id)
    await db.execute(
        "UPDATE season_amendment_state SET modified_flag = 0 WHERE season_id = ?", (season_id,)
    )
    return Saved(
        changed=True,
        audits=(AuditRecord(
            "POINTS_AMENDMENT_REVERTED",
            {"season_id": season_id, "staged": staged},
            {"season_id": season_id, "staged": []},
        ),),
    )


async def _flag_modified_on(db: aiosqlite.Connection, season_id: int) -> None:
    await db.execute(
        "UPDATE season_amendment_state SET modified_flag = 1 WHERE season_id = ?", (season_id,)
    )


def _staged_position(
    season_id: int, config_name: str, session_type: str, position: int, points: int | None
) -> dict[str, object]:
    """One staged position as an audit entry records it."""
    return {
        "season_id": season_id, "config": config_name, "session_type": session_type,
        "position": position, "points": points,
    }


async def stage_points_on(
    db: aiosqlite.Connection,
    season_id: int,
    config_name: str,
    session_type: str,
    pairs: list[tuple[int, int]],
) -> Saved:
    """Stage every ``(position, points)`` of *pairs* in the store on *db*, committing nothing.

    One `POINTS_AMENDMENT_STAGED` entry for each position whose staged points change, from what
    to what, and the modified flag set when any does; positions already staged at what is asked
    write nothing, and where none changes the answer is unchanged and the flag stands as it was.
    A position repeated in *pairs* takes its last value.
    """
    audits = []
    for position, points in pairs:
        cursor = await db.execute(
            "SELECT points FROM season_modification_entries "
            "WHERE season_id = ? AND config_name = ? AND session_type = ? AND position = ?",
            (season_id, config_name, session_type, position),
        )
        row = await cursor.fetchone()
        old = None if row is None else row["points"]
        if old == points:
            continue
        await db.execute(
            "INSERT OR REPLACE INTO season_modification_entries "
            "(season_id, config_name, session_type, position, points) VALUES (?, ?, ?, ?, ?)",
            (season_id, config_name, session_type, position, points),
        )
        audits.append(AuditRecord(
            "POINTS_AMENDMENT_STAGED",
            _staged_position(season_id, config_name, session_type, position, old),
            _staged_position(season_id, config_name, session_type, position, points),
        ))
    if audits:
        await _flag_modified_on(db, season_id)
    return Saved(changed=bool(audits), audits=tuple(audits))


def _staged_fastest_lap_value(
    season_id: int, config_name: str, session_type: str, fl_points: int | None, limit: int | None
) -> dict[str, object]:
    """One staged fastest-lap row as an audit entry records it."""
    return {
        "season_id": season_id, "config": config_name, "session_type": session_type,
        "fl_points": fl_points, "fl_position_limit": limit,
    }


async def stage_fastest_lap_on(
    db: aiosqlite.Connection,
    season_id: int,
    config_name: str,
    session_type: str,
    *,
    fl_points: int | None = None,
    fl_position_limit: int | None = None,
) -> Saved:
    """Stage a race session's fastest-lap bonus and/or position limit on *db*, committing nothing.

    Only the column given is staged; the other stays as the store holds it, the bonus being 0
    and the limit unset where the store has no row yet. A value the store already holds changes
    nothing: no write, no entry, the modified flag as it stood. Otherwise one
    `POINTS_AMENDMENT_FL_STAGED` entry records the row as it was and as it is, and the flag is set.
    """
    cursor = await db.execute(
        "SELECT fl_points, fl_position_limit FROM season_modification_fl "
        "WHERE season_id = ? AND config_name = ? AND session_type = ?",
        (season_id, config_name, session_type),
    )
    existing = await cursor.fetchone()
    old = (existing["fl_points"], existing["fl_position_limit"]) if existing else (None, None)
    held = {"fl_points": old[0], "fl_position_limit": old[1]}
    asked = {"fl_points": fl_points, "fl_position_limit": fl_position_limit}
    if existing is not None and all(
        held[name] == value for name, value in asked.items() if value is not None
    ):
        return Saved(changed=False)
    new_points = fl_points if fl_points is not None else (old[0] if existing else 0)
    new_limit = fl_position_limit if fl_position_limit is not None else old[1]
    await db.execute(
        """
        INSERT INTO season_modification_fl (season_id, config_name, session_type, fl_points, fl_position_limit)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT (season_id, config_name, session_type)
        DO UPDATE SET fl_points = excluded.fl_points, fl_position_limit = excluded.fl_position_limit
        """,
        (season_id, config_name, session_type, new_points, new_limit),
    )
    await _flag_modified_on(db, season_id)
    return Saved(
        changed=True,
        audits=(AuditRecord(
            "POINTS_AMENDMENT_FL_STAGED",
            _staged_fastest_lap_value(season_id, config_name, session_type, old[0], old[1]),
            _staged_fastest_lap_value(season_id, config_name, session_type, new_points, new_limit),
        ),),
    )
