"""penalty_service.py — Post-race penalty staging and application."""
from __future__ import annotations

import datetime
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.results.models.points_config import SessionType
from leaguebot.core.utils.input_validator import (
    is_disqualification,
    is_no_further_action,
    parse_gap,
    parse_penalty_seconds,
    parse_time,
)
from leaguebot.results.stores import session_result_store, verdict_store
from leaguebot.results.stores.verdict_store import VERDICT_TABLES

if TYPE_CHECKING:
    from leaguebot.results.services.module.attendance_hook import AttendanceAfterReview
    from leaguebot.results.services.review.review_state import StagedPardon

log = logging.getLogger(__name__)


@dataclass
class StagedPenalty:
    driver_user_id: int
    session_type: SessionType
    #: ``NFA`` is no further action (#138): a finding that the incident was investigated and no
    #: penalty follows. It carries no seconds, as ``DSQ`` does, and alters no classification.
    penalty_type: Literal["TIME", "DSQ", "NFA"]
    penalty_seconds: int | None
    description: str = ""
    justification: str = ""
    #: Who decided this and when, where it was read back from a decided round rather than typed
    #: now (#345). An amendment writes a round's decisions out again, and a verdict it keeps
    #: must keep its author and its time — otherwise every kept verdict would name the admin who
    #: amended the round, at the moment they did. None for a decision staged now, which takes
    #: the approving manager and the time of approval as it always has.
    decided_by: str | None = None
    decided_at: str | None = None

    def to_payload(self) -> dict[str, Any]:
        """This staged penalty as plain data, for the payload of a change on the queue (#439)."""
        return {
            "driver_user_id": self.driver_user_id,
            "session_type": self.session_type.value,
            "penalty_type": self.penalty_type,
            "penalty_seconds": self.penalty_seconds,
            "description": self.description,
            "justification": self.justification,
            "decided_by": self.decided_by,
            "decided_at": self.decided_at,
        }

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "StagedPenalty":
        """The staged penalty `to_payload` gave."""
        return cls(
            driver_user_id=int(payload["driver_user_id"]),
            session_type=SessionType(payload["session_type"]),
            penalty_type=payload["penalty_type"],
            penalty_seconds=payload["penalty_seconds"],
            description=payload.get("description", ""),
            justification=payload.get("justification", ""),
            decided_by=payload.get("decided_by"),
            decided_at=payload.get("decided_at"),
        )


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def validate_penalty_input(
    driver_user_id: int,
    session_type: SessionType,
    penalty_value: str,
    current_time_ms: int | None = None,
    current_time_penalty_s: int | None = None,
) -> StagedPenalty | str:
    """Parse penalty_value for the given session.

    Returns a StagedPenalty on success or an error string on failure.

    Args:
        driver_user_id: The Discord user ID of the driver.
        session_type: The session the penalty applies to.
        penalty_value: Raw input string, e.g. ``+5s``, ``-3``, ``10``, ``DSQ``, ``NFA``.
        current_time_ms: The driver's current total race time in milliseconds.
            When provided, negative penalties are rejected if they would make
            the resulting time negative.  Pass ``None`` to skip this check.
        current_time_penalty_s: The driver's currently applied time penalty in
            seconds (``post_race_time_penalties`` column).  When provided,
            negative penalties are rejected if their absolute value exceeds
            this figure — you cannot remove more penalty than was applied.
    """
    if is_disqualification(penalty_value):
        return StagedPenalty(
            driver_user_id=driver_user_id,
            session_type=session_type,
            penalty_type="DSQ",
            penalty_seconds=None,
        )

    # Taken before the qualifying refusal: it alters nothing, so a qualifying incident can be
    # cleared as well as a race one.
    if is_no_further_action(penalty_value):
        return StagedPenalty(
            driver_user_id=driver_user_id,
            session_type=session_type,
            penalty_type="NFA",
            penalty_seconds=None,
        )

    if session_type.is_qualifying:
        return "Only DSQ or NFA (no further action) is accepted for qualifying sessions."

    seconds = parse_penalty_seconds(penalty_value)
    if seconds is None:
        return (
            "Invalid penalty. Use seconds (e.g. `5`, `+5s`, `-3s`), `DSQ`, "
            "or `NFA` for no further action."
        )

    # A penalty of no seconds is no sanction (#138). It was the only way to publish a cleared
    # driver before no further action existed, and it published them as sanctioned.
    if seconds == 0:
        return (
            "A penalty of no seconds is no sanction. To clear the driver, enter `NFA` "
            "for no further action."
        )

    if seconds < 0 and current_time_penalty_s is not None:
        if abs(seconds) > current_time_penalty_s:
            return (
                f"A {seconds}s penalty cannot be applied — the driver only has "
                f"{current_time_penalty_s}s of time penalties in this session."
            )

    if seconds < 0 and current_time_ms is not None:
        resulting_ms = current_time_ms + seconds * 1000
        if resulting_ms < 0:
            return (
                f"A {seconds}s penalty would result in a negative race time. "
                "Please review your input."
            )

    return StagedPenalty(
        driver_user_id=driver_user_id,
        session_type=session_type,
        penalty_type="TIME",
        penalty_seconds=seconds,
    )


