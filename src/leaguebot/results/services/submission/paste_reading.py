"""paste_reading.py — Reading and validating a pasted results block: each row of a
qualifying or race paste, the fastest-lap override line, and the checks against the
division's drivers, teams and accounts."""
from __future__ import annotations

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Mapping, NamedTuple, TypeVar

from leaguebot.framework.db.database import get_connection
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.models.session_result import OutcomeModifier
from leaguebot.results.utils.fastest_lap import fastest_lap_sharers, has_recorded_lap
from leaguebot.results.utils.results_formatter import format_session_label
from leaguebot.core.services.drivers.team_service import TeamService, resolve_team_reference
from leaguebot.utils.messages import USER_MENTION
from leaguebot.core.utils.input_validator import (
    parse_gap,
    parse_lap_gap,
    parse_role_mention,
    parse_time,
    parse_user_mention,
)
from leaguebot.results.utils.tyre_compound import (
    canonicalise_tyre,
    records_no_tyre,
    tyre_compound_list,
)

if TYPE_CHECKING:
    from leaguebot.results.services.submission.result_submission_service import CollectedSession


def _placeholders(items) -> str:
    """``?, ?, ?`` for binding *items* into an ``IN (...)`` clause."""
    return ", ".join("?" for _ in items)


# ---------------------------------------------------------------------------
# Validation — regex constants
# ---------------------------------------------------------------------------

# Times, gaps and lap gaps are read by the shared parsers (#362): one strict form across the
# bot, the one this paste always asked for.

# Optional fastest-lap override line:  FL: <@123>  (case-insensitive). The mention is the
# shared one (#362), so the line names a driver exactly as a row of the paste does.
_FL_OVERRIDE_RE = re.compile(rf"^FL:\s*{USER_MENTION}\s*$", re.IGNORECASE)


_OUTCOME_LITERALS: frozenset[str] = frozenset({"DNS", "DNF", "DSQ"})


def _parse_outcome(time_field: str) -> OutcomeModifier:
    """Infer OutcomeModifier from a race/qualifying time field value."""
    val = time_field.strip().upper()
    if val == "DNS":
        return OutcomeModifier.DNS
    if val == "DNF":
        return OutcomeModifier.DNF
    if val == "DSQ":
        return OutcomeModifier.DSQ
    return OutcomeModifier.CLASSIFIED


# ---------------------------------------------------------------------------
# Validation — parsed row types
# ---------------------------------------------------------------------------

@dataclass
class ParsedQualifyingRow:
    position: int
    driver_user_id: int
    #: The role the team column mentions, where it mentions one — which is refused, a team
    #: being typed by its shorthand (#381). None where the column holds anything else.
    team_role_id: int | None
    #: The canonical compound, or None where the submission recorded none (v7.8.0).
    tyre: str | None
    best_lap: str           # time string or DNS/DNF/DSQ (in-game result)
    gap: str                # delta string or "N/A"
    outcome: OutcomeModifier  # derived from best_lap
    #: The division's team *team_typed* names, set by ``validate_submission_block``. The
    #: shorthand is only what was typed; the team is what is stored (#375, #381).
    team_instance_id: int | None = None
    #: The team column as typed: the team's shorthand (#381). Echoed in a refusal.
    team_typed: str = ""


@dataclass
class ParsedRaceRow:
    position: int
    driver_user_id: int
    #: As on ParsedQualifyingRow.
    team_role_id: int | None
    total_time: str         # absolute time, delta, lap-gap, or outcome literal
    fastest_lap: str        # time string or "N/A"
    ingame_penalties: str   # time string (e.g. "5.000") or "N/A"
    outcome: OutcomeModifier  # derived from total_time
    # No post-race or appeal sanction: those are decided in the review stages, never pasted —
    # an amendment included, since #345 withdrew the two columns it used to take.
    #: As on ParsedQualifyingRow: the team the typed shorthand resolved to (#375, #381).
    team_instance_id: int | None = None
    #: As on ParsedQualifyingRow.
    team_typed: str = ""


# ---------------------------------------------------------------------------
# Validation — per-row functions
# ---------------------------------------------------------------------------

def _tyre_error(tyre: str) -> str | None:
    """The error a tyre field earns, or None where it is acceptable.

    The five compounds are a closed set the module defines (Constitution XIV.13, v7.8.0),
    so a submission naming something else names nothing the bot can draw, and is refused
    here rather than resolved to a placeholder six steps later. What is stored is the
    canonical spelling from :func:`canonicalise_tyre`, which is what lets the qualifying
    graphic find its file on every row without the league supplying any tyre artwork.

    An **empty** field is not an error and is stored as null: the submission of a session
    does not oblige a compound, and its absence is a state the graphic depicts rather than
    a gap it reports (XIV.13's per-field absent-datum declaration). `N/A` says the same
    thing and is accepted for it.
    """
    if records_no_tyre(tyre) or canonicalise_tyre(tyre) is not None:
        return None
    return f"Tyre must be one of {tyre_compound_list()}, got `{tyre}`"


