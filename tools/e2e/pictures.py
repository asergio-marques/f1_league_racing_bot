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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from lxml import etree
from PIL import Image

from .fake_discord.messages import Attachment, png_size


@dataclass(frozen=True)
class Canvas:
    """The size of a template, and where it is cut *down* and *across*: after the last of its rows or columns that
    there is something for. Each cut has the size left, by what is drawn last, `row` and 7 for one."""

    width: int
    height: int
    down: dict[tuple[str, int], int]
    across: dict[tuple[str, int], int]

    def size_of(self, drawing: Drawing) -> tuple[int, int]:
        """The size of the picture made of *drawing*."""
        last: dict[str, int] = {}
        for id_, words in dict.items(drawing.words):
            if words and (found := re.match(r"([a-z]+)_(\d+)_", id_)):
                last[found[1]] = max(last.get(found[1], 0), int(found[2]))
        width, height = (
            next((cuts[each] for each in last.items() if each in cuts), whole)
            for cuts, whole in ((self.across, self.width), (self.down, self.height))
        )
        return width, height


class Read(dict[str, str]):
    """What a drawing holds by ID, which knows what of it has been asked for."""

    def __init__(self, held: dict[str, str]) -> None:
        super().__init__(held)
        self.asked: set[str] = set()

    def get(self, id_: str, default: Any = None) -> Any:  # type: ignore[override]
        self.asked.add(id_)
        return super().get(id_, default)

    def __getitem__(self, id_: str) -> str:
        self.asked.add(id_)
        return super().__getitem__(id_)


@dataclass(frozen=True)
class Drawing:
    """What a picture was drawn from, by the ID each part has in its template. What is not shown is left out."""

    #: The words of each text. One that was left blank has none.
    words: Read
    #: The name of the file each image is drawn from, without its folder and its ending, or nothing for a blank one.
    images: Read
    #: The images whose file is not there, by ID, and the file.
    missing: dict[str, str]
    #: The colour each text is drawn in, where it has one of its own.
    colours: dict[str, str]
    #: The numbers of the rounds that are covered as called off.
    called_off: frozenset[int]
    #: Where the middle of each image is, by ID.
    middles: dict[str, tuple[float, float]]
    #: The picture itself.
    picture: Image.Image = field(repr=False)
    #: Whether any check has asked for them.
    _asked: set[str] = field(default_factory=set)

    @property
    def rows(self) -> int:
        """How many rows its table has."""
        return len({found[1] for id_ in self.words if (found := re.match(r"row_(\d+)_", id_))})

    def veiled(self, round_: int) -> bool:
        """Whether the round of that number is covered as called off."""
        self._asked.add("called off")
        return round_ in self.called_off

    def colour_at(self, x: float, y: float) -> str:
        """The colour of the picture at that point, `#00C853` for one, as whoever looks at it sees it."""
        return "#{:02X}{:02X}{:02X}".format(*self.picture.getpixel((int(x), int(y))))

    def images_in(self, *colours: str) -> set[str]:
        """The IDs of the images whose middle is in one of *colours*."""
        return {id_ for id_, middle in self.middles.items() if self.colour_at(*middle) in colours}

    def unasked(self) -> list[str]:
        """What the picture shows that no check has asked for: its words, and the images that are artwork the bot
        chooses between. What stands in for artwork the league did not supply is for the notices to tell."""
        words = [f"{id_}: {held!r}" for id_, held in self.words.items() if held and id_ not in self.words.asked]
        if self.called_off and not self._asked:
            words.append(f"the rounds {sorted(self.called_off)} covered as called off")
        return words + [
            f"{id_}: the image {held}" for id_, held in self.images.items()
            if held not in ("", "fallback") and id_ not in self.images.asked
        ]


_HREFS = ("href", "{http://www.w3.org/1999/xlink}href")


