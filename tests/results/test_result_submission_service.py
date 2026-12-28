"""Unit tests for result_submission_service."""
from __future__ import annotations

import pytest

from leaguebot.results.models.points_config import SessionType
from leaguebot.core.models.round import RoundFormat
from leaguebot.results.models.session_result import OutcomeModifier
from leaguebot.results.services.submission.result_submission_service import get_sessions_for_format
from leaguebot.results.services.submission.paste_reading import (
    ParsedQualifyingRow,
    ParsedRaceRow,
    _format_time_ms,
    _parse_time_to_ms,
    _validate_qualifying_row_wizard,
    _validate_race_row_wizard,
    extract_fl_override,
    validate_submission_block,
)
from leaguebot.results.utils.tyre_compound import TYRE_COMPOUNDS
from tests.support.teams import seed_team_instances


# ---------------------------------------------------------------------------
# get_sessions_for_format
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fmt, expected",
    [
        (RoundFormat.NORMAL, {"FEATURE_QUALIFYING", "FEATURE_RACE"}),
        (RoundFormat.SPRINT, {"SPRINT_QUALIFYING", "SPRINT_RACE", "FEATURE_RACE"}),
        (RoundFormat.ENDURANCE, {"FEATURE_RACE"}),
    ],
    ids=["normal", "sprint", "endurance"],
)
def test_get_sessions_for_format(fmt, expected):
    sessions = get_sessions_for_format(fmt)
    session_names = {s.value for s in sessions}
    for name in expected:
        assert name in session_names


# ---------------------------------------------------------------------------
# validate_qualifying_row
# ---------------------------------------------------------------------------


def test_validate_qualifying_row_success():
    line = "1, <@123>, T456, Soft, 1:23.456, N/A"
    result = _validate_qualifying_row_wizard(line)
    assert isinstance(result, ParsedQualifyingRow)
    assert result.position == 1
    assert result.driver_user_id == 123
    assert result.team_typed == "T456"


def test_validate_qualifying_row_dns():
    line = "1, <@100>, T200, N/A, DNS, N/A"
    result = _validate_qualifying_row_wizard(line)
    assert isinstance(result, ParsedQualifyingRow)


# ---------------------------------------------------------------------------
# The tyre compound (Constitution XIV.13, v7.8.0)
#
# The five compounds are a closed set the module defines, so a submission naming
# something else names nothing the bot can draw. What is stored is always the canonical
# spelling, which is what lets the qualifying graphic find its file on every row without
# the league supplying any tyre artwork at all.
#
# The eight-field form the amend path used is gone (#345): an amendment takes the same six
# fields as a first submission, so there is one parser to hold these rules.
# ---------------------------------------------------------------------------

def _wizard(tyre: str) -> ParsedQualifyingRow | str:
    return _validate_qualifying_row_wizard(f"1, <@123>, T456, {tyre}, 1:23.456, N/A")


@pytest.mark.parametrize("parse", [_wizard], ids=["wizard"])
@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("Soft", "Soft"), ("soft", "Soft"), ("SOFT", "Soft"), ("softs", "Soft"), ("S", "Soft"),
        ("Mediums", "Medium"), ("M", "Medium"),
        ("hard", "Hard"), ("H", "Hard"),
        ("Inter", "Intermediate"), ("Intermediates", "Intermediate"), ("I", "Intermediate"),
        ("ExWets", "Wet"), ("wets", "Wet"), ("W", "Wet"),
    ],
)
def test_an_accepted_spelling_is_stored_canonically(parse, written, expected):
    """A steward writes what they like of the accepted forms; one spelling is stored.

    Storing the canonical name is what makes the graphic's lookup total: `softs` would
    resolve to `softs.svg`, which does not ship and never will.
    """
    result = parse(written)
    assert isinstance(result, ParsedQualifyingRow), result
    assert result.tyre == expected


@pytest.mark.parametrize("parse", [_wizard], ids=["wizard"])
@pytest.mark.parametrize(
    "written", ["Ultrasoft", "Supersoft", "C3", "Slick", "banana", "Rainbow"]
)
def test_a_compound_outside_the_set_is_refused(parse, written):
    """Refused at submission rather than resolved to a placeholder six steps later."""
    result = parse(written)
    assert isinstance(result, str)
    assert "Tyre must be one of" in result
    assert written in result


@pytest.mark.parametrize("parse", [_wizard], ids=["wizard"])
def test_the_refusal_names_every_compound_a_steward_may_write(parse):
    """The error is the only place a steward is told what the set is, so it lists it."""
    result = parse("Ultrasoft")
    assert isinstance(result, str)
    for compound in TYRE_COMPOUNDS:
        assert compound in result


@pytest.mark.parametrize("parse", [_wizard], ids=["wizard"])
@pytest.mark.parametrize("written", ["", "   ", "N/A", "n/a"])
def test_a_row_recording_no_compound_is_accepted_and_stores_none(parse, written):
    """A closed vocabulary constrains what a compound may be, not whether one was given.

    The submission of a session does not oblige a tyre (XIV.13's per-field absent-datum
    rule), and the qualifying catalogue declares the field `fallback_when_absent` on that
    basis — so an empty field is a state to draw, never a line to send back.
    """
    result = parse(written)
    assert isinstance(result, ParsedQualifyingRow), result
    assert result.tyre is None


# ---------------------------------------------------------------------------
# validate_race_row
# ---------------------------------------------------------------------------


def test_validate_race_row_accepts_delta_format():
    line = "2, <@200>, T300, +1:23.456, 1:23.456, N/A"
    result = _validate_race_row_wizard(line)
    assert isinstance(result, ParsedRaceRow)
    assert result.position == 2


def test_validate_race_row_first_place_success():
    line = "1, <@100>, T200, 1:23:45.678, 1:23.456, N/A"
    result = _validate_race_row_wizard(line)
    assert isinstance(result, ParsedRaceRow)
    assert result.position == 1


# ---------------------------------------------------------------------------
# validate_submission_block — position gaps and wrong team
# ---------------------------------------------------------------------------


def _make_qual_block(lines: list[str]) -> list[ParsedQualifyingRow | ParsedRaceRow] | list[str]:
    return validate_submission_block(
        lines,
        session_type=SessionType.FEATURE_QUALIFYING,
        division_driver_ids={100, 200},
        team_of_role={300: 300, 400: 400},
        team_of_shorthand={"t300": 300, "t400": 400},
        reserve_team_role_id=None,
        driver_team_map={100: 300, 200: 400},
    )


def test_validate_submission_block_position_gap():
    lines = [
        "1, <@100>, T300, Soft, 1:23.456, N/A",
        "3, <@200>, T400, Soft, 1:24.000, +0:00.544",  # gap: no position 2
    ]
    result = _make_qual_block(lines)
    assert isinstance(result, list)
    assert all(isinstance(r, str) for r in result)
    combined = " ".join(result)
    assert "gap" in combined.lower() or "position" in combined.lower()


