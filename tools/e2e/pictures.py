"""The pictures a run posts, kept as files and checked to be whole.

What a picture shows is not judged here: it is for whoever looks at it afterwards.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from pathlib import Path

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
