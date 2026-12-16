"""The warning of the sanctions a change applies, read before it is made (#722).

A report approval, an amendment's last stage, a points amendment and a penalty change each end by
asking `owed_sanctions` whom the totals they leave put over a limit, and sanction them. A manager
wants to know that *before* pressing the button, with the pardons staged in the same review
counted. `projected_totals_on` gives the totals a change would leave, and `warning_lines_on` turns
them into the lines results places on its prompt, its question and its panel.

**A read-only projection, sharing the scoring helpers.** The projection restates, in memory, what
the four writers do to a division's attendance, and calls the same pure rules they do
(`_net_points`, `carried_total`, `_owed_from_totals_on`, `_judged_round_on`), so that the
two cannot drift in what a point is worth or who is owed a sanction. Each mode mirrors its writer:

``"review"``
    The report approval (`AttendanceAfterReview.record_on`): the subject's attended flags are
    recorded upgrade-only (FR-003), its recorded pardons and the staged ones apply, and it counts
    as approved, the totals then carried through every approved round after it.
``"amendment"``
    An amendment's last stage (`rewrite_pardons_on`, then `recalculate_on`): the subject's attended
    flags are rebuilt from its results both ways, its pardons are exactly the staged ones, and the
    totals are carried through the rounds after it.
``"points"``
    A points amendment (`_recalculate_forward` with nothing rebuilt): attendance changes nowhere,
    and the totals are scored again from the record as it stands.
``"penalties"``
    A penalty change (`/attendance sync` from the first approved round): every approved round
    from the subject on is rebuilt from its results both ways, at the penalties given.

*Rejected:* a rehearsal of the change on a connection that is then rolled back. It would write
outside the change queue's one write lock, which is what keeps one save at a time (architecture.md,
"How a change is carried out"), and a warning drawn while another change saves would wait on it.

**The pin** is `test_the_warning_names_exactly_whom_the_change_then_sanctions` in
`tests/attendance/test_sanction_warnings.py`: for each mode, including an approval of an earlier
round after a later one, it reads the warning, carries out the writer and compares the drivers
`owed_sanctions` names. A change to a writer's rebuild that the projection does not follow fails it.

Reads only, and holds no transaction of its own: a caller hands the connection it reads on.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from leaguebot.attendance.models.attendance import CheckInAnswer, SeatKind
from leaguebot.attendance.services.sanctions import attendance_sanctions
from leaguebot.attendance.services.scoring import attendance_scoring
from leaguebot.core.models.round import RoundStatus
from leaguebot.core.services.seasons.season_service import division_on, division_round_states_on
from leaguebot.results.services.standings.standings_service import profiles_with_a_result_in_round_on

__all__ = [
    "AMENDMENT", "PENALTIES", "POINTS", "REVIEW", "projected_totals_on", "warning_items_on",
    "warning_lines_on",
]

REVIEW = "review"
AMENDMENT = "amendment"
POINTS = "points"
PENALTIES = "penalties"
_MODES = (REVIEW, AMENDMENT, POINTS, PENALTIES)

_APPROVED = (RoundStatus.AWAITING_APPEAL_VERDICTS.value, RoundStatus.FINAL.value)


async def _configured_penalties_on(db) -> tuple[int, int, int] | None:
    """The (no-RSVP, absent, no-show) penalties as `distribute_attendance_points` reads them,
    None where attendance has no configuration."""
    row = await (await db.execute(
        "SELECT no_rsvp_penalty, absent_penalty, no_show_penalty FROM attendance_config"
    )).fetchone()
    if row is None:
        return None
    return (
        int(row["no_rsvp_penalty"] or 0),
        int(row["absent_penalty"] or 0),
        int(row["no_show_penalty"] or 0),
    )


def _pardon_type(pardon: Any) -> str:
    """A staged pardon's type as the stored column holds it."""
    kind = pardon.pardon_type
    return str(getattr(kind, "value", kind))