def test_validate_submission_block_duplicate_driver():
    # Driver 100 appears at positions 1 and 2
    lines = [
        "1, <@100>, T300, Soft, 1:23.456, N/A",
        "2, <@100>, T300, Soft, 1:24.000, +0:00.544",
    ]
    result = _make_qual_block(lines)
    assert isinstance(result, list)
    assert all(isinstance(r, str) for r in result)
    combined = " ".join(result)
    assert "more than once" in combined.lower()


def test_validate_submission_block_wrong_team_driver():
    # Driver 100 is assigned to team 300, but submits team 400
    lines = [
        "1, <@100>, T400, Soft, 1:23.456, N/A",
        "2, <@200>, T400, Soft, 1:24.000, +0:00.544",
    ]
    result = _make_qual_block(lines)
    assert isinstance(result, list)
    assert all(isinstance(r, str) for r in result)
    combined = " ".join(result)
    assert "assigned to" in combined.lower() or "team" in combined.lower() or "submitted as" in combined.lower()


@pytest.mark.parametrize(
    "other_active_assignments",
    [None, {}],
    ids=["not given", "no other active session"],
)
def test_validate_submission_block_success(other_active_assignments):
    """A round with no other ACTIVE session yet raises nothing new (the common case), whether
    the other sessions' assignments are left out or given as none."""
    lines = [
        "1, <@100>, T300, Soft, 1:23.456, N/A",
        "2, <@200>, T400, Soft, 1:24.000, +0:00.544",
    ]
    extra = {} if other_active_assignments is None else {
        "other_active_assignments": other_active_assignments
    }
    result = validate_submission_block(
        lines,
        session_type=SessionType.FEATURE_QUALIFYING,
        division_driver_ids={100, 200},
        team_of_role={300: 300, 400: 400},
        team_of_shorthand={"t300": 300, "t400": 400},
        reserve_team_role_id=None,
        driver_team_map={100: 300, 200: 400},
        **extra,
    )
    assert isinstance(result, list)
    assert all(isinstance(r, ParsedQualifyingRow) for r in result)


# ---------------------------------------------------------------------------
# validate_submission_block — cross-session team consistency [RES-PAS-020]
# ---------------------------------------------------------------------------


def test_validate_submission_block_rejects_a_reserve_recorded_for_a_different_team():
    """A reserve who subbed for team 300 in another ACTIVE session may not sub for 400 here.

    The seat-based check exempts a reserve entirely, since reserves legitimately sub for
    different teams across different rounds — this closes the gap within one round.
    """
    lines = [
        "1, <@500>, T400, Soft, 1:23.456, N/A",
        "2, <@200>, T300, Soft, 1:24.000, +0:00.544",
    ]
    result = validate_submission_block(
        lines,
        session_type=SessionType.FEATURE_QUALIFYING,
        division_driver_ids={500, 200},
        team_of_role={300: 300, 400: 400},
        team_of_shorthand={"t300": 300, "t400": 400},
        reserve_team_role_id=None,
        driver_team_map={200: 300},
        reserve_driver_ids={500},
        other_active_assignments={500: (300, "FEATURE_RACE")},
    )
    assert isinstance(result, list)
    assert all(isinstance(r, str) for r in result)
    assert any("500" in e and "400" in e for e in result)


def test_validate_submission_block_accepts_a_reserve_recorded_for_the_same_team():
    lines = [
        "1, <@500>, T300, Soft, 1:23.456, N/A",
        "2, <@200>, T400, Soft, 1:24.000, +0:00.544",
    ]
    result = validate_submission_block(
        lines,
        session_type=SessionType.FEATURE_QUALIFYING,
        division_driver_ids={500, 200},
        team_of_role={300: 300, 400: 400},
        team_of_shorthand={"t300": 300, "t400": 400},
        reserve_team_role_id=None,
        driver_team_map={200: 400},
        reserve_driver_ids={500},
        other_active_assignments={500: (300, "FEATURE_RACE")},
    )
    assert isinstance(result, list)
    assert all(isinstance(r, ParsedQualifyingRow) for r in result)


def test_validate_submission_block_rejects_the_same_conflict_for_a_non_reserve_driver():
    """The check applies uniformly — it is not a special case carved out for reserves."""
    lines = [
        "1, <@100>, T300, Soft, 1:23.456, N/A",
        "2, <@200>, T400, Soft, 1:24.000, +0:00.544",
    ]
    result = validate_submission_block(
        lines,
        session_type=SessionType.FEATURE_QUALIFYING,
        division_driver_ids={100, 200},
        team_of_role={300: 300, 400: 400},
        team_of_shorthand={"t300": 300, "t400": 400},
        reserve_team_role_id=None,
        driver_team_map={100: 300, 200: 400},
        other_active_assignments={100: (400, "FEATURE_RACE")},
    )
    assert isinstance(result, list)
    assert all(isinstance(r, str) for r in result)
    assert any("100" in e for e in result)


# ---------------------------------------------------------------------------
# validate_submission_block — one refusal gives every mistake that can be judged (#975)
# ---------------------------------------------------------------------------


def _mistakes(
    lines: list[str], session_type: SessionType = SessionType.FEATURE_RACE,
) -> list[str]:
    """The mistakes found in *lines*, for a division whose drivers 100, 200 and 300 sit in teams
    T500, T600 and T700, and whose reserves are 800 and 900. Reserve 900 stood in for T700 in the
    round's Sprint Race."""
    result = validate_submission_block(
        lines,
        session_type=session_type,
        division_driver_ids={100, 200, 300, 800, 900},
        team_of_role={500: 500, 600: 600, 700: 700},
        team_of_shorthand={"t500": 500, "t600": 600, "t700": 700},
        reserve_team_role_id=None,
        driver_team_map={100: 500, 200: 600, 300: 700},
        reserve_driver_ids={800, 900},
        other_active_assignments={900: (700, "SPRINT_RACE")},
    )
    return [each for each in result if isinstance(each, str)]


def _are_exactly(mistakes: list[str], *fragments: str) -> bool:
    """Whether *mistakes* are one for each of *fragments*, in any order, and no other."""
    return len(mistakes) == len(fragments) and all(
        sum(fragment in mistake for mistake in mistakes) == 1 for fragment in fragments
    )


