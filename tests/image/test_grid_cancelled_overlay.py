"""The cancelled-round overlay of the packaged grid templates, verified on the PNG (#814).

A round called off keeps its column on the drivers' and constructors' standings and on the
attendance sheet, and its heading is veiled by its ``round_<z>_cancelled`` overlay; a round
still to be raced loses the overlay and is drawn exactly as it was before any overlay was
drawn. Read from the rasterised picture rather than the SVG, which is where a veil drawn
beneath the heading instead of over it would show (XIV.14).

What the veil looks like is the template's to decide, so nothing here pins a colour: only
that the cancelled heading's flag is drawn over, and that nothing else is.
"""
from __future__ import annotations

import copy
import dataclasses
from pathlib import Path

import pytest
from lxml import etree

DEFAULTS = Path(__file__).resolve().parents[2] / "resources" / "defaults"
TEMPLATES = DEFAULTS / "templates"
#: The packaged asset folders, tracked and identical on every host; the league's own are
#: gitignored and hold whatever this machine carries.
DIRECTORIES = {
    "flag": DEFAULTS / "flags",
    "team": DEFAULTS / "teams",
    "marker": DEFAULTS / "markers",
}
GRIDS = (
    "attendance_template",
    "standings_constructors_template",
    "standings_drivers_template",
)


class _Team:
    def __init__(self, name: str, reserve: bool = False) -> None:
        self.name, self.is_reserve = name, reserve


TEAMS = [_Team("Alpha"), _Team("Bravo"), _Team("Charlie"), _Team("Reserve", True)]


def _filled(key: str, root, *, cancelled: bool) -> bytes:
    """The sample drawing of *key* over two rounds, round 2 called off where *cancelled*.

    The fill edits the document it is handed, so each picture is drawn on a copy of *root*."""
    root = copy.deepcopy(root)
    from tests.support.image_sample_data import build_attendance_drawing, build_standings_drawing

    if key == "attendance_template":
        from leaguebot.image.services.aspects.image_attendance_service import (
            RoundHeading,
            build_fill_spec,
        )

        drawing = build_attendance_drawing(root, TEAMS)
    else:
        from leaguebot.image.services.aspects.image_standings_service import (
            RoundHeading,
            build_fill_spec,
        )

        drawing = build_standings_drawing(root, key, TEAMS)

    headings = [
        RoundHeading(ordinal=1, number="1", country="United Kingdom", cancelled=False),
        RoundHeading(ordinal=2, number="2", country="Belgium", cancelled=cancelled),
    ]
    if key == "attendance_template":
        # The sample sheet stands after its third round; only its first two are compared.
        headings += [
            dataclasses.replace(heading, cancelled=False) for heading in drawing.rounds[2:]
        ]
    drawing = dataclasses.replace(drawing, rounds=headings)

    from leaguebot.image.utils.svg_fill import fill

    result = fill(build_fill_spec(drawing, root, asset_directories=DIRECTORIES))
    return result.svg


def _png(svg: bytes, destination: Path):
    from PIL import Image

    from leaguebot.image.services.render.image_render_service import rasterise
    from leaguebot.image.utils.svg_document import canvas_of

    rasterise(svg, destination, canvas_of(etree.fromstring(svg)))
    return Image.open(destination).convert("RGB")


def _flag_box(root, ordinal: int) -> tuple[int, int, int, int]:
    """The inside of round *ordinal*'s flag slot, kept clear of its letterboxed edges."""
    flag = root.xpath(f'//*[@id="round_{ordinal}_flag"]')[0]
    left, top = float(flag.get("x")), float(flag.get("y"))
    width, height = float(flag.get("width")), float(flag.get("height"))
    return (int(left) + 3, int(top) + 3, int(left + width) - 3, int(top + height) - 3)


def _heading_box(root, ordinal: int) -> tuple[int, int, int, int]:
    """Round *ordinal*'s number and flag, with a margin round them."""
    number = root.xpath(f'//*[@id="round_{ordinal}_number"]')[0]
    flag = root.xpath(f'//*[@id="round_{ordinal}_flag"]')[0]
    left, top = float(flag.get("x")), float(flag.get("y"))
    width, height = float(flag.get("width")), float(flag.get("height"))
    return (
        int(left) - 8,
        int(float(number.get("y"))) - 18,
        int(left + width) + 8,
        int(top + height) + 2,
    )


def _changed_share(first, second, box) -> float:
    """The share of *box*'s pixels drawn plainly differently in the two pictures."""
    before, after = first.crop(box).getdata(), second.crop(box).getdata()
    changed = sum(
        1 for a, b in zip(before, after) if max(abs(x - y) for x, y in zip(a, b)) > 32
    )
    return changed / len(before)


@pytest.mark.rasteriser
@pytest.mark.xfail(
    strict=True,
    reason="#814: the shipped grid templates draw no cancellation overlay, and a round "
    "heading cannot be marked cancelled yet",
)
@pytest.mark.parametrize("key", GRIDS)
def test_a_cancelled_round_is_veiled_and_a_live_one_is_drawn_as_before(key, tmp_path):
    """Each shipped grid drawn three times from its sample, over rounds 1 and 2: both live; round
    2 called off; and both live on the template stripped of every overlay. The two live pictures
    are identical, the live round's heading is the same whether round 2 is called off or not, and
    round 2's flag is drawn over once it is."""
    path = TEMPLATES / f"{key}.svg"
    root = etree.parse(str(path)).getroot()
    overlays = [
        element
        for element in root.iter()
        if (element.get("id") or "").startswith("round_")
        and (element.get("id") or "").endswith("_cancelled")
    ]
    assert root.xpath('//*[@id="round_2_cancelled"]'), f"{key} draws no round_2_cancelled"

    stripped = etree.parse(str(path)).getroot()
    for element in list(stripped.iter()):
        if element.get("id") in {overlay.get("id") for overlay in overlays}:
            element.getparent().remove(element)

    live = _png(_filled(key, root, cancelled=False), tmp_path / "live.png")
    called_off = _png(_filled(key, root, cancelled=True), tmp_path / "cancelled.png")
    bare = _png(_filled(key, stripped, cancelled=False), tmp_path / "bare.png")

    # A live round loses its overlay: the picture is the one the template drew before it had any.
    assert live.tobytes() == bare.tobytes()
    # The veil reaches no other round's heading.
    assert _changed_share(live, called_off, _heading_box(root, 1)) == 0
    # And it is drawn over its own heading, not beneath it: the flag it covers is changed.
    assert _changed_share(live, called_off, _flag_box(root, 2)) > 0.5
