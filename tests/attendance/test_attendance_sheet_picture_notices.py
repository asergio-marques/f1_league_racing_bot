"""Degradations reach staff and never a channel drivers read [IMG-PST-021].

Covers a driver's flag in its three states: drawn, missing for a driver who gave no nationality,
and left out for a league that collects none; the artwork that falls back; and where a report
of either may go.

The distinction this file exists to hold is this one: a **configured** absence has not degraded
and raises nothing. A league that switched nationality collection off has already been told, by
itself; reporting it back once per driver on every render would bury the notices that mean
something under the one that cannot.
"""
from __future__ import annotations

import inspect

import pytest
from lxml import etree as ET

from leaguebot.attendance.services.sheet import attendance_sheet
from leaguebot.image.models.image_constants import NOTICE_OPTIONAL_FIELD_EMPTIED
from leaguebot.image.services.aspects import image_attendance_post, image_rsvp_post
from leaguebot.image.services.aspects.image_attendance_service import (
    DriverRecord,
    RoundHeading,
    build_fill_spec,
    resolve_drawing,
)
from leaguebot.image.utils.svg_fill import fill

SVG_NS = "http://www.w3.org/2000/svg"


def _svg(ids):
    root = ET.Element(f"{{{SVG_NS}}}svg", {"width": "1200", "height": "675"})
    for name in ids:
        tag = "image" if name.endswith(("_image", "_flag")) else "text"
        ET.SubElement(root, f"{{{SVG_NS}}}{tag}", {"id": name})
    return root


def _sheet(rows=1, rounds=0):
    ids = ["division_name", "round_number"]
    for r in range(1, rows + 1):
        ids += [
            f"row_{r}_group", f"row_{r}_driver_name", f"row_{r}_points",
            f"row_{r}_team_name", f"row_{r}_team_image", f"row_{r}_driver_flag",
        ]
    for z in range(1, rounds + 1):
        ids += [f"round_{z}_group", f"round_{z}_number", f"round_{z}_flag"]
    return _svg(ids)


def _drawing(**kwargs):
    base = dict(
        division_name="Division 1",
        round_number=3,
        records=[DriverRecord(key=1, total=4)],
        display_names={1: "Adam"},
    )
    base.update(kwargs)
    return resolve_drawing(**base)


def _reported_empty(spec) -> list[str]:
    """The fields a manager is told were left empty, once the picture is really filled."""
    return [
        notice.field_id
        for notice in fill(spec).notices
        if notice.notice_kind == NOTICE_OPTIONAL_FIELD_EMPTIED
    ]


# ── The flag, in its three states [IMG-ART-035, IMG-ART-036] ──────────────


def test_a_recorded_nationality_draws_its_flag_and_reports_nothing():
    spec = build_fill_spec(_drawing(nationalities={1: "British"}), _sheet())
    assert spec.image_data["row_1_driver_flag"] == ("flag", "United Kingdom")
    assert spec.empty == []


def test_a_driver_who_stated_none_is_an_ordinary_emptied_optional_and_reports():
    """The league collects nationality; this driver simply did not give one."""
    spec = build_fill_spec(
        _drawing(nationalities={1: None}, nationality_collected=True), _sheet()
    )
    assert _reported_empty(spec) == ["row_1_driver_flag"]
    assert not spec.root.xpath("//*[@id='row_1_driver_flag']")


def test_collection_switched_off_at_its_source_reports_nothing_at_all():
    """Nothing has degraded: the graphic draws what the league configured [IMG-ART-036]."""
    spec = build_fill_spec(
        _drawing(nationalities={1: None}, nationality_collected=False), _sheet()
    )
    assert "row_1_driver_flag" in spec.remove
    assert spec.empty == []


def test_a_sheet_with_no_flags_at_all_is_a_legitimate_outcome():
    drawing = resolve_drawing(
        division_name="D",
        round_number=1,
        records=[DriverRecord(key=k, total=0) for k in (1, 2, 3)],
        display_names={1: "A", 2: "B", 3: "C"},
        nationalities={1: None, 2: None, 3: None},
        nationality_collected=False,
    )
    spec = build_fill_spec(drawing, _sheet(rows=3))
    assert spec.empty == []
    assert not any(name.endswith("_driver_flag") for name in spec.text)


# ── The assets that fall back ─────────────────────────────────────────────


def test_a_team_image_is_resolved_by_the_team_name_so_a_miss_can_report_it():
    spec = build_fill_spec(_drawing(team_names={1: "Backmarker GP"}), _sheet())
    assert spec.image_data["row_1_team_image"] == ("team", "Backmarker GP")


def test_teams_that_could_not_be_read_remove_the_badge():
    """Where the division's seats could not be read, no row is known to hold no seat: the row
    names no team, and its badge is removed rather than left stale, an image field having nothing
    to empty. A driver known to hold no seat draws the team fallback instead (#713)."""
    drawing = _drawing(team_names=None)
    spec = build_fill_spec(drawing, _sheet())
    assert drawing.entries[0].team_name == ""
    assert "row_1_team_image" in spec.remove


def test_a_round_image_is_resolved_by_its_track_naming_the_round_in_any_report():
    drawing = _drawing(rounds=[RoundHeading(1, "1", "Nowhere Circuit", "Nowhereland")])
    spec = build_fill_spec(drawing, _sheet(rounds=1))
    assert spec.image_data["round_1_flag"] == ("flag", "Nowhereland")


def test_a_round_with_no_track_has_its_image_removed():
    drawing = _drawing(rounds=[RoundHeading(1, "1", None)])
    spec = build_fill_spec(drawing, _sheet(rounds=1))
    assert "round_1_flag" in spec.remove


# ── Where a report goes [IMG-PST-021, IMG-PST-025, IMG-PST-026] ───────────


def test_neither_hook_can_post_into_a_channel_a_driver_reads():
    """A notice must never reach an attendance or RSVP channel [IMG-PST-021]."""
    for module in (image_attendance_post, image_rsvp_post):
        source = inspect.getsource(module)
        assert "channel.send" not in source
        assert "attendance_channel" not in source
        assert "rsvp_channel" not in source


# ── The configured absence is read from the league's own switch ───────────


def test_the_live_sheet_path_reads_the_nationality_switch():
    """Without this the suppression is unreachable in production."""
    source = inspect.getsource(attendance_sheet._sheet_attachment)
    assert "_nationality_collected" in source
    assert "nationality_collected=" in source


def test_the_live_sheet_path_reads_nationalities_through_the_shared_convention():
    """The picture reads nationalities through the shared convention.

    Drivers' names are read once, by the sheet itself, and handed to the picture
    (``test_the_driver_name_is_resolved_by_the_shared_convention_not_a_second_one``).
    """
    source = inspect.getsource(attendance_sheet._sheet_attachment)
    assert "_nationalities" in source


def test_the_seat_lookup_is_empty_for_no_drivers():
    """The picture maps the seat holders the sheet's rows were read from, and reads no seats of
    its own: driver 111 holds a seat in Echo (shorthand ECH), but a sheet listing no drivers
    names no team and keys no badge."""
    from leaguebot.core.models.team import SeatHolder

    holders = [SeatHolder(
        profile_id=1, discord_user_id=111, team_name="Echo", team_key="ECH", is_reserve=False,
    )]
    assert attendance_sheet._seat_teams(holders, []) == ({}, {})
