"""Unit tests for the standings resolution utility — T021.

Covers `resolve_drawing` for both championships:
  1. The heading fields and the lifecycle label.
  2. The classification's composition, shared with the textual standings (FR-011, FR-012).
  3. Names, through the person and team conventions.
  4. The drivers graphic drawing the team seating the driver **now** (FR-020).
  5. The three derived columns arriving finished — the utility does no arithmetic (XIV.7).
  6. The round grid: cell resolution and the constructors' car allocation.
"""
from __future__ import annotations

import pytest

from leaguebot.results.models.session_result import OutcomeModifier, QualifyingSessionResult, RaceSessionResult
from leaguebot.results.models.standings_snapshot import DriverStandingsSnapshot, TeamStandingsSnapshot
from leaguebot.image.services.aspects.image_standings_service import (
    CONSTRUCTORS_TEMPLATE_KEY,
    DRIVERS_TEMPLATE_KEY,
    HIGHLIGHT_P1,
    HIGHLIGHT_P2,
    HIGHLIGHT_P3,
    HIGHLIGHT_POINTS,
    RoundHeading,
)
from leaguebot.results.services.publishing.standings_drawing_composer import (
    highlight_for,
    resolve_drawing,
)
from leaguebot.image.models.standings_drawing import MovementText
from leaguebot.results.services.standings.standings_service import MOVEMENT_GAINED, MOVEMENT_UNCHANGED, Movement
from leaguebot.results.utils import results_formatter


def _driver(user_id: int, position: int, points: int, *, participant: bool = True):
    return DriverStandingsSnapshot(
        id=0,
        round_id=1,
        division_id=1,
        driver_user_id=user_id,
        standing_position=position,
        total_points=points,
        finish_counts={},
        first_finish_rounds={},
        race_participant=participant,
    )


def _team(role_id: int, position: int, points: int):
    return TeamStandingsSnapshot(
        id=0,
        round_id=1,
        division_id=1,
        team_instance_id=role_id,
        standing_position=position,
        total_points=points,
        finish_counts={},
        first_finish_rounds={},
    )


def _drivers_drawing(**overrides):
    values = dict(
        template_key=DRIVERS_TEMPLATE_KEY,
        division_name="Division 1",
        round_number=4,
        result_status="FINAL",
        snapshots=[_driver(1, 1, 50), _driver(2, 2, 30)],
        display_names={1: "Verstappen", 2: "Hamilton"},
        team_names={1: "Apex Racing", 2: "Meridian GP"},
        movements={1: None, 2: None},
    )
    values.update(overrides)
    return resolve_drawing(**values)


def _constructors_drawing(**overrides):
    values = dict(
        template_key=CONSTRUCTORS_TEMPLATE_KEY,
        division_name="Division 1",
        round_number=4,
        result_status="FINAL",
        snapshots=[_team(10, 1, 60)],
        display_names={10: "Apex Racing"},
        team_names={10: "Apex Racing"},
        movements={10: None},
    )
    values.update(overrides)
    return resolve_drawing(**values)


def _qual(
    driver: int,
    team: int,
    position: int,
    *,
    outcome=OutcomeModifier.CLASSIFIED,
    points: int = 0,
):
    return QualifyingSessionResult(
        id=0,
        session_result_id=0,
        driver_user_id=driver,
        team_instance_id=team,
        finishing_position=position,
        outcome=outcome,
        tyre=None,
        best_lap=None,
        points_awarded=points,
    )


def _race(
    driver: int,
    team: int,
    position: int,
    *,
    outcome=OutcomeModifier.CLASSIFIED,
    points: int = 0,
    fl_bonus: int = 0,
):
    return RaceSessionResult(
        id=0,
        session_result_id=0,
        driver_user_id=driver,
        team_instance_id=team,
        finishing_position=position,
        outcome=outcome,
        base_time_ms=None,
        laps_behind=None,
        ingame_time_penalties_ms=0,
        postrace_time_penalties_ms=0,
        appeal_time_penalties_ms=0,
        fastest_lap=None,
        fastest_lap_bonus=fl_bonus,
        points_awarded=points,
    )


# ── 1. Headings and the lifecycle label ───────────────────────────────────


def test_the_heading_fields_are_carried_through():
    drawing = _drivers_drawing(season_number=3, division_tier=1, race_name="Belgian GP")
    assert drawing.division_name == "Division 1"
    assert drawing.classification_label == "After Round 4"
    assert drawing.season_number == "3"
    assert drawing.division_tier == "1"
    assert drawing.race_name == "Belgian GP"