#: What to tell somebody who pasted the amendment's old eight-column format (#345).
#:
#: Amending a round used to take two extra columns carrying the post-race and appeal penalties,
#: so that a re-inserted classification kept the sanctions already applied. The replay decides
#: those in its report and appeal stages instead, where they keep their justification and their
#: author — and where a disqualification can carry the mark that only a verdict record produces.
#: Pasting them now would apply each sanction twice, the stages adding to columns the paste had
#: already filled, so the format is refused rather than ignored.
_RETIRED_SANCTION_COLUMNS = (
    "Amending a round now takes the **same format as a first submission** — without the "
    "post-race and appeal penalty columns. Sanctions are no longer pasted: the amendment "
    "replays the round's report and appeal stages, where you keep or change each one with "
    "its justification intact."
)


def _field_count_error(parts: list[str], expected: int, line: str) -> str:
    """The error for a row of the wrong width, naming the retired columns where that is why."""
    got = len(parts)
    message = f"Expected {expected} comma-separated fields, got {got}: `{line.strip()}`"
    if got == expected + 2:
        message += f"\n{_RETIRED_SANCTION_COLUMNS}"
    return message


def _validate_qualifying_row_wizard(line: str) -> ParsedQualifyingRow | str:
    """Parse and validate a single qualifying-result line for the main submission wizard (6 fields).

    Fields: Position, Driver mention, Team (its shorthand), Tyre, Best Lap, Gap
    Postrace and appeal penalty fields default to N/A; outcome is derived from Best Lap.
    """
    parts = [p.strip() for p in line.strip().split(",")]
    if len(parts) != 6:
        return _field_count_error(parts, 6, line)

    pos_str, driver_str, team_str, tyre, best_lap, gap = parts

    if not pos_str.isdecimal():
        return f"Position must be a positive integer, got `{pos_str}`"
    position = int(pos_str)

    driver_user_id = parse_user_mention(driver_str)
    if driver_user_id is None:
        return f"Driver must be a Discord member mention (<@user_id>), got `{driver_str}`"

    # A team is typed by its shorthand (#381), and which team a text names is the division's
    # business, settled by `validate_submission_block`. Only an empty field is refused here.
    if not team_str:
        return "Team must be named, by its shorthand."
    team_role_id = parse_role_mention(team_str)

    tyre_error = _tyre_error(tyre)
    if tyre_error is not None:
        return tyre_error

    best_lap_upper = best_lap.upper()
    if best_lap_upper not in _OUTCOME_LITERALS and parse_time(best_lap) is None:
        return f"Best Lap must be a time (e.g. 1:23.456) or DNS/DNF/DSQ, got `{best_lap}`"

    if position != 1:
        gap_upper = gap.upper()
        if (
            gap_upper != "N/A"
            and parse_gap(gap) is None
            and parse_time(gap) is None
        ):
            return f"Gap must be a delta time (e.g. +1:23.456), an absolute time, or N/A, got `{gap}`"

    outcome = _parse_outcome(best_lap)
    return ParsedQualifyingRow(
        position=position,
        driver_user_id=driver_user_id,
        team_role_id=team_role_id,
        team_typed=team_str,
        tyre=canonicalise_tyre(tyre),
        best_lap=best_lap,
        gap=gap,
        outcome=outcome,
    )


def _validate_race_row_wizard(line: str) -> ParsedRaceRow | str:
    """Parse and validate a single race-result line for the main submission wizard (6 fields).

    Fields: Position, Driver mention, Team (its shorthand), Total Time, Fastest Lap,
    Ingame Penalties
    Postrace and appeal penalty fields default to N/A; outcome is derived from Total Time.
    The winner, whose Total Time must be an absolute time, is the driver in position 1, wherever
    their line stands in the paste [RES-PAS-043].
    """
    parts = [p.strip() for p in line.strip().split(",")]
    if len(parts) != 6:
        return _field_count_error(parts, 6, line)

    pos_str, driver_str, team_str, total_time, fastest_lap, ingame_penalties = parts

    if not pos_str.isdecimal():
        return f"Position must be a positive integer, got `{pos_str}`"
    position = int(pos_str)

    driver_user_id = parse_user_mention(driver_str)
    if driver_user_id is None:
        return f"Driver must be a Discord member mention (<@user_id>), got `{driver_str}`"

    # A team is typed by its shorthand (#381), and which team a text names is the division's
    # business, settled by `validate_submission_block`. Only an empty field is refused here.
    if not team_str:
        return "Team must be named, by its shorthand."
    team_role_id = parse_role_mention(team_str)

    total_upper = total_time.upper()
    if position == 1:
        if parse_time(total_time) is None:
            return (
                f"1st-place Total Time must be an absolute time (e.g. 1:23:45.678), "
                f"got `{total_time}`"
            )
    else:
        valid = (
            total_upper in _OUTCOME_LITERALS
            or parse_time(total_time) is not None
            or parse_gap(total_time) is not None
            or parse_lap_gap(total_time) is not None
        )
        if not valid:
            return (
                f"Total Time must be a time, delta (+M:SS.mmm), lap gap (x Laps), "
                f"or DNS/DNF/DSQ, got `{total_time}`"
            )

    # Every row's Fastest Lap is a time or N/A, a DNS, DNF or DSQ row's included, so scoring and
    # the paste read a lap alike (#769).
    if fastest_lap.upper() != "N/A" and parse_time(fastest_lap) is None:
        return f"Fastest Lap must be a time (e.g. 1:23.456) or N/A, got `{fastest_lap}`"

    ip_upper = ingame_penalties.upper()
    if ip_upper != "N/A" and parse_time(ingame_penalties) is None:
        return (
            f"Time Penalties must be a time (e.g. 5.000, 0:05.000) or N/A, "
            f"got `{ingame_penalties}`"
        )

    outcome = _parse_outcome(total_time)
    return ParsedRaceRow(
        position=position,
        driver_user_id=driver_user_id,
        team_role_id=team_role_id,
        team_typed=team_str,
        total_time=total_time,
        fastest_lap=fastest_lap,
        ingame_penalties=ingame_penalties,
        outcome=outcome,
    )