@pytest.mark.parametrize("rows, mistake", [
    pytest.param(
        ["2, <@999>, T600, DNF, N/A, N/A", "3, <@300>, T700, +5.000, 1:27.000, N/A"],
        "driver <@999> held no confirmed seat in this division", id="outside the division",
    ),
    pytest.param(
        ["2, <@200>, T600, DNF, N/A, N/A", "3, <@200>, T600, +5.000, 1:27.000, N/A"],
        "driver <@200> appears more than once", id="a repeated driver",
    ),
    pytest.param(
        ["2, <@800>, XYZ, DNF, N/A, N/A", "3, <@300>, T700, +5.000, 1:27.000, N/A"],
        "has the shorthand `XYZ`", id="no such team",
    ),
    pytest.param(
        ["2, <@200>, T700, DNF, N/A, N/A", "3, <@300>, T700, +5.000, 1:27.000, N/A"],
        "driver <@200> submitted as T700", id="not the team held",
    ),
    pytest.param(
        ["2, <@900>, T600, DNF, N/A, N/A", "3, <@300>, T700, +5.000, 1:27.000, N/A"],
        "driver <@900> was recorded under", id="another team in another session",
    ),
    pytest.param(
        ["2, <@300>, T700, DNF, N/A, N/A", "3, <@800>, T700, +5.000, 1:27.000, N/A",
         "4, <@900>, T700, +6.000, 1:27.000, N/A"],
        "has 3 drivers submitted", id="three in a team",
    ),
])
def test_a_badly_written_row_hides_no_mistake_of_the_others(rows, mistake):
    """Row 1 of a race is short of its last field, and another row is mistaken too: its driver is
    from outside the division, listed twice, under no team of the division, under a team not
    theirs, under another team than in the round's Sprint Race, or the third in a team. Both
    mistakes are given and no other: that position 1 cannot be read is not reported as a missing
    position, nor the retirement standing ahead of a finisher as a wrong order."""
    short = "1, <@100>, T500, 1:23:45.678, 1:25.000"

    assert _are_exactly(_mistakes([short, *rows]), "Row 1: Expected 6", mistake)


@pytest.mark.parametrize("rows, mistakes", [
    pytest.param(
        ["1, <@100>, T500, 1:23:45.678, 1:25.000, N/A", "2, <@100>, T500, +3.000, 1:26.000, N/A",
         "3, <@999>, T600, +5.000, 1:27.000, N/A"],
        ["driver <@100> appears more than once", "driver <@999> held no confirmed seat"],
        id="another from outside the division",
    ),
    pytest.param(
        ["1, <@100>, T500, 1:23:45.678, 1:25.000, N/A", "2, <@100>, T500, +3.000, 1:26.000, N/A",
         "3, <@800>, T500, +5.000, 1:27.000, N/A"],
        ["driver <@100> appears more than once"],
        id="beside one team-mate",
    ),
])
def test_a_repeated_driver_hides_nothing_and_counts_once_in_their_team(rows, mistakes):
    """A race lists driver 100 twice. With a driver from outside the division in it too, both
    mistakes are given. With a reserve beside 100 in the team, only the repeat is: two drivers over
    three rows are not three in a team."""
    assert _are_exactly(_mistakes(rows), *mistakes)


#: A session's three rows, their positions left to fill in: a driver of the division, one (999)
#: from outside it, and one whose result puts the rows out of order; with what is said of the order.
_OUT_OF_ORDER = [
    pytest.param(
        SessionType.FEATURE_RACE,
        ["{}, <@100>, T500, 1:23:45.678, 1:25.000, N/A", "{}, <@999>, T600, DNF, N/A, N/A",
         "{}, <@300>, T700, +5.000, 1:27.000, N/A"],
        "Finishing order must be", id="race",
    ),
    pytest.param(
        SessionType.FEATURE_QUALIFYING,
        ["{}, <@100>, T500, Soft, 1:20.000, N/A", "{}, <@999>, T600, Soft, DNF, N/A",
         "{}, <@300>, T700, Soft, 1:21.000, +1.000"],
        "Qualifying order must be", id="qualifying",
    ),
]


@pytest.mark.parametrize(
    "positions", [(1, 3, 4), (1, 4, 3)], ids=["lines-in-order", "lines-out-of-order"]
)
@pytest.mark.parametrize("session_type, rows, _order", _OUT_OF_ORDER)
def test_a_missing_position_holds_back_only_the_order(session_type, rows, _order, positions):
    """A race, or a qualifying, has positions 1, 3 and 4, its lines in that order or with the last
    two exchanged. The second line is from outside the division, and retired ahead of a driver who
    finished in the first case. The missing position and the driver from outside are both given.
    Neither the wrong order of outcomes nor that of the lines is."""
    lines = [row.format(position) for row, position in zip(rows, positions)]

    assert _are_exactly(
        _mistakes(lines, session_type), "expected position 2, got 3", "driver <@999> held no",
    )


@pytest.mark.parametrize("session_type, rows, order", _OUT_OF_ORDER)
def test_a_wrong_order_is_given_beside_a_seat_mistake(session_type, rows, order):
    """A race, or a qualifying, has sound positions 1 to 3: 2 is from outside the division, and
    retired ahead of a driver who finished. The driver from outside and the wrong order are both
    given."""
    lines = [row.format(position) for row, position in zip(rows, (1, 2, 3))]

    assert _are_exactly(_mistakes(lines, session_type), "driver <@999> held no", order)


#: A session's three lines, sound whatever order they are pasted in, by position.
_SOUND_RACE = {
    1: "1, <@100>, T500, 1:30:00.000, 1:25.000, N/A",
    2: "2, <@200>, T600, 1:30:05.000, 1:26.000, N/A",
    3: "3, <@300>, T700, +7.000, 1:27.000, N/A",
}
_SOUND_QUALIFYING = {
    1: "1, <@100>, T500, Soft, 1:20.000, N/A",
    2: "2, <@200>, T600, Soft, 1:20.500, +0.500",
    3: "3, <@300>, T700, Soft, 1:21.000, +1.000",
}


@pytest.mark.parametrize("session_type, rows, pasted, refusal", [
    pytest.param(
        SessionType.FEATURE_RACE, _SOUND_RACE, (2, 1, 3), "Line 1: position 2 is out of place",
        id="race-second-place-first",
    ),
    pytest.param(
        SessionType.FEATURE_RACE, _SOUND_RACE, (1, 3, 2), "Line 2: position 3 is out of place",
        id="race-last-two-exchanged",
    ),
    pytest.param(
        SessionType.FEATURE_QUALIFYING, _SOUND_QUALIFYING, (2, 1, 3),
        "Line 1: position 2 is out of place", id="qualifying-second-place-first",
    ),
])
def test_lines_out_of_order_are_refused_naming_the_first(session_type, rows, pasted, refusal):
    """Three sound lines are pasted out of the order of their positions. The one mistake given is
    the first line out of place, by its place in the paste and its position [RES-PAS-003]. A race
    pasted second place first is not told that second place needs an absolute time, though it
    stands on the first line (#1027)."""
    assert _are_exactly(_mistakes([rows[p] for p in pasted], session_type), refusal)


def test_the_winner_s_time_is_asked_of_position_1_wherever_it_is_pasted():
    """Second place is pasted first, with an absolute time, and the winner next, as a gap. The
    absolute time is asked of the winner's line, and the paste is refused for it [RES-PAS-043]:
    it was once saved, the winner slower than second (#1027)."""
    lines = [_SOUND_RACE[2], "1, <@100>, T500, +5.000, 1:25.000, N/A"]

    assert _are_exactly(_mistakes(lines), "Row 2: 1st-place Total Time must be an absolute time")


