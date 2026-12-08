"""The verdict field catalogue — T010, T012.

Written against specs/043-verdicts-image-generation/contracts/verdicts-catalogue.md and
Constitution XIV.2, XIV.3, XIV.10, XIV.11 and XIV.13.

The verdict is the module's simplest catalogue: one template serving three kinds of
verdict, told apart by the text on three fields, and declaring **no collection at all**. Only
the weather mystery notice had reached that before it.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from leaguebot.image.models.image_catalogues import (
    DIVISION_LOGO_ASSET,
    DIVISION_LOGO_FIELD,
    CATALOGUES,
    catalogue_for,
    sibling_fields_declared,
)
from leaguebot.image.utils.svg_document import FieldIndex, parse_svg_bytes

KEY = "verdicts_template"

TEMPLATE = (
    Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates" / "verdicts_template.svg"
)

EXPECTED_MANDATORY = {
    "division_name",
    "round_number",
    "session_name",
    "verdict_stage",
    "driver_name",
    "penalty",
    "description",
    "justification",
}

EXPECTED_OPTIONAL = {
    "season_number",
    "season_number_group",
    "division_tier",
    "division_tier_group",
    "race_name",
    "team_name",
    "team_name_group",
    "session_name_group",
    "driver_flag",
    "team_image",
    # The footer's name for the kind of card (#731); optional, so a league template without
    # it still draws.
    "verdict_kind",
    # Every catalogue admits one (2026-09-02). No template the bot ships declares the slot.
    DIVISION_LOGO_FIELD,
}


def _catalogue():
    return catalogue_for(KEY)


# ── The shape ─────────────────────────────────────────────────────────────


def test_the_catalogue_is_registered_and_not_empty():
    assert KEY in CATALOGUES
    assert not _catalogue().is_empty, "an empty catalogue would be skipped by Layer 2"


def test_mandatory_fields_are_exactly_the_eight_declared():
    assert set(_catalogue().mandatory) == EXPECTED_MANDATORY


@pytest.mark.xfail(strict=True, reason="#731: the catalogue declares no verdict_kind field")
def test_optional_fields_are_exactly_those_declared():
    assert set(_catalogue().optional) == EXPECTED_OPTIONAL


def test_session_name_is_mandatory():
    """Every kind of verdict draws a session line, a sanction's reading "Round" (#731)."""
    assert "session_name" in _catalogue().mandatory
    assert "session_name" not in _catalogue().optional


def test_the_two_image_fields_name_their_asset_classes():
    # `division_logo` is on every catalogue (2026-09-02); the two named here are the
    # verdict graphic's own.
    assert _catalogue().assets == {
        "driver_flag": "flag",
        "team_image": "team",
        DIVISION_LOGO_FIELD: DIVISION_LOGO_ASSET,
    }


def test_no_collection_of_any_kind_is_declared():
    """The second catalogue of the module to declare none, after the mystery notice."""
    catalogue = _catalogue()
    assert catalogue.rows is None
    assert catalogue.columns is None
    assert catalogue.singleton is None


def test_every_id_is_flat_and_carries_no_discriminator():
    """A discriminator in a verdicts id means a template authored against another type."""
    for field_id in set(_catalogue().mandatory) | set(_catalogue().optional):
        parts = field_id.split("_")
        assert not any(part.isdigit() for part in parts), field_id


def test_the_catalogue_declares_nothing_it_was_told_not_to_draw():
    """No track image, country, date, session result, points, lifecycle or steward."""
    declared = set(_catalogue().mandatory) | set(_catalogue().optional)
    for forbidden in (
        "track_image",
        "track_name",
        "country_name",
        "round_date",
        "result_status",
        "points",
        "steward_name",
    ):
        assert forbidden not in declared


# ── The shipped template answers to it ────────────────────────────────────


def _shipped_root():
    if not TEMPLATE.is_file():
        pytest.skip("the packaged verdicts template is not present")
    return parse_svg_bytes(TEMPLATE.read_bytes())


def test_the_shipped_template_declares_every_mandatory_field():
    """The packaged template and the catalogue must not drift apart."""
    index = FieldIndex(_shipped_root())
    missing = sorted(
        name for name in _catalogue().all_mandatory_ids() if index.resolve(name) is None
    )
    assert missing == []


def test_the_shipped_template_declares_no_sibling_field():
    index = FieldIndex(_shipped_root())
    assert sibling_fields_declared(KEY, index.declared()) == []


def _text_outside(element, skip) -> str:
    """The text *element* carries, less that of the *skip* element and its descendants."""
    if element is skip:
        return ""
    parts = [element.text or ""]
    for child in element:
        if not isinstance(child.tag, str):
            parts.append(child.tail or "")
            continue
        parts.append(_text_outside(child, skip))
        parts.append(child.tail or "")
    return "".join(parts)


@pytest.mark.xfail(strict=True, reason="#731: the shipped footer is fixed text, not a field")
def test_the_shipped_template_draws_its_footer_from_the_kind_field():
    """The footer names the kind of card from a field, never from fixed text (#731)."""
    root = _shipped_root()
    field = FieldIndex(root).resolve("verdict_kind")
    assert field is not None

    for element in root.iter("{http://www.w3.org/2000/svg}text"):
        fixed = _text_outside(element, field)
        assert "stewards' verdict" not in fixed.casefold(), fixed


def test_the_shipped_template_declares_two_wrapped_fields_with_leading():
    """description and justification wrap; a wrapped field with no leading is fatal."""
    from leaguebot.image.utils.svg_document import computed_style, stylesheet  # noqa: PLC0415

    root = _shipped_root()
    rules = stylesheet(root)
    index = FieldIndex(root)

    wrapped = []
    for field_id in set(_catalogue().mandatory) | set(_catalogue().optional):
        element = index.resolve(field_id)
        if element is None:
            continue
        style = computed_style(element, rules)
        if "shape-inside" in style:
            wrapped.append(field_id)
            assert style.get("line-height"), f"{field_id} wraps but declares no leading"

    assert set(wrapped) == {"description", "justification"}
