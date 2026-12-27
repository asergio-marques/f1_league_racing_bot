"""Field resolution: identifier first, layer label as fallback (Constitution XIV.2).

Pure tests — no database, no Discord, no rasteriser.
"""
from __future__ import annotations

import pytest

from leaguebot.image.utils.svg_document import FieldIndex, canvas_of, parse_svg_bytes

SVG_OPEN = (
    '<svg xmlns="http://www.w3.org/2000/svg" '
    'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
    'width="400" height="300">'
)


def build(body: str):
    return parse_svg_bytes((SVG_OPEN + body + "</svg>").encode("utf-8"))


def layer(label: str, node_id: str, inner: str = "") -> str:
    return (
        f'<g inkscape:groupmode="layer" inkscape:label="{label}" id="{node_id}">'
        f"{inner}</g>"
    )


# ── Resolution precedence ─────────────────────────────────────────────────


def test_resolves_by_identifier():
    index = FieldIndex(build('<text id="driver_name">x</text>'))
    element = index.resolve("driver_name")
    assert element is not None
    assert element.get("id") == "driver_name"


def test_resolves_by_layer_label_when_no_such_identifier():
    """The manager set the label; the editor generated the id [IMG-TPL-019]."""
    index = FieldIndex(build(layer("driver_name", "g4821")))
    element = index.resolve("driver_name")
    assert element is not None
    assert element.get("id") == "g4821"


def test_identifier_wins_when_both_exist():
    """Two different nodes, and the identifier is normative [IMG-TPL-020]."""
    index = FieldIndex(
        build('<text id="driver_name">by id</text>' + layer("driver_name", "g99"))
    )
    element = index.resolve("driver_name")
    assert element is not None
    assert element.get("id") == "driver_name"
    assert element.text == "by id"


@pytest.mark.parametrize(
    "name",
    ["driver_name", "", "   ", "row_1_"],
    ids=["unknown", "empty", "blank", "trailing-underscore"],
)
def test_unresolvable_name_returns_none(name):
    """An unknown name, and an odd one, resolve to nothing rather than raising."""
    index = FieldIndex(build('<text id="points">3</text>'))
    assert index.resolve(name) is None


def test_label_on_a_non_layer_group_is_not_an_address():
    """Inkscape writes labels on ordinary objects without the manager choosing them.

    Indexing those would let a field name collide with a shape nobody meant to address.
    """
    index = FieldIndex(
        build('<g inkscape:label="driver_name" id="g1"><rect id="r1"/></g>')
    )
    assert index.resolve("driver_name") is None
    assert index.resolve("g1") is not None  # still reachable by its identifier


def test_label_on_a_non_group_element_is_not_an_address():
    index = FieldIndex(build('<rect inkscape:label="driver_name" id="r2"/>'))
    assert index.resolve("driver_name") is None


def test_declared_unions_identifiers_and_layer_labels():
    """What a catalogue is checked against: every name the template can be addressed by."""
    index = FieldIndex(build('<text id="points">3</text>' + layer("driver_name", "g7")))
    assert index.declared() == {"points", "driver_name", "g7"}


def test_contains_follows_resolve():
    index = FieldIndex(build(layer("driver_name", "g7")))
    assert "driver_name" in index
    assert "missing" not in index


def test_first_of_duplicate_identifiers_wins():
    """A malformed template with a repeated id resolves deterministically."""
    index = FieldIndex(build('<text id="dup">first</text><text id="dup">second</text>'))
    assert index.resolve("dup").text == "first"


# ── Removable groups ──────────────────────────────────────────────────────


def test_group_for_finds_the_wrapper_by_identifier():
    index = FieldIndex(
        build('<g id="sanctions_group"><text id="sanctions">x</text></g>')
    )
    group = index.group_for("sanctions")
    assert group is not None
    assert group.get("id") == "sanctions_group"


def test_group_for_finds_the_wrapper_by_layer_label():
    """A group is addressed on the same terms as any other field."""
    index = FieldIndex(build(layer("sanctions_group", "g55", '<text id="sanctions"/>')))
    group = index.group_for("sanctions")
    assert group is not None
    assert group.get("id") == "g55"


def test_group_for_returns_none_when_no_wrapper_declared():
    index = FieldIndex(build('<text id="sanctions">x</text>'))
    assert index.group_for("sanctions") is None


def test_group_wrapping_a_field_the_catalogue_does_not_name_is_still_found():
    """A template may declare groups beyond those a catalogue names [IMG-TPL-034]."""
    index = FieldIndex(
        build('<g id="league_motto_group"><text id="league_motto">x</text></g>')
    )
    assert index.group_for("league_motto") is not None