def _second_place_on(total_time: str) -> list[str]:
    """`_SOUND_RACE`, won in 1:30:00.000, with *total_time* given to second place."""
    return [_SOUND_RACE[1], f"2, <@200>, T600, {total_time}, 1:26.000, N/A", _SOUND_RACE[3]]


@pytest.mark.parametrize("total_time", ["5.321", "1:29:59.999"], ids=["gap-without-plus", "by-1ms"])
def test_a_total_time_faster_than_the_winner_s_is_refused(total_time):
    """Second place has a gap typed without its "+", which reads as a total time of five seconds,
    or a full time one millisecond under the winner's. It is the one mistake given, quoting both
    times, and says how a gap is written [RES-PAS-024, RES-PAS-044] (#1027)."""
    found = _mistakes(_second_place_on(total_time))

    assert _are_exactly(found, "Row 2: driver <@200> has a Total Time of")
    assert f"`{total_time}`, faster than the winner's `1:30:00.000`" in found[0]
    assert "as in `+5.321`" in found[0]


@pytest.mark.parametrize("total_time", ["1:30:00.000", "1:30:00.001"], ids=["equal", "slower"])
def test_a_total_time_no_faster_than_the_winner_s_is_accepted(total_time):
    """Second place has the winner's own time, or one a millisecond slower: neither is faster."""
    assert _mistakes(_second_place_on(total_time)) == []


def test_a_time_faster_than_the_winner_s_is_given_beside_an_unreadable_line():
    """Third place's line is short of a field and second place's gap has no "+". Both mistakes are
    given, the winner's line being read [RES-PAS-059]."""
    lines = [*_second_place_on("5.321")[:2], "3, <@300>, T700, +7.000, 1:27.000"]

    assert _are_exactly(_mistakes(lines), "Row 3: Expected 6", "faster than the winner's")


# ---------------------------------------------------------------------------
# A gap under ten seconds, one digit before the dot, is a time
# ---------------------------------------------------------------------------


def test_validate_qualifying_row_accepts_sub10s_gap():
    """+0.039 must be accepted: the seconds before the dot may be a single digit."""
    line = "2, <@200>, T400, Soft, 1:23.456, +0.039"
    result = _validate_qualifying_row_wizard(line)
    assert isinstance(result, ParsedQualifyingRow)


def test_validate_race_row_accepts_sub10s_gap():
    """+0.202 delta must be accepted for race Total Time."""
    line = "2, <@200>, T300, +0.202, 1:14.532, 0.000"
    result = _validate_race_row_wizard(line)
    assert isinstance(result, ParsedRaceRow)


# ---------------------------------------------------------------------------
# The Fastest Lap of a race row is checked [RES-PAS-046]
# ---------------------------------------------------------------------------


def test_validate_race_row_normal_fl_validated():
    """Beside a normal Total Time, a Fastest Lap that is no time is refused, naming the field."""
    line = "2, <@200>, T300, +5.321, BADLAP, 0.000"
    result = _validate_race_row_wizard(line)
    assert isinstance(result, str)
    assert "Fastest Lap" in result


# ---------------------------------------------------------------------------
# DNF best-lap derivation in validate_submission_block [RES-PAS-034]
# ---------------------------------------------------------------------------


def _make_qual_block_3(lines):
    return validate_submission_block(
        lines,
        session_type=SessionType.FEATURE_QUALIFYING,
        division_driver_ids={100, 200, 300},
        team_of_role={400: 400, 500: 500, 600: 600},
        team_of_shorthand={"t400": 400, "t500": 500, "t600": 600},
        reserve_team_role_id=None,
        driver_team_map={100: 400, 200: 500, 300: 600},
    )


def test_dnf_best_lap_derived_from_gap():
    """DNF + valid gap → best_lap computed as P1_best_lap + gap."""
    lines = [
        "1, <@100>, T400, Soft, 1:11.606, N/A",   # P1 best lap = 71606ms
        "2, <@200>, T500, Soft, 1:11.645, +0.039", # normal
        "3, <@300>, T600, Soft, DNF, +0.202",       # DNF + gap → derived
    ]
    result = _make_qual_block_3(lines)
    assert not isinstance(result[0], str), f"Expected parsed rows, got errors: {result}"
    p3 = next(r for r in result if r.position == 3)
    # P1 best lap 1:11.606 + 0.202 = 1:11.808
    assert p3.best_lap == "1:11.808"


def test_dnf_best_lap_not_derived_without_valid_gap():
    """DNF with N/A gap → best_lap stays as DNF."""
    lines = [
        "1, <@100>, T400, Soft, 1:11.606, N/A",
        "2, <@200>, T500, Soft, DNF, N/A",         # DNF, gap = N/A → no derivation
    ]
    result = validate_submission_block(
        lines,
        session_type=SessionType.FEATURE_QUALIFYING,
        division_driver_ids={100, 200},
        team_of_role={400: 400, 500: 500},
        team_of_shorthand={"t400": 400, "t500": 500},
        reserve_team_role_id=None,
        driver_team_map={100: 400, 200: 500},
    )
    assert not isinstance(result[0], str)
    p2 = next(r for r in result if r.position == 2)
    assert p2.best_lap == "DNF"


def test_validate_qualifying_row_ingame_dsq():
    """In-game DSQ (from best_lap) → outcome DSQ."""
    line = "2, <@200>, T400, Soft, DSQ, N/A"
    result = _validate_qualifying_row_wizard(line)
    assert isinstance(result, ParsedQualifyingRow)
    assert result.outcome == OutcomeModifier.DSQ


def test_qualify_ordering_dsq_must_be_last():
    """DSQ driver placed before a CLASSIFIED driver is rejected."""
    lines = [
        "1, <@100>, T300, Soft, DSQ, N/A",  # DSQ at P1
        "2, <@200>, T400, Soft, 1:22.000, +2.000",  # CLASSIFIED at P2
    ]
    result = validate_submission_block(
        lines,
        session_type=SessionType.FEATURE_QUALIFYING,
        division_driver_ids={100, 200},
        team_of_role={300: 300, 400: 400},
        team_of_shorthand={"t300": 300, "t400": 400},
        reserve_team_role_id=None,
        driver_team_map={100: 300, 200: 400},
    )
    assert isinstance(result, list)
    assert all(isinstance(r, str) for r in result)
    combined = " ".join(result)
    assert "dsq" in combined.lower() or "order" in combined.lower()


def test_qualify_ordering_dsq_after_classified_valid():
    """CLASSIFIED then DSQ is valid ordering."""
    lines = [
        "1, <@100>, T300, Soft, 1:20.000, N/A",
        "2, <@200>, T400, Soft, DSQ, N/A",
    ]
    result = validate_submission_block(
        lines,
        session_type=SessionType.FEATURE_QUALIFYING,
        division_driver_ids={100, 200},
        team_of_role={300: 300, 400: 400},
        team_of_shorthand={"t300": 300, "t400": 400},
        reserve_team_role_id=None,
        driver_team_map={100: 300, 200: 400},
    )
    assert isinstance(result, list)
    assert all(isinstance(r, ParsedQualifyingRow) for r in result)