def staged_seconds(
    staged: list[StagedPenalty], driver_user_id: int, session_type: SessionType
) -> int:
    """The seconds *staged* puts on one driver in one session: the sum of their TIME entries,
    the negative sanctions taken off it."""
    return sum(
        sp.penalty_seconds
        for sp in staged
        if sp.driver_user_id == driver_user_id
        and sp.session_type == session_type
        and sp.penalty_type == "TIME"
        and sp.penalty_seconds is not None
    )


async def seconds_carried_on(
    db: aiosqlite.Connection, round_id: int, session_type: SessionType, driver_user_id: int
) -> int:
    """The time penalties on the driver's race result, in whole seconds: those given in the game,
    after the race and on appeal together [RES-REV-046]; 0 where they have no such row.

    *driver_user_id* is the account the row stands under, which a staged penalty carries.
    """
    row = await (
        await db.execute(
            "SELECT rsr.ingame_time_penalties_ms, rsr.postrace_time_penalties_ms, "
            "rsr.appeal_time_penalties_ms FROM session_results sr "
            "JOIN race_session_results rsr ON rsr.session_result_id = sr.id "
            "WHERE sr.round_id = ? AND sr.session_type = ? AND sr.status = 'ACTIVE' "
            "AND rsr.driver_user_id = ?",
            (round_id, session_type.value, driver_user_id),
        )
    ).fetchone()
    if row is None:
        return 0
    return (
        (row["ingame_time_penalties_ms"] or 0)
        + (row["postrace_time_penalties_ms"] or 0)
        + (row["appeal_time_penalties_ms"] or 0)
    ) // 1000


def to_remove_first(
    carried_s: int, staged: list[StagedPenalty], driver_user_id: int, session_type: SessionType
) -> list[int]:
    """The places in *staged* of the negative sanctions to remove, newest first, so that the
    driver has no more time taken back than penalties in the session [RES-REV-047]: none where
    they have no more already.

    *carried_s* is what their result carries (`seconds_carried_on`); a caller measuring the
    removal of an entry of *staged* passes it less that entry's seconds, so that the places stay
    those of the list as the review numbers it.
    """
    total = carried_s + staged_seconds(staged, driver_user_id, session_type)
    places: list[int] = []
    for place in reversed(range(len(staged))):
        if total >= 0:
            break
        sp = staged[place]
        if (
            sp.driver_user_id == driver_user_id
            and sp.session_type == session_type
            and sp.penalty_type == "TIME"
            and sp.penalty_seconds is not None
            and sp.penalty_seconds < 0
        ):
            places.append(place)
            total -= sp.penalty_seconds
    return places


# ---------------------------------------------------------------------------
# Time helpers
# ---------------------------------------------------------------------------

def _time_to_ms(time_str: str) -> int | None:
    """A stored time in milliseconds, or None where there is none (``-``, ``N/A``, empty).

    Read by the shared strict parser (#362). Every stored time was written in its form, by
    the results paste or by `_ms_to_time`, so a value outside it is refused rather than
    guessed.
    """
    if not time_str or time_str.strip() in ("-", "N/A", ""):
        return None
    return parse_time(time_str)


