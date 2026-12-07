"""How each driver answered a round's check-in, and when: what a manager looks a round up by (#725).

Every press of a check-in call's buttons is kept in `check_in_answers` (attendance's own table,
written by `AttendanceService`): its answer, the moment it was pressed, and, where the press was
refused, the reason and the lock moment it was judged against (listed only for a press the lock
barred). `answer_history` reads them on its
own connection and writes nothing, so looking a round up leaves no record, as a view
does not. The drivers' names come through core's `driver_service` and the round's through
`round_label`, never from core's tables.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from leaguebot.attendance.models.attendance import NO_ANSWER, CheckInAnswer
from leaguebot.attendance.services.check_in.attendance_config_service import RsvpOutcome
from leaguebot.core.services.cancellations.cancellation_notice_service import round_label
from leaguebot.core.services.drivers import driver_service
from leaguebot.framework.db.database import get_connection
from leaguebot.utils.messages import discord_ts

#: An answer as the listing words it.
_WORDS = {
    CheckInAnswer.ACCEPTED: "accepted",
    CheckInAnswer.TENTATIVE: "tentative",
    CheckInAnswer.DECLINED: "declined",
    NO_ANSWER: "no answer",
}

#: Why a press was refused, as the listing words it, by the `RsvpOutcome` the table holds.
_REFUSALS = {
    RsvpOutcome.LOCKED_AT_DEADLINE.name: "the deadline had passed",
    RsvpOutcome.LOCKED_ACCEPTED.name: "already accepted and the deadline had passed",
    RsvpOutcome.LOCKED_AT_START.name: "the round had started",
    RsvpOutcome.UNCHANGED.name: "already their answer",
}


def _moment(stored: str) -> datetime:
    parsed = datetime.fromisoformat(stored)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _entry_line(entry: Any) -> str:
    """One press: when, what, and where it was refused, why; for a press the lock barred, the moment it was judged against.

    A press repeating the answer held was refused for that and not for the clock, so the moment
    explains nothing there and is not shown, though it is kept.
    """
    line = f"  {discord_ts(_moment(entry['answered_at']), 'f')} {_WORDS[entry['answer']]}"
    if entry["refused"] is None:
        return line
    line += f" — refused: {_REFUSALS[entry['refused']]}"
    if entry["judged_against"] is not None and entry["refused"] != RsvpOutcome.UNCHANGED.name:
        line += f" (judged against {discord_ts(_moment(entry['judged_against']), 'f')})"
    return line


async def answer_history(db_path: str, division: Any, round_row: Any) -> str:
    """The listing of *round_row*'s check-in answers in *division*, blocks joined by blank lines.

    *division* is anything with a `name`, and *round_row* a core `Round`. After a title, each
    driver with any press has one block, in the order of their first press: their mention (and
    the name a test driver goes by), the answer standing, and every press beneath it in the order
    it was made, a refused press marked with its reason. The drivers holding a record of the round
    but no press at all are named last, under "Never answered". A driver whose every press was
    refused is listed with them and with "no answer" standing, and not as never answered. A driver
    holding no record of the round (placed after its call went out) has no press kept and is not
    listed. A round with no record at all, its call never posted or given up, is said to have none.
    """
    title = f"**Check-in answers, {division.name}, {round_label(round_row.round_number, round_row.track_name)}**"
    async with get_connection(db_path) as db:
        rows = await (await db.execute(
            "SELECT id, driver_profile_id, rsvp_status FROM driver_round_attendance "
            "WHERE round_id = ? AND division_id = ?",
            (round_row.id, round_row.division_id),
        )).fetchall()
        entries = await (await db.execute(
            """
            SELECT a.id AS attendance_id, h.id, h.answer, h.answered_at, h.refused,
                   h.judged_against
              FROM check_in_answers h
              JOIN driver_round_attendance a ON a.id = h.attendance_id
             WHERE a.round_id = ? AND a.division_id = ?
            """,
            (round_row.id, round_row.division_id),
        )).fetchall()
    if not rows:
        return (
            f"No check-in was recorded for {round_label(round_row.round_number, round_row.track_name)}"
            f" of {division.name}: its call was never posted, or was given up."
        )

    names = await driver_service.driver_names_for_profiles(
        db_path, [row["driver_profile_id"] for row in rows]
    )

    def _who(row: Any) -> str:
        discord_user_id, test_display_name = names[row["driver_profile_id"]]
        return f"<@{discord_user_id}>" + (f" ({test_display_name})" if test_display_name else "")

    by_row: dict[int, list[Any]] = {}
    for entry in sorted(entries, key=lambda e: (_moment(e["answered_at"]), e["id"])):
        by_row.setdefault(entry["attendance_id"], []).append(entry)

    answered = sorted(
        (row for row in rows if row["id"] in by_row),
        key=lambda row: (_moment(by_row[row["id"]][0]["answered_at"]), by_row[row["id"]][0]["id"]),
    )
    blocks = [title]
    for row in answered:
        standing = _WORDS.get(row["rsvp_status"], row["rsvp_status"])
        lines = [f"{_who(row)} — standing: {standing}"]
        lines += [_entry_line(entry) for entry in by_row[row["id"]]]
        blocks.append("\n".join(lines))
    silent = sorted(
        (row for row in rows if row["id"] not in by_row),
        key=lambda row: int(names[row["driver_profile_id"]][0]),
    )
    if silent:
        blocks.append("Never answered: " + ", ".join(_who(row) for row in silent))
    return "\n\n".join(blocks)