# ---------------------------------------------------------------------------
# Validation — block-level function
# ---------------------------------------------------------------------------

_BOTH_FL_LINES = "Only one `FL:` line may be given — the first line or the last, not both."
_FL_IN_QUALIFYING = "An `FL:` line is only for race sessions; remove it from the qualifying paste."


def extract_fl_override(lines: list[str]) -> tuple[int | None, list[str], str | None]:
    """Strip an optional ``FL: <@user_id>`` line from *lines*: the first line or the last that
    is not blank, so a paste can come straight from the game with the line added at either end.

    Returns ``(fl_driver_id, remaining_lines, refusal)``.  If neither end matches, returns
    ``(None, lines, None)`` with *lines* unchanged.  A line at both ends names no holder: both
    are stripped and the refusal says only one may be given.  A paste of the one line counts it
    once.  Only meaningful for race sessions: for a qualifying session
    `extract_current_fl_override` uses it only to find and strip the line, then refuses it
    with its own reason.
    """
    last = next((i for i in range(len(lines) - 1, -1, -1) if lines[i].strip()), None)
    if last is None:
        return None, lines, None
    at_first = _FL_OVERRIDE_RE.match(lines[0].strip())
    at_last = _FL_OVERRIDE_RE.match(lines[last].strip())
    if at_first is not None and at_last is not None and last != 0:
        return None, lines[1:last] + lines[last + 1:], _BOTH_FL_LINES
    if at_first is not None:
        return int(at_first.group(1)), lines[1:], None
    if at_last is not None:
        return int(at_last.group(1)), lines[:last] + lines[last + 1:], None
    return None, lines, None


def extract_current_fl_override(
    lines: list[str], session_type: SessionType, current_of: Mapping[int, int]
) -> tuple[int | None, list[str], str | None]:
    """`extract_fl_override` for a race session, the holder moved onto their current account.

    The rows of the paste are moved onto current accounts by `validate_submission_block`, so
    the override has to be moved the same way or `FL: <@old>` would not be found among rows
    that now read `<@new>` (issue #243). A qualifying session carries no override, so an `FL:`
    line at either end, or at both, is stripped and refused with `_FL_IN_QUALIFYING` alone; the
    rows left are still validated, so their own errors follow it.  A qualifying paste with no
    `FL:` line is returned as it came.
    """
    if session_type.is_qualifying:
        fl_override, stripped, refusal = extract_fl_override(lines)
        if fl_override is None and refusal is None:
            return None, lines, None
        return None, stripped, _FL_IN_QUALIFYING
    fl_override, lines, refusal = extract_fl_override(lines)
    if fl_override is not None:
        fl_override = current_of.get(fl_override, fl_override)
    return fl_override, lines, refusal


#: What an `FL:` line's driver is refused for, as `fl_override_fault` gives it: the words that
#: follow "FL override <the driver>".
FL_NOT_IN_RESULTS = "is not in the submitted results"
FL_NO_RECORDED_LAP = "has no recorded fastest lap"


def fl_override_fault(
    lines: list[str], fl_driver_id: int, current_of: Mapping[int, int]
) -> str | None:
    """What refuses *fl_driver_id* as the `FL:` line's driver in a race paste, or None.

    *lines* are the paste's, the `FL:` line stripped, and are read here with the row validator, so
    that the mistake can be given beside `validate_submission_block`'s, which returns no row where
    it returns a mistake (#975). *fl_driver_id* is already the current account, as
    `extract_current_fl_override` gives it, and each row is moved onto its own by *current_of*.

    A driver is in none of the rows only once every row can be read, an unread row being perhaps
    theirs. A driver listed twice has a recorded lap where either row does. A paste with no result
    lines earns neither: it is refused for that alone.
    """
    read = [_validate_race_row_wizard(line) for line in lines if line.strip()]
    if not read:
        return None
    theirs = [
        row for row in read
        if not isinstance(row, str)
        and current_of.get(row.driver_user_id, row.driver_user_id) == fl_driver_id
    ]
    if not theirs:
        return None if any(isinstance(row, str) for row in read) else FL_NOT_IN_RESULTS
    if not any(has_recorded_lap(row.fastest_lap) for row in theirs):
        return FL_NO_RECORDED_LAP
    return None


