"""Where a cancellation overlay is drawn is checked, not only that it exists (#175, #814).

The calendar veils a round's card; the three grid types (the drivers' and constructors'
standings and the attendance sheet) may veil a round's heading, and where they do the same four
rules judge it, the crop point read across rather than down.

The render keeps the overlay or removes it and does nothing else to it — it never moves it,
resizes it or restacks it. So a veil drawn under the round's text, left at another round's
coordinates after a copy, or below the cut renders perfectly in every check a template author
runs, and shows itself for the first time in a league's channel the day a round is cancelled.

Each rule here is either read off the tree — document order, which group a node sits in — or
compares the overlay against the fields of its **own** round, which share whatever transform
their group carries. Nothing depends on resolving a transform, because nothing in the codebase
can, and a template authored in a graphical editor would otherwise be refused for being drawn
the ordinary way.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from lxml import etree

SVG_NS = "http://www.w3.org/2000/svg"
TEMPLATES = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"
PACKAGED = TEMPLATES / "calendar_template.svg"

#: The image types whose round headings a cancellation overlay may veil.
GRIDS = ("standings_drivers_template", "standings_constructors_template", "attendance_template")

RENAMED = "#814: the placement check is still calendar_overlay_faults_of, for the calendar alone"
NOT_ON_GRIDS = "#814: where a grid template draws a cancellation overlay is not judged"


def _check(root, template_key: str) -> list[str]:
    """The placement check, imported here so that the file collects before it is renamed."""
    from leaguebot.image.services.validity.image_validity_service import (
        cancellation_overlay_faults_of,
    )

    return cancellation_overlay_faults_of(root, template_key)

#: One round's card: the fields a round draws, and where this fixture puts them.
FIELDS = ("number", "country_name", "race_name", "date")
CARD_W, CARD_H, ROW_H = 600.0, 100.0, 140.0


def _template(
    rounds: int = 2,
    *,
    group: bool = True,
    overlay_first: bool = False,
    overlay_outside: bool = False,
    overlay_below_crop: bool = False,
    overlay_box: tuple[float, float, float, float] | None = None,
    overlay_measurable: bool = True,
    abreast: bool = False,
):
    """A calendar template, correct unless a keyword asks for one fault.

    *abreast* lays two rounds to a row, as the packaged template does, which is the layout in
    which a veil copied from the round beside it is a real mistake rather than a contrived one.
    """
    root = etree.Element(f"{{{SVG_NS}}}svg")
    root.set("width", "1300")
    root.set("height", str(ROW_H * rounds))
    etree.SubElement(root, f"{{{SVG_NS}}}text").set("id", "division_name")

    for ordinal in range(1, rounds + 1):
        if abreast:
            left = 40.0 + ((ordinal - 1) % 2) * 640.0
            top = 20.0 + ((ordinal - 1) // 2) * ROW_H
            crop_y = 20.0 + (((ordinal - 1) // 2) + 1) * ROW_H
        else:
            left, top = 40.0, 20.0 + (ordinal - 1) * ROW_H
            crop_y = 20.0 + ordinal * ROW_H

        container = root
        if group:
            container = etree.SubElement(root, f"{{{SVG_NS}}}g")
            container.set("id", f"round_{ordinal}_group")

        def _overlay(into):
            node = etree.SubElement(into, f"{{{SVG_NS}}}g")
            node.set("id", f"round_{ordinal}_cancelled")
            if not overlay_measurable:
                etree.SubElement(node, f"{{{SVG_NS}}}path").set("d", "M0 0 L1 1")
                return node
            box = overlay_box or (left, top, CARD_W, CARD_H)
            veil = etree.SubElement(node, f"{{{SVG_NS}}}rect")
            for name, value in zip(("x", "y", "width", "height"), box):
                veil.set(name, str(value))
            return node

        if overlay_first:
            _overlay(container)

        for position, suffix in enumerate(FIELDS):
            child = etree.SubElement(container, f"{{{SVG_NS}}}text")
            child.set("id", f"round_{ordinal}_{suffix}")
            child.set("x", str(left + 20.0 + position))
            child.set("y", str(top + 40.0))

        crop = etree.SubElement(container, f"{{{SVG_NS}}}rect")
        crop.set("id", f"round_{ordinal}_vertical_crop_point")
        crop.set("x", str(left))
        crop.set("y", str(crop_y))

        if not overlay_first:
            if overlay_below_crop:
                node = _overlay(container)
                node[0].set("y", str(crop_y + 5.0))
            elif overlay_outside:
                _overlay(root)
            else:
                _overlay(container)

    return root


def _faults(root) -> list[str]:
    return _check(root, "calendar_template")


# ── The template drawn correctly ──────────────────────────────────────────


@pytest.mark.xfail(strict=True, reason=RENAMED)
@pytest.mark.parametrize("abreast", [False, True])
def test_an_overlay_drawn_as_the_docs_say_passes(abreast):
    assert _faults(_template(4, abreast=abreast)) == []


@pytest.mark.xfail(strict=True, reason=RENAMED)
def test_a_template_without_round_groups_is_judged_on_the_other_rules():
    """The group is optional, so its absence is not a fault and must not skip the rest."""
    assert _faults(_template(2, group=False)) == []
    assert _faults(_template(2, group=False, overlay_first=True))


@pytest.mark.xfail(strict=True, reason=RENAMED)
def test_the_packaged_calendar_draws_every_overlay_where_it_belongs():
    root = etree.parse(str(PACKAGED)).getroot()
    assert _faults(root) == []


@pytest.mark.xfail(strict=True, reason=RENAMED)
def test_nothing_is_checked_on_another_image_type():
    """Only the calendar declares the field; another type's template is not its business."""
    assert _check(_template(2, overlay_first=True), "lineup_template") == []