def test_nested_groups_are_both_addressable():
    index = FieldIndex(
        build(
            '<g id="outer_group"><g id="inner_group">'
            '<text id="inner">x</text></g></g>'
        )
    )
    assert index.group_for("outer") is not None
    assert index.group_for("inner") is not None


def test_removing_a_group_does_not_change_the_canvas():
    """The gap it leaves stays, so a block that may vanish belongs where one is survivable
    [IMG-TPL-036]."""
    root = build('<g id="sanctions_group"><text id="sanctions">x</text></g>')
    before = canvas_of(root)

    index = FieldIndex(root)
    group = index.group_for("sanctions")
    group.getparent().remove(group)

    assert canvas_of(root) == before


def test_index_must_be_rebuilt_after_a_removal():
    """Documents the contract: a stale index still holds the detached element."""
    root = build('<g id="sanctions_group"><text id="sanctions">x</text></g>')
    index = FieldIndex(root)
    group = index.group_for("sanctions")
    group.getparent().remove(group)

    assert FieldIndex(root).resolve("sanctions") is None


# ══════════════════════════════════════════════════════════════════════════
# Group removal, emptying, and the canvas
# ══════════════════════════════════════════════════════════════════════════

from leaguebot.image.models.image_catalogues import FieldCatalogue, RowSpec  # noqa: E402
from leaguebot.image.services.render.image_render_service import grouped_notice_lines  # noqa: E402
from leaguebot.image.utils.svg_fill import FillSpec, fill  # noqa: E402
from leaguebot.image.utils.svg_document import parse_svg_bytes as _parse  # noqa: E402

FLAG_SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64"/>'


def render(body: str, **spec_kwargs):
    root = build(body)
    result = fill(FillSpec(root=root, image_type="t", **spec_kwargs))
    return result, _parse(result.svg)


def test_emptying_a_field_with_a_group_removes_the_whole_block():
    """The label leaves with the value it introduces [IMG-TPL-033]."""
    result, out = render(
        '<g id="sanctions_group">'
        '<text id="sanctions_label">Sanctions</text>'
        '<text id="sanctions">x</text></g>',
        empty=["sanctions"],
    )
    index = FieldIndex(out)

    assert index.resolve("sanctions_group") is None
    assert index.resolve("sanctions_label") is None
    assert index.resolve("sanctions") is None
    assert result.unresolved == []


def test_emptying_a_field_without_a_group_strands_its_label():
    """The contrast the group convention exists to let an author avoid."""
    result, out = render(
        '<text id="sanctions_label">Sanctions</text><text id="sanctions">x</text>',
        empty=["sanctions"],
    )
    index = FieldIndex(out)

    assert index.resolve("sanctions_label") is not None   # stranded, by design
    assert index.resolve("sanctions") is not None
    assert not (index.resolve("sanctions").text or "")    # emptied, not removed


def test_emptying_raises_a_notice_naming_the_field():
    result, _ = render('<text id="sanctions">x</text>', empty=["sanctions"])

    assert len(result.notices) == 1
    assert result.notices[0].notice_kind == "OPTIONAL_FIELD_EMPTIED"
    assert result.notices[0].field_id == "sanctions"


def test_an_optional_field_on_a_layer_without_one_text_is_named_once():
    """The value has nowhere to go, which is a notice and not a failure. Its line names the field
    once: the list puts it in front, so the sentence does not say it again."""
    result, _ = render(
        layer("sanctions", "g71", '<rect width="1" height="1"/>'),
        text={"sanctions": "5s"},
        catalogue=FieldCatalogue(mandatory=frozenset(), optional=frozenset({"sanctions"})),
    )

    assert result.unresolved == []
    assert grouped_notice_lines(result.notices) == [
        "Field left empty",
        "- `sanctions` — resolves to a layer holding no single <text> element, so nothing was "
        "placed on it",
    ]


def test_a_group_addressed_by_layer_label_is_removed_too():
    _, out = render(
        layer("sanctions_group", "g70", '<text id="sanctions">x</text>'),
        empty=["sanctions"],
    )
    assert FieldIndex(out).resolve("sanctions") is None


def test_removing_a_group_leaves_the_canvas_alone():
    """Stated on the rendered output, not just the tree [IMG-TPL-036]."""
    before, out_before = render('<g id="a_group"><text id="a">x</text></g>')
    after, out_after = render(
        '<g id="a_group"><text id="a">x</text></g>', empty=["a"]
    )
    assert before.canvas == after.canvas == (400, 300)
    assert canvas_of(out_before) == canvas_of(out_after)