def shared_fastest_lap_fault(lines: list[str], current_of: Mapping[int, int]) -> str | None:
    """The mistake of a race paste with no `FL:` line whose fastest lap drivers share, or None.

    Only the `FL:` line says whose such a lap is, so the paste is refused without one
    [RES-PAS-052, RES-PAS-054]; a caller asks this only where no line was given or refused.
    *lines* are the paste's, read as `fl_override_fault` reads them, each driver moved onto their
    current account by *current_of*. Every row is compared, whatever its outcome, as scoring
    compares it. Nothing is said until every line can be read, an unread one perhaps holding a
    faster lap [RES-PAS-070].
    """
    read = [_validate_race_row_wizard(line) for line in lines if line.strip()]
    rows = [row for row in read if isinstance(row, ParsedRaceRow)]
    if len(rows) != len(read):
        return None
    sharers = fastest_lap_sharers(
        (current_of.get(row.driver_user_id, row.driver_user_id), row.fastest_lap) for row in rows
    )
    if len(sharers) < 2:
        return None
    *others, last = [f"<@{driver}>" for driver in sharers]
    return (
        f"{', '.join(others)} and {last} share the fastest lap, {next(iter(sharers.values()))}. "
        'Add a line "FL: @Driver", the first or the last, saying whose it is.'
    )


_Row = TypeVar("_Row", ParsedQualifyingRow, ParsedRaceRow)


def split_validation(
    result: list[ParsedQualifyingRow | ParsedRaceRow] | list[str],
) -> tuple[list[str], list[ParsedQualifyingRow | ParsedRaceRow]]:
    """`validate_submission_block`'s errors and its rows, of which one is always empty."""
    errors = [item for item in result if isinstance(item, str)]
    rows = [item for item in result if not isinstance(item, str)]
    return errors, rows


def _rows_of_kind(
    rows: list[ParsedQualifyingRow | ParsedRaceRow], kind: type[_Row]
) -> list[_Row]:
    """*rows*, every one of which the validator parsed as *kind* for this session.

    A session is qualifying or a race, and the validator parses each of its rows as that one
    kind; a row of the other kind here is raised by name rather than silently dropped (#228).
    """
    typed = [row for row in rows if isinstance(row, kind)]
    if len(typed) != len(rows):
        raise RuntimeError(f"a session of {kind.__name__}s held a row of another kind")
    return typed


