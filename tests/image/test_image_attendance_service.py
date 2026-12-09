"""Resolution and projection of the attendance sheet (041, US1).

Covers FR-007, FR-010–FR-020, FR-030, FR-031 and FR-039, and the floor obligations of
``specs/041-attendance-image-generation/contracts/sibling-and-floor.md`` Part 2.

The two rules worth stating twice here: an **empty cell means zero** and never an unknown, and
the **row ordinal is a place in the layout and not a datum** — a sheet is a record, not a
classification, and two drivers level on totals stand level.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from leaguebot.image.services.aspects.image_attendance_service import (
    LIMIT_LABEL_RESERVE,
    LIMIT_LABEL_SACK,
    MARK_ASSET_CLASS,
    MARK_DATA,
    MARK_NEAR,
    MARK_NEAR_BAND,
    MARK_REACHED,
    AttendanceDataError,
    DriverRecord,
    RoundHeading,
    active_limit,
    build_fill_spec,
    cell_text,
    mark_for,
    resolve_drawing,
)

SVG_NS = "http://www.w3.org/2000/svg"


def _svg(ids):
    root = ET.Element(f"{{{SVG_NS}}}svg", {"width": "1200", "height": "675"})
    for name in ids:
        image = name.endswith(("_image", "_flag", "_background"))
        attrs = {"id": name}
        if name.endswith("_background"):
            # The chip slots stretch to their cell and say so, which is what exempts them
            # from the class aspect the position-change arrows are still held to.
            attrs["preserveAspectRatio"] = "none"
        ET.SubElement(root, f"{{{SVG_NS}}}{'image' if image else 'text'}", attrs)
    return root


def _sheet_svg(rows=3, rounds=0, extras=()):
    ids = ["division_name", "round_number"]
    for r in range(1, rows + 1):
        ids += [
            f"row_{r}_group",
            f"row_{r}_driver_name",
            f"row_{r}_points",
            f"row_{r}_points_background",
            f"row_{r}_team_name",
            f"row_{r}_team_image",
            f"row_{r}_driver_flag",
            f"row_{r}_sanction",
        ]
        for z in range(1, rounds + 1):
            ids.append(f"row_{r}_round_{z}_points")
    for z in range(1, rounds + 1):
        ids += [f"round_{z}_group", f"round_{z}_number", f"round_{z}_flag"]
    ids += list(extras)
    return _svg(ids)


def _records(*specs):
    """One record per ``(key, total, cells, kind)``: *kind* is the sanction standing against the
    driver, AUTORESERVE or AUTOSACK, and a falsy one is none, which the record is left to
    default to."""
    return [
        DriverRecord(
            key=key, total=total, round_points=cells or {},
            **({"sanction": kind} if kind else {}),
        )
        for key, total, cells, kind in specs
    ]


# ── The floor ─────────────────────────────────────────────────────────────


def test_a_division_holding_no_driver_is_fatal_and_names_the_division():
    """XIV.12's floor, raised against the data before any template is in view.

    A template declaring one row is perfectly valid; the division is what is at fault, so
    the template goes unnamed.
    """
    with pytest.raises(AttendanceDataError) as exc:
        resolve_drawing(
            division_name="Division 1",
            round_number=3,
            records=[],
            display_names={},
        )
    assert "Division 1" in str(exc.value)
    assert "no driver" in str(exc.value)
    assert "template" not in str(exc.value).lower()


def test_one_driver_against_a_ten_row_template_draws_with_no_error():
    drawing = resolve_drawing(
        division_name="D",
        round_number=3,
        records=_records((1, 5, {}, False)),
        display_names={1: "Ayrton"},
        nationalities={1: "British"},
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=10))
    assert spec.text["row_1_driver_name"] == "Ayrton"
    assert "row_10_group" in spec.remove
    assert spec.empty == []


# ── Ordering, and the ordinal that is not a datum ─────────────────────────


def test_rows_are_drawn_in_the_order_they_are_handed():
    """The order is attendance's, the textual sheet's: the image module never re-orders."""
    drawing = resolve_drawing(
        division_name="D",
        round_number=3,
        records=_records((1, 2, {}, False), (2, 9, {}, False), (3, 5, {}, False)),
        display_names={1: "Zoe", 2: "Mike", 3: "Alice"},
    )
    assert [e.driver_name for e in drawing.entries] == ["Zoe", "Mike", "Alice"]
    assert [e.points for e in drawing.entries] == ["2", "9", "5"]
    assert [e.ordinal for e in drawing.entries] == [1, 2, 3]


def test_the_sheet_draws_no_position_even_though_it_is_ordered():
    """XIV.11 (v4.6.0): a numbered row would publish a ranking never computed."""
    drawing = resolve_drawing(
        division_name="D",
        round_number=3,
        records=_records((1, 9, {}, False), (2, 9, {}, False)),
        display_names={1: "A", 2: "B"},
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=2, extras=("row_1_position",)))
    assert "row_1_position" not in spec.text
    # Two drivers level on totals stand level: both draw the same points and no rank.
    assert spec.text["row_1_points"] == spec.text["row_2_points"] == "9"


# ── An empty cell means zero ──────────────────────────────────────────────


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, ""), (0, ""), (3, "3")],
    ids=["nothing-conferred", "zero-conferred", "points-conferred"],
)
def test_a_round_cell_draws_the_points_conferred_and_nothing_for_none(value, expected):
    assert cell_text(value) == expected


def test_every_emptying_of_a_cell_is_quiet():
    """None of the six cases is a value that could not be determined (FR-015)."""
    drawing = resolve_drawing(
        division_name="D",
        round_number=2,
        records=_records((1, 0, {1: 0, 2: None}, False)),
        display_names={1: "A"},
        nationalities={1: "British"},
        rounds=[RoundHeading(1, "1", "Silverstone"), RoundHeading(2, "2", None)],
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=1, rounds=2))

    assert spec.text.get("row_1_round_1_points") is None
    assert "row_1_round_1_points" in spec.empty_quietly
    assert "row_1_round_2_points" in spec.empty_quietly
    assert spec.empty == []


def test_a_driver_holding_no_record_for_a_round_draws_as_one_the_round_cost_nothing():
    drawing = resolve_drawing(
        division_name="D",
        round_number=2,
        records=_records((1, 0, {}, False), (2, 0, {1: 0}, False)),
        display_names={1: "A", 2: "B"},
        rounds=[RoundHeading(1, "1", "Silverstone")],
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=2, rounds=1))
    assert "row_1_round_1_points" in spec.empty_quietly
    assert "row_2_round_1_points" in spec.empty_quietly


def test_an_empty_cell_is_never_drawn_as_a_dash_or_a_zero():
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 0, {1: 0}, False)),
        display_names={1: "A"},
        rounds=[RoundHeading(1, "1", "Silverstone")],
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=1, rounds=1))
    for value in spec.text.values():
        assert value not in ("-", "—", "0") or value == "0"
    assert "row_1_round_1_points" not in spec.text


# ── The sanction annotation ───────────────────────────────────────────────


_WORDS = {"AUTORESERVE": "Moved to Reserve", "AUTOSACK": "Sacked"}


def test_a_sanctioned_driver_carries_the_annotation():
    """One driver per kind of sanction attendance records, in the order its enum lists them, each
    on the limit: each row draws the words for its kind, the plain literal the message emphasises.
    A kind with no words fails here, as does one image holds no label for."""
    from leaguebot.attendance.models.attendance import SanctionKind
    from leaguebot.image.services.aspects.image_attendance_service import SANCTION_ANNOTATIONS

    kinds = [kind.value for kind in SanctionKind]
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records(*((ordinal, 10, {}, kind) for ordinal, kind in enumerate(kinds, 1))),
        display_names={ordinal: "A" for ordinal in range(1, len(kinds) + 1)},
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=len(kinds)))
    for ordinal, kind in enumerate(kinds, 1):
        assert spec.text[f"row_{ordinal}_sanction"] == _WORDS[kind] == SANCTION_ANNOTATIONS[kind]


def test_every_other_driver_has_the_sanction_field_emptied_quietly():
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 4, {}, None)),
        display_names={1: "A"},
        nationalities={1: "British"},
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=1))
    assert "row_1_sanction" in spec.empty_quietly
    assert spec.empty == []


# ── The two point limits ──────────────────────────────────────────────────


_LIMIT_FIELDS = ("limit_group", "limit_label", "limit_value")


@pytest.mark.parametrize(
    ("autoreserve", "autosack", "label", "value"),
    [
        (None, 20, "SACKED AT", "20"),
        (10, None, "RESERVE AT", "10"),
        (10, 0, "RESERVE AT", "10"),
        # A database holding both, which the config commands refuse to produce. Auto-sack
        # wins because the enforcement applies it first and moves on, so a plate naming the
        # reserve limit would announce a sanction that could no longer be the one applied.
        (10, 20, "SACKED AT", "20"),
    ],
)
def test_the_one_configured_limit_is_drawn(autoreserve, autosack, label, value):
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 4, {}, False)),
        display_names={1: "A"},
        autoreserve_threshold=autoreserve,
        autosack_threshold=autosack,
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=1, extras=_LIMIT_FIELDS))
    assert spec.text["limit_label"] == label
    assert spec.text["limit_value"] == value
    assert "limit_group" not in spec.remove


def test_a_disabled_functionality_removes_its_block_whole_and_reports_nothing():
    """A configured absence: the graphic draws what the league configured (XIV.4)."""
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 4, {}, False)),
        display_names={1: "A"},
        nationalities={1: "British"},
        autoreserve_threshold=None,
        autosack_threshold=0,
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=1, extras=_LIMIT_FIELDS))
    assert "limit_group" in spec.remove
    assert spec.empty == []


def test_without_a_block_group_the_limit_fields_alone_are_emptied():
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 4, {}, False)),
        display_names={1: "A"},
    )
    spec = build_fill_spec(
        drawing, _sheet_svg(rows=1, extras=("limit_label", "limit_value"))
    )
    assert "limit_label" in spec.empty_quietly
    assert "limit_value" in spec.empty_quietly
    assert "limit_group" not in spec.remove


# ── The mark beneath a total ──────────────────────────────────────────────


@pytest.mark.parametrize(
    ("autoreserve", "autosack", "expected"),
    [
        (None, None, None),
        (0, 0, None),
        (6, None, (LIMIT_LABEL_RESERVE, 6)),
        (None, 10, (LIMIT_LABEL_SACK, 10)),
        (0, 10, (LIMIT_LABEL_SACK, 10)),
        (6, 0, (LIMIT_LABEL_RESERVE, 6)),
        # Not a state the config commands can produce: each refuses to be set while the other
        # is active. Auto-sack still wins, because `owed_sanctions` tests it
        # first and moves on to the next driver.
        (6, 10, (LIMIT_LABEL_SACK, 10)),
    ],
)
def test_the_one_live_threshold_is_the_one_the_sheet_answers_to(
    autoreserve, autosack, expected
):
    assert (
        active_limit(autoreserve_threshold=autoreserve, autosack_threshold=autosack)
        == expected
    )


@pytest.mark.parametrize(
    ("total", "limit", "expected"),
    [
        (10, 10, MARK_REACHED),   # `>=`, as the enforcement compares
        (11, 10, MARK_REACHED),
        (9, 10, MARK_NEAR),       # one point away
        (8, 10, MARK_NEAR),       # two points away, the far edge of the band
        (7, 10, None),            # three away is not close
        (1, 10, None),
        (4, None, None),          # neither functionality on: nothing is marked
        (4, 0, None),
        (None, 10, None),
    ],
)
def test_a_total_is_marked_by_how_close_it_stands_to_the_limit(total, limit, expected):
    assert mark_for(total, limit) == expected


def test_the_near_band_is_two_points_wide():
    """Stated against the constant so the band and the number cannot drift apart."""
    limit = 10
    marked = [t for t in range(limit) if mark_for(t, limit) == MARK_NEAR]
    assert marked == [limit - MARK_NEAR_BAND, limit - 1]


@pytest.mark.parametrize("limit", [1, 2, 3])
def test_a_clean_sheet_is_never_marked(limit):
    """A total of zero earns nothing, however low the limit stands.

    The near band would otherwise be anchored below zero for a limit of one or two, painting
    the mark across every driver who has done nothing wrong — a warning of nothing, drawn
    over almost the whole column.
    """
    assert mark_for(0, limit) is None
    assert mark_for(None, limit) is None


def test_the_mark_is_projected_beneath_the_total_it_answers_to():
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 10, {}, "AUTOSACK"), (2, 8, {}, False), (3, 1, {}, False)),
        display_names={1: "A", 2: "B", 3: "C"},
        autosack_threshold=10,
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=3, extras=_LIMIT_FIELDS))

    assert spec.image_data["row_1_points_background"] == (MARK_ASSET_CLASS, MARK_REACHED)
    assert spec.image_data["row_2_points_background"] == (MARK_ASSET_CLASS, MARK_NEAR)
    # A row earning no mark is left alone: neither filled nor removed, its hrefless slot
    # drawing nothing.
    assert "row_3_points_background" not in spec.image_data
    assert "row_3_points_background" not in spec.remove


def test_a_template_declaring_no_mark_slot_is_silent():
    """A league's own sheet may draw the totals plain, and owes no field for the mark."""
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 10, {}, False)),
        display_names={1: "A"},
        autosack_threshold=10,
    )
    root = _sheet_svg(rows=1, extras=_LIMIT_FIELDS)
    for node in list(root):
        if (node.get("id") or "").endswith("_points_background"):
            root.remove(node)

    spec = build_fill_spec(drawing, root)
    reported = (*spec.image_data, *spec.empty, *spec.empty_quietly, *spec.remove)
    assert not any(name.endswith("_points_background") for name in reported)