def _ms_to_time(ms: int) -> str:
    """Format total milliseconds as HH:MM:SS.mmm."""
    total_s, ms_part = divmod(ms, 1000)
    total_m, secs = divmod(total_s, 60)
    hours, mins = divmod(total_m, 60)
    if hours:
        return f"{hours}:{mins:02d}:{secs:02d}.{ms_part:03d}"
    return f"{mins}:{secs:02d}.{ms_part:03d}"


def _delta_to_ms(delta_str: str) -> int | None:
    """A stored gap to the leader in milliseconds, or None — read by the shared parser."""
    return parse_gap(delta_str)


def _ms_to_delta(gap_ms: int) -> str:
    """Format a gap in milliseconds as a delta string (+SS.mmm, +M:SS.mmm, etc.)."""
    total_s, ms_part = divmod(gap_ms, 1000)
    total_m, secs = divmod(total_s, 60)
    hours, mins = divmod(total_m, 60)
    if hours:
        return f"+{hours}:{mins:02d}:{secs:02d}.{ms_part:03d}"
    if mins:
        return f"+{mins}:{secs:02d}.{ms_part:03d}"
    return f"+{secs}.{ms_part:03d}"


def _apply_time_penalty(total_time_str: str, penalty_seconds: int) -> str:
    """Add *penalty_seconds* (positive or negative) to a total-time string.

    Returns the adjusted time string, or the original string unchanged when
    the time cannot be parsed.

    Note: callers (i.e. ``validate_penalty_input``) are responsible for
    guaranteeing that the resulting time is non-negative before calling this
    function.  No floor clamp is applied here.
    """
    ms = _time_to_ms(total_time_str)
    if ms is None:
        return total_time_str  # Cannot parse — leave unchanged
    ms += penalty_seconds * 1000
    return _ms_to_time(ms)


def _after_the_disqualified(row: dict) -> tuple[bool, int]:
    """Sort key for the rows a review leaves in place: the disqualified come last.

    A driver disqualified at a penalty review is ranked last in that session
    [RES-SCO-012]: after the lapped, retired and
    non-starting drivers as well as the classified finishers. The old finishing
    position alone is not enough, because the driver was ranked above them
    before the review and would keep that place. These rows are ordered by
    ``(outcome == "DSQ", finishing_position)``, so the disqualified fall last and
    keep their order among themselves. *row* carries ``outcome`` and ``fp``, the
    old finishing position.
    """
    return (row["outcome"] == "DSQ", row["fp"])


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------