def test_qualify_ordering_dnf_before_dns_valid():
    """DNF must appear before DNS."""
    lines = [
        "1, <@100>, T300, Soft, 1:20.000, N/A",
        "2, <@200>, T400, Soft, DNF, N/A",
        "3, <@300>, T500, Soft, DNS, N/A",
    ]
    result = validate_submission_block(
        lines,
        session_type=SessionType.FEATURE_QUALIFYING,
        division_driver_ids={100, 200, 300},
        team_of_role={300: 300, 400: 400, 500: 500},
        team_of_shorthand={"t300": 300, "t400": 400, "t500": 500},
        reserve_team_role_id=None,
        driver_team_map={100: 300, 200: 400, 300: 500},
    )
    assert isinstance(result, list)
    assert all(isinstance(r, ParsedQualifyingRow) for r in result)


def test_qualify_ordering_dns_before_dnf_rejected():
    """DNS placed before DNF is rejected (order must be DNF then DNS)."""
    lines = [
        "1, <@100>, T300, Soft, 1:20.000, N/A",
        "2, <@200>, T400, Soft, DNS, N/A",
        "3, <@300>, T500, Soft, DNF, N/A",
    ]
    result = validate_submission_block(
        lines,
        session_type=SessionType.FEATURE_QUALIFYING,
        division_driver_ids={100, 200, 300},
        team_of_role={300: 300, 400: 400, 500: 500},
        team_of_shorthand={"t300": 300, "t400": 400, "t500": 500},
        reserve_team_role_id=None,
        driver_team_map={100: 300, 200: 400, 300: 500},
    )
    assert isinstance(result, list)
    assert all(isinstance(r, str) for r in result)
    combined = " ".join(result)
    assert "dnf" in combined.lower() or "order" in combined.lower() or "dns" in combined.lower()


# ---------------------------------------------------------------------------
# _parse_time_to_ms / _format_time_ms helpers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("time_str,expected_ms", [
    ("0.039", 39),
    ("9.456", 9456),
    ("1:11.606", 71606),
    ("1:23.456", 83456),
    ("1:23:45.678", 5025678),
    ("+0.039", 39),
    ("+1:11.606", 71606),
])
def test_parse_time_to_ms(time_str, expected_ms):
    assert _parse_time_to_ms(time_str) == expected_ms


@pytest.mark.parametrize("ms,expected_str", [
    (39, "0.039"),
    (9456, "9.456"),
    (71606, "1:11.606"),
    (83456, "1:23.456"),
])
def test_format_time_ms(ms, expected_str):
    assert _format_time_ms(ms) == expected_str


# ---------------------------------------------------------------------------
# Penalty-state entry after final session (the flag set is pinned in
# test_penalty_flow.py::test_penalty_review_flag_lifecycle)
# ---------------------------------------------------------------------------


async def test_channel_not_in_penalty_review_when_flag_zero(tmp_path):
    """is_channel_in_penalty_review returns False when in_penalty_review=0."""
    from leaguebot.framework.db.database import get_connection, run_migrations
    from leaguebot.results.services.review.review_prompts import is_channel_in_penalty_review

    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)

    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, interaction_channel_id, log_channel_id) VALUES (1,10,20,30)"
        )
        cursor = await db.execute(
            "INSERT INTO seasons (start_date, status, season_number) VALUES ('2026-01-01','ACTIVE',1)"
        )
        season_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO divisions (season_id, name, mention_role_id, forecast_channel_id) VALUES (?,?,777,888)",
            (season_id, "Main"),
        )
        division_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO rounds (division_id, round_number, format, scheduled_at) VALUES (?,1,'NORMAL','2026-01-01T18:00:00+00:00')",
            (division_id,),
        )
        round_id = cursor.lastrowid
        channel_id = 555
        await db.execute(
            "INSERT INTO round_submission_channels (round_id, channel_id, created_at, closed, in_penalty_review) VALUES (?,?,'2026-01-01T18:00:00',0,0)",
            (round_id, channel_id),
        )
        await db.commit()

    assert await is_channel_in_penalty_review(db_path, channel_id) is False


# ---------------------------------------------------------------------------
# extract_fl_override
# ---------------------------------------------------------------------------


_ROW = "1, <@100>, T400, 1:23:45.678, 1:25.000, N/A"


@pytest.mark.parametrize(
    "lines, expected, rows",
    [
        (["FL: <@12345>", _ROW], 12345, [_ROW]),
        (["FL: <@!99999>", _ROW], 99999, [_ROW]),
        (["fl: <@777>", _ROW], 777, [_ROW]),
        ([_ROW, "FL: <@12345>"], 12345, [_ROW]),
        ([_ROW, "FL: <@12345>", "", "   "], 12345, [_ROW]),
        (["FL: <@12345>"], 12345, []),
    ],
    ids=["mention", "legacy mention", "lower case", "last line", "last line then blank",
         "only line"],
)
def test_extract_fl_override_present(lines, expected, rows):
    """A valid FL: line is stripped and the driver ID is returned, with no refusal. It may be the
    first line or the last line that is not blank; FL: <@!id> (legacy mention format) is also
    accepted, the 'FL:' prefix is matched case-insensitively, and a paste of the FL: line alone
    counts it once."""
    fl_id, remaining, refusal = extract_fl_override(lines)
    assert fl_id == expected
    assert [line for line in remaining if line.strip()] == rows
    assert refusal is None


def test_extract_fl_override_refuses_a_line_at_both_ends():
    """A paste with an FL: line first and another last names no holder: both lines are stripped
    and the paste is refused, the reason saying only one may be given."""
    fl_id, remaining, refusal = extract_fl_override(["FL: <@1>", _ROW, "FL: <@2>"])
    assert fl_id is None
    assert remaining == [_ROW]
    assert refusal == (
        "Only one `FL:` line may be given — the first line or the last, not both."
    )


@pytest.mark.parametrize(
    "lines",
    [
        [_ROW],
        [_ROW, "2, <@200>, T500, +0:05.000, 1:26.000, N/A"],
    ],
    ids=["one row", "two rows"],
)
def test_extract_fl_override_absent(lines):
    """When no FL: line is present, None is returned with no refusal and lines is unchanged: a
    first or last line that looks like a driver row is not consumed."""
    fl_id, remaining, refusal = extract_fl_override(lines)
    assert fl_id is None
    assert remaining is lines  # same object — unchanged
    assert refusal is None


def test_extract_fl_override_empty_list():
    """Empty input returns (None, [], None)."""
    assert extract_fl_override([]) == (None, [], None)


