"""What only the bot's own code can say of a host: which Inkscape it finds, and whether the shipped
templates' fonts are there for it and for Inkscape alike.

`host_check.py` runs this in a process of its own, from the checkout's `src/`, once the packages the bot
needs are known to be installed. It prints one line for each thing that is missing, and nothing else.
"""
from __future__ import annotations

import hashlib
import re
import sys
import tempfile
from pathlib import Path

from leaguebot.image.services.render.image_render_service import RasterisationError, find_converter, rasterise
from leaguebot.image.utils.font_metrics import parse_font_family, resolve_family

#: A family no host has, so that Inkscape draws with whatever it falls back on.
NO_SUCH_FONT = "No Such Font 1224"
CANVAS = (600, 100)


def _drawn(folder: Path, family: str, weight: int) -> str:
    """The picture Inkscape makes of some text in *family*, as a digest."""
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS[0]}" height="{CANVAS[1]}">'
        f'<text x="10" y="60" style="font-family:\'{family}\';font-weight:{weight};font-size:40px">'
        "Hamburgefonstiv 0123456789</text></svg>"
    )
    return hashlib.sha256(rasterise(svg.encode(), folder / "probe.png", CANVAS).read_bytes()).hexdigest()


def missing(templates: Path) -> list[str]:
    if find_converter(use_cache=False) is None:
        return ["Inkscape: the bot finds none, neither by the INKSCAPE setting, on the PATH nor where it is "
                "usually installed (on Debian and Ubuntu: sudo apt install inkscape)"]
    declared = {
        parse_font_family(found)[0]
        for template in sorted(templates.glob("*.svg"))
        for found in re.findall(r'font-family[=:]\s*"?([^";>]+)', template.read_text(encoding="utf-8"))
    }
    found: list[str] = []
    with tempfile.TemporaryDirectory() as folder:
        for family in sorted(declared):
            install = " (on Debian and Ubuntu: sudo apt install fonts-inter)" if family == "Inter" else ""
            for weight in (400, 700):
                if resolve_family(family, bold=weight == 700).substituted:
                    found.append(
                        f"The font {family}, which the shipped templates name: the bot does not find it{install}")
                    break
                try:
                    alike = _drawn(Path(folder), family, weight) == _drawn(Path(folder), NO_SUCH_FONT, weight)
                except RasterisationError as error:
                    return [*found, f"Inkscape: it is there, at {find_converter()}, and draws nothing: {error}"]
                if alike:
                    found.append(f"The font {family}, which the shipped templates name: Inkscape draws it as it "
                                 f"draws a font that does not exist{install}")
                    break
    return found


if __name__ == "__main__":
    for each in missing(Path(sys.argv[1])):
        print(each)