def test_nested_groups_leave_together():
    _, out = render(
        '<g id="outer_group"><g id="inner_group">'
        '<text id="inner">x</text></g><text id="outer">y</text></g>',
        empty=["outer"],
    )
    index = FieldIndex(out)
    assert index.resolve("inner") is None
    assert index.resolve("outer") is None


def test_a_field_taken_off_by_its_group_is_not_unresolved():
    """Constitution XIV.3 — removal is not a failure to fill."""
    result, _ = render(
        '<g id="a_group"><text id="a">x</text></g>',
        empty=["a"],
        expected_fields={"a"},
    )
    assert result.unresolved == []


# ── Which bound a field gets is decided by what it declares ───────────────


def test_inline_size_alone_reduces_to_one_line():
    """An `inline-size` with no `max-lines` is a one-line box, and one line is never cut."""
    name = "Bartholomew Fotheringay-Pemberton III"
    result, out = render(
        '<text id="name" style="inline-size:40px;font-size:12px">x</text>',
        text={"name": name},
    )
    kinds = {n.notice_kind for n in result.notices}
    assert "FIELD_REDUCED" in kinds, "40px for that name must pass below the floor"

    element = FieldIndex(out).resolve("name")
    assert element.text == name, "the whole name must be drawn"
    assert "…" not in element.text


def test_shape_inside_without_inline_size_wraps(tmp_path):
    """A shape-inside is meaningless except as a wrap instruction."""
    # `line-height` is declared because a wrapped field without one is a problem and never
    # reaches layout (XIV.5, v4.8.0); the wrap this test pins is unaffected by its value.
    result, out = render(
        '<rect id="box" x="0" y="0" width="120" height="200"/>'
        '<text id="prose" style="shape-inside:url(#box);font-size:10px;line-height:1.2">x</text>',
        text={"prose": "one two three four five six seven eight nine ten eleven"},
    )
    tspans = list(FieldIndex(out).resolve("prose"))
    assert len(tspans) > 1, "a shape-inside field must wrap, not run on one line"


def test_declaring_neither_gives_one_unbounded_line():
    _, out = render(
        '<text id="plain">x</text>',
        text={"plain": "a very long value that nothing bounds at all whatsoever"},
    )
    element = FieldIndex(out).resolve("plain")
    assert len(list(element)) == 0
    assert element.text.startswith("a very long")
    assert "…" not in element.text


# ── Row ids are built, never concatenated by a utility ────────────────────


def test_row_ids_come_from_the_rowspec():
    rows = RowSpec(capacity=3, fields=frozenset({"position", "driver_name"}))
    assert rows.field_id(2, "driver_name") == "row_2_driver_name"
    assert rows.group_id(2) == "row_2_group"
    assert "row_10_position" not in rows.all_field_ids()  # capacity is 3


def _rows(count: int) -> str:
    return "".join(
        f'<g id="row_{i}_group"><text id="row_{i}_position">{i}</text>'
        f'<text id="row_{i}_driver_name">d</text></g>'
        for i in range(1, count + 1)
    )


def test_emptying_a_row_takes_the_whole_row_with_it():
    """`row_3_group` wraps the row, so the row is addressed as `row_3`."""
    _, out = render(_rows(3), empty=["row_3"])
    index = FieldIndex(out)

    assert index.resolve("row_3_position") is None
    assert index.resolve("row_3_driver_name") is None
    assert index.resolve("row_2_driver_name") is not None


def test_emptying_one_field_of_a_row_leaves_the_rest_of_the_row():
    """A field is not its row: `row_3_position` has no `_group` of its own here."""
    _, out = render(_rows(3), empty=["row_3_position"])
    index = FieldIndex(out)

    assert index.resolve("row_3_driver_name") is not None
    assert not (index.resolve("row_3_position").text or "")


def test_unused_rows_are_removed_by_their_groups():
    """Fewer data than slots: the spare rows leave (Constitution XIV.12)."""
    rows = RowSpec(capacity=5, fields=frozenset({"position", "driver_name"}))
    _, out = render(_rows(5), empty=[rows.row_id(i) for i in (4, 5)])
    index = FieldIndex(out)

    assert index.resolve("row_3_position") is not None
    assert index.resolve("row_4_position") is None
    assert index.resolve("row_5_position") is None