def validate_submission_block(
    lines: list[str],
    session_type: SessionType,
    division_driver_ids: set[int],
    team_of_role: Mapping[int, int],
    reserve_team_role_id: int | None,
    driver_team_map: dict[int, int],
    reserve_driver_ids: set[int] | None = None,
    other_active_assignments: dict[int, tuple[int, str]] | None = None,
    current_of: Mapping[int, int] | None = None,
    team_names: Mapping[int, str] | None = None,
    team_of_shorthand: Mapping[str, int] | None = None,
    is_sprint: bool = True,
    roleless_team_of_driver: Mapping[int, str] | None = None,
) -> list[ParsedQualifyingRow | ParsedRaceRow] | list[str]:
    """Validate all result lines for a session.

    Returns a list of parsed rows on success, or a list of error strings on failure.

    **A refusal gives every mistake that can be judged** (#975): a row that cannot be read, or a
    mistake of one kind, ends no check, and every row that can be read is held to the rest. Two
    checks wait, since they would otherwise report mistakes that are not there. A missing
    position is looked for only once every row can be read, an unread row's position being
    unknown. The order, of the lines and of the outcomes, is judged only once every row can be
    read and the positions are sound, being read from them.

    Checks: field formats; sequential positions from 1; lines in the order of their positions,
    from 1st to last; no total time faster than the winner's; drivers in the round's lineup; valid
    team roles; each driver entered under the team they held (reserves may sub for any team);
    max 2 drivers per team per session, a driver listed twice counting once; and, where
    *other_active_assignments* is given, that no driver disagrees with another ACTIVE session of
    the same round about which team they raced for.

    *division_driver_ids*, *driver_team_map* and *reserve_driver_ids* are the lineup the round
    started with, never the seats held now, and the refusals of a driver say so, naming a team
    by its full name from *team_names*. *roleless_team_of_driver* gives, for each driver of
    the lineup whose team has no role, that team's full name: they are refused for that reason.

    **A team is compared as the division's team, never as its role** (#375). *team_of_role*
    maps each non-reserve team's role to that team's id, and *team_of_shorthand* each such
    team's shorthand, casefolded, to the same id. A team is typed by its shorthand alone
    (#381): a role mention in the team column is refused. Each row's team is resolved through
    ``resolve_team_reference`` once, onto ``team_instance_id``; *driver_team_map* and
    *other_active_assignments* name teams by the same id. A league may give a team another
    role mid-season, and the rounds recorded before stay the team's all the same. So a
    refusal names a team by its full name, from *team_names*: the role a driver's team holds now is
    not necessarily the one a round was recorded under. What was typed is echoed as typed.
    Another session is named as the round names it, *is_sprint* saying which round that is (#720).

    *current_of* maps a driver's past accounts to their current one (issue #243). Any account
    names the driver, so each row is moved onto the current account before anything is
    checked: the round's lineup names the driver by it, and the row is stored under it. Two
    rows naming one driver by two accounts are then the same driver twice, and refused as such.
    """
    if reserve_driver_ids is None:
        reserve_driver_ids = set()
    is_qualifying = session_type.is_qualifying
    non_empty = [ln for ln in lines if ln.strip()]

    if not non_empty:
        return ["No result lines found — please submit at least one driver line."]

    errors: list[str] = []
    # Collected by kind, so that what only one kind has is read off rows of that kind.
    qualifying_rows: list[ParsedQualifyingRow] = []
    race_rows: list[ParsedRaceRow] = []

    for i, line in enumerate(non_empty, start=1):
        if is_qualifying:
            qualifying = _validate_qualifying_row_wizard(line)
            if isinstance(qualifying, str):
                errors.append(f"Row {i}: {qualifying}")
            else:
                qualifying_rows.append(qualifying)
        else:
            race = _validate_race_row_wizard(line)
            if isinstance(race, str):
                errors.append(f"Row {i}: {race}")
            else:
                race_rows.append(race)
    parsed_rows: list[ParsedQualifyingRow | ParsedRaceRow] = [*qualifying_rows, *race_rows]

    # An unread row leaves its position unknown, so no position is then called missing.
    every_row_read = not errors

    if current_of:
        for row in parsed_rows:
            row.driver_user_id = current_of.get(row.driver_user_id, row.driver_user_id)

    # Positions must be contiguous from 1
    positions_sound = every_row_read
    if every_row_read:
        positions = sorted(r.position for r in parsed_rows)
        for expected, actual in enumerate(positions, start=1):
            if actual != expected:
                errors.append(
                    f"Position gap: expected position {expected}, got {actual}. "
                    "All positions must be sequential starting from 1."
                )
                positions_sound = False
                break

    # The lines must run from 1st to last; the first one out of place is named [RES-PAS-003]
    if positions_sound:
        for i, row in enumerate(parsed_rows, start=1):
            if row.position != i:
                errors.append(
                    f"Line {i}: position {row.position} is out of place. "
                    "The lines must run in order of position, from 1st to last."
                )
                break

    # Each driver must appear exactly once
    seen_driver_ids: set[int] = set()
    for row in parsed_rows:
        if row.driver_user_id in seen_driver_ids:
            errors.append(
                f"Row {row.position}: driver <@{row.driver_user_id}> "
                "appears more than once in this submission."
            )
        seen_driver_ids.add(row.driver_user_id)

    # Each driver must have held a seat in the division when the round started
    for row in parsed_rows:
        if row.driver_user_id in division_driver_ids:
            continue
        roleless = (roleless_team_of_driver or {}).get(row.driver_user_id)
        if roleless is not None:
            errors.append(
                f"Row {row.position}: driver <@{row.driver_user_id}> held a seat in "
                f"**{roleless}** when the round started, but that team has no role, so it "
                "cannot be entered."
            )
        else:
            errors.append(
                f"Row {row.position}: driver <@{row.driver_user_id}> "
                "held no confirmed seat in this division when the round started."
            )

    # Each row's team must be a non-reserve team of the division, typed by its shorthand, and
    # is resolved here to that team (#375, #381). Reserves sub *into* a real team, so the
    # reserve team is never among those that may be named. Nor is a team with no role, as it
    # never has been (reconfirmed 2026-09-22): `team_of_shorthand` holds neither.
    role_of_team = {team: role for role, team in team_of_role.items()}
    namable = [
        {"id": team, "name": shorthand} for shorthand, team in (team_of_shorthand or {}).items()
    ]

    def _team(team_id: int) -> str:
        # By full name where one is known, as every caller supplies; the team's role otherwise.
        name = (team_names or {}).get(team_id)
        return f"**{name}**" if name else f"<@&{role_of_team.get(team_id)}>"

    for row in parsed_rows:
        reference = resolve_team_reference(row.team_typed, namable, scope=" of this division")
        row.team_instance_id = reference.team["id"] if reference.team is not None else None
        if row.team_instance_id is None:
            errors.append(f"Row {row.position}: {reference.refusal}")

    # Driver must be entered under the team they held — unless the driver is a reserve,
    # in which case they may sub for any valid non-reserve team.
    for row in parsed_rows:
        if row.driver_user_id in reserve_driver_ids:
            # Reserve driver: only check that the target team role is a real team
            # (already validated above); no further team-match restriction.
            continue
        mapped_team = driver_team_map.get(row.driver_user_id)
        if mapped_team is None:
            continue  # already reported above as outside the lineup
        if row.team_instance_id != mapped_team:
            errors.append(
                f"Row {row.position}: driver <@{row.driver_user_id}> "
                f"submitted as {row.team_typed} "
                f"but held a seat in {_team(mapped_team)} when the round started."
            )

    # A driver already recorded under a different team by another ACTIVE session of this
    # round is rejected here too. The seat-based check above exempts a reserve, since a
    # reserve may legitimately sub for any team across different rounds — this closes the
    # gap it leaves within one round: a reserve (or anyone else) recorded for team A in one
    # session and team B in another of the same round is never legitimate.
    if other_active_assignments:
        for row in parsed_rows:
            existing = other_active_assignments.get(row.driver_user_id)
            if existing is not None and existing[0] != row.team_instance_id:
                existing_team, existing_session = existing
                # Named as the round names it (#720): *is_sprint* says whether it is a sprint.
                existing_label = format_session_label(
                    SessionType(existing_session), is_sprint=is_sprint
                )
                errors.append(
                    f"Row {row.position}: driver <@{row.driver_user_id}> was recorded under "
                    f"{_team(existing_team)} in {existing_label} of this round, but is "
                    f"submitted here as {row.team_typed}."
                )

    # Max 2 drivers per team (counting reserve subs)
    team_drivers: dict[int, set[int]] = {}
    for row in parsed_rows:
        if row.team_instance_id is not None:
            team_drivers.setdefault(row.team_instance_id, set()).add(row.driver_user_id)
    for team, drivers in team_drivers.items():
        if len(drivers) > 2:
            errors.append(
                f"Team {_team(team)} has {len(drivers)} drivers submitted — maximum is 2."
            )

    # No total time may be faster than the winner's [RES-PAS-044]. It waits for nothing but the
    # winner's own line: where none can be read, or two claim 1st, there is no time to compare with.
    winners = [row for row in race_rows if row.position == 1]
    winner_ms = parse_time(winners[0].total_time) if len(winners) == 1 else None
    if winner_ms is not None:
        for row in race_rows:
            total_ms = parse_time(row.total_time)
            if total_ms is not None and total_ms < winner_ms:
                errors.append(
                    f"Row {row.position}: driver <@{row.driver_user_id}> has a Total Time of "
                    f"`{row.total_time}`, faster than the winner's `{winners[0].total_time}`. "
                    # A fixed example: a full time mistyped is no gap, and echoed as one would be taken.
                    "A gap to the winner is written with a `+`, as in `+5.321`."
                )

    # Race ordering: positions must respect time-type hierarchy.
    # Lead-lap times (abs/delta) → lapped drivers (lap gap) → non-finishers (DNS/DNF/DSQ).
    # A lower position number must never have a higher category than a subsequent driver.
    if positions_sound and not is_qualifying:
        def _race_time_category(row: "ParsedRaceRow") -> int:
            # A postrace/appeal DSQ puts the driver in the DSQ group
            # regardless of what total_time says.
            if row.outcome == OutcomeModifier.DSQ:
                return 4
            tt = row.total_time.upper()
            if tt == "DNS":
                return 3
            if tt == "DNF":
                return 2
            if parse_lap_gap(row.total_time) is not None:
                return 1  # lapped finisher
            return 0      # lead-lap finisher (absolute or delta time)

        _CATEGORY_LABEL = {0: "lead-lap time", 1: "lap gap (+x Laps)", 2: "DNF", 3: "DNS", 4: "DSQ"}
        rows_by_pos = sorted(race_rows, key=lambda r: r.position)
        max_cat = 0
        for row in rows_by_pos:
            cat = _race_time_category(row)
            if cat < max_cat:
                errors.append(
                    f"Row {row.position}: driver <@{row.driver_user_id}> has a "
                    f"{_CATEGORY_LABEL[cat]} but appears after a "
                    f"{_CATEGORY_LABEL[max_cat]} entry. "
                    "Finishing order must be: lead-lap finishers first, "
                    "then lapped drivers (+x Laps), then DNS/DNF/DSQ."
                )
                break
            max_cat = max(max_cat, cat)

        # Within lapped drivers, lap counts must be non-decreasing with position.
        _LAP_INT_RE = re.compile(r"(\d+)")
        prev_lap_count: int | None = None
        for row in rows_by_pos:
            if parse_lap_gap(row.total_time) is not None:
                m = _LAP_INT_RE.search(row.total_time)
                if m:
                    lap_count = int(m.group(1))
                    if prev_lap_count is not None and lap_count < prev_lap_count:
                        errors.append(
                            f"Row {row.position}: driver <@{row.driver_user_id}> "
                            f"is {lap_count} lap(s) behind but appears after a driver "
                            f"who is {prev_lap_count} lap(s) behind. "
                            "Lap counts must be non-decreasing with position."
                        )
                        break
                    prev_lap_count = lap_count

    # Qualifying ordering: CLASSIFIED → DNF → DNS → DSQ
    # Uses derived outcome so penalty-field DSQ is handled correctly.
    if positions_sound and is_qualifying:
        def _qual_outcome_category(row: "ParsedQualifyingRow") -> int:
            # 0=CLASSIFIED, 1=DNF, 2=DNS, 3=DSQ
            if row.outcome == OutcomeModifier.DSQ:
                return 3
            if row.outcome == OutcomeModifier.DNS:
                return 2
            if row.outcome == OutcomeModifier.DNF:
                return 1
            return 0

        _QUAL_CATEGORY_LABEL = {0: "classified", 1: "DNF", 2: "DNS", 3: "DSQ"}
        qualifying_by_pos = sorted(qualifying_rows, key=lambda r: r.position)
        max_qual_cat = 0
        for qualifying_row in qualifying_by_pos:
            cat = _qual_outcome_category(qualifying_row)
            if cat < max_qual_cat:
                errors.append(
                    f"Row {qualifying_row.position}: driver <@{qualifying_row.driver_user_id}> has outcome "
                    f"{_QUAL_CATEGORY_LABEL[cat]} but appears after a "
                    f"{_QUAL_CATEGORY_LABEL[max_qual_cat]} entry. "
                    "Qualifying order must be: classified first, then DNF, then DNS, then DSQ."
                )
                break
            max_qual_cat = max(max_qual_cat, cat)

    if errors:
        return errors

    # Derive Best Lap for qualifying DNF entries that have a valid gap [RES-PAS-034]
    if is_qualifying:
        p1_row = next((r for r in qualifying_rows if r.position == 1), None)
        if (
            p1_row is not None
            and p1_row.best_lap.upper() not in _OUTCOME_LITERALS
            and parse_time(p1_row.best_lap) is not None
        ):
            try:
                p1_ms = _parse_time_to_ms(p1_row.best_lap)
                for row in qualifying_rows:
                    if row.best_lap.upper() == "DNF" and (
                        parse_gap(row.gap) is not None or parse_time(row.gap) is not None
                    ):
                        gap_ms = _parse_time_to_ms(row.gap)
                        row.best_lap = _format_time_ms(p1_ms + gap_ms)
            except ValueError:
                pass  # parsing failed; leave best_lap unchanged

    return parsed_rows