async def apply_penalties_on(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    staged: list[StagedPenalty],
    applied_by: int,
    *,
    now: datetime.datetime,
    _phase: Literal["PENALTY", "APPEAL"] = "PENALTY",
) -> list[dict]:
    """Apply a list of staged penalties on the connection it is handed, committing nothing.

    Inserts one row into ``penalty_records`` per staged penalty and returns
    the list of inserted record dicts (including ``id`` from the DB).

    This applies and nothing more (#482): it writes no line to the log channel and does not
    recompute or repost, because every caller is an approval or an amendment stage that does
    both itself and whose own line carries what was applied.

    The caller saves, so a change's one save can hold the penalties with the points, the
    standings and the attendance, and stamps them: *now* is the time a record is given where
    its staged penalty carries none of its own, taken from the queue's clock and never read
    here.
    """
    # Map (session_type_value, driver_user_id) -> new table row id (race or qual)
    driver_to_new_result_id: dict[tuple[str, int], int] = {}
    inserted_records: list[dict] = []

    # Group staged penalties by session_type
    session_types = {sp.session_type for sp in staged}

    for session_type in session_types:
        session_penalties = [sp for sp in staged if sp.session_type == session_type]

        # Fetch the session_result for this round + session
        cursor = await db.execute(
            "SELECT id FROM session_results WHERE round_id = ? AND session_type = ? AND status = 'ACTIVE'",
            (round_id, session_type.value),
        )
        sr_row = await cursor.fetchone()
        if sr_row is None:
            log.warning(
                "apply_penalties_on: no ACTIVE session_result for round %s, session %s",
                round_id,
                session_type.value,
            )
            continue
        session_result_id: int = sr_row["id"]

        # No further action alters no classification (#138), so a session nothing else
        # touches is not re-sorted: its rows are read for the verdict's record and left as
        # they stand, rather than trusting a re-sort to put them back where they were.
        reorders = any(sp.penalty_type != "NFA" for sp in session_penalties)

        # --- Update new result tables ---
        if not session_type.is_qualifying:
            for sp in session_penalties:
                if sp.penalty_type == "DSQ":
                    await session_result_store.disqualify(
                        db, session_result_id, session_type, sp.driver_user_id
                    )
                elif sp.penalty_type == "TIME" and sp.penalty_seconds is not None:
                    penalty_ms = sp.penalty_seconds * 1000
                    await session_result_store.add_time_penalty(
                        db, session_result_id, sp.driver_user_id, penalty_ms,
                        on_appeal=_phase == "APPEAL",
                    )
            # Re-sort race_session_results: CLASSIFIED lead-lap drivers by total time, then the rest
            # in their old order, the disqualified last of all
            rr_cursor = await db.execute(
                "SELECT id, driver_user_id, outcome, base_time_ms, laps_behind, "
                "ingame_time_penalties_ms, postrace_time_penalties_ms, "
                "appeal_time_penalties_ms, finishing_position "
                "FROM race_session_results WHERE session_result_id = ? "
                "ORDER BY finishing_position",
                (session_result_id,),
            )
            rsr_rows = list(await rr_cursor.fetchall())
            for rr in rsr_rows:
                driver_to_new_result_id[(session_type.value, int(rr["driver_user_id"]))] = rr["id"]
            if not reorders:
                continue
            sortable_rsr = []
            fixed_rsr = []
            for rr in rsr_rows:
                if (
                    rr["outcome"] == "CLASSIFIED"
                    and rr["laps_behind"] is None
                    and rr["base_time_ms"] is not None
                ):
                    total_ms = (
                        rr["base_time_ms"]
                        + rr["ingame_time_penalties_ms"]
                        + rr["postrace_time_penalties_ms"]
                        + rr["appeal_time_penalties_ms"]
                    )
                    sortable_rsr.append({"id": rr["id"], "total_ms": total_ms})
                else:
                    fixed_rsr.append(
                        {"id": rr["id"], "outcome": rr["outcome"], "fp": rr["finishing_position"]}
                    )
            sortable_rsr.sort(key=lambda r: r["total_ms"])
            next_pos = 1
            for item in sortable_rsr:
                await session_result_store.set_position(db, session_type, item["id"], next_pos)
                next_pos += 1
            fixed_rsr.sort(key=_after_the_disqualified)
            for item in fixed_rsr:
                await session_result_store.set_position(db, session_type, item["id"], next_pos)
                next_pos += 1
        else:
            # Qualifying: apply DSQ, then re-sort positions
            for sp in session_penalties:
                if sp.penalty_type == "DSQ":
                    await session_result_store.disqualify(
                        db, session_result_id, session_type, sp.driver_user_id
                    )
            # Re-sort qualifying_session_results: CLASSIFIED by best lap, then the rest in their old
            # order, the disqualified last of all
            qr_cursor = await db.execute(
                "SELECT id, driver_user_id, outcome, best_lap, finishing_position "
                "FROM qualifying_session_results WHERE session_result_id = ? "
                "ORDER BY finishing_position",
                (session_result_id,),
            )
            qsr_rows = list(await qr_cursor.fetchall())
            for qr in qsr_rows:
                driver_to_new_result_id[(session_type.value, int(qr["driver_user_id"]))] = qr["id"]
            if not reorders:
                continue
            sortable_qsr = []
            fixed_qsr = []
            for qr in qsr_rows:
                if qr["outcome"] == "CLASSIFIED":
                    lap_ms = _time_to_ms(qr["best_lap"] or "")
                    if lap_ms is not None:
                        sortable_qsr.append({"id": qr["id"], "lap_ms": lap_ms})
                        continue
                fixed_qsr.append(
                    {"id": qr["id"], "outcome": qr["outcome"], "fp": qr["finishing_position"]}
                )
            sortable_qsr.sort(key=lambda r: r["lap_ms"])
            next_pos = 1
            for item in sortable_qsr:
                await session_result_store.set_position(db, session_type, item["id"], next_pos)
                next_pos += 1
            fixed_qsr.sort(key=_after_the_disqualified)
            for item in fixed_qsr:
                await session_result_store.set_position(db, session_type, item["id"], next_pos)
                next_pos += 1

    # INSERT one penalty_records row per staged penalty.
    now_str = now.isoformat()
    for sp in staged:
        new_result_id = driver_to_new_result_id.get((sp.session_type.value, sp.driver_user_id))
        if new_result_id is None:
            log.warning(
                "apply_penalties_on: no result row for user %s session %s — skipping record",
                sp.driver_user_id,
                sp.session_type.value,
            )
            continue
        race_result_id = new_result_id if not sp.session_type.is_qualifying else None
        qual_result_id = new_result_id if sp.session_type.is_qualifying else None
        # A decision read back from the round keeps its own author and time (#345).
        record_by = sp.decided_by or str(applied_by)
        record_id = await verdict_store.record_penalty(
            db,
            race_result_id=race_result_id,
            qual_result_id=qual_result_id,
            penalty_type=sp.penalty_type,
            time_seconds=sp.penalty_seconds,
            description=sp.description,
            justification=sp.justification,
            applied_by=record_by,
            applied_at=sp.decided_at or now_str,
        )
        inserted_records.append(
            {
                "id": record_id,
                "race_result_id": race_result_id,
                "qual_result_id": qual_result_id,
                "driver_user_id": sp.driver_user_id,
                "penalty_type": sp.penalty_type,
                "time_seconds": sp.penalty_seconds,
                "description": sp.description,
                "justification": sp.justification,
                "applied_by": record_by,
                "announcement_channel_id": None,
            }
        )

    return inserted_records