def drawing_of(picture: bytes, drawings: Path) -> Drawing | None:
    """The drawing of *picture* among those kept in *drawings*, or None where there is none."""
    path = drawings / f"{hashlib.sha256(picture).hexdigest()}.svg"
    if not path.is_file():
        return None
    words, images, missing, colours, middles, called_off = {}, {}, {}, {}, {}, set()
    with Image.open(io.BytesIO(picture)) as opened:
        looks = opened.convert("RGB")
    # The drawing comes from this run's own bot, and is read all the same without anything from outside it.
    root = etree.parse(path, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)).getroot()
    size = float(root.get("width", "inf").removesuffix("px")), float(root.get("height", "inf").removesuffix("px"))
    for element in root.iter(etree.Element):
        id_ = element.get("id")
        if id_ is None or any(_is_hidden(each) or _is_cut_off(each, *size) for each in (element, *element.iterancestors())):
            continue
        kind = etree.QName(element).localname
        if kind in ("text", "tspan"):
            words[id_] = _words(element)
            if colour := element.get("fill") or _style(element).get("fill"):
                colours[id_] = colour
        elif kind == "image":
            href = next((found for each in _HREFS if (found := element.get(each))), "")
            images[id_] = Path(href).stem
            if href:
                x, y, width, height = (float(element.get(each, "0")) for each in ("x", "y", "width", "height"))
                along, down = _moved(element)
                middle = x + along + width / 2, y + down + height / 2
                if middle[0] < looks.width and middle[1] < looks.height:
                    middles[id_] = middle
            link = urlsplit(href)
            if href and link.scheme != "data" and not (link.scheme == "file" and Path(unquote(link.path)).is_file()):
                missing[id_] = href
        elif kind == "g" and (found := re.fullmatch(r"round_(\d+)_cancelled", id_)):
            called_off.add(int(found[1]))
    # The rounds a calendar has not are cut off, covers and all, and only their words tell it.
    return Drawing(Read(words), Read(images), missing, colours, frozenset(
        each for each in called_off if f"round_{each}_number" in words
    ), middles, looks)


def _words(element: etree._Element) -> str:
    """The words of a text. One set in several lines is broken between two words, whose space the break takes."""
    lines = [each for each in element if etree.QName(each).localname == "tspan" and each.get("y") is not None]
    if len(lines) < 2:
        return "".join(element.itertext())
    return " ".join("".join(each.itertext()) for each in lines)


def _style(element: etree._Element) -> dict[str, str]:
    parts = [each.partition(":") for each in (element.get("style") or "").split(";")]
    return {name.strip(): value.strip() for name, _colon, value in parts if name.strip()}


def _moved(element: etree._Element) -> tuple[float, float]:
    """How far *element* is moved across and down from where it says it is."""
    moved = 0.0, 0.0
    for each in (element, *element.iterancestors()):
        if by := re.fullmatch(r"translate\((-?[\d.]+),(-?[\d.]+)\)", each.get("transform", "")):
            moved = moved[0] + float(by[1]), moved[1] + float(by[2])
    return moved


def _is_cut_off(element: etree._Element, width: float, height: float) -> bool:
    """Whether *element* begins beyond the edge the drawing was cut to, where a calendar leaves the rounds it has not."""
    moved = _moved(element)
    return any(
        (at := element.get(name)) is not None and re.fullmatch(r"-?[\d.]+", at) is not None and float(at) + by >= edge
        for name, by, edge in (("x", moved[0], width), ("y", moved[1], height))
    )


def _is_hidden(element: etree._Element) -> bool:
    style = _style(element)

    def of(name: str) -> str | None:
        return style.get(name) or element.get(name)
    faint = any(re.fullmatch(r"0*\.?0*%?", of(name) or "1") for name in ("opacity", "fill-opacity"))
    unfilled = of("fill") == "none" and etree.QName(element).localname in ("text", "tspan")
    return of("display") == "none" or of("visibility") == "hidden" or faint or unfilled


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
    down, across = {}, {}
    for point in re.finditer(r'<rect id="([a-z]+)_(\d+)_(vertical|horizontal)_crop_point"([^>]*)>', drawing):
        x, y, width, height = (int(re.search(rf'\s{each}="(\d+)"', point[4])[1]) for each in ("x", "y", "width", "height"))
        (down if point[3] == "vertical" else across)[point[1], int(point[2])] = (
            y + height if point[3] == "vertical" else x + width
        )
    return Canvas(int(size[0][1]), int(size[1][1]), down, across)


def keep(attachment: Attachment, path: Path, expected: Canvas, drawing: Drawing | None) -> list[str]:
    """Write *attachment* to *path*, and say what is wrong with it as the picture made of *drawing* on the canvas
    *expected*."""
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
    if drawing is None:
        return [f"{attachment.filename} has no drawing to be read from"]
    if picture.size != (size := expected.size_of(drawing)):
        wrong.append(f"{attachment.filename} is {picture.size}, and what it shows takes {size}")
    if drawing.missing:
        wrong.append(f"{attachment.filename} is drawn with files that are not there: {drawing.missing}")
    if all(darkest == lightest for darkest, lightest in shades):
        wrong.append(f"{attachment.filename} is all one colour")
    return wrong