# ---------------------------------------------------------------------------
# shared_fastest_lap_fault
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "lines, drivers",
    [
        pytest.param(
            [
                "1, <@100>, T500, 1:23:45.678, 1:20.000, N/A",
                "2, <@200>, T600, +5.321, 1:20.000, N/A",
                "3, <@300>, T700, +10.000, 1:21.000, N/A",
            ],
            "<@100> and <@200>",
            id="two drivers",
        ),
        pytest.param(
            [
                "1, <@100>, T500, 1:23:45.678, 1:20.000, N/A",
                "2, <@200>, T600, +5.321, 1:20.000, N/A",
                "3, <@300>, T700, +10.000, 1:20.000, N/A",
            ],
            "<@100>, <@200> and <@300>",
            id="three drivers",
        ),
        pytest.param(
            [
                "1, <@100>, T500, 1:23:45.678, 1:21.000, N/A",
                "2, <@200>, T600, +5.321, 1:20.000, N/A",
                "3, <@300>, T700, DSQ, 1:20.000, N/A",
            ],
            "<@200> and <@300>",
            id="one of them disqualified",
        ),
        pytest.param(
            [
                "1, <@100>, T500, 1:23:45.678, 1:20.000, N/A",
                "2, <@200>, T600, +5.321, 1:21.000, N/A",
                "3, <@300>, T700, +10.000, 1:21.000, N/A",
            ],
            None,
            id="shared below the fastest lap",
        ),
        pytest.param(
            [
                "1, <@100>, T500, 1:23:45.678, 1:20.000, N/A",
                "2, <@100>, T500, +5.321, 1:20.000, N/A",
            ],
            None,
            id="one driver listed twice",
        ),
        pytest.param(
            [
                "1, <@100>, T500, 1:23:45.678, 1:20.000, N/A",
                "2, <@109>, T500, +5.321, 1:20.000, N/A",
            ],
            None,
            id="one driver listed by two accounts",
        ),
        pytest.param(
            [
                "1, <@100>, T500, 1:23:45.678, N/A, N/A",
                "2, <@200>, T600, +5.321, N/A, N/A",
            ],
            None,
            id="no laps",
        ),
        pytest.param(
            [
                "1, <@100>, T500, 1:23:45.678, 1:20.000, N/A",
                "2, <@200>, T600, +5.321, 1:20.000, N/A",
                "3, <@300>, T700, +10.000, 1:19.000",
            ],
            None,
            id="a line unreadable",
        ),
    ],
)
@pytest.mark.xfail(
    strict=True, reason="#1027: a shared fastest lap with no `FL:` line is not refused",
)
def test_a_shared_fastest_lap_names_every_driver_who_shares_it(lines, drivers):
    """A race paste with no `FL:` line; 109 is an old account of driver 100. Where two or three
    drivers share the fastest lap, a disqualified one included, the mistake names each of them and
    the lap, and asks for an `FL:` line [RES-PAS-052, RES-PAS-054]. There is none where the lap
    shared is not the fastest, where one driver is listed twice, by one account or by two, where
    nobody set a lap, and while a line cannot be read, since it may hold a faster lap."""
    from leaguebot.results.services.submission.paste_reading import shared_fastest_lap_fault

    said = shared_fastest_lap_fault(lines, {109: 100})

    assert said == (None if drivers is None else (
        f"{drivers} share the fastest lap, 1:20.000. "
        'Add a line "FL: @Driver", the first or the last, saying whose it is.'
    ))


# ---------------------------------------------------------------------------
# Race result ordering — lap-gap / outcome hierarchy
# ---------------------------------------------------------------------------

def _make_race_block(lines):
    return validate_submission_block(
        lines,
        session_type=SessionType.FEATURE_RACE,
        division_driver_ids={100, 200, 300, 400},
        team_of_role={500: 500, 600: 600, 700: 700, 800: 800},
        team_of_shorthand={"t500": 500, "t600": 600, "t700": 700, "t800": 800},
        reserve_team_role_id=None,
        driver_team_map={100: 500, 200: 600, 300: 700, 400: 800},
    )


def test_race_ordering_lap_gap_before_lead_lap_rejected():
    """A driver with '+1 Lap' must not appear before a driver with a lead-lap time."""
    lines = [
        "1, <@100>, T500, 1:23:45.678, 1:25.000, N/A",
        "2, <@200>, T600, +1 Lap, 1:26.000, N/A",
        "3, <@300>, T700, +5.321, 1:27.000, N/A",   # lead-lap delta after a lap-gap
    ]
    result = _make_race_block(lines)
    assert isinstance(result, list)
    assert all(isinstance(r, str) for r in result)
    combined = " ".join(result)
    assert "lap" in combined.lower() or "order" in combined.lower() or "lead" in combined.lower()


def test_race_ordering_outcome_before_lead_lap_rejected():
    """A DNS/DNF/DSQ must not appear before a driver with a lead-lap time."""
    lines = [
        "1, <@100>, T500, 1:23:45.678, 1:25.000, N/A",
        "2, <@200>, T600, DNS, N/A, N/A",
        "3, <@300>, T700, +5.321, 1:27.000, N/A",   # lead-lap after DNS
    ]
    result = _make_race_block(lines)
    assert isinstance(result, list)
    assert all(isinstance(r, str) for r in result)


def test_race_ordering_outcome_before_lap_gap_rejected():
    """A DNS/DNF/DSQ must not appear before a lapped driver."""
    lines = [
        "1, <@100>, T500, 1:23:45.678, 1:25.000, N/A",
        "2, <@200>, T600, DNF, N/A, N/A",
        "3, <@300>, T700, +1 Lap, 1:27.000, N/A",   # lap-gap after DNF
    ]
    result = _make_race_block(lines)
    assert isinstance(result, list)
    assert all(isinstance(r, str) for r in result)


def test_race_ordering_valid_full_field_accepted():
    """Correct ordering: lead-lap → lap-gap → DNS/DSQ is accepted."""
    lines = [
        "1, <@100>, T500, 1:23:45.678, 1:25.000, N/A",
        "2, <@200>, T600, +5.321, 1:26.000, N/A",
        "3, <@300>, T700, +1 Lap, 1:27.000, N/A",
        "4, <@400>, T800, DNS, N/A, N/A",
    ]
    result = _make_race_block(lines)
    assert isinstance(result, list)
    assert all(isinstance(r, ParsedRaceRow) for r in result)


def test_race_ordering_all_lead_lap_accepted():
    """All drivers finishing on the lead lap (no gaps) is always valid."""
    lines = [
        "1, <@100>, T500, 1:23:45.678, 1:25.000, N/A",
        "2, <@200>, T600, +5.321, 1:26.000, N/A",
        "3, <@300>, T700, +10.000, 1:27.000, N/A",
        "4, <@400>, T800, +15.444, 1:28.000, N/A",
    ]
    result = _make_race_block(lines)
    assert isinstance(result, list)
    assert all(isinstance(r, ParsedRaceRow) for r in result)