def test_the_lifecycle_label_is_drawn_on_the_graphic():
    """XIV.16 (v4.5.0): the split with message text is not exclusive."""
    assert _drivers_drawing(result_status="FINAL").result_status_label == "Final Results"
    assert (
        _drivers_drawing(result_status="AWAITING_REPORT_VERDICTS").result_status_label
        == "Provisional Results"
    )


# ── 2. Composition, shared with the textual standings ─────────────────────


def test_every_non_reserve_driver_is_drawn_including_at_zero_points():
    drawing = _drivers_drawing(
        snapshots=[_driver(1, 1, 50), _driver(2, 2, 0)],
        display_names={1: "A", 2: "B"},
        team_names={1: "T", 2: "T"},
        movements={1: None, 2: None},
    )
    assert [e.ordinal for e in drawing.entries] == [1, 2]


def test_a_reserve_with_no_points_and_no_race_is_not_drawn():
    drawing = _drivers_drawing(
        snapshots=[_driver(1, 1, 50), _driver(9, 2, 0, participant=False)],
        display_names={1: "A", 9: "R"},
        team_names={1: "T", 9: "Reserve"},
        movements={1: None, 9: None},
        reserve_user_ids={9},
        show_reserves=True,
    )
    assert [e.ordinal for e in drawing.entries] == [1]


def test_a_reserve_who_raced_is_drawn_when_the_toggle_is_on():
    drawing = _drivers_drawing(
        snapshots=[_driver(1, 1, 50), _driver(9, 2, 0, participant=True)],
        display_names={1: "A", 9: "R"},
        team_names={1: "T", 9: "Reserve"},
        movements={1: None, 9: None},
        reserve_user_ids={9},
        show_reserves=True,
    )
    assert [e.ordinal for e in drawing.entries] == [1, 2]


def test_a_reserve_is_not_drawn_when_the_toggle_is_off():
    drawing = _drivers_drawing(
        snapshots=[_driver(1, 1, 50), _driver(9, 2, 20)],
        display_names={1: "A", 9: "R"},
        team_names={1: "T", 9: "Reserve"},
        movements={1: None, 9: None},
        reserve_user_ids={9},
        show_reserves=False,
    )
    assert [e.ordinal for e in drawing.entries] == [1]


def test_every_non_reserve_team_is_drawn_including_at_zero_points():
    drawing = resolve_drawing(
        template_key=CONSTRUCTORS_TEMPLATE_KEY,
        division_name="Division 1",
        round_number=4,
        result_status="FINAL",
        snapshots=[_team(10, 1, 60), _team(20, 2, 0)],
        display_names={10: "Apex Racing", 20: "Meridian GP"},
        team_names={10: "Apex Racing", 20: "Meridian GP"},
        movements={10: None, 20: None},
    )
    assert [e.ordinal for e in drawing.entries] == [1, 2]
    assert [e.team_name for e in drawing.entries] == ["Apex Racing", "Meridian GP"]


def test_entries_are_ordered_by_the_position_the_standings_recorded():
    """The countback is already applied there; the graphic reads it (XIV.12)."""
    drawing = _drivers_drawing(
        snapshots=[_driver(2, 2, 30), _driver(1, 1, 50)],
        display_names={1: "A", 2: "B"},
        team_names={1: "T", 2: "T"},
        movements={1: None, 2: None},
    )
    assert [e.ordinal for e in drawing.entries] == [1, 2]
    assert [e.driver_name for e in drawing.entries] == ["A", "B"]


# ── 3. Names ──────────────────────────────────────────────────────────────


def test_a_driver_name_comes_from_the_person_convention():
    drawing = _drivers_drawing()
    assert [e.driver_name for e in drawing.entries] == ["Verstappen", "Hamilton"]


def test_the_drivers_graphic_draws_the_team_seating_the_driver_now():
    """FR-020: never the team whose car they drove in any one round."""
    drawing = _drivers_drawing()
    assert [e.team_name for e in drawing.entries] == ["Apex Racing", "Meridian GP"]


def test_the_constructors_graphic_carries_no_driver_name():
    drawing = resolve_drawing(
        template_key=CONSTRUCTORS_TEMPLATE_KEY,
        division_name="D",
        round_number=1,
        result_status="FINAL",
        snapshots=[_team(10, 1, 60)],
        display_names={10: "Apex Racing"},
        team_names={10: "Apex Racing"},
        movements={10: None},
    )
    assert drawing.entries[0].driver_name is None
    assert drawing.entries[0].nationality is None