# ── One rule at a time ────────────────────────────────────────────────────


@pytest.mark.xfail(strict=True, reason=RENAMED)
def test_an_overlay_drawn_before_its_round_is_refused():
    faults = _faults(_template(2, overlay_first=True))
    assert len(faults) == 2
    assert "`round_1_cancelled` is drawn before" in faults[0]
    assert "Draw it last of its round" in faults[0]


@pytest.mark.xfail(strict=True, reason=RENAMED)
def test_an_overlay_outside_its_round_group_is_refused():
    faults = _faults(_template(2, overlay_outside=True))
    assert "outside `round_1_group`" in faults[0]


@pytest.mark.xfail(strict=True, reason=RENAMED)
def test_an_overlay_at_or_below_the_crop_point_is_refused():
    faults = _faults(_template(2, overlay_below_crop=True))
    assert "at or below `round_1_vertical_crop_point`" in faults[0]


@pytest.mark.xfail(strict=True, reason=RENAMED)
def test_an_overlay_left_at_another_round_s_position_is_refused():
    """The copy an author makes when they fill in the rest of the rounds: the id is right,
    the coordinates are the round they copied from. Two abreast, so it is the card beside it."""
    root = _template(2, abreast=True)
    veil = root.find(f".//*[@id='round_2_cancelled']")[0]
    veil.set("x", "40")  # round 1's column

    faults = _faults(root)

    assert len(faults) == 1
    assert "`round_2_cancelled` does not cover `round_2_country_name`" in faults[0]
    assert "copied from another round" in faults[0]


@pytest.mark.xfail(strict=True, reason=RENAMED)
def test_an_overlay_too_small_to_veil_its_card_is_refused():
    faults = _faults(_template(1, overlay_box=(40.0, 20.0, 5.0, 5.0)))
    assert "does not cover" in faults[0]


@pytest.mark.xfail(strict=True, reason=RENAMED)
def test_an_overlay_that_declares_no_box_is_not_measured():
    """A veil drawn as paths declares no box. Refusing it would be a rule about how it is
    drawn rather than where, so the covering rule is skipped and the rest still apply."""
    assert _faults(_template(2, overlay_measurable=False)) == []
    assert _faults(_template(2, overlay_measurable=False, overlay_first=True))