# ---------------------------------------------------------------------------
# Time parsing helpers (for DNF best-lap derivation)
# ---------------------------------------------------------------------------

def _parse_time_to_ms(s: str) -> int:
    """A time, or a gap to the leader, in milliseconds — read by the shared parsers (#362)."""
    ms = parse_gap(s) if s.strip().startswith("+") else parse_time(s)
    if ms is None:
        raise ValueError(f"Cannot parse time string {s!r}")
    return ms


def _format_time_ms(total_ms: int) -> str:
    """Format milliseconds to 'M:SS.mmm' or 'SS.mmm'."""
    ms = total_ms % 1000
    total_s = total_ms // 1000
    mins = total_s // 60
    secs = total_s % 60
    if mins == 0:
        return f"{secs}.{ms:03d}"
    return f"{mins}:{secs:02d}.{ms:03d}"


class DivisionValidationData(NamedTuple):
    """What a round's lineup says a submission may record, as ``validate_submission_block``
    reads it. Every team is named by its id in the division (#375). A driver is "seated" here
    where the lineup the round started with holds them."""

    division_driver_ids: set[int]
    #: Each non-reserve team's Discord role -> that team's id: the one place a role typed in a
    #: submission is resolved to the team it names.
    team_of_role: dict[int, int]
    reserve_team_role_id: int | None
    #: Seated driver -> the id of the team they sit in.
    driver_team_map: dict[int, int]
    #: Drivers seated in the reserve team. They appear in ``division_driver_ids`` and
    #: ``driver_team_map`` too, but may stand in for any team.
    reserve_driver_ids: set[int]
    #: Team id -> its full name, for the messages that name a team.
    team_names: dict[int, str]
    #: Each non-reserve team's shorthand, casefolded -> that team's id: how a submission names
    #: a team (#381). Only a team with a role is here, as in ``team_of_role``: a team with no
    #: role stays out of a submission (reconfirmed 2026-09-22).
    team_of_shorthand: dict[str, int]
    #: Driver of the lineup whose team has no role -> that team's full name. Such a driver is
    #: in none of the structures above.
    roleless_team_of_driver: Mapping[int, str] = MappingProxyType({})