def test_a_nationality_is_carried_where_one_is_recorded():
    drawing = _drivers_drawing(nationalities={1: "dutch", 2: None})
    assert drawing.entries[0].nationality == "dutch"
    assert drawing.entries[1].nationality is None


# ── 4. The derived columns arrive finished ────────────────────────────────


def test_the_movement_record_is_carried_through_untouched():
    """XIV.7: the composer formats it as the textual standings do and performs no arithmetic of
    its own."""
    movement = Movement(previous_position=3, change=2, direction=MOVEMENT_GAINED)
    drawing = _drivers_drawing(movements={1: movement, 2: None})
    assert drawing.entries[0].movement == MovementText(
        previous_position=results_formatter.format_previous_position(3),
        change=results_formatter.format_position_change(2),
        direction=MOVEMENT_GAINED,
    )
    assert drawing.entries[1].movement is None


def test_an_entry_with_no_movement_record_carries_none():
    drawing = _drivers_drawing(movements={1: None, 2: None})
    assert all(e.movement is None for e in drawing.entries)


def test_the_utility_holds_no_arithmetic_over_points_or_positions():
    """A reviewer's test for the derived-columns contract.

    The movement record is the *only* source of a gap or a change, so a drawing built with
    a deliberately wrong record must carry that wrong record, as text, rather than a
    recomputed one.
    """
    absurd = Movement(previous_position=99, change=97, direction=MOVEMENT_UNCHANGED)
    drawing = _drivers_drawing(movements={1: absurd, 2: None}, gaps={1: 999, 2: 0})
    assert drawing.entries[0].gap_to_leader == results_formatter.format_gap_to_leader(
        999, is_leader=False
    )
    assert drawing.entries[0].movement.change == results_formatter.format_position_change(97)


# ── 5. Configured absence ─────────────────────────────────────────────────


def test_nationality_collection_switched_off_is_carried_on_the_drawing():
    drawing = _drivers_drawing(nationality_collected=False)
    assert drawing.nationality_collected is False


def test_the_points_are_the_recorded_totals_rendered_as_text():
    drawing = _drivers_drawing()
    assert [e.points for e in drawing.entries] == ["50", "30"]


# ── 6. The position drawn agrees with the textual standings ───────────────


def test_the_recorded_position_is_carried_not_the_drawing_order():
    """XIV.7: the graphic and the table may not disagree about a value both draw.

    A reserve who raced holds a standing position. With the reserves toggle off they are
    not drawn, so the recorded positions of those below them keep their gaps — exactly as
    `format_driver_standings` prints them.
    """
    drawing = _drivers_drawing(
        snapshots=[
            _driver(1, 1, 50),
            _driver(2, 2, 40),
            _driver(9, 3, 30, participant=True),  # reserve, filtered out
            _driver(4, 4, 20),
        ],
        display_names={1: "A", 2: "B", 9: "R", 4: "D"},
        team_names={1: "T", 2: "T", 9: "Reserve", 4: "T"},
        movements={1: None, 2: None, 9: None, 4: None},
        reserve_user_ids={9},
        show_reserves=False,
    )
    assert [e.ordinal for e in drawing.entries] == [1, 2, 3]
    assert [e.position for e in drawing.entries] == ["1", "2", "4"]


def test_the_position_matches_what_the_textual_standings_print():
    """The two renderings compared directly, on the same snapshots."""
    from leaguebot.results.utils.results_formatter import format_driver_standings

    snapshots = [
        _driver(1, 1, 50),
        _driver(2, 2, 40),
        _driver(9, 3, 30, participant=True),
        _driver(4, 4, 20),
    ]
    text = format_driver_standings(snapshots, {9}, False, driver_display={
        1: "A", 2: "B", 9: "R", 4: "D"
    })
    printed = [line.split(".", 1)[0] for line in text.splitlines()]

    drawing = _drivers_drawing(
        snapshots=snapshots,
        display_names={1: "A", 2: "B", 9: "R", 4: "D"},
        team_names={1: "T", 2: "T", 9: "Reserve", 4: "T"},
        movements={1: None, 2: None, 9: None, 4: None},
        reserve_user_ids={9},
        show_reserves=False,
    )
    assert [e.position for e in drawing.entries] == printed