def test_a_sheet_with_no_limit_marks_no_one():
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 99, {}, False)),
        display_names={1: "A"},
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=1, extras=_LIMIT_FIELDS))
    assert spec.image_data == {}


def test_every_mark_the_projection_can_emit_has_a_packaged_file():
    """A datum named without a file would resolve to the fallback and draw the wrong picture.

    The packaged tier is what a fresh install draws from, so a gap here reaches every league
    at once and reaches them before they have supplied anything of their own.
    """
    from pathlib import Path

    from leaguebot.image.models.image_constants import packaged_directory_for
    from leaguebot.framework.utils.paths import PROJECT_ROOT

    packaged = Path(PROJECT_ROOT) / packaged_directory_for(MARK_ASSET_CLASS)
    for datum in MARK_DATA:
        assert (packaged / f"{datum}.svg").is_file(), f"no packaged file for `{datum}`"


# ── The team of a row, and the assets ─────────────────────────────────────


def test_the_team_of_a_row_is_the_seat_held_at_generation():
    drawing = resolve_drawing(
        division_name="D",
        round_number=3,
        records=_records((1, 4, {}, False)),
        display_names={1: "A"},
        team_names={1: "Reserve"},
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=1))
    assert spec.text["row_1_team_name"] == "Reserve"
    assert spec.image_data["row_1_team_image"] == ("team", "Reserve")


