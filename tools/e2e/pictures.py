"""The pictures a run posts, kept as files and checked to be whole.

What a picture shows is not judged here: it is for whoever looks at it afterwards.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

from PIL import Image

from .fake_discord.messages import Attachment, png_size


def canvas(templates: Path, template: str) -> tuple[int, int]:
    """The size of the pictures drawn from the shipped template called *template*, `calendar` for one."""
    head = (templates / f"{template}_template.svg").read_text(encoding="utf-8")[:4000]
    svg = re.search(r"<svg\b[^>]*>", head)
    size = [re.search(rf'\s{side}="(\d+)(?:px)?"', svg[0]) for side in ("width", "height")] if svg else [None]
    if None in size:
        raise ValueError(f"The template {template} does not give its size")
    return int(size[0][1]), int(size[1][1])


def keep(attachment: Attachment, path: Path, expected: tuple[int, int]) -> list[str]:
    """Write *attachment* to *path*, and say what is wrong with it as a picture of the *expected* size."""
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
    if picture.size != expected:
        wrong.append(f"{attachment.filename} is {picture.size}, and its template {expected}")
    if all(darkest == lightest for darkest, lightest in shades):
        wrong.append(f"{attachment.filename} is all one colour")
    return wrong