def test_with_the_toggle_on_the_two_still_agree():
    from leaguebot.results.utils.results_formatter import format_driver_standings

    snapshots = [_driver(1, 1, 50), _driver(9, 2, 30, participant=True)]
    names = {1: "A", 9: "R"}
    text = format_driver_standings(snapshots, {9}, True, driver_display=names)
    printed = [line.split(".", 1)[0] for line in text.splitlines()]

    drawing = _drivers_drawing(
        snapshots=snapshots,
        display_names=names,
        team_names={1: "T", 9: "Reserve"},
        movements={1: None, 9: None},
        reserve_user_ids={9},
        show_reserves=True,
    )
    assert [e.position for e in drawing.entries] == printed == ["1", "2"]


# ── 7. The round grid ───────────────────────────────────────────────────────


def test_a_classified_result_draws_its_finishing_position():
    drawing = _drivers_drawing(
        rounds=[RoundHeading(ordinal=1, number="1")],
        round_session_results={1: {"FEATURE_RACE": [_race(1, 900, 3)]}},
    )
    assert drawing.entries[0].cells[1].sessions["feature_race_result"].text == "3"


@pytest.mark.parametrize("outcome", [OutcomeModifier.DNF, OutcomeModifier.DNS, OutcomeModifier.DSQ])
def test_a_non_classified_result_draws_its_outcome_literal_not_its_position(outcome):
    """A driver dropped by disqualification carries the literal, never the drop's position."""
    drawing = _drivers_drawing(
        rounds=[RoundHeading(ordinal=1, number="1")],
        round_session_results={1: {"FEATURE_RACE": [_race(1, 900, 1, outcome=outcome)]}},
    )
    assert drawing.entries[0].cells[1].sessions["feature_race_result"].text == outcome.value


def test_a_round_not_yet_run_draws_every_cell_of_it_empty():
    """FR-024: a round absent from round_session_results is not yet run, or was cancelled."""
    drawing = _drivers_drawing(
        rounds=[RoundHeading(ordinal=1, number="1")], round_session_results={}
    )
    cells = drawing.entries[0].cells[1].sessions
    assert set(cells) == {
        "sprint_qualifying_result",
        "sprint_race_result",
        "feature_qualifying_result",
        "feature_race_result",
    }
    assert all(value.text == "" for value in cells.values())


def test_a_round_the_division_holds_no_session_of_a_type_draws_that_cell_empty():
    drawing = _drivers_drawing(
        rounds=[RoundHeading(ordinal=1, number="1")],
        round_session_results={1: {"FEATURE_RACE": [_race(1, 900, 1)]}},
    )
    cells = drawing.entries[0].cells[1].sessions
    assert cells["feature_race_result"].text == "1"
    assert cells["sprint_race_result"].text == ""
    assert cells["sprint_qualifying_result"].text == ""
    assert cells["feature_qualifying_result"].text == ""


def test_a_driver_absent_from_a_session_the_round_holds_draws_that_cell_empty():
    """The driver took no part — a determined absence, not a session the round lacks."""
    drawing = _drivers_drawing(
        round_number=4,
        rounds=[RoundHeading(ordinal=1, number="1")],
        round_session_results={1: {"FEATURE_RACE": [_race(2, 900, 1)]}},
    )
    assert drawing.entries[0].cells[1].sessions["feature_race_result"].text == ""
    assert drawing.entries[1].cells[1].sessions["feature_race_result"].text == "1"


def test_a_seated_driver_takes_their_seat_ordinal():
    drawing = _constructors_drawing(
        rounds=[RoundHeading(ordinal=1, number="1")],
        round_session_results={1: {"FEATURE_RACE": [_race(501, 10, 1)]}},
        team_seat_assignments={10: {501: 2}},
        driver_display_names={501: "Verstappen"},
    )
    cars = drawing.entries[0].cells[1].cars
    assert set(cars) == {2}
    name, sessions = cars[2]
    assert name == "Verstappen"
    assert {suffix: cell.text for suffix, cell in sessions.items()} == {
        "sprint_qualifying_result": "",
        "sprint_race_result": "",
        "feature_qualifying_result": "",
        "feature_race_result": "1",
    }


def test_a_seated_driver_who_did_not_drive_leaves_their_car_free():
    drawing = _constructors_drawing(
        rounds=[RoundHeading(ordinal=1, number="1")],
        round_session_results={1: {}},
        team_seat_assignments={10: {501: 1, 502: 2}},
    )
    assert drawing.entries[0].cells[1].cars == {}