def test_a_driver_holding_no_seat_reads_unseated_beside_the_team_fallback():
    """The division's seats were read, and A holds one in Apex Racing while B holds none: B's
    row reads "Unseated" and is marked unseated, and its badge is asked for with no datum, which
    the catalogue answers with the team folder's fallback and no notice."""
    drawing = resolve_drawing(
        division_name="D",
        round_number=3,
        records=_records((1, 4, {}, False), (2, 9, {}, False)),
        display_names={1: "A", 2: "B"},
        team_names={1: "Apex Racing"},
        team_keys={1: "APX"},
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=2))

    assert [(e.team_name, e.seated) for e in drawing.entries] == [
        ("Apex Racing", True),
        ("Unseated", False),
    ]
    assert spec.text["row_2_team_name"] == "Unseated"
    assert spec.image_data["row_1_team_image"] == ("team", "APX")
    assert spec.image_data["row_2_team_image"] == ("team", "")
    assert "row_2_team_image" not in spec.empty
    assert spec.catalogue.draws_fallback_when_absent("row_2_team_image")


def test_a_recorded_nationality_resolves_a_flag():
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 4, {}, False)),
        display_names={1: "A"},
        nationalities={1: "British"},
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=1))
    assert spec.image_data["row_1_driver_flag"] == ("flag", "United Kingdom")


