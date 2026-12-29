"""Fabricated outcomes for the `/images test` previews.

A preview draws the league's own division, round, teams and drivers. What it cannot draw
from the league's records is the *outcome* — a classification of a session not yet run, a
forecast not yet made, an attendance record not yet kept, a verdict no steward has issued.
This module fabricates exactly those, and nothing else.

Nothing here reads the database and nothing here writes to it. The values are handed to the
same ``resolve_drawing`` each posting path calls, so a preview and a post differ in where
the outcome came from and in nothing else.

The prose constants are inherited from the withdrawn sample-data module. They survive it
because the wrapping of a steward's text is still the verdict graphic's whole difficulty,
and text at five lengths is still the only way to judge it.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from types import SimpleNamespace
from typing import Any, NamedTuple

#: A display name of the sort no league controls the length of. Any template field carrying
#: a driver name should be bounded, and this is what proves it. Used for a fabricated driver
#: so that the bound is exercised without waiting for a league to seat someone unlucky.
LONG_DRIVER_NAME = "Bartholomew Fotheringay-Pemberton III"

#: One line of prose, comfortably inside any rectangle a league would draw.
VERDICT_TEXT_SHORT = "Contact at turn four."

#: Enough to fill a six-line box at the size the packaged template declares.
VERDICT_TEXT_FULL = (
    "The stewards reviewed onboard footage from both cars and from the car following. "
    "Car 14 was alongside at the apex and had the corner. The contact was avoidable."
)

#: A little more than the box admits, so the reduction of the font size can be judged.
VERDICT_TEXT_OVER = VERDICT_TEXT_FULL + (
    " The driver was warned for the same manoeuvre in the preceding round, which the panel "
    "took into account when setting the length of the penalty."
)

#: An order of magnitude too much, so the text set below half its size, and the notice of it,
#: can be judged. It carries the steward's own paragraph breaks, which the graphic keeps as the
#: message does.
VERDICT_TEXT_HUGE = "\n\n".join([VERDICT_TEXT_OVER] * 12)

#: What the textual announcement carries where the steward entered neither, **without** the
#: channel emphasis that message applies (`docs/design/image_module.md`, "Image is asked only to
#: draw").
VERDICT_TEXT_NOT_PROVIDED = "(not provided)"

#: The five lengths a verdict preview draws its free text at, shortest first. The fifth is
#: the case where the steward entered nothing at all.
VERDICT_TEXT_CASES: tuple[str, ...] = (
    VERDICT_TEXT_SHORT,
    VERDICT_TEXT_FULL,
    VERDICT_TEXT_OVER,
    VERDICT_TEXT_HUGE,
    VERDICT_TEXT_NOT_PROVIDED,
)


# ── Fabricated outcomes ───────────────────────────────────────────────────
#
# What a league cannot configure in advance, and a preview must therefore invent: a
# classification of a session not yet run, a forecast not yet made, an attendance record
# not yet kept, a verdict no steward has issued.
#
# Everything here is deterministic in its inputs. A manager judging a drawing does not need
# different numbers on every invocation, and a reproducible picture is far easier to compare
# against a template than a shifting one.

from leaguebot.core.models.session import MAX_SLOTS, SESSIONS_BY_FORMAT, SessionType  # noqa: E402
from leaguebot.image.models.forecast_values import ForecastSession, ForecastValues  # noqa: E402
from leaguebot.image.services.preview.preview_sources import PreviewSources  # noqa: E402

#: The three types a phase 2 forecast draws for a session.
PHASE2_TYPES = ("sunny", "mixed", "rain")

#: The five concrete conditions a phase 3 slot draws. All five must appear across a round so
#: that every icon can be judged in one picture [IMG-WEA-032].
PHASE3_SLOTS = ("Clear", "Light Cloud", "Overcast", "Wet", "Very Wet")

#: The outcomes the module can record and issue, and no others [IMG-VER-020]: the four sanctions,
#: and no further action, which the results module issues since #138. A qualifying ban and a
#: race ban are deliberately absent: the bot cannot record them, and a preview must never draw
#: what the bot cannot issue.
VERDICT_SANCTIONS = (
    ("TIME", 5),
    ("TIME", 10),
    ("TIME", -3),
    ("DSQ", None),
    ("NFA", None),
)


def sessions_for(round_format) -> list[SessionType]:
    """The sessions a round of *round_format* is run over, read and never restated."""
    from leaguebot.core.models.round import RoundFormat

    raw = str(getattr(round_format, "value", round_format) or "NORMAL")
    try:
        key = RoundFormat(raw)
    except ValueError:
        key = RoundFormat.NORMAL
    return list(SESSIONS_BY_FORMAT.get(key, []))


# ── Classifications ───────────────────────────────────────────────────────


#: What the fastest lap is worth in the made-up points configuration a race is scored by.
FASTEST_LAP_POINTS = 1


def fabricate_qualifying_rows(drivers, team_keys, points_map, *, sources: PreviewSources):
    """A believable qualifying classification over *drivers*.

    Every driver appears exactly once, positions run 1..n with no gap, and the best laps
    ascend with position so the gaps the formatter derives agree with the order.

    The compounds are dealt in turn to the rows that record one, so all five appear on a
    field of six rather than only those whose position happens to land on them. Same
    reasoning as PHASE3_SLOTS above: a preview exists to let every icon be judged in one
    picture, and a compound the fabrication never deals is a compound never seen.

    A large enough field also carries a DNS and a DSQ — the outcome literals a session can
    record — so a manager can judge their chips (#144). They stand in the order
    ``validate_submission_block`` requires of a submitted qualifying, the DSQ last of all,
    so the preview never draws a classification the results module would refuse.
    """
    rows = []
    count = len(drivers)
    compounds = sources.tyre_compounds()
    compounds_dealt = 0
    # A field of five or more ends DNS, DSQ; a field of four ends with the DNS alone.
    dsq_position = count if count >= 5 else None
    dns_position = count - 1 if count >= 5 else (count if count >= 4 else None)
    for position, driver in enumerate(drivers, start=1):
        seconds = 88.400 + (position - 1) * 0.400
        best_lap: str | None = f"1:{int(seconds - 60):02d}.{int(round((seconds % 1) * 1000)):03d}"

        outcome = "CLASSIFIED"
        if position == dsq_position:
            outcome = "DSQ"
            best_lap = None
        # A driver of a large enough field set no time, so that case is drawn too.
        elif position == dns_position:
            outcome = "DNS"
            best_lap = None

        # P2 records no tyre at all, so the absent-datum case is drawn beside the five.
        if position == 2:
            tyre = None
        else:
            tyre = compounds[compounds_dealt % len(compounds)]
            compounds_dealt += 1

        rows.append(
            sources.qualifying_row(
                position=position,
                driver_user_id=driver.key,
                team_instance_id=team_keys.get(
                    getattr(driver, "team_key", "") or driver.team_name, 0
                ),
                outcome=outcome,
                tyre=tyre,
                best_lap=best_lap,
            )
        )
    # Scored by the results module's own rule, which gives a DNS and a DSQ nothing whatever
    # the position they stand in (#839).
    return sources.score_rows(
        rows, is_qualifying=True, points_map=points_map, fastest_lap_points=None
    )


def fabricate_race_rows(
    drivers, team_keys, points_map, *, sources: PreviewSources, fastest_lap_position=2
):
    """A believable race classification over *drivers*.

    The leader carries a total race time; everyone else an interval growing with position.
    The time is the total the game reports, its in-game penalty already inside it, so the
    lead-lap finishers stand in the order of their totals whichever of them carries the
    penalty; the results module stores the base beneath it (#839).
    A driver who did not finish is placed behind every finisher, as the results module
    renumbers them, so the outcome literal is drawn where a league would actually see it.

    *fastest_lap_position* is where the bonus falls. It is a parameter because a standings
    grid draws many races at once: pinned to one place, the fastest-lap highlight would
    only ever be seen over the same chip, and a manager judging their template would never
    see it over a winner or over a midfield points finish. A single classification has no
    such need and keeps the second place it always had. A place that falls on the DSQ moves
    to the driver just above it.

    A large enough field also carries a DSQ, beside the DNF and the lapped finish, so every
    outcome literal a league's results module can record is exercised (#144). The tail
    stands in the order ``validate_submission_block`` requires of a submitted race —
    lapped, then DNF, then DSQ last of all — so the preview never draws a classification
    the results module would refuse.
    """
    rows = []
    count = len(drivers)
    # Six or more end lapped, DNF, DSQ; five end lapped, DNF; four end on the lapped finish.
    # The lapped car always stands directly ahead of the non-finishers and behind every
    # lead-lap finisher — on four it was once third with a lead-lap car behind it.
    dsq_position = count if count >= 6 else None
    dnf_position = count - 1 if count >= 6 else (count if count >= 5 else None)
    non_finishers = (dsq_position is not None) + (dnf_position is not None)
    lapped_position = count - non_finishers if count >= 4 else None
    # A disqualified driver cannot hold the fastest lap, so where it lands on the DSQ the lap
    # goes to the driver just above (#839).
    if fastest_lap_position == dsq_position:
        fastest_lap_position -= 1
    for position, driver in enumerate(drivers, start=1):
        outcome = "CLASSIFIED"
        total_time_ms: int | None = 3_723_000 + (position - 1) * 1_800
        laps_behind = None

        if position == dsq_position:
            outcome = "DSQ"
            total_time_ms = None
        elif position == dnf_position:
            outcome = "DNF"
            total_time_ms = None
        elif position == lapped_position:
            laps_behind = 1
            total_time_ms = None

        # One entry carrying a penalty the game applied, and the rest none.
        ingame_penalty_ms = 5_000 if position == 3 else 0
        rows.append(
            sources.race_row(
                position=position,
                driver_user_id=driver.key,
                team_instance_id=team_keys.get(
                    getattr(driver, "team_key", "") or driver.team_name, 0
                ),
                outcome=outcome,
                total_time_ms=total_time_ms,
                laps_behind=laps_behind,
                ingame_time_penalties_ms=ingame_penalty_ms,
                fastest_lap="1:29.145" if position == fastest_lap_position else None,
            )
        )
    # Scored by the results module's own rule over the made-up configuration, so a DNF and a
    # DSQ score nothing and the fastest lap's bonus falls on its holder alone (#839).
    return sources.score_rows(
        rows,
        is_qualifying=False,
        points_map=points_map,
        fastest_lap_points=FASTEST_LAP_POINTS,
    )


# ── Standings grid ────────────────────────────────────────────────────────


#: Where the fastest lap falls, cycled by round. Chosen to put the overlay over each ground
#: it can land on within a few rounds of any grid: a win, the rest of the podium, a midfield
#: points finish, and a finish outside the points where it stands alone.
_FASTEST_LAP_PLACES = (2, 6, 1, 11, 3)


def _scattered(drivers, ordinal: int, session_index: int):
    """*drivers* in the order they finished this session — a different order each round.

    Without this every round of a preview grid would hold the same classification, the
    builders below numbering the field in the order they are handed it. The first driver
    would then be first in every round, and a manager judging a template would see one flat
    column: a solid stripe of winner's chips down the top row and nothing anywhere else.

    **Derived, never random.** This module's contract is stated at the head of the file — a
    preview must draw the same picture on every invocation, or two renders of one round
    cannot be compared against each other. So the order is a pure function of the round and
    the session.

    An affine map ``i -> (step*i + offset) mod n`` is a permutation whenever *step* is
    coprime to *n*, so every driver appears exactly once by construction rather than by
    luck. The arithmetic is written out here rather than left to `random.shuffle` so that
    no change of Python can move it.

    **The multiplier varies by round, and must.** Holding it fixed and moving only the
    offset shifts every driver by the same amount from one round to the next — a rotation
    in all but name, which preserves who follows whom and draws the grid as a set of
    diagonal stripes. Changing the multiplier reorders the field against itself, which is
    what scatters it.
    """
    count = len(drivers)
    if count < 3:
        return list(drivers)

    steps = [s for s in range(2, count) if _coprime(s, count)] or [1]
    step = steps[(ordinal * 3 + session_index) % len(steps)]
    offset = (ordinal * 7 + session_index * 3) % count
    return [drivers[(step * i + offset) % count] for i in range(count)]


def _coprime(a: int, b: int) -> bool:
    while b:
        a, b = b, a % b
    return a == 1


def fabricate_standings_totals(count: int, *, leader: int) -> list[int]:
    """The points total for each position of a fabricated standings, 1st first.

    Descending and scaled to *count* so the ramp never runs off its own floor by accident —
    the defect this replaces was a fixed step that reached zero from position 15 on the
    drivers' ramp and 13 on the constructors', so a normal-sized field never showed either
    of the two cases below at all (#144).

    Two cases are **placed**, not left to arithmetic to produce or fail to produce:

    - **The tie.** 2nd and 3rd are set level, the leader kept clear of it, whenever the
      field holds at least three. *Which* of the two stands higher is not decided here: the
      preview orders its classification through the standings service's own rule over the
      grid it draws, so the pair is separated by the countback a reader can check beneath
      them. Leaving it to the order of the list once drew a driver with a win beneath one
      without.
    - **The nought.** The last entry is set to zero, unless it is the leader (a field of
      one) or already part of the tie (a field of three) — a tie *on* nought is the
      accidental case #144 reported, not the deliberate one this places.
    """
    if count <= 0:
        return []
    step = max(1, leader // count)
    totals = [step * (count - position) for position in range(count)]
    if count >= 3:
        totals[1] = totals[2]
    if count != 3 and count > 1:
        totals[-1] = 0
    return totals


def fabricate_unseated_driver(driver_points: Mapping[int, int]) -> int | None:
    """The racing driver the standings preview draws as holding no seat, or None.

    The driver on the fewest points above nought, other than the leader, whom no other driver is
    level with, so that the row neither leads nor sits in the preview's placed tie or on its placed
    nought (`fabricate_standings_totals`), and is the one a preview draws the same way each time
    whatever order *driver_points* comes in. The leader is never chosen, even where it is the only
    driver alone on points: a small field whose only candidate leads shows no unseated row. None is
    chosen where no driver qualifies or where fewer than three race: a field that small has no row
    to spare. *driver_points* is each racing driver's total, the reserve driver left out.
    """
    if len(driver_points) < 3:
        return None
    level = Counter(driver_points.values())
    leader = max(driver_points.values())
    alone = [
        (points, key)
        for key, points in driver_points.items()
        if 0 < points < leader and level[points] == 1
    ]
    return min(alone)[1] if alone else None


def fabricate_standings_previous_positions(
    keys: list[int], *, newcomers: frozenset[int] = frozenset()
) -> dict[int, int]:
    """A fictitious reference round's positions, keyed as the current classification is.

    ``build_standings_preview`` stands against no real reference round, so nothing about a
    previous classification is on hand to read — but it fabricates the *current* round
    wholesale already, and a fabricated previous one is no different. Handed to
    ``standings_service.derive_movement`` alongside the current positions, it is what lets
    the preview draw all three movement markers [IMG-STA-085, IMG-STA-090], rather than omitting
    the column because no real history exists (corrected from the "deliberate" omission this
    replaced, whose reasoning did not hold once the current round was already invented).

    *keys* is every entry's key (``driver_user_id`` or ``team_instance_id``), in the order
    of its **current** standing position, 1st first. The previous positions returned put
    the **third**-placed entry ahead of the **second** — one gained, one lost, and the rest
    unchanged — wherever the field is large enough to hold the swap. A field of fewer than
    three holds every entry unchanged; there is nothing to swap.

    *newcomers* are left out of the previous round altogether, so ``derive_movement`` finds
    no record for them: a driver the round before did not hold [IMG-STA-085], whose movement
    columns a template must be able to empty.
    """
    previous = {key: position for position, key in enumerate(keys, start=1)}
    if len(keys) >= 3:
        previous[keys[1]], previous[keys[2]] = previous[keys[2]], previous[keys[1]]
    for key in newcomers:
        previous.pop(key, None)
    return previous


def _team_of(driver) -> str:
    return driver.team_key or driver.team_name


def choose_stand_in(run_ordinals, drivers, reserve_driver) -> tuple[int, Any, Any, Any] | None:
    """The standings preview's substitution, or None where the reserve can stand in for nobody.

    Returned as the round it falls in (the latest of *run_ordinals*, which holds no cancelled
    round), the regular whose car nobody drove, the absent regular and the stand-in: the reserve
    under the absent regular's team and seat.

    The car nobody drove is the **last** regular's, and the absent regular is the last of **any
    other** team. The second is sought by team and not simply taken as the regular before the
    first: on the commonest field of all, every team seating two, the two last regulars are
    teammates, and taking them both would have skipped the substitution on exactly the division a
    league most often runs. None where there is no reserve, no round has been run, or fewer than
    two regular teams have a driver: no case is fabricated into existence beyond what the
    field allows [IMG-STA-081] (#144).
    """
    if reserve_driver is None or not run_ordinals:
        return None
    regulars = [d for d in drivers if _team_of(d) != _team_of(reserve_driver)]
    if not regulars:
        return None
    undriven_driver = regulars[-1]
    absent_driver = next(
        (d for d in reversed(regulars) if _team_of(d) != _team_of(undriven_driver)), None
    )
    if absent_driver is None:
        return None
    standin = SimpleNamespace(
        key=reserve_driver.key,
        display_name=reserve_driver.display_name,
        team_name=absent_driver.team_name,
        team_key=_team_of(absent_driver),
        seat_number=absent_driver.seat_number,
        flag=reserve_driver.flag,
        nationality=reserve_driver.nationality,
    )
    return max(run_ordinals), undriven_driver, absent_driver, standin


def fabricate_standings_round_results(
    run_ordinals, round_formats, drivers, team_keys, *, sources: PreviewSources, reserve_driver=None
):
    """Session results for every round already run, over the division's own drivers.

    Reuses ``fabricate_qualifying_rows``/``fabricate_race_rows`` — the same builders the
    results preview already calls — once per session per round, so the standings grid's
    outcome data and the results preview's come from one code path. *round_formats* maps a
    round's ordinal to its format string; a round absent from *run_ordinals* is simply not
    represented in the result, which the grid reads as "not yet run".

    The **results** module's own session vocabulary is used here (Sprint/Feature Qualifying
    and Race), read through the preview sources' ``sample_sessions`` — not the
    schedule's Short/Long/Full vocabulary ``sessions_for`` reads for the weather previews,
    which answers a different question (how many weather slots a session carries).

    *reserve_driver*, where given, draws the three cases below for one run round, the one
    ``choose_stand_in`` names, over two *different* regular teams, so that a stand-in filling the
    very seat it vacates does not paper over the empty-car case with it:

    - one regular is dropped from the round's field entirely, so their team's car goes undriven
      for it [IMG-STA-092] — with no reserve to fill the seat, unlike the case
      below;
    - a regular of another team is dropped and the reserve credited to that team instead (a
      reserve standing in) — which is also what makes that regular's own absence visible (a
      driver absent from one round);
    - whatever remains of the first team is classified at the back of every session of
      that round, so it is a team conferred no points in one of the rounds run. Placed and
      not left to the scatter, which on a small field puts every finisher in the points.

    The reserve races that round alone. Every other round, and every round where there is no
    stand-in to make, is run over the regulars: a reserve's result belongs to the team they stood
    in for, and the reserve team fields no car of its own (#911).
    """
    substitution = choose_stand_in(run_ordinals, drivers, reserve_driver)
    regulars = drivers
    if reserve_driver is not None:
        regulars = [d for d in drivers if _team_of(d) != _team_of(reserve_driver)]

    out: dict[int, dict[str, list]] = {}
    for ordinal in run_ordinals:
        session_map: dict[str, list] = {}
        for index, session_type in enumerate(
            sources.sample_sessions(round_formats.get(ordinal, "NORMAL"))
        ):
            points_map = (
                {1: 3, 2: 2, 3: 1}
                if session_type.is_qualifying
                else {n: max(0, 26 - 2 * (n - 1)) for n in range(1, 14)}
            )
            active = (
                substitution
                if substitution is not None and ordinal == substitution[0]
                else None
            )
            round_drivers = regulars
            if active is not None:
                _, undriven_driver, absent_driver, standin = active
                dropped = {undriven_driver.key, absent_driver.key}
                round_drivers = [d for d in drivers if d.key not in dropped]
                round_drivers = [
                    standin if d.key == reserve_driver.key else d for d in round_drivers
                ]
            field = _scattered(round_drivers, ordinal, index)
            if active is not None:
                # The team short of a car finishes at the back as well, so the round it
                # scores nothing in is placed rather than left to the scatter — which on a
                # field of five teams or fewer, every finisher in the points, never
                # produced one. Last is the DNF of a race and the DNS of a qualifying.
                short_team = _team_of(active[1])
                field = [d for d in field if _team_of(d) != short_team] + [
                    d for d in field if _team_of(d) == short_team
                ]
            rows = (
                fabricate_qualifying_rows(field, team_keys, points_map, sources=sources)
                if session_type.is_qualifying
                else fabricate_race_rows(
                    field,
                    team_keys,
                    points_map,
                    sources=sources,
                    fastest_lap_position=_FASTEST_LAP_PLACES[
                        ordinal % len(_FASTEST_LAP_PLACES)
                    ],
                )
            )
            session_map[session_type.value] = rows
        out[ordinal] = session_map
    return out


# ── Attendance ────────────────────────────────────────────────────────────


#: The sack threshold a preview seeds where the calendar is long enough to reach it. A round
#: of ten is what a league most often sets, and it leaves the near band well clear of zero.
NOMINAL_ATTENDANCE_LIMIT = 10


class AttendanceChoices(NamedTuple):
    """What the attendance preview fabricates: the point *limit* the sheet is drawn against and,
    for each driver's key, the case chosen for each round ordinal the driver holds a record of
    (``{ordinal: case key}``). A driver who holds nothing maps to ``{}``."""

    limit: int
    chosen: dict[int, dict[int, str]]


def _compose(
    target: int, values: list[int], rounds: int, *, many: bool
) -> tuple[int, list[int]]:
    """The greatest total not above *target* that *values* can make over at most *rounds* rounds
    (one value a round), and the values making it, largest first.

    *many* has it use as many rounds as it can, the penalties spread thin; otherwise as few, a
    round filled to what it can confer before the next. Where *target* itself cannot be made, the
    penalties cannot make it, and the greatest total below it they can is the answer."""
    reach: list[dict[int, int]] = [{0: 0}]
    for _ in range(rounds):
        step: dict[int, int] = {}
        for total in sorted(reach[-1]):
            for value in values:
                if total + value <= target:
                    step.setdefault(total + value, value)
        reach.append(step)
    for total in range(target, -1, -1):
        counts = [count for count, sums in enumerate(reach) if total in sums]
        if not counts:
            continue
        count = max(counts) if many else min(counts)
        parts: list[int] = []
        remaining = total
        while count:
            parts.append(reach[count][remaining])
            remaining -= reach[count][remaining]
            count -= 1
        return total, sorted(parts, reverse=True)
    return 0, []


def fabricate_attendance_cases(
    drivers,
    round_ordinals,
    cases,
    *,
    standing_through: int | None = None,
    reserves: frozenset[int] = frozenset(),
) -> AttendanceChoices:
    """The limit and, for each of *drivers*, how each of *round_ordinals* went, chosen from
    *cases*, the ways a round can go that attendance hands the previews with the points its rule
    gives each. The preview only chooses: attendance scores every cell and total from the choice.

    **The limit** is the most one full-time round confers, as many times over as rounds count
    (those run, or those before the last where a sanction stands), and no more than
    `NOMINAL_ATTENDANCE_LIMIT` points' worth of rounds: ten points over two rounds run would
    leave every row unmarked. So the tiers of the mark come down with what the rounds can confer.

    **The states drawn**, as far as the driver count and the penalties allow: a driver holding
    nothing at all, one on the limit, two level two points short (one where the limit is two),
    and several clear of the near band, descending so that adjacent rows differ. The driver on
    the limit takes the round that confers most in each of the latest rounds it takes to reach the
    limit, the last round run first. *standing_through*, the ordinal of the latest round run
    before the last, adds a driver who reached the limit at that round and holds no record after
    it, as a sheet at a division's last round shows a sanction standing from an earlier one. Every
    other total is composed exactly from the cases: where the penalties cannot make a target the
    greatest total below it they can is drawn. The second driver sits out the first round run
    where their total still composes over the rounds left, and one driver of the band has one
    round a pardon waived in full, the case that confers nothing (one of the pair where a field
    of more than four has no band driver, none in a field of four).

    **A reserve** among *reserves* (driver keys) holds no record, but the first of them, who is
    distributed into a seat for the latest round run and holds that round alone, as a posted sheet
    lists a reserve from the round they were first distributed into and no reserve before.

    The choices are the same on every invocation."""
    from leaguebot.image.services.aspects.image_attendance_service import MARK_NEAR_BAND

    ordinals = list(round_ordinals)
    full = [case for case in cases if not case.distributed]
    plain = [case for case in full if not case.pardoned]
    zero = min(plain, key=lambda case: case.points).key
    positive: dict[int, str] = {}
    for case in plain:
        if case.points > 0:
            positive.setdefault(case.points, case.key)
    values = sorted(positive)
    most = max((case.points for case in full), default=0)

    counted = ordinals if standing_through is None else ordinals[:-1]
    reaching = min(max(1, len(counted)), max(1, NOMINAL_ATTENDANCE_LIMIT // max(1, most)))
    limit = max(1, most * reaching)
    chosen: dict[int, dict[int, str]] = {driver.key: {} for driver in drivers}
    if not ordinals:
        return AttendanceChoices(limit, chosen)

    def fill(key: int, held: list[int], parts: list[int], offset: int) -> None:
        """Give *key* a case in each of *held*: *parts* laid from round *offset* on, the rest
        conferring nothing."""
        chosen[key] = {ordinal: zero for ordinal in held}
        for position, value in enumerate(parts):
            chosen[key][held[(offset + position) % len(held)]] = positive[value]

    eligible = [driver for driver in drivers if driver.key not in reserves]
    standing = standing_through is not None
    roles = ["limit", "standing", "short", "short"] if standing else ["limit", "short", "short"]
    role: dict[int, str] = {}
    for offset, name in enumerate(roles):
        position = len(eligible) - 1 - offset
        if position <= 0:  # never the driver drawn holding nothing at all
            break
        role[eligible[position].key] = name

    # The driver on the limit and the one sanctioned earlier take the round that confers most in
    # each of the latest rounds they hold, which takes `reaching` of them.
    held_by = {"limit": ordinals}
    if standing_through is not None:
        held_by["standing"] = [o for o in ordinals if o <= standing_through]
    for key, name in role.items():
        if name in held_by:
            held = held_by[name]
            chosen[key] = {ordinal: zero for ordinal in held}
            for ordinal in held[-reaching:]:
                chosen[key][ordinal] = positive.get(most, zero)

    short = max(0, limit - 1 if limit == 2 else limit - 2)
    # Nobody but the driver on the limit reaches it: where a single round counted confers one
    # point the limit is one, and the band falls to holding nothing.
    band_targets = [
        target for target in range(max(1, limit - MARK_NEAR_BAND - 1), 0, -1) if target < limit
    ] or [0]
    sat_out_key = eligible[1].key if len(eligible) > 1 else None
    pardoned_case = next(
        (case.key for case in full if case.pardoned and case.points == 0), None
    )

    def layout(key: int, target: int, many: bool) -> tuple[list[int], list[int], bool]:
        """The rounds *key* holds, the values composing *target* over them and whether they sit
        out the first round: only the second driver does, and only where *target* still composes
        over the rounds left."""
        total, parts = _compose(target, values, len(ordinals), many=many)
        if key == sat_out_key and len(ordinals) > 1:
            rest_total, rest_parts = _compose(target, values, len(ordinals) - 1, many=many)
            if rest_total == total:
                return ordinals[1:], rest_parts, True
        return ordinals, parts, False

    entries: list[tuple[int, int, int]] = []  # position among the eligible, key, target
    band_position = 0
    for position, driver in enumerate(eligible):
        if position == 0 or role.get(driver.key) in ("limit", "standing"):
            continue
        if role.get(driver.key) == "short":
            target = short
        else:
            target = band_targets[band_position % len(band_targets)]
            band_position += 1
        entries.append((position, driver.key, target))

    # The round a pardon waived in full goes to the first driver of the band below the marks, or
    # where the field has none to spare (a field of four is a driver holding nothing, the pair
    # and the one on the limit) of the pair, in a round that otherwise confers nothing on them:
    # the cell is empty and the total is the same. The round is left them by spreading the
    # driver's points over as few rounds as they can be.
    pardon_key = None
    if pardoned_case is not None:
        shortlist = [entry for entry in entries if entry[1] not in role]
        if len(drivers) > 4:
            shortlist += [entry for entry in entries if role.get(entry[1]) == "short"]
        for _position, key, target in shortlist:
            held, parts, sat_out = layout(key, target, many=False)
            if not sat_out and len(parts) < len(held):
                pardon_key = key
                break

    for position, key, target in entries:
        held, parts, _sat_out = layout(key, target, many=position % 2 == 0 and key != pardon_key)
        fill(key, held, parts, position)
        if key == pardon_key and pardoned_case is not None:
            idle = [ordinal for ordinal in held if chosen[key][ordinal] == zero]
            chosen[key][idle[0]] = pardoned_case

    distributed = [case for case in cases if case.distributed and case.points < limit]
    reserve = next((driver for driver in drivers if driver.key in reserves), None)
    if reserve is not None and distributed:
        case = max(distributed, key=lambda case: case.points)
        chosen[reserve.key] = {ordinals[-1]: case.key}

    return AttendanceChoices(limit, chosen)


# ── Forecasts ─────────────────────────────────────────────────────────────


#: What each phase's forecast is called, as the weather module names it when it hands a real one
#: over: the preview fabricates its own words, so the image module needs no import of its.
_FORECAST_DESCRIPTIONS = {
    1: "Initial chance of rain",
    2: "Initial session forecast",
    3: "Final session forecast",
}


def fabricate_rain_probability() -> str:
    """A likelihood of rain as text, deliberately not a round figure [IMG-WEA-030].

    The sample figure is 37.4%, shown rounded to the nearest whole percentage as a real forecast
    shows it, so the rounding is the one thing about this value a manager can still judge.
    """
    return "37%"


def _session_label(session: SessionType) -> str:
    """A session as a forecast names it: its type with no qualifier of its length."""
    label = session.value.replace("_", " ").title()
    for prefix in ("Short ", "Long ", "Full "):
        if label.startswith(prefix):
            return label[len(prefix):]
    return label


def _slot_summary(slots) -> str:
    """A session's slots as one value: the bare label of a session of one weather, else the
    labels joined by an arrow."""
    return slots[0] if len(set(slots)) == 1 else " → ".join(slots)


def fabricate_forecast_values(phase: int, round_format) -> ForecastValues:
    """The words of a forecast a preview draws, composed as a real one's are handed over.

    Phase 1 carries a likelihood alone. Phase 2 adds one weather type per session, covering what
    the format admits: a sprint round runs four sessions and shows all three types, a
    two-session round shows two, and nothing is fabricated into existence to reach a case the
    format cannot hold. Phase 3 adds a slot sequence per session, with all five
    conditions dealt round-robin across the round's slots so every icon appears: each session is
    given the slots its own type admits and no more, and every non-mystery format holds at least
    five slots in all, the normal format reaching it exactly.
    """
    sessions: list[ForecastSession] = []
    slot_index = 0
    for index, session in enumerate(sessions_for(round_format) if phase >= 2 else []):
        slots: list[str] = []
        if phase == 3:
            for _ in range(MAX_SLOTS.get(session, 1)):
                slots.append(PHASE3_SLOTS[slot_index % len(PHASE3_SLOTS)])
                slot_index += 1
        sessions.append(
            ForecastSession(
                label=_session_label(session),
                weather_type=PHASE2_TYPES[index % len(PHASE2_TYPES)].capitalize(),
                slots=tuple(slots),
                summary=_slot_summary(slots) if slots else None,
            )
        )
    return ForecastValues(
        description=_FORECAST_DESCRIPTIONS[phase],
        rain_probability=fabricate_rain_probability(),
        sessions=tuple(sessions),
    )


# ── Verdicts ──────────────────────────────────────────────────────────────


def fabricate_verdict_cases(driver, session_names):
    """The verdicts a preview draws, one per case.

    Each pairs a sanction the module can issue with free text at one of five lengths, so the
    wrapping — the whole of this type's difficulty — can be judged at every extent the field
    admits.
    """
    cases = []
    for index, (penalty_type, seconds) in enumerate(VERDICT_SANCTIONS):
        cases.append(
            {
                "penalty_type": penalty_type,
                "time_seconds": seconds,
                "description": VERDICT_TEXT_CASES[index % len(VERDICT_TEXT_CASES)],
                "justification": VERDICT_TEXT_CASES[
                    (index + 1) % len(VERDICT_TEXT_CASES)
                ],
                "session_name": (
                    session_names[index % len(session_names)] if session_names else None
                ),
                "driver": driver,
            }
        )
    return cases