@pytest.mark.xfail(strict=True, reason=RENAMED)
def test_a_round_whose_overlay_is_missing_is_left_to_the_catalogue():
    """Absence is the mandatory-field report's to make; this one says nothing about it."""
    root = _template(2)
    overlay = root.find(f".//*[@id='round_2_cancelled']")
    overlay.getparent().remove(overlay)

    assert _faults(root) == []


# ── Drawn the ways a graphical editor draws things ────────────────────────


INKSCAPE_NS = "http://www.inkscape.org/namespaces/inkscape"


@pytest.mark.xfail(strict=True, reason=RENAMED)
def test_an_overlay_declared_as_an_inkscape_layer_is_read(tmp_path):
    """Inkscape names a layer by `inkscape:label`, which is how the bot addresses one. An
    overlay drawn that way must be judged, not passed over for carrying no id."""
    root = _template(1)
    overlay = root.find(".//*[@id='round_1_cancelled']")
    del overlay.attrib["id"]
    overlay.set(f"{{{INKSCAPE_NS}}}label", "round_1_cancelled")
    overlay.set(f"{{{INKSCAPE_NS}}}groupmode", "layer")
    # Move it to the head of its group: the fault the first rule exists to catch.
    group = overlay.getparent()
    group.remove(overlay)
    group.insert(0, overlay)

    faults = _faults(root)

    assert len(faults) == 1
    assert "drawn before" in faults[0]


@pytest.mark.xfail(strict=True, reason=RENAMED)
def test_a_round_group_carrying_a_transform_is_not_refused_for_it():
    """An editor commonly wraps a round in a transformed group. The overlay and the fields
    share that transform, so the comparison holds and nothing here resolves it."""
    root = _template(2)
    for ordinal in (1, 2):
        root.find(f".//*[@id='round_{ordinal}_group']").set("transform", "translate(120,64)")

    assert _faults(root) == []


@pytest.mark.xfail(strict=True, reason=RENAMED)
def test_an_overlay_nested_deeper_in_its_round_group_is_inside_it():
    """A veil drawn as a panel and a word inside a group of its own is still in the round."""
    root = _template(1)
    group = root.find(".//*[@id='round_1_group']")
    overlay = root.find(".//*[@id='round_1_cancelled']")
    group.remove(overlay)
    wrapper = etree.SubElement(group, f"{{{SVG_NS}}}g")
    wrapper.append(overlay)

    assert _faults(root) == []


# ── The grid types: a round's heading, cut across rather than down ─────────


#: One round's heading on a grid: its column's width, and where this fixture draws it.
COLUMN_W, HEADING_TOP, HEADING_H = 110.0, 252.0, 56.0


def _grid(
    rounds: int = 2,
    *,
    overlay: bool = True,
    overlay_first: bool = False,
    overlay_outside: bool = False,
    overlay_right_of_crop: bool = False,
):
    """A grid's round headings, correct unless a keyword asks for one fault.

    Each round is drawn as the packaged grids draw it: a group holding the round's number, its
    flag and the point its column is cut at, with the veil last over the number and the flag.
    """
    root = etree.Element(f"{{{SVG_NS}}}svg")
    root.set("width", "1920")
    root.set("height", "1080")
    etree.SubElement(root, f"{{{SVG_NS}}}text").set("id", "division_name")

    for ordinal in range(1, rounds + 1):
        left = 460.0 + (ordinal - 1) * COLUMN_W
        group = etree.SubElement(root, f"{{{SVG_NS}}}g")
        group.set("id", f"round_{ordinal}_group")

        def _overlay(into, x=left):
            node = etree.SubElement(into, f"{{{SVG_NS}}}g")
            node.set("id", f"round_{ordinal}_cancelled")
            veil = etree.SubElement(node, f"{{{SVG_NS}}}rect")
            for name, value in zip(
                ("x", "y", "width", "height"), (x, HEADING_TOP, COLUMN_W - 2.0, HEADING_H)
            ):
                veil.set(name, str(value))
            return node

        if overlay and overlay_first:
            _overlay(group)

        number = etree.SubElement(group, f"{{{SVG_NS}}}text")
        number.set("id", f"round_{ordinal}_number")
        number.set("x", str(left + 55.0))
        number.set("y", "278")
        flag = etree.SubElement(group, f"{{{SVG_NS}}}image")
        flag.set("id", f"round_{ordinal}_flag")
        for name, value in zip(("x", "y", "width", "height"), (left + 45.0, 289.0, 20.0, 13.0)):
            flag.set(name, str(value))
        crop = etree.SubElement(group, f"{{{SVG_NS}}}rect")
        crop.set("id", f"round_{ordinal}_horizontal_crop_point")
        crop.set("x", str(left + COLUMN_W))
        crop.set("y", str(HEADING_TOP))

        if overlay and not overlay_first:
            if overlay_outside:
                _overlay(root)
            elif overlay_right_of_crop:
                _overlay(group, x=left + COLUMN_W + 5.0)
            else:
                _overlay(group)

    return root