def test_a_non_seated_driver_takes_the_lowest_free_car():
    """A reserve substituting mid-round, holding no seat of the team's own."""
    drawing = _constructors_drawing(
        rounds=[RoundHeading(ordinal=1, number="1")],
        round_session_results={1: {"FEATURE_RACE": [_race(501, 10, 1), _race(999, 10, 2)]}},
        team_seat_assignments={10: {501: 2}},
        driver_display_names={501: "Verstappen", 999: "Reserve Driver"},
    )
    cars = drawing.entries[0].cells[1].cars
    # Seat 2 is taken by its seated driver; the non-seated substitute takes car 1, the
    # lowest ordinal no seated driver occupies.
    assert cars[1][0] == "Reserve Driver"
    assert cars[2][0] == "Verstappen"


def test_a_car_nobody_drove_is_absent_from_the_cells():
    drawing = _constructors_drawing(
        rounds=[RoundHeading(ordinal=1, number="1")],
        round_session_results={1: {"FEATURE_RACE": [_race(501, 10, 1)]}},
        team_seat_assignments={10: {501: 1, 502: 2}},
    )
    assert set(drawing.entries[0].cells[1].cars) == {1}


# ── 7. Which cells are worth calling out ──────────────────────────────────
#
# The conditions are facts about the data alone. Which paint answers a kind, and whether the
# template asked for any, is settled in `build_fill_spec` and tested with the projection.


@pytest.mark.parametrize(
    "position,expected",
    [(1, HIGHLIGHT_P1), (2, HIGHLIGHT_P2), (3, HIGHLIGHT_P3)],
)
def test_a_podium_finish_earns_its_own_background(position, expected):
    assert highlight_for(_race(1, 10, position)) == (expected, False)


def test_a_points_finish_off_the_podium_earns_the_points_background():
    assert highlight_for(_race(1, 10, 7, points=6)) == (HIGHLIGHT_POINTS, False)


def test_the_podium_takes_priority_over_the_points_position():
    """A winner scores points too, and the gold is the thing worth saying."""
    assert highlight_for(_race(1, 10, 1, points=25)) == (HIGHLIGHT_P1, False)


def test_a_finish_outside_the_points_earns_no_background():
    assert highlight_for(_race(1, 10, 12, points=0)) == (None, False)


@pytest.mark.parametrize(
    "outcome", [OutcomeModifier.DNF, OutcomeModifier.DNS, OutcomeModifier.DSQ]
)
def test_a_driver_not_classified_first_is_not_a_winner(outcome):
    """A disqualification from first place draws `DSQ`, and gold beneath it would lie."""
    assert highlight_for(_race(1, 10, 1, outcome=outcome)) == (None, False)


def test_the_fastest_lap_layer_follows_the_bonus_the_points_config_awarded():
    """`fastest_lap_bonus` already answers *both* halves of the rule.

    It is non-zero only where the driver held the lap **and** the configuration made
    fastest-lap points available for that race and this finishing position. A league that
    awards none therefore lights no cell, which is what the specification asks for.
    """
    assert highlight_for(_race(1, 10, 5, points=10, fl_bonus=1))[1] is True
    assert highlight_for(_race(1, 10, 5, points=10, fl_bonus=0))[1] is False


def test_the_fastest_lap_stands_alongside_a_podium_rather_than_replacing_it():
    assert highlight_for(_race(1, 10, 2, points=18, fl_bonus=1)) == (HIGHLIGHT_P2, True)


def test_a_qualifying_result_can_never_carry_the_fastest_lap_layer():
    """It holds no such field — the layer is a race-session matter and only that."""
    assert highlight_for(_qual(1, 10, 1, points=3)) == (HIGHLIGHT_P1, False)


def test_a_qualifying_result_outside_the_points_earns_no_background():
    assert highlight_for(_qual(1, 10, 5, points=0)) == (None, False)


def test_a_cell_the_data_left_empty_carries_no_highlight():
    drawing = _drivers_drawing(
        rounds=[RoundHeading(ordinal=1, number="1")], round_session_results={}
    )
    cell = drawing.entries[0].cells[1].sessions["feature_race_result"]
    assert (cell.text, cell.highlight, cell.fastest_lap) == ("", None, False)


def test_a_drivers_cell_carries_the_highlight_its_result_earns():
    drawing = _drivers_drawing(
        rounds=[RoundHeading(ordinal=1, number="1")],
        round_session_results={1: {"FEATURE_RACE": [_race(1, 900, 1, points=25, fl_bonus=1)]}},
    )
    cell = drawing.entries[0].cells[1].sessions["feature_race_result"]
    assert (cell.text, cell.highlight, cell.fastest_lap) == ("1", HIGHLIGHT_P1, True)


