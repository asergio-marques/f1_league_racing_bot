"""The pictures a run posts, kept as files and checked to be whole, and what each was drawn from.

**What a picture says is read from its drawing,** the SVG that the bot hands Inkscape, which is kept beside it
(`inkscape_timer.sh`): the bot fills each blank of a template by its ID, so the drawing holds every value under a
name, `row_3_points`. Nothing of the bot's is asked. How a picture looks is not judged here: it is for whoever looks
at it afterwards.
"""
from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass
from pathlib import Path

from lxml import etree
from PIL import Image

from .fake_discord.messages import Attachment, png_size


@dataclass(frozen=True)
class Canvas:
    """The size of a template. A picture drawn on it may be smaller only where the template can be *cut*, which
    it is after the last row or column that there is something for."""

    width: int
    height: int
    cut_down: bool
    cut_across: bool

    def fits(self, width: int, height: int) -> bool:
        return (
            (width == self.width or (self.cut_across and 0 < width < self.width))
            and (height == self.height or (self.cut_down and 0 < height < self.height))
        )


@dataclass(frozen=True)
class Drawing:
    """What a picture was drawn from, by the ID each part has in its template. What is not shown is left out."""

    #: The words of each text. One that was left blank has none.
    words: dict[str, str]
    #: The name of the file each image is drawn from, without its folder and its ending, or nothing for a blank one.
    images: dict[str, str]
    #: The colour each text is drawn in, where it has one of its own.
    colours: dict[str, str]

    @property
    def rows(self) -> int:
        """How many rows its table has."""
        return len({found[1] for id_ in self.words if (found := re.match(r"row_(\d+)_", id_))})


_HREFS = ("href", "{http://www.w3.org/1999/xlink}href")


def drawing_of(picture: bytes, drawings: Path) -> Drawing | None:
    """The drawing of *picture* among those kept in *drawings*, or None where there is none."""
    path = drawings / f"{hashlib.sha256(picture).hexdigest()}.svg"
    if not path.is_file():
        return None
    words, images, colours = {}, {}, {}
    # The drawing comes from this run's own bot, and is read all the same without anything from outside it.
    root = etree.parse(path, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)).getroot()
    for element in root.iter(etree.Element):
        id_ = element.get("id")
        if id_ is None or any(_is_hidden(each) for each in (element, *element.iterancestors())):
            continue
        kind = etree.QName(element).localname
        if kind in ("text", "tspan"):
            words[id_] = _words(element)
            if colour := element.get("fill") or _style(element).get("fill"):
                colours[id_] = colour
        elif kind == "image":
            href = next((found for each in _HREFS if (found := element.get(each))), "")
            images[id_] = Path(href).stem
    return Drawing(words, images, colours)


def _words(element: etree._Element) -> str:
    """The words of a text. One set in several lines is broken between two words, whose space the break takes."""
    lines = [each for each in element if etree.QName(each).localname == "tspan" and each.get("y") is not None]
    if len(lines) < 2:
        return "".join(element.itertext())
    return " ".join("".join(each.itertext()) for each in lines)


def _style(element: etree._Element) -> dict[str, str]:
    parts = [each.partition(":") for each in (element.get("style") or "").split(";")]
    return {name.strip(): value.strip() for name, _colon, value in parts if name.strip()}


def _is_hidden(element: etree._Element) -> bool:
    style = _style(element)
    return "none" in (element.get("display"), style.get("display")) or "hidden" in (
        element.get("visibility"), style.get("visibility"),
    )


def drawing_times(times: Path) -> tuple[int, float, float]:
    """What `inkscape_timer.sh` wrote down: how often Inkscape ran, for how many seconds it was at work in all, two
    at once counted once, and how long the longest took."""
    if not times.exists():
        return 0, 0.0, 0.0
    spans = sorted((int(line.split()[0]), int(line.split()[1])) for line in times.read_text().splitlines())
    busy, until = 0, 0
    for began, ended in spans:
        busy += max(0, ended - max(began, until))
        until = max(until, ended)
    return len(spans), busy / 1e9, max(ended - began for began, ended in spans) / 1e9


def canvas(templates: Path, template: str) -> Canvas:
    """The size of the pictures drawn from the shipped template called *template*, `calendar` for one."""
    drawing = (templates / f"{template}_template.svg").read_text(encoding="utf-8")
    svg = re.search(r"<svg\b[^>]*>", drawing)
    size = [re.search(rf'\s{side}="(\d+)(?:px)?"', svg[0]) for side in ("width", "height")] if svg else [None]
    if None in size:
        raise ValueError(f"The template {template} does not give its size")
    return Canvas(
        int(size[0][1]), int(size[1][1]), "_vertical_crop_point" in drawing, "_horizontal_crop_point" in drawing,
    )


def keep(attachment: Attachment, path: Path, expected: Canvas) -> list[str]:
    """Write *attachment* to *path*, and say what is wrong with it as a picture drawn on the canvas *expected*."""
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(attachment.data)
    if png_size(attachment.data) == (None, None):
        return [f"{attachment.filename} is not a PNG"]
    try:
        with Image.open(io.BytesIO(attachment.data)) as picture:
            picture.load()
            shades = picture.convert("RGB").getextrema()
    except (OSError, ValueError, SyntaxError) as error:
        return [f"{attachment.filename} is broken: {error}"]
    wrong = []
    if not expected.fits(*picture.size):
        wrong.append(f"{attachment.filename} is {picture.size}, which its template does not come to: {expected}")
    if all(darkest == lightest for darkest, lightest in shades):
        wrong.append(f"{attachment.filename} is all one colour")
    return wrong