def test_race_ordering_decreasing_lap_count_rejected():
    """A driver 2 laps down cannot appear ahead of a driver 1 lap down."""
    lines = [
        "1, <@100>, T500, 1:23:45.678, 1:25.000, N/A",
        "2, <@200>, T600, +5.321, 1:26.000, N/A",
        "3, <@300>, T700, +2 Laps, 1:27.000, N/A",
        "4, <@400>, T800, +1 Lap, 1:28.000, N/A",  # 1 < 2 — invalid
    ]
    result = _make_race_block(lines)
    assert isinstance(result, list)
    assert all(isinstance(r, str) for r in result)
    combined = " ".join(result)
    assert "lap" in combined.lower()


def test_race_ordering_increasing_lap_count_accepted():
    """Correctly ordered lapped drivers (1 then 2 laps down) must be accepted."""
    lines = [
        "1, <@100>, T500, 1:23:45.678, 1:25.000, N/A",
        "2, <@200>, T600, +5.321, 1:26.000, N/A",
        "3, <@300>, T700, +1 Lap, 1:27.000, N/A",
        "4, <@400>, T800, +2 Laps, 1:28.000, N/A",
    ]
    result = _make_race_block(lines)
    assert isinstance(result, list)
    assert all(isinstance(r, ParsedRaceRow) for r in result)


def test_race_ordering_equal_lap_count_accepted():
    """Two drivers on the same lap count (both +1 Lap) is valid."""
    lines = [
        "1, <@100>, T500, 1:23:45.678, 1:25.000, N/A",
        "2, <@200>, T600, +1 Lap, 1:26.000, N/A",
        "3, <@300>, T700, +1 Lap, 1:27.000, N/A",
        "4, <@400>, T800, DNS, N/A, N/A",
    ]
    result = _make_race_block(lines)
    assert isinstance(result, list)
    assert all(isinstance(r, ParsedRaceRow) for r in result)


# ---------------------------------------------------------------------------
# Race — where a disqualified driver may stand
# ---------------------------------------------------------------------------

def test_race_ordering_dsq_must_be_last():
    """A disqualified driver must not appear before a classified one."""
    lines = [
        "1, <@100>, T500, 1:23:45.678, 1:25.000, N/A",
        "2, <@200>, T600, DSQ, N/A, N/A",          # DSQ at P2
        "3, <@300>, T700, +10.000, 1:27.000, N/A",  # CLASSIFIED at P3
        "4, <@400>, T800, DNS, N/A, N/A",
    ]
    result = _make_race_block(lines)
    assert isinstance(result, list)
    assert all(isinstance(r, str) for r in result)
    combined = " ".join(result)
    assert "dsq" in combined.lower() or "order" in combined.lower()


def test_race_ordering_dsq_last_accepted():
    """A disqualified driver placed last is valid."""
    lines = [
        "1, <@100>, T500, 1:23:45.678, 1:25.000, N/A",
        "2, <@200>, T600, +5.321, 1:26.000, N/A",
        "3, <@300>, T700, +10.000, 1:27.000, N/A",
        "4, <@400>, T800, DSQ, N/A, N/A",  # disqualified, last
    ]
    result = _make_race_block(lines)
    assert isinstance(result, list)
    assert all(isinstance(r, ParsedRaceRow) for r in result)


@pytest.mark.parametrize(
    "line, expected",
    [
        ("4, <@400>, T800, DSQ, N/A, N/A", OutcomeModifier.DSQ),
        ("3, <@300>, T400, DNF, N/A, N/A", OutcomeModifier.DNF),
        ("4, <@400>, T500, DNS, N/A, N/A", OutcomeModifier.DNS),
        ("2, <@200>, T300, DSQ, N/A, 0.000", OutcomeModifier.DSQ),
        ("3, <@300>, T400, DNF, N/A, 0.000", OutcomeModifier.DNF),
        ("4, <@400>, T500, DNS, N/A, 0.000", OutcomeModifier.DNS),
    ],
    ids=["dsq", "dnf", "dns", "dsq-no-penalty", "dnf-no-penalty", "dns-no-penalty"],
)
def test_a_retirement_in_the_race_time_is_read_as_its_outcome(line, expected):
    """A following race row whose Total Time is DNF, DNS or DSQ (in-game), its Fastest Lap
    N/A and its penalties N/A or 0.000, is read with that outcome."""
    result = _validate_race_row_wizard(line)
    assert isinstance(result, ParsedRaceRow)
    assert result.outcome == expected


def test_race_ordering_dns_before_dnf_rejected():
    """DNS placed before DNF is rejected (order must be DNF then DNS then DSQ) [RES-PAS-049]."""
    lines = [
        "1, <@100>, T500, 1:23:45.678, 1:25.000, N/A",
        "2, <@200>, T600, +5.321, 1:26.000, N/A",
        "3, <@300>, T700, DNS, N/A, N/A",
        "4, <@400>, T800, DNF, N/A, N/A",  # DNF after DNS — invalid
    ]
    result = _make_race_block(lines)
    assert isinstance(result, list)
    assert all(isinstance(r, str) for r in result)
    combined = " ".join(result)
    assert "dnf" in combined.lower() or "order" in combined.lower() or "dns" in combined.lower()


def test_race_ordering_dnf_dns_dsq_accepted():
    """DNF then DNS then DSQ is valid ordering."""
    lines = [
        "1, <@100>, T500, 1:23:45.678, 1:25.000, N/A",
        "2, <@200>, T600, DNF, N/A, N/A",
        "3, <@300>, T700, DNS, N/A, N/A",
        "4, <@400>, T800, DSQ, N/A, N/A",  # disqualified, last
    ]
    result = _make_race_block(lines)
    assert isinstance(result, list)
    assert all(isinstance(r, ParsedRaceRow) for r in result)


# ---------------------------------------------------------------------------
# other_active_team_assignments
# ---------------------------------------------------------------------------


async def _seed_round(db) -> int:
    await db.execute(
        "INSERT INTO server_configs (server_id, manager_role_id, interaction_channel_id, log_channel_id) VALUES (1,10,20,30)"
    )
    cursor = await db.execute(
        "INSERT INTO seasons (start_date, status, season_number) VALUES ('2026-01-01','ACTIVE',1)"
    )
    season_id = cursor.lastrowid
    cursor = await db.execute(
        "INSERT INTO divisions (season_id, name, mention_role_id, forecast_channel_id) VALUES (?,?,777,888)",
        (season_id, "Main"),
    )
    division_id = cursor.lastrowid
    await seed_team_instances(db, division_id, 300, 301, 999)
    cursor = await db.execute(
        "INSERT INTO rounds (division_id, round_number, format, scheduled_at) VALUES (?,1,'NORMAL','2026-01-01T18:00:00+00:00')",
        (division_id,),
    )
    return cursor.lastrowid


