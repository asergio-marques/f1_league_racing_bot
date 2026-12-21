"""The sanctions attendance owes: who is owed one, and applying it.

A driver whose total reaches a threshold is owed an autoreserve or an autosack (`owed_sanctions`,
`check_sanction`); `apply_sanction_on` saves one on a connection, and `sync_hint` names the
command that finishes a run that did not all apply. The announcement of a
sanction is a job of the sync's change (`attendance_sync_change`), the card results' own.
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from typing import Any

from leaguebot.attendance.models.attendance import SanctionKind
from leaguebot.attendance.services.scoring import attendance_scoring
from leaguebot.attendance.services.sheet import attendance_sheet
from leaguebot.framework.db.database import get_connection
from leaguebot.core.services.drivers.driver_service import driver_test_names_on
from leaguebot.core.services.drivers.team_service import TeamService, division_team_references
from leaguebot.core.models.round import RoundStatus
from leaguebot.core.services.seasons.season_service import division_on, division_round_states_on


class SanctionNotApplicable(Exception):
    """A sanction that cannot be applied to a driver who is owed it: a division with no Reserve
    team to move them to. A failure of the sanction, never one passed over in silence."""


async def _thresholds_on(db) -> tuple[int | None, int | None]:
    """The (autoreserve, autosack) thresholds read on *db*, each None where unset or off."""
    cursor = await db.execute(
        "SELECT autoreserve_threshold, autosack_threshold FROM attendance_config"
    )
    row = await cursor.fetchone()
    if row is None:
        return None, None
    return row["autoreserve_threshold"] or None, row["autosack_threshold"] or None


async def _thresholds(db_path: str) -> tuple[int | None, int | None]:
    """The (autoreserve, autosack) thresholds, each None where unset or off (FR-027)."""
    async with get_connection(db_path) as db:
        return await _thresholds_on(db)


async def _display_name_on(db, discord_user_id: int) -> str | None:
    """The test display name of the driver holding *discord_user_id*, None where they have none."""
    return (await driver_test_names_on(db, [discord_user_id])).get(discord_user_id)


async def _display_name_of(db_path: str, discord_user_id: int) -> str | None:
    async with get_connection(db_path) as db:
        return await _display_name_on(db, discord_user_id)


def sanctions_judged_at(subject_number: int, live_numbers: Collection[int]) -> bool:
    """Whether a change concerning the round numbered *subject_number* sanctions anyone, given
    the numbers of the division's rounds not cancelled (*live_numbers*): the one place the last
    round's rule is written (decided in #722).

    A division's **last round** is its highest-numbered round that is not cancelled. Nobody is
    sanctioned where the subject is that round, nor where the subject is itself cancelled and so
    not among *live_numbers*, a driver already over the limit beforehand included.
    """
    return subject_number in live_numbers and subject_number < max(live_numbers)


async def _judged_round_on(db, subject_round_id: int, division_id: int) -> int | None:
    """The round whose totals decide who is owed a sanction for a change concerning
    *subject_round_id*, or None where nobody is.

    A division's **last round** is its highest-numbered round that is not cancelled: where none
    is still to be raced, nobody has a race left to be sanctioned for. A round is **approved**
    once it awaits its appeals' verdicts or is final. The rule, decided in #722:

    - where the subject is the division's last round, nobody is sanctioned, a driver already over
      the limit beforehand included (a sanction discarded, or a record corrected);
    - otherwise the judged round (``J``) is the latest approved round of the division that is not
      its last, from the subject on, the subject itself counting as approved because the change
      concerns it. A driver is owed what their total reaches at ``J``. Totals only grow, so a
      correction that takes a driver over the limit at an earlier round has them over it at ``J``
      (the rule for a late correction, decided 2026-10-09, stands), and a driver who first reaches
      the limit at the last round is never sanctioned.

    Mid-season ``J`` is the latest approved round, as the sanctions were always judged. Reads only.
    """
    states = await division_round_states_on(db, division_id)
    subject = states.get(subject_round_id)
    if subject is None or subject[1] == RoundStatus.CANCELLED.value:
        return None
    subject_number = subject[0]
    live_numbers = [
        number for number, status in states.values() if status != RoundStatus.CANCELLED.value
    ]
    if not sanctions_judged_at(subject_number, live_numbers):
        return None
    last_number = max(live_numbers)
    approved = (RoundStatus.AWAITING_APPEAL_VERDICTS.value, RoundStatus.FINAL.value)
    judged = [
        (number, round_id)
        for round_id, (number, status) in states.items()
        if subject_number <= number < last_number
        and (status in approved or round_id == subject_round_id)
    ]
    return max(judged)[1]


async def _round_number_on(db, division_id: int, round_id: int) -> int:
    """The number of *round_id* in the division, read on *db*."""
    return (await division_round_states_on(db, division_id))[round_id][0]


async def owed_sanctions(
    db_path: str, subject_round_id: int, division_id: int, season_id: int | None = None, *, db=None
) -> tuple[list[dict], list[tuple[int, int]]]:
    """The sanctions the division's drivers owe for a change concerning *subject_round_id*, and
    who is passed over.

    The round judged is `_judged_round_on`'s: the division's latest approved round that is not its
    last, from the subject on, and none at all, so no sanction, where the subject is the
    division's last round (see there for the rule set). Each placed driver holding a committed
    seat (a placement not yet confirmed is judged by none, `_owed_from_totals_on`) is judged on
    their latest total up to that round, as the sheet shows it (`attendance_scoring.latest_totals_on`),
    whether or not they raced it. The first list holds a candidate for each placed driver whose
    total is over a threshold and who is not already sanctioned: ``driver_profile_id``,
    ``driver_user_id``, ``sanction`` (``"AUTOSACK"``, which supersedes ``"AUTORESERVE"``,
    FR-025), ``other_divisions``, the divisions an autosack reaches (issue #220), as the
    sheet of each is posted again, ``reserve``, whether the driver is in the division's Reserve
    team (the card words their sack by it, the seat being freed by then) and
    ``judged_round_id``, the round judged. The second holds the ``(profile id, total)`` of each
    driver over the autosack threshold already signed off, the one refusal that is expected
    rather than a failure (I1). A driver in the Reserve team is owed an autosack like any other
    and is passed over for an autoreserve without a word (FR-026, `sanction_owed`). Both are
    empty where attendance sets no threshold (FR-027).

    A driver sanctioned drops out of the first list, which is what makes a sanction safe to try
    again: one run applies only what is still owed. Reads only; the one source of who is owed,
    for the review's jobs and for `/attendance sync`'s change (#439). *db* is the connection of
    a save that has just recalculated the totals: they are read there, uncommitted, where a
    connection of its own would find the old ones.
    """
    async with attendance_scoring._shared_or_own(db_path, db) as db:
        if season_id is None:
            division = await division_on(db, division_id)
            if division is None:
                return [], []
            season_id = division.season_id
        judged_round_id = await _judged_round_on(db, subject_round_id, division_id)
        if judged_round_id is None:
            return [], []
        totals = {
            profile_id: found.total
            for profile_id, found in (
                await attendance_scoring.latest_totals_on(
                    db, division_id, await _round_number_on(db, division_id, judged_round_id)
                )
            ).items()
        }
        owed, signed_off = await _owed_from_totals_on(db, totals, division_id, season_id)
        for candidate in owed:
            candidate["judged_round_id"] = judged_round_id
        return owed, signed_off


def sanction_owed(
    total: int | None, *, reserve: bool, autoreserve_threshold: int | None,
    autosack_threshold: int | None,
) -> SanctionKind | None:
    """The sanction a driver's *total* owes, None where it owes none: the one place the rule of
    who is owed is written.

    A threshold of 0 or None is off, and no total is nought. A total at the autosack threshold
    owes `SanctionKind.AUTOSACK`, whether the driver is a *reserve* (in the division's Reserve
    team) or not, and it supersedes the autoreserve (FR-025). Otherwise a total at the
    autoreserve threshold owes `SanctionKind.AUTORESERVE` to a driver who is not a reserve; one
    already in the Reserve team is passed over for it without a word (FR-026). It holds no
    record of an earlier move: a driver already moved to Reserve is judged like any other.
    """
    total = total or 0
    if autosack_threshold and total >= autosack_threshold:
        return SanctionKind.AUTOSACK
    if autoreserve_threshold and total >= autoreserve_threshold and not reserve:
        return SanctionKind.AUTORESERVE
    return None


async def _owed_from_totals_on(
    db, totals: dict[int, int], division_id: int, season_id: int
) -> tuple[list[dict], list[tuple[int, int]]]:
    """Who of the division's placed drivers, those in the Reserve team included, *totals*
    (profile id to total) puts over a threshold, as `owed_sanctions` gives it: the candidates
    and the signed-off passed over. Each candidate carries ``reserve``, whether the driver is in
    the Reserve team.

    Only a driver whose placement is committed is judged: one placed again but not yet confirmed
    stands outside the championship (core specification, Ongoing placements), holds no seat as
    far as `TeamService.seat_holders_on` reads, is owed nothing and is never named, and so no
    sack is tried that `judge_sack_on` would refuse.

    `sanction_owed` decides what each total owes (autosack supersedes autoreserve, FR-025, and a
    driver in the Reserve team is passed over for an autoreserve without a word, FR-026), and a
    driver over the autosack threshold who is signed off is set apart, not sanctioned. Both lists
    are empty where no threshold is set (FR-027). Reads only: the one rule of who is owed, whether
    the totals are the stored ones or a projection's (`sanction_warnings`).
    """
    autoreserve_threshold, autosack_threshold = await _thresholds_on(db)
    if not autoreserve_threshold and not autosack_threshold:
        return [], []
    holding = {holder.profile_id for holder in await TeamService.seat_holders_on(db, division_id)}
    placed = [
        driver
        for driver in await TeamService.placed_drivers_on(db, division_id)
        if driver.profile_id in totals and driver.profile_id in holding
    ]

    owed: list[dict] = []
    signed_off: list[tuple[int, int]] = []
    for driver in placed:
        profile_id = driver.profile_id
        total = totals[profile_id] or 0
        kind = sanction_owed(
            total, reserve=driver.is_reserve, autoreserve_threshold=autoreserve_threshold,
            autosack_threshold=autosack_threshold,
        )
        if kind is SanctionKind.AUTOSACK:
            if driver.current_state == "NOT_SIGNED_UP":
                signed_off.append((profile_id, total))
                continue
            # Autosack takes every seat in every division (issue #220), so every division
            # the driver sits in has its sheet posted again, not only this one.
            owed.append({
                "driver_profile_id": profile_id,
                "driver_user_id": driver.discord_user_id,
                "sanction": "AUTOSACK",
                "reserve": driver.is_reserve,
                "other_divisions": [
                    other
                    for other in await TeamService.divisions_placed_in_on(db, profile_id, season_id)
                    if other != division_id
                ],
            })
        elif kind is SanctionKind.AUTORESERVE:
            owed.append({
                "driver_profile_id": profile_id,
                "driver_user_id": driver.discord_user_id,
                "sanction": "AUTORESERVE",
                "reserve": driver.is_reserve,
                "other_divisions": [],
            })
    return owed, signed_off


def _sanction_line(
    candidate: dict, driver: str, total: int, threshold: int | None,
    reserve_team_name: str | None = None,
) -> str:
    """The log line of one driver's sanction: an autosack's, or an autoreserve's naming the
    Reserve team the driver was moved to."""
    profile_id = candidate["driver_profile_id"]
    if candidate["sanction"] == "AUTOSACK":
        return (
            f"ATTENDANCE_AUTOSACK | {driver}"
            f" | driver_profile_id={profile_id} | total={total} >= threshold={threshold}"
        )
    return (
        f"ATTENDANCE_AUTORESERVE | {driver}"
        f" | driver_profile_id={profile_id} | total={total} >= threshold={threshold}"
        f" → moved to {reserve_team_name}"
    )


async def _judged_total_on(
    db, division_id: int, round_id: int, candidate: dict
) -> attendance_scoring.LatestTotal | None:
    """The driver's latest total up to the round the sanction was judged at, with the round that
    carries it, None where they have none.

    The round judged is the candidate's ``judged_round_id``, where `owed_sanctions` named one:
    the sanction is applied at the latest round, which after a late correction is the division's
    last round, while it was judged one round before it. A sanction queued before the upgrade
    carries no ``judged_round_id`` and is read at *round_id*, the round handed, as it always was.
    """
    judged_round_id = candidate.get("judged_round_id", round_id)
    totals = await attendance_scoring.latest_totals_on(
        db, division_id, await _round_number_on(db, division_id, judged_round_id)
    )
    return totals.get(candidate["driver_profile_id"])


async def _sanction_facts_on(db, division_id: int, round_id: int, candidate: dict,
                             season_id: int | None) -> tuple[int, int, str | None, str]:
    """The season, the driver's total as judged (`_judged_total_on`), the division's Reserve team
    (None where it has none) and the driver as a line names them, read on *db*."""
    if season_id is None:
        division = await division_on(db, division_id)
        if division is None:
            raise SanctionNotApplicable(f"division {division_id} is not in a season")
        season_id = division.season_id
    judged = await _judged_total_on(db, division_id, round_id, candidate)
    total = (judged.total if judged else None) or 0
    reserve_name = next(
        (team["name"] for team in await division_team_references(db, division_id) if team["is_reserve"]),
        None,
    )
    driver = f"<@{candidate['driver_user_id']}>"
    display_name = await _display_name_on(db, int(candidate["driver_user_id"]))
    if display_name:
        driver += f" ({display_name})"
    return season_id, total, reserve_name, driver


async def check_sanction(
    db_path: str, placement, round_id: int, division_id: int, candidate: dict,
) -> None:
    """Refuse a sanction that cannot be saved, before it is: an autoreserve in a division with no
    Reserve team (`SanctionNotApplicable`), or one the placement service's capacity guards refuse
    (`Refused`). Reads templates off the loop, which a save cannot; an autosack needs no check.
    """
    if candidate["sanction"] != "AUTORESERVE":
        return
    async with get_connection(db_path) as db:
        season_id, _total, reserve_team_name, _driver = await _sanction_facts_on(
            db, division_id, round_id, candidate, None
        )
    if reserve_team_name is None:
        raise SanctionNotApplicable("the division has no Reserve team")
    await placement.guard_move(division_id, season_id, reserve_team_name)


async def _record_kind_on(
    db, round_id: int, division_id: int, candidate: dict, kind: SanctionKind
) -> None:
    """Note *kind* on the driver's attendance row carrying the total they were judged on
    (`_judged_total_on`), on *db*: their latest scored row up to the round judged. The row always
    exists, the total having come from it.

    The only reader, `attendance_sheet._standing_sanctions`, is division-wide and ignores the
    round, and a row inserted at the round judged for a driver who did not race it would be an
    attendance record the sheet would draw. A row holds two kinds at most, `sanction` and
    `sanction_also`, so that a driver moved to Reserve and then sacked on the same total keeps
    both notes: the kind goes to the first of the two that is free, and is not written twice.

    Noting `AUTOSACK` also clears `sack_returned_at`, so that a sack noted on a row whose earlier
    sack was answered by a return stands open again, for the return that follows it
    (`sack_return`).
    """
    judged = await _judged_total_on(db, division_id, round_id, candidate)
    if judged is None:
        return
    await db.execute(
        "UPDATE driver_round_attendance SET "
        "sanction = CASE WHEN sanction IS NULL THEN ?1 ELSE sanction END, "
        "sanction_also = CASE WHEN sanction IS NULL OR sanction = ?1 THEN sanction_also "
        "ELSE ?1 END, "
        "sack_returned_at = CASE WHEN ?1 = 'AUTOSACK' THEN NULL ELSE sack_returned_at END "
        "WHERE round_id = ?2 AND division_id = ?3 AND driver_profile_id = ?4",
        (kind.value, judged.round_id, division_id, candidate["driver_profile_id"]),
    )


async def apply_sanction_on(
    db,
    placement,
    round_id: int,
    division_id: int,
    candidate: dict,
    *,
    actor_id: int,
    actor_name: str,
    now: datetime,
) -> dict[str, Any]:
    """Save one driver's sanction on *db* and return its line and the roles to change.

    Every read and every write is on the connection handed, which this commits nothing on and awaits
    nothing but: no role is changed, no member fetched, nothing posted and no capacity guarded
    (`check_sanction`'s). The result holds the log line and ``roles``: ``None`` for a test driver,
    who holds none, else the driver's ``user_id`` and ``profile_id`` with the role ids to ``revoke``
    and to ``grant``, which a job of its own changes (#439). The sanction is applied at *round_id*,
    the latest round reached, but it was judged at the candidate's ``judged_round_id``: the log line
    names the driver's total up to that round and the kind (`SanctionKind`) is noted on the row
    carrying it (`_record_kind_on`), on the same connection and so on the same save, so that the
    warning, the line and the note agree. Every later sheet of the division marks the driver by the
    kind while it stands (`attendance_sheet`). A sanction queued before the upgrade carries no
    ``judged_round_id`` and is read at *round_id* (`_judged_total_on`), as it always was. The audit
    entry is stamped with *now* (UTC), the queue's clock. **Raises** `SanctionNotApplicable` for a
    division with no Reserve team, and what the placement service raises where the driver can no
    longer be sanctioned.
    """
    profile_id = candidate["driver_profile_id"]
    season_id, total, reserve_team_name, driver = await _sanction_facts_on(
        db, division_id, round_id, candidate, None
    )
    autoreserve_threshold, autosack_threshold = await _thresholds_on(db)
    user_id = int(candidate["driver_user_id"])

    if candidate["sanction"] == SanctionKind.AUTOSACK:
        saved = await placement.sack_on(
            db, driver_profile_id=profile_id, season_id=season_id,
            acting_user_id=actor_id, acting_user_name=actor_name, now=now,
        )
        await _record_kind_on(db, round_id, division_id, candidate, SanctionKind.AUTOSACK)
        roles = None if saved.is_test_driver else {
            "user_id": user_id, "profile_id": profile_id,
            "revoke": list(saved.revoke_role_ids), "grant": [],
        }
        return {
            "line": _sanction_line(candidate, driver, total, autosack_threshold),
            "roles": roles,
        }

    if reserve_team_name is None:
        raise SanctionNotApplicable("the division has no Reserve team")
    moved = await placement.move_on(
        db, driver_profile_id=profile_id, season_id=season_id,
        from_division_id=division_id, to_division_id=division_id,
        team_name=reserve_team_name, acting_user_id=actor_id, acting_user_name=actor_name,
        now=now,
    )
    await _record_kind_on(db, round_id, division_id, candidate, SanctionKind.AUTORESERVE)
    roles = None if moved["is_test_driver"] else {
        "user_id": user_id, "profile_id": profile_id,
        "revoke": list(moved["revoke"]), "grant": list(moved["grant"]),
    }
    return {
        "line": _sanction_line(candidate, driver, total, autoreserve_threshold,
                               reserve_team_name),
        "roles": roles,
    }


def sync_hint_text(division_name: str, round_number: int | str) -> str:
    """The line telling a manager how to finish a run of sanctions that did not all apply, the
    division and the round named as they are typed."""
    return (
        f"Repair the cause, then run `/attendance sync division:{division_name} "
        f"round:{round_number}`."
    )


async def sync_hint(db_path: str, division_id: int, round_id: int) -> str:
    """`sync_hint_text` of the division and the round, read."""
    return sync_hint_text(
        await attendance_sheet._division_name(db_path, division_id),
        attendance_sheet._number_of(
            await attendance_sheet._round_facts(db_path, round_id), round_id
        ),
    )