def test_an_absent_nationality_removes_the_flag_and_reports_it():
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 4, {}, False)),
        display_names={1: "A"},
        nationalities={1: None},
        nationality_collected=True,
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=1))
    assert "row_1_driver_flag" in spec.remove
    assert "row_1_driver_flag" in spec.empty


def test_nationality_switched_off_at_its_source_reports_nothing():
    """A league that switched collection off has configured a sheet with no flags (XIV.4)."""
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 4, {}, False)),
        display_names={1: "A"},
        nationalities={1: None},
        nationality_collected=False,
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=1))
    assert "row_1_driver_flag" in spec.remove
    assert spec.empty == []


def test_the_switch_beats_a_nationality_the_driver_already_stated():
    """The switch is read before the value, so no driver keeps a flag the others lost."""
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 4, {}, False)),
        display_names={1: "A"},
        nationalities={1: "British"},
        nationality_collected=False,
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=1))
    assert "row_1_driver_flag" not in spec.image_data
    assert "row_1_driver_flag" in spec.remove
    assert spec.empty == []


# ── The grid ──────────────────────────────────────────────────────────────


def test_every_round_the_division_holds_is_drawn_run_or_not():
    """FR-016 — unlike the standings grid, which draws only rounds already run."""
    drawing = resolve_drawing(
        division_name="D",
        round_number=2,
        records=_records((1, 4, {1: 2}, False)),
        display_names={1: "A"},
        rounds=[RoundHeading(z, str(z), f"Track {z}") for z in (1, 2, 3)],
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=1, rounds=3))
    assert spec.text["round_1_number"] == "1"
    assert spec.text["round_3_number"] == "3"
    assert "round_3_group" not in spec.remove