@pytest.mark.xfail(strict=True, reason=NOT_ON_GRIDS)
@pytest.mark.parametrize("template_key", GRIDS)
def test_a_grid_overlay_drawn_before_its_heading_is_refused(template_key):
    faults = _check(_grid(2, overlay_first=True), template_key)

    assert len(faults) == 2
    assert "`round_1_cancelled` is drawn before" in faults[0]
    assert "Draw it last of its round" in faults[0]


@pytest.mark.xfail(strict=True, reason=NOT_ON_GRIDS)
@pytest.mark.parametrize("template_key", GRIDS)
def test_a_grid_overlay_outside_its_round_group_is_refused(template_key):
    faults = _check(_grid(2, overlay_outside=True), template_key)

    assert len(faults) == 2
    assert "outside `round_1_group`" in faults[0]


@pytest.mark.xfail(strict=True, reason=NOT_ON_GRIDS)
@pytest.mark.parametrize("template_key", GRIDS)
def test_a_grid_overlay_at_or_right_of_its_crop_point_is_refused(template_key):
    faults = _check(_grid(2, overlay_right_of_crop=True), template_key)

    assert len(faults) == 2
    assert "at or right of `round_1_horizontal_crop_point`" in faults[0]
    assert "Draw it left of that point" in faults[0]


@pytest.mark.xfail(strict=True, reason=NOT_ON_GRIDS)
@pytest.mark.parametrize("template_key", GRIDS)
def test_a_grid_overlay_not_covering_its_heading_is_refused(template_key):
    """The copy an author makes along the header: round 2's veil left over round 1's column."""
    root = _grid(2)
    veil = root.find(".//*[@id='round_2_cancelled']")[0]
    veil.set("x", "460")  # round 1's column

    faults = _check(root, template_key)

    assert len(faults) == 1
    assert "`round_2_cancelled` does not cover `round_2_" in faults[0]
    assert "copied from another round" in faults[0]


@pytest.mark.xfail(strict=True, reason=NOT_ON_GRIDS)
@pytest.mark.parametrize("template_key", GRIDS)
def test_a_grid_template_declaring_no_overlay_is_not_faulted(template_key):
    """The overlay is optional on a grid: a template drawing none is drawn as it always was.
    One drawing it as the packaged grids do is not faulted either, so each refusal above is the
    fault it names and not the fixture's."""
    assert _check(_grid(3, overlay=False), template_key) == []
    assert _check(_grid(3), template_key) == []


@pytest.mark.xfail(strict=True, reason=NOT_ON_GRIDS)
@pytest.mark.parametrize("template_key", GRIDS)
def test_the_packaged_grid_templates_draw_every_overlay_where_they_belong(template_key):
    root = etree.parse(str(TEMPLATES / f"{template_key}.svg")).getroot()
    assert _check(root, template_key) == []