async def test_other_active_team_assignments_reads_other_active_sessions_only(tmp_path):
    """Excludes the queried session type and any non-ACTIVE session [RES-PAS-020]."""
    from leaguebot.framework.db.database import get_connection, run_migrations
    from leaguebot.results.services.submission.paste_reading import other_active_team_assignments

    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)

    async with get_connection(db_path) as db:
        round_id = await _seed_round(db)
        division_id = (
            await (await db.execute("SELECT division_id FROM rounds WHERE id = ?", (round_id,))).fetchone()
        )["division_id"]

        # An ACTIVE qualifying session: driver 500 raced for team 300.
        cursor = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) "
            "VALUES (?, ?, 'FEATURE_QUALIFYING', 'ACTIVE')",
            (round_id, division_id),
        )
        qual_id = cursor.lastrowid
        await db.execute(
            "INSERT INTO qualifying_session_results (session_result_id, driver_user_id, "
            "team_instance_id, finishing_position, outcome, tyre, best_lap, points_awarded) "
            "VALUES (?, 500, 300, 1, 'CLASSIFIED', 'Soft', '1:23.456', 25)",
            (qual_id,),
        )

        # A CANCELLED race session recording a different team — must not be read.
        cursor = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) "
            "VALUES (?, ?, 'FEATURE_RACE', 'CANCELLED')",
            (round_id, division_id),
        )
        cancelled_id = cursor.lastrowid
        await db.execute(
            "INSERT INTO race_session_results (session_result_id, driver_user_id, "
            "team_instance_id, finishing_position, outcome, base_time_ms, laps_behind, "
            "ingame_time_penalties_ms, postrace_time_penalties_ms, appeal_time_penalties_ms, "
            "fastest_lap, fastest_lap_bonus, points_awarded) "
            "VALUES (?, 500, 999, 1, 'CLASSIFIED', 3700000, NULL, 0, 0, 0, NULL, 0, 0)",
            (cancelled_id,),
        )
        await db.commit()

    result = await other_active_team_assignments(db_path, round_id, SessionType.FEATURE_RACE)
    assert result == {500: (300, "FEATURE_QUALIFYING")}


async def test_other_active_team_assignments_leaves_out_the_sessions_an_amendment_replaces(tmp_path):
    """Their recorded rows are about to go, and must not be held against their own correction
    (#345) — the sessions an amendment is not touching still count."""
    from leaguebot.framework.db.database import get_connection, run_migrations
    from leaguebot.results.services.submission.paste_reading import other_active_team_assignments

    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)

    async with get_connection(db_path) as db:
        round_id = await _seed_round(db)
        division_id = (
            await (await db.execute("SELECT division_id FROM rounds WHERE id = ?", (round_id,))).fetchone()
        )["division_id"]
        for session_type, driver, team in (
            ("SPRINT_RACE", 500, 300), ("FEATURE_QUALIFYING", 501, 301),
        ):
            cursor = await db.execute(
                "INSERT INTO session_results (round_id, division_id, session_type, status) "
                "VALUES (?, ?, ?, 'ACTIVE')",
                (round_id, division_id, session_type),
            )
            table = "race_session_results" if "RACE" in session_type else "qualifying_session_results"
            await db.execute(
                f"INSERT INTO {table} (session_result_id, driver_user_id, team_instance_id, "
                "finishing_position) VALUES (?, ?, ?, 1)",
                (cursor.lastrowid, driver, team),
            )
        await db.commit()

    result = await other_active_team_assignments(
        db_path, round_id, SessionType.FEATURE_RACE,
        also_exclude=[SessionType.FEATURE_QUALIFYING],
    )
    assert result == {500: (300, "SPRINT_RACE")}


# ---------------------------------------------------------------------------
# Times are read by the shared strict parser (#362)
# ---------------------------------------------------------------------------


def test_a_best_lap_with_seconds_of_sixty_or_more_is_refused():
    """The paste's own pattern let `1:75.000` through; the shared parser, which signup reads
    by too, refuses what no clock shows."""
    line = "1, <@123>, T456, Soft, 1:75.000, N/A"
    assert isinstance(_validate_qualifying_row_wizard(line), str)


@pytest.mark.parametrize(
    "line",
    ["1, <@123>, T456, Soft, 58.123, N/A", "1, <@100>, T300, Soft, 9.456, N/A"],
    ids=["58.123", "G2: under ten seconds, 9.456"],
)
def test_a_best_lap_under_a_minute_is_still_read(line):
    assert not isinstance(_validate_qualifying_row_wizard(line), str)


# ---------------------------------------------------------------------------
# _recompute_session_points_on — the points on a handed connection (#439)
# ---------------------------------------------------------------------------


async def test_recompute_session_points_on_raises_and_skips_unconfigured(tmp_path):
    """A session that cannot be scored raises out of the call, so the approval's save rolls back
    rather than publishing the old points; a session with no points configuration is skipped, not
    a failure. A clean run scores on the connection it is handed and commits nothing."""
    from unittest.mock import AsyncMock, patch

    from leaguebot.framework.db.database import get_connection, run_migrations
    from leaguebot.results.services.points.scoring import _recompute_session_points_on

    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        round_id = await _seed_round(db)
        division_id = (
            await (await db.execute("SELECT division_id FROM rounds WHERE id = ?", (round_id,))).fetchone()
        )["division_id"]
        sessions = {}
        for session_type, config_name in (("FEATURE_RACE", "Standard"), ("FEATURE_QUALIFYING", None)):
            cursor = await db.execute(
                "INSERT INTO session_results (round_id, division_id, session_type, status, "
                "config_name) VALUES (?, ?, ?, 'ACTIVE', ?)",
                (round_id, division_id, session_type, config_name),
            )
            sessions[session_type] = cursor.lastrowid
        await db.commit()

    target = "leaguebot.results.services.points.scoring._apply_points_in_tx"
    failing = AsyncMock(side_effect=RuntimeError("the points could not be calculated"))
    async with get_connection(db_path) as db:
        with patch(target, new=failing), pytest.raises(RuntimeError):
            await _recompute_session_points_on(db, round_id)
    assert [call.args[1] for call in failing.await_args_list] == [sessions["FEATURE_RACE"]]

    scored: list[tuple[int, str, SessionType]] = []

    async def _record(conn, session_result_id, season_id, config_name, session_type):
        scored.append((session_result_id, config_name, session_type))
        await conn.execute(
            "UPDATE session_results SET config_name = 'Scored' WHERE id = ?", (session_result_id,)
        )
        return True

    async def _config(session_result_id):
        async with get_connection(db_path) as other:
            row = await (await other.execute(
                "SELECT config_name FROM session_results WHERE id = ?", (session_result_id,)
            )).fetchone()
        return row["config_name"]

    async with get_connection(db_path) as db:
        with patch(target, new=_record):
            await _recompute_session_points_on(db, round_id)
        own = await (await db.execute(
            "SELECT config_name FROM session_results WHERE id = ?", (sessions["FEATURE_RACE"],)
        )).fetchone()
        assert own["config_name"] == "Scored"
        assert await _config(sessions["FEATURE_RACE"]) == "Standard"
        await db.rollback()

    assert scored == [(sessions["FEATURE_RACE"], "Standard", SessionType.FEATURE_RACE)]
    assert await _config(sessions["FEATURE_RACE"]) == "Standard"