def test_a_round_the_template_declares_beyond_the_calendar_takes_its_cells_with_it():
    """One capacity governs both id families (XIV.12); containment cannot carry the cells."""
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 4, {1: 2}, False)),
        display_names={1: "A"},
        rounds=[RoundHeading(1, "1", "Silverstone")],
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=2, rounds=3))

    assert "round_2_group" in spec.remove
    assert "round_3_group" in spec.remove
    # The cells hang off the row, not the heading group, so they are named separately.
    assert "row_1_round_2_points" in spec.remove
    assert "row_2_round_3_points" in spec.remove


def test_without_a_heading_group_every_field_bearing_the_ordinal_is_removed_one_by_one():
    ids = ["division_name", "round_number", "row_1_group", "row_1_driver_name",
           "row_1_points", "round_1_number", "round_2_number", "row_1_round_2_points"]
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 4, {}, False)),
        display_names={1: "A"},
        rounds=[RoundHeading(1, "1", "Silverstone")],
    )
    spec = build_fill_spec(drawing, _svg(ids))
    assert "round_2_number" in spec.remove
    assert "row_1_round_2_points" in spec.remove


def test_a_template_declaring_no_round_draws_the_totals_alone():
    drawing = resolve_drawing(
        division_name="D",
        round_number=3,
        records=_records((1, 4, {1: 2}, False)),
        display_names={1: "A"},
        rounds=[RoundHeading(1, "1", "Silverstone")],
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=1, rounds=0))
    assert spec.text["row_1_points"] == "4"
    assert not any("round_1" in name for name in spec.text)