async def projected_totals_on(
    db, division_id: int, *, from_round_id: int, latest_round_id: int, mode: str,
    pardons: Sequence[Any] = (), penalties: tuple[int, int, int] | None = None,
) -> dict[int, dict[int, int]]:
    """The totals *mode*'s change would leave, as ``{round id: {profile id: latest total as at that
    round}}``, a driver's total being their latest up to the round, whether or not they raced it
    (`attendance_scoring.latest_totals_on`, which seeds each projection with the totals before the
    first round simulated, each round's own rebuilt or stored totals then overriding), for the
    division's approved rounds from *from_round_id* (the round the change concerns, which counts as
    approved) to *latest_round_id*; empty where the round is not one of the division's live rounds.
    Each simulated round charges the drivers `attendance_scoring.scored_rows` names from its rows'
    recorded seats, as the writers do, in every mode, so a driver moved to Reserve since is still
    projected for a round they held a full-time seat in. See the module for what each mode rebuilds. *pardons* are the staged pardons the review's and
    the amendment's modes apply, and *penalties* the (no-RSVP, absent, no-show) values a penalty
    change overrides the configuration with. Reads only."""
    if mode not in _MODES:
        raise ValueError(f"unknown projection mode {mode!r}")
    states = await division_round_states_on(db, division_id)
    if from_round_id not in states or states[from_round_id][1] == RoundStatus.CANCELLED.value:
        return {}
    from_number = states[from_round_id][0]
    latest_number = max(states[latest_round_id][0] if latest_round_id in states else 0, from_number)
    approved = {
        round_id for round_id, (_number, status) in states.items() if status in _APPROVED
    } | {from_round_id}
    simulated = [
        round_id for round_id in approved if from_number <= states[round_id][0] <= latest_number
    ]
    simulated.sort(key=lambda round_id: states[round_id][0])
    config = penalties if penalties is not None else await _configured_penalties_on(db)
    if config is None:
        return {}

    marks = ",".join("?" * len(approved))
    cursor = await db.execute(
        "SELECT id, round_id, driver_profile_id, rsvp_status, attended, assigned_team_id, "  # noqa: S608
        f"seat_kind, points_awarded, total_points_after, total_cap FROM driver_round_attendance "
        f"WHERE division_id = ? AND round_id IN ({marks}) ORDER BY id",
        (division_id, *approved),
    )
    rows: dict[int, list[dict[str, Any]]] = {round_id: [] for round_id in approved}
    for row in await cursor.fetchall():
        rows[int(row["round_id"])].append(dict(row))
    cursor = await db.execute(
        "SELECT p.attendance_id, p.pardon_type FROM attendance_pardons p "
        "JOIN driver_round_attendance a ON a.id = p.attendance_id WHERE a.division_id = ?",
        (division_id,),
    )
    pardoned: dict[int, set[str]] = {}
    for pardon in await cursor.fetchall():
        pardoned.setdefault(int(pardon["attendance_id"]), set()).add(str(pardon["pardon_type"]))
    if mode == AMENDMENT:
        # The amendment leaves the round carrying exactly the pardons its stage holds.
        for row in rows[from_round_id]:
            pardoned.pop(int(row["id"]), None)
    if mode in (REVIEW, AMENDMENT):
        for pardon in pardons:
            pardoned.setdefault(int(pardon.attendance_id), set()).add(_pardon_type(pardon))

    awarded: dict[int, dict[int, int]] = {
        round_id: {
            int(row["driver_profile_id"]): int(row["points_awarded"])
            for row in each if row["points_awarded"] is not None
        }
        for round_id, each in rows.items()
    }
    # A row's ``total_cap`` (set at a return after an auto-sack) holds a total as the stored
    # totals hold it: every fold below goes through `carried_total`, in round order.
    caps: dict[int, dict[int, int | None]] = {
        round_id: {int(row["driver_profile_id"]): row["total_cap"] for row in each}
        for round_id, each in rows.items()
    }
    # A driver's total is their latest, as the sheet shows it, whether or not they raced the round
    # (`attendance_scoring.latest_totals_on`): each round's projection starts from the totals the
    # division holds before the first simulated round, and carries every driver's latest forward.
    carried = {
        profile_id: found.total
        for profile_id, found in (
            await attendance_scoring.latest_totals_on(db, division_id, from_number - 1)
        ).items()
    }
    projected: dict[int, dict[int, int]] = {}
    for round_id in simulated:
        number = states[round_id][0]
        rebuilt = _rebuilds_attendance(mode, round_id, from_round_id)
        attended_ids = await profiles_with_a_result_in_round_on(db, round_id) if rebuilt else set()
        totals = {
            int(row["driver_profile_id"]): int(row["total_points_after"])
            for row in rows[round_id] if row["total_points_after"] is not None
        }
        priors: dict[int, int] = {}
        for earlier in sorted(awarded, key=lambda each: states[each][0]):
            if earlier != round_id and states[earlier][0] < number:
                for profile_id, points in awarded[earlier].items():
                    priors[profile_id] = attendance_scoring.carried_total(
                        priors.get(profile_id, 0), points, caps[earlier].get(profile_id)
                    )
        # Who the round charges is the writers' rule, read off the rows' recorded seats.
        scored = attendance_scoring.scored_rows(rows[round_id])
        for row in rows[round_id]:
            profile_id = int(row["driver_profile_id"])
            kind = scored.get(int(row["id"]))
            if kind is not None and rebuilt:
                if mode == REVIEW:
                    # Upgrade-only (FR-003): a driver recorded as attending is never revoked.
                    if profile_id in attended_ids:
                        row["attended"] = 1
                    elif row["attended"] is None:
                        row["attended"] = 0
                else:
                    row["attended"] = 1 if profile_id in attended_ids else 0
            if row["attended"] is None:
                continue
            kinds = pardoned.get(int(row["id"]), set())
            if kind is SeatKind.FULL_TIME:
                net = attendance_scoring._net_points(
                    row["rsvp_status"], bool(row["attended"]), kinds, config
                )
            elif kind is SeatKind.RESERVE and row["rsvp_status"] == CheckInAnswer.ACCEPTED:
                net = attendance_scoring._net_points(
                    row["rsvp_status"], bool(row["attended"]), kinds, config,
                    allocated_reserve=True,
                )
            else:
                continue
            awarded[round_id][profile_id] = net
            totals[profile_id] = attendance_scoring.carried_total(
                priors.get(profile_id, 0), net, caps[round_id].get(profile_id)
            )
        carried.update(totals)
        projected[round_id] = dict(carried)
    return projected