# ---------------------------------------------------------------------------
# Reading a decided round back into staged form (#345)
# ---------------------------------------------------------------------------


async def load_staged_from_records(
    db_path: str, round_id: int, *, attendance: AttendanceAfterReview,
    session_types: list[SessionType] | None = None,
) -> tuple[list[StagedPenalty], list[StagedPenalty], list["StagedPardon"]]:
    """Rebuild a round's decided reports, appeals and pardons as staged entries.

    The amendment replay shows a manager what was decided and lets them change it, which means
    reading the decisions back out of the tables they were written to. Nothing did that before:
    :class:`StagedPenalty` was only ever built from a steward's typed input, and the review
    wizard's own restart recovery deliberately reopens with an **empty** staged list rather than
    re-hydrating one.

    **The driver and the session have to be recovered by join.** ``penalty_records`` and
    ``appeal_records`` store neither ``driver_user_id`` nor ``session_type`` — only a reference
    to one driver's row in ``race_session_results`` or ``qualifying_session_results``, from which
    the driver reads directly and the session through ``session_results``.

    **Which list a penalty record belongs to is not recorded either.** ``apply_penalties_on``
    inserts into ``penalty_records`` on both phases, so the appeal phase writes a row there *and*
    a row in ``appeal_records``. The appeals are therefore taken from ``appeal_records`` alone,
    and a ``penalty_records`` row is a report unless an appeal record of the same driver, session
    and sanction accounts for it — matched once each, so two identical penalties are not both
    swallowed by one appeal.

    *attendance* reads the round's pardons, which attendance records. *session_types* narrows the read to those sessions, which is what an amendment wants: it
    replays the sessions it re-entered, and re-applying a report belonging to another would add
    to penalty columns that already hold it — the rows of an unamended session were never
    re-inserted at zero.

    Returned in the order the records were written, so a manager reads them as they were decided.
    """
    from leaguebot.results.services.review.review_state import StagedPardon

    reports: list[StagedPenalty] = []
    appeals: list[StagedPenalty] = []
    pardons: list[StagedPardon] = []

    from leaguebot.results.services.review.verdict_records import select_verdicts

    async with get_connection(db_path) as db:
        rows_of: dict[str, list[dict]] = {}
        # The two tables name their author and time differently.
        provenance = {
            "penalty_records": ("applied_by", "applied_at"),
            "appeal_records": ("submitted_by", "submitted_at"),
        }
        for table in VERDICT_TABLES:
            by_col, at_col = provenance[table]
            rows_of[table] = await select_verdicts(
                db, table,
                "v.id AS record_id, v.penalty_type, v.time_seconds, v.description, "
                f"v.justification, v.{by_col} AS decided_by, v.{at_col} AS decided_at, "
                "r.driver_user_id AS driver_user_id, sr.session_type AS session_type",
                round_id=round_id, session_types=session_types,
            )

        for row in sorted(rows_of["appeal_records"], key=lambda r: r["record_id"]):
            appeals.append(_staged_from_record(row))

        for row in reports_only(
            sorted(rows_of["penalty_records"], key=lambda r: r["record_id"]),
            rows_of["appeal_records"],
        ):
            reports.append(_staged_from_record(row))

    # The pardons are attendance's to read, on a connection of its own.
    for pardon_row in await attendance.recorded_pardons(round_id):
        try:
            driver_user_id = int(pardon_row["discord_user_id"])
        except (TypeError, ValueError):
            driver_user_id = 0
        pardons.append(
            StagedPardon(
                driver_user_id=driver_user_id,
                driver_profile_id=pardon_row["driver_profile_id"],
                attendance_id=pardon_row["attendance_id"],
                pardon_type=pardon_row["pardon_type"],
                justification=pardon_row["justification"] or "",
                grantor_id=int(pardon_row["granted_by"]) if pardon_row["granted_by"] else 0,
                granted_at=pardon_row["granted_at"],
            )
        )

    return reports, appeals, pardons