def test_a_constructors_car_carries_the_same_highlight_as_the_drivers_cell():
    """Both grids resolve their cells through one funnel, so neither can drift."""
    drawing = _constructors_drawing(
        rounds=[RoundHeading(ordinal=1, number="1")],
        round_session_results={1: {"FEATURE_RACE": [_race(501, 10, 3, points=15, fl_bonus=2)]}},
        team_seat_assignments={10: {501: 1}},
        driver_display_names={501: "Verstappen"},
    )
    _, sessions = drawing.entries[0].cells[1].cars[1]
    cell = sessions["feature_race_result"]
    assert (cell.text, cell.highlight, cell.fastest_lap) == ("3", HIGHLIGHT_P3, True)


# ── The occasion the sheet stands at ──────────────────────────────────────
#
# One phrase, composed once, for the three moments a season publishes a classification.


def test_each_occasion_composes_its_own_heading():
    from leaguebot.core.models.classification_occasion import ClassificationOccasion

    assert (
        _drivers_drawing(occasion=ClassificationOccasion.SEASON_OPENING).classification_label
        == "Opening Classification"
    )
    assert _drivers_drawing().classification_label == "After Round 4"
    assert (
        _drivers_drawing(occasion=ClassificationOccasion.SEASON_FINAL).classification_label
        == "Final Classification"
    )


def test_the_constructors_sheet_composes_the_same_phrase():
    """The two championships of one division must not describe the same moment apart."""
    from leaguebot.core.models.classification_occasion import ClassificationOccasion

    for occasion in ClassificationOccasion:
        assert (
            _drivers_drawing(occasion=occasion, round_number=4).classification_label
            == _constructors_drawing(occasion=occasion, round_number=4).classification_label
        )


def test_the_opening_sheet_names_no_results_phase():
    """No session has run, so there is no phase to stand between — the field is emptied.

    `result_status` is otherwise mandatory and would have said `Final Results` above a
    classification in which nothing whatever had been decided.
    """
    from leaguebot.core.models.classification_occasion import ClassificationOccasion

    drawing = _drivers_drawing(occasion=ClassificationOccasion.SEASON_OPENING)
    assert drawing.result_status_label == ""


def test_the_final_sheet_keeps_the_last_round_s_phase():
    from leaguebot.core.models.classification_occasion import ClassificationOccasion

    drawing = _drivers_drawing(occasion=ClassificationOccasion.SEASON_FINAL)
    assert drawing.result_status_label == "Final Results"


# ── The name drawn and the artwork key part company (#381) ────────────────


def test_a_constructors_row_carries_the_shorthand_its_artwork_is_found_by():
    drawing = _constructors_drawing(
        display_names={10: "Oracle Red Bull Racing"},
        team_names={10: "Oracle Red Bull Racing"},
        team_keys={10: "RBR"},
    )

    assert drawing.entries[0].team_name == "Oracle Red Bull Racing"
    assert drawing.entries[0].team_key == "RBR"


def test_a_drivers_row_carries_the_shorthand_of_the_team_seating_the_driver():
    drawing = _drivers_drawing(
        team_names={1: "Oracle Red Bull Racing", 2: "Meridian GP"},
        team_keys={1: "RBR", 2: "MER"},
    )

    assert [(e.team_name, e.team_key) for e in drawing.entries] == [
        ("Oracle Red Bull Racing", "RBR"),
        ("Meridian GP", "MER"),
    ]


# ── A driver holding no seat (#713) ───────────────────────────────────────


@pytest.mark.xfail(strict=True, reason="#713: a driver holding no seat is not yet drawn as Unseated")
def test_a_driver_holding_no_seat_reads_unseated():
    """Hamilton holds points but no seat of the division, so no team is named for him: his row
    reads "Unseated" and is marked unseated, with no shorthand, while Verstappen's keeps his
    team; on the constructors graphic every row is a team, and so seated."""
    from leaguebot.core.models.team import UNSEATED_TEAM_NAME

    drawing = _drivers_drawing(team_names={1: "Apex Racing"}, team_keys={1: "APX"})
    constructors = _constructors_drawing()

    assert UNSEATED_TEAM_NAME == "Unseated"
    assert [(e.team_name, e.team_key, e.seated) for e in drawing.entries] == [
        ("Apex Racing", "APX", True),
        ("Unseated", None, False),
    ]
    assert [e.seated for e in constructors.entries] == [True]