async def _build_division_validation_data(
    round_id: int, teams: TeamService
) -> DivisionValidationData:
    """Build validation structures for *round_id*, from the lineup it started with.

    The seats held now are never read: a driver sacked, released or moved since the round
    started is still entered as they sat then, and one seated since is not (#947). A team's
    role is read as it stands now. A team whose role is not mapped cannot be typed, and is left
    out; its drivers are then outside ``division_driver_ids`` too, and named in
    ``roleless_team_of_driver``.
    """
    lineup = await teams.get_round_lineup(round_id)
    teams_with_roles = await teams.get_teams_with_roles()

    name_to_role: dict[str, int] = {
        t["name"]: t["role_id"]
        for t in teams_with_roles
        if t["role_id"] is not None
    }

    division_driver_ids: set[int] = set()
    team_of_role: dict[int, int] = {}
    reserve_team_role_id: int | None = None
    driver_team_map: dict[int, int] = {}
    reserve_driver_ids: set[int] = set()
    team_names: dict[int, str] = {}
    team_of_shorthand: dict[str, int] = {}
    roleless_team_of_driver: dict[int, str] = {}

    for team in lineup:
        role_id = name_to_role.get(team["name"])
        if role_id is None:
            for seat in team["seats"]:
                uid_str = seat.get("discord_user_id")
                if uid_str is not None:
                    roleless_team_of_driver[int(uid_str)] = team["full_name"]
            continue
        team_names[team["id"]] = team["full_name"]
        if team["is_reserve"]:
            reserve_team_role_id = role_id
        else:
            team_of_role[role_id] = team["id"]
            team_of_shorthand[team["name"].casefold()] = team["id"]
        for seat in team["seats"]:
            uid_str = seat.get("discord_user_id")
            if uid_str is not None:
                uid = int(uid_str)
                division_driver_ids.add(uid)
                driver_team_map[uid] = team["id"]
                if team["is_reserve"]:
                    reserve_driver_ids.add(uid)

    return DivisionValidationData(
        division_driver_ids, team_of_role, reserve_team_role_id, driver_team_map,
        reserve_driver_ids, team_names, team_of_shorthand,
        roleless_team_of_driver,
    )