def _rebuilds_attendance(mode: str, round_id: int, from_round_id: int) -> bool:
    """Whether the writer of *mode* rebuilds the attended flags of *round_id*, the change
    concerning *from_round_id*: the review's and the amendment's do the round it concerns alone,
    a penalty change's every round it recalculates, and a points amendment's none."""
    if mode in (REVIEW, AMENDMENT):
        return round_id == from_round_id
    return mode == PENALTIES


def _points(total: int) -> str:
    return f"{total} point{'' if total == 1 else 's'}"


def _clause(sanction: str, *, mode: str, division_name: str | None) -> str:
    """What befalls the driver, as the line closes it: the change is said by *mode*."""
    subject = "the change" if mode == PENALTIES else "approving"
    if sanction == "AUTOSACK":
        return f"{subject} sacks them from every seat in every division."
    where = f" in {division_name}" if mode == PENALTIES and division_name else ""
    return f"{subject} moves them to Reserve{where}."


async def warning_items_on(
    db, division_id: int, *, subject_round_id: int, latest_round_id: int, mode: str,
    pardons: Sequence[Any] = (), penalties: tuple[int, int, int] | None = None,
    division_name: str | None = None,
) -> list[str]:
    """One line for each driver the change concerning *subject_round_id* sanctions in the
    division: ``• <@id> (name) — 7 points, limit 6: approving moves them to Reserve.``, or, where
    the subject is the division's last round and nobody is sanctioned, one for each driver it would
    otherwise have sanctioned, saying no sanction applies. Empty where no limit is set or nobody
    reaches one. *division_name* names the division in a penalty change's line, which can cover
    several. Reads only. The wording is attendance's, as `sanction_card_texts` is."""
    thresholds = await attendance_sanctions._thresholds_on(db)
    if not any(thresholds):
        return []
    division = await division_on(db, division_id)
    if division is None:
        return []
    projected = await projected_totals_on(
        db, division_id, from_round_id=subject_round_id, latest_round_id=latest_round_id,
        mode=mode, pardons=pardons, penalties=penalties,
    )
    if not projected:
        return []
    judged = await attendance_sanctions._judged_round_on(db, subject_round_id, division_id)
    last_round = judged is None
    read_at = latest_round_id if last_round else judged
    if read_at not in projected:
        return []
    owed, _signed_off = await attendance_sanctions._owed_from_totals_on(
        db, projected[read_at], division_id, division.season_id
    )
    autoreserve, autosack = thresholds
    items: list[str] = []
    for candidate in owed:
        sanction = candidate["sanction"]
        limit = autosack if sanction == "AUTOSACK" else autoreserve
        profile_id = int(candidate["driver_profile_id"])
        user_id = int(candidate["driver_user_id"])
        driver = f"<@{user_id}>"
        name = await attendance_sanctions._display_name_on(db, user_id)
        if name:
            driver += f" ({name})"
        total = projected[read_at][profile_id]
        if last_round:
            items.append(
                f"• {driver} — {_points(total)}, limit {limit}; no sanction applies, this being "
                "the division's last round."
            )
        else:
            items.append(
                f"• {driver} — {_points(total)}, limit {limit}: "
                f"{_clause(sanction, mode=mode, division_name=division_name)}"
            )
    return items


async def warning_lines_on(
    db, division_id: int, *, subject_round_id: int, latest_round_id: int, mode: str,
    pardons: Sequence[Any] = (),
) -> list[str]:
    """The warning of what approving the change sanctions: a heading counting the drivers
    (``**Attendance limits reached on approval (N):**``) and `warning_items_on`'s lines, or an
    empty list where there are none. A points amendment's panel carries one warning for each
    division, so in that *mode* the heading names the division (``… on approval in Pro (N):``).
    Reads only."""
    items = await warning_items_on(
        db, division_id, subject_round_id=subject_round_id, latest_round_id=latest_round_id,
        mode=mode, pardons=pardons,
    )
    if not items:
        return []
    division = await division_on(db, division_id) if mode == "points" else None
    where = "" if division is None else f" in {division.name}"
    return [f"**Attendance limits reached on approval{where} ({len(items)}):**", *items]