def reports_only(penalty_rows: list, appeal_rows: list) -> list:
    """The penalty records that are reports, leaving out the ones an appeal wrote.

    ``apply_penalties_on`` inserts into ``penalty_records`` on both phases, so upholding an appeal
    writes a row there *and* a row in ``appeal_records``, and nothing records which phase a
    penalty row came from. A penalty row is therefore a report unless an appeal record of the
    same shape accounts for it — matched once each, so two identical penalties are not both
    swallowed by one appeal.

    Both the amendment's hydration and its republish need the split (#345): the one to show a
    report once rather than as a report *and* an appeal, the other to announce an upheld appeal
    once rather than as a penalty verdict as well. *penalty_rows* keep their order.
    """
    unclaimed = [_record_shape(row) for row in appeal_rows]
    kept = []
    for row in penalty_rows:
        shape = _record_shape(row)
        if shape in unclaimed:
            unclaimed.remove(shape)
            continue
        kept.append(row)
    return kept


def _record_shape(row) -> tuple:
    """What makes two verdict records the same sanction, for pairing an appeal to its penalty.

    **The text is part of it.** ``_apply_staged_appeals_on`` writes the ``appeal_records`` row and
    the ``penalty_records`` row from the *same* ``StagedPenalty``, copying the description and
    the justification into both, so a genuine pair always agrees on all six fields.

    Matching on the driver, session, type and seconds alone was enough to stop an appeal being
    counted twice, but it also claimed a *different* report of the same shape: a driver given a
    5 s report for one incident and a separate 5 s appeal for another, in one session, lost the
    report from the review stage entirely — the manager could neither see nor edit it. Including
    the text distinguishes the two, and costs nothing, because a real pair shares it.
    """
    return (
        row["driver_user_id"],
        row["session_type"],
        row["penalty_type"],
        row["time_seconds"],
        row["description"] or "",
        row["justification"] or "",
    )


def _staged_from_record(row) -> StagedPenalty:
    """One verdict record as the staged entry a steward would have typed to produce it."""
    return StagedPenalty(
        driver_user_id=row["driver_user_id"],
        session_type=SessionType(row["session_type"]),
        penalty_type=row["penalty_type"],
        penalty_seconds=row["time_seconds"],
        description=row["description"] or "",
        justification=row["justification"] or "",
        decided_by=row["decided_by"],
        decided_at=row["decided_at"],
    )