async def other_active_team_assignments(
    db_path: str,
    round_id: int,
    exclude_session_type: SessionType,
    *,
    also_exclude: "tuple[SessionType, ...] | list[SessionType]" = (),
) -> dict[int, tuple[int, str]]:
    """driver_user_id -> (team_instance_id, session_type value) recorded by another ACTIVE
    session of *round_id*.

    Feeds the cross-session team check in ``validate_submission_block``: a driver's team
    must agree across every session of one round, and this is what the second session's
    validation reads to catch a disagreement the first session already recorded.

    *also_exclude* leaves out further sessions — those an amendment is replacing, whose recorded
    rows are about to go and must not be held against their own correction (#345).
    """
    excluded = [exclude_session_type.value, *(st.value for st in also_exclude)]
    marks = _placeholders(excluded)
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            f"""
            SELECT sr.session_type, x.driver_user_id, x.team_instance_id
            FROM session_results sr
            JOIN qualifying_session_results x ON x.session_result_id = sr.id
            WHERE sr.round_id = ? AND sr.status = 'ACTIVE' AND sr.session_type NOT IN ({marks})
            UNION ALL
            SELECT sr.session_type, x.driver_user_id, x.team_instance_id
            FROM session_results sr
            JOIN race_session_results x ON x.session_result_id = sr.id
            WHERE sr.round_id = ? AND sr.status = 'ACTIVE' AND sr.session_type NOT IN ({marks})
            """,  # noqa: S608 — only placeholders are interpolated
            (round_id, *excluded, round_id, *excluded),
        )
        rows = await cursor.fetchall()

        # A session recorded before the driver changed account stands under the old one;
        # the check compares drivers, so both are read as the account in use (issue #243).
        from leaguebot.core.services.drivers.driver_service import current_account_map
        from leaguebot.core.services.seasons.season_service import round_facts_on

        current_of = (
            await current_account_map(db) if await round_facts_on(db, round_id) else {}
        )

    result: dict[int, tuple[int, str]] = {}
    for row in rows:
        uid = current_of.get(row["driver_user_id"], row["driver_user_id"])
        result.setdefault(uid, (row["team_instance_id"], row["session_type"]))
    return result


async def current_accounts(db_path: str) -> dict[int, int]:
    """`driver_service.current_account_map` on a connection of its own, for the paste paths."""
    from leaguebot.core.services.drivers.driver_service import current_account_map

    async with get_connection(db_path) as db:
        return await current_account_map(db)


def collected_team_assignments(
    collected: list[CollectedSession],
    exclude_session_type: SessionType,
) -> dict[int, tuple[int, str]]:
    """What `other_active_team_assignments` answers, read from a resubmission in progress.

    driver_user_id -> (team_instance_id, session_type value) from every ACTIVE session collected so
    far other than *exclude_session_type*.
    """
    result: dict[int, tuple[int, str]] = {}
    for session in collected:
        if session.status != "ACTIVE" or session.session_type is exclude_session_type:
            continue
        for row in session.driver_rows:
            result.setdefault(
                row["driver_user_id"], (row["team_instance_id"], session.session_type.value)
            )
    return result