def test_more_rounds_than_the_template_declares_is_fatal_and_names_them():
    drawing = resolve_drawing(
        division_name="D",
        round_number=3,
        records=_records((1, 4, {}, False)),
        display_names={1: "A"},
        rounds=[RoundHeading(z, str(z), None) for z in (1, 2, 3)],
    )
    with pytest.raises(AttendanceDataError) as exc:
        build_fill_spec(drawing, _sheet_svg(rows=1, rounds=2))
    assert "3" in str(exc.value)


@pytest.mark.xfail(
    strict=True, reason="#814: a sheet's round heading cannot be marked cancelled yet"
)
def test_a_cancelled_round_keeps_its_heading_overlay_and_a_live_one_loses_it():
    """Rounds 1 and 2 under a sheet veiling both headings, round 2 cancelled: round 2 keeps its
    overlay and round 1 loses it, and round 2's number and flag are filled all the same."""
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 4, {1: 2}, False)),
        display_names={1: "A"},
        rounds=[
            RoundHeading(1, "1", "Albert Park Circuit", "Australia"),
            RoundHeading(2, "2", "Silverstone Circuit", "United Kingdom", cancelled=True),
        ],
    )
    spec = build_fill_spec(
        drawing,
        _sheet_svg(rows=1, rounds=2, extras=("round_1_cancelled", "round_2_cancelled")),
    )

    assert "round_1_cancelled" in spec.remove
    assert "round_2_cancelled" not in spec.remove
    assert "round_2_cancelled" not in spec.text
    assert "round_2_cancelled" not in spec.empty
    assert spec.text["round_2_number"] == "2"
    assert spec.image_data["round_2_flag"] == ("flag", "United Kingdom")


@pytest.mark.xfail(
    strict=True, reason="#814: a sheet's round heading cannot be marked cancelled yet"
)
def test_a_template_declaring_no_overlay_draws_a_cancelled_round_as_before():
    """A sheet drawing no ``round_<z>_cancelled``, its one round cancelled: the heading is drawn
    as any other, and the spec names no overlay to keep or remove."""
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 4, {}, False)),
        display_names={1: "A"},
        rounds=[RoundHeading(1, "1", "Silverstone Circuit", "United Kingdom", cancelled=True)],
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=1, rounds=1))

    assert spec.text["round_1_number"] == "1"
    assert spec.image_data["round_1_flag"] == ("flag", "United Kingdom")
    for field_ids in (spec.remove, spec.empty, spec.empty_quietly, spec.off_canvas):
        assert "round_1_cancelled" not in field_ids
    assert "round_1_cancelled" not in spec.text


def test_a_rounds_image_is_resolved_from_its_track():
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 4, {}, False)),
        display_names={1: "A"},
        rounds=[RoundHeading(1, "1", "Silverstone Circuit", "United Kingdom")],
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=1, rounds=1))
    assert spec.image_data["round_1_flag"] == ("flag", "United Kingdom")


# ── Unused rows ───────────────────────────────────────────────────────────


def test_unused_rows_leave_by_their_group_with_their_fields_off_canvas():
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 4, {}, False)),
        display_names={1: "A"},
        nationalities={1: "British"},
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=3))
    assert "row_2_group" in spec.remove
    assert "row_3_group" in spec.remove
    assert "row_2_driver_name" in spec.off_canvas
    assert spec.empty == []


def test_the_row_count_reported_is_the_driver_count():
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=_records((1, 4, {}, False), (2, 3, {}, False)),
        display_names={1: "A", 2: "B"},
    )
    spec = build_fill_spec(drawing, _sheet_svg(rows=5))
    assert spec.row_count == 2


# ── The name drawn and the artwork key part company (#381) ────────────────


def test_a_row_carries_the_shorthand_its_team_s_artwork_is_found_by():
    drawing = resolve_drawing(
        division_name="D",
        round_number=3,
        records=_records((1, 5, {}, False)),
        display_names={1: "Ayrton"},
        team_names={1: "Oracle Red Bull Racing"},
        team_keys={1: "RBR"},
    )

    assert drawing.entries[0].team_name == "Oracle Red Bull Racing"
    assert drawing.entries[0].team_key == "RBR"
