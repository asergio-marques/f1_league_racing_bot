"""Font indexing and string measurement.

Resolves a CSS ``font-family`` list to the face a renderer would actually land on, and
measures a string by summing advance widths.

A field whose first declared family is absent is measured against the substitute and
raises a ``FONT_SUBSTITUTED`` **notice**, never a problem [IMG-PST-007, IMG-PST-019]: a host
missing a template's preferred face still renders.

Pure: no database, no Discord.
"""
from __future__ import annotations

import logging
import os
import struct
import sys
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from fontTools.ttLib import TTFont, TTLibError

log = logging.getLogger(__name__)

#: Where installed fonts live, per platform.
_FONT_DIRS_WINDOWS = (
    Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts",
)
_FONT_DIRS_POSIX = (
    Path("/usr/share/fonts"),
    Path("/usr/local/share/fonts"),
    Path.home() / ".fonts",
    Path.home() / ".local/share/fonts",
    Path("/System/Library/Fonts"),
    Path("/Library/Fonts"),
    Path.home() / "Library/Fonts",
)

_FONT_SUFFIXES = {".ttf", ".otf", ".ttc"}

#: Generic CSS families, mapped to something a host is likely to carry. A generic name
#: is never itself an installed face, so resolving one is a substitution but an expected
#: one — the template asked for "whatever you have".
_GENERIC_FAMILIES = {
    "sans-serif": ("Arial", "Helvetica", "DejaVu Sans", "Liberation Sans"),
    "serif": ("Times New Roman", "DejaVu Serif", "Liberation Serif"),
    "monospace": ("Consolas", "Courier New", "DejaVu Sans Mono"),
}

#: Last resort when nothing at all resolves. Measurement then falls back to an estimate.
_FALLBACK_ADVANCE_RATIO = 0.5

#: CSS numeric weights at or above this count as bold, matching the usual rendering of
#: `font-weight: bold` as 700 and the OS/2 usWeightClass of a semibold face.
_BOLD_THRESHOLD = 600

#: The two weight classes a declaration resolves towards. A family's nearest face to one
#: of these is the one measured against.
_WEIGHT_REGULAR = 400
_WEIGHT_BOLD = 700

#: OS/2 usWidthClass 5 is the normal width. A condensed face declaring the same typographic
#: family as its normal sibling — Arial Narrow calls itself "Arial" at nameID 16 — would
#: otherwise be measured against, and every line would be reckoned narrower than drawn.
_WIDTH_NORMAL = 5


@dataclass(frozen=True)
class ResolvedFont:
    """The face a renderer would land on for a given family list."""

    family: str | None          # the installed family actually used
    path: Path | None
    requested: str              # the first family the template asked for
    substituted: bool           # True when `family` is not `requested`


@lru_cache(maxsize=1)
def font_index() -> dict[str, Path]:
    """Map lowercase family name -> font file.

    Built once and cached for the process lifetime: rebuilding it per render costs more
    than the rasterisation itself.
    """
    index: dict[str, Path] = {}
    directories = _FONT_DIRS_WINDOWS if os.name == "nt" else _FONT_DIRS_POSIX

    for directory in directories:
        if not directory or not directory.is_dir():
            continue
        for path in directory.rglob("*"):
            if path.suffix.lower() not in _FONT_SUFFIXES:
                continue
            try:
                families = _families_of(path)
            except Exception:  # noqa: BLE001 — a bad font is skipped; the others are indexed
                log.warning("font_index: could not read the font %s", path, exc_info=True)
                continue
            for family in families:
                index.setdefault(family.lower(), path)

    log.debug("font_index: %d families indexed", len(index))
    return index


@lru_cache(maxsize=1)
def face_index() -> dict[tuple[str, bool], list[tuple[int, int, Path]]]:
    """Map (lowercase family, italic) -> the faces of that family, by weight class.

    ``font_index`` keys on the family alone and keeps the *first* file it meets, which on
    a host carrying ``DejaVuSans-Bold.ttf``, ``DejaVuSans-ExtraLight.ttf`` and
    ``DejaVuSans.ttf`` is whichever sorts first. That is fine for asking whether a family
    exists and wrong for measuring text, which is measured against the
    family, **weight and style** the field declares. Measuring a bold field against a
    regular face admits lines the canvas will not hold, which is the one direction the
    "errs narrow" obligation forbids; measuring a regular field against an extra-light one
    does the same, more quietly.
    """
    index: dict[tuple[str, bool], list[tuple[int, int, Path]]] = {}
    directories = _FONT_DIRS_WINDOWS if os.name == "nt" else _FONT_DIRS_POSIX

    for directory in directories:
        if not directory or not directory.is_dir():
            continue
        for path in directory.rglob("*"):
            if path.suffix.lower() not in _FONT_SUFFIXES:
                continue
            try:
                faces = _faces_of(path)
            except Exception:  # noqa: BLE001 — a bad font is skipped; the others are indexed
                log.warning("face_index: could not read the font %s", path, exc_info=True)
                continue
            for family, weight, width, italic in faces:
                index.setdefault((family.lower(), italic), []).append((weight, width, path))

    log.debug("face_index: %d family/style pairs indexed", len(index))
    return index


def _faces_of(path: Path) -> list[tuple[str, int, int, bool]]:
    """(family, OS/2 weight class, OS/2 width class, italic) per family name declared.

    A face with no OS/2 table, or one that is there but cannot be read (a truncated table),
    is indexed as regular weight, normal width and upright, as it was before the index's
    catches moved into its loops: its family's other faces must not stand in for it, a bold
    face measuring a regular request too wide. The unreadable table is logged, once for each
    index built, which is not noise: the indexes are built once a run. Raises for a font file
    that cannot be read at all; `face_index` skips that file and logs it with its traceback.
    A family skipped here is still found by `font_index`, which `_face` falls back to.
    """
    weight, width, italic = _WEIGHT_REGULAR, _WIDTH_NORMAL, False
    with closing(TTFont(path, fontNumber=0, lazy=True)) as font:
        os2 = None
        if "OS/2" in font:
            try:
                os2 = font["OS/2"]
            except (struct.error, TTLibError, ValueError):
                log.warning("face_index: the OS/2 table of %s cannot be read", path, exc_info=True)
        if os2 is not None:
            weight = int(getattr(os2, "usWeightClass", _WEIGHT_REGULAR))
            width = int(getattr(os2, "usWidthClass", _WIDTH_NORMAL))
            # fsSelection bit 0 is italic; bit 5 is bold, which some faces set without a
            # usWeightClass to match.
            selection = int(getattr(os2, "fsSelection", 0))
            italic = bool(selection & 0x01)
            if selection & 0x20:
                weight = max(weight, _WEIGHT_BOLD)

    return [(family, weight, width, italic) for family in _families_of(path)]


def _families_of(path: Path) -> list[str]:
    """Read the family names a font file declares. Raises for a file that cannot be read,
    which each index's loop skips and logs, as `_faces_of` says."""
    families: list[str] = []
    with closing(TTFont(str(path), fontNumber=0, lazy=True)) as font:
        for record in font["name"].names:
            # nameID 1 is the family; 16 is the typographic family.
            if record.nameID not in (1, 16):
                continue
            try:
                value = record.toUnicode()
            except Exception:  # noqa: BLE001 — the other names of the font still count
                log.warning(
                    "font_index: could not decode a family name of %s", path, exc_info=True
                )
                continue
            if value and value not in families:
                families.append(value)

    return families


def parse_font_family(declaration: str | None) -> list[str]:
    """Split a CSS ``font-family`` list into its family names, in order."""
    if not declaration:
        return []
    families = []
    for part in declaration.split(","):
        name = part.strip().strip("'\"").strip()
        if name:
            families.append(name)
    return families


def _face(family: str, bold: bool, italic: bool) -> Path | None:
    """The file whose weight is nearest the one asked for, or None.

    The declared style is preferred; where a family carries no italic face the upright one
    stands in, which is what the rasteriser will oblique for itself. Falling back to
    ``font_index`` last keeps a family findable even where its OS/2 table would not read.
    """
    target = _WEIGHT_BOLD if bold else _WEIGHT_REGULAR
    faces = face_index()

    def rank(face: tuple[int, int, Path]) -> tuple[int, int, str]:
        weight, width, path = face
        return abs(weight - target), abs(width - _WIDTH_NORMAL), str(path)

    for key in ((family.lower(), italic), (family.lower(), False)):
        candidates = faces.get(key)
        if candidates:
            return min(candidates, key=rank)[2]

    return font_index().get(family.lower())


def resolve_family(
    declaration: str | None, *, bold: bool = False, italic: bool = False
) -> ResolvedFont:
    """Resolve a ``font-family`` list to the face a renderer would land on.

    *bold* and *italic* select among a family's faces (`docs/design/image_module.md`, "The template
    model"). They default to the upright regular so every existing caller keeps its behaviour.
    """
    families = parse_font_family(declaration)
    requested = families[0] if families else "sans-serif"

    for family in families:
        hit = _face(family, bold, italic)
        if hit is not None:
            return ResolvedFont(family, hit, requested, substituted=family != requested)

    # Nothing named resolved; try the generic fallbacks the last family implies.
    for family in families + ["sans-serif"]:
        for candidate in _GENERIC_FAMILIES.get(family.lower(), ()):
            hit = _face(candidate, bold, italic)
            if hit is not None:
                return ResolvedFont(candidate, hit, requested, substituted=True)

    return ResolvedFont(None, None, requested, substituted=True)


@lru_cache(maxsize=64)
def _metrics(path_str: str) -> tuple[dict[str, int], int, int]:
    """Return (advance widths by glyph name, units per em, fallback advance)."""
    font = TTFont(path_str, fontNumber=0, lazy=True)
    hmtx = font["hmtx"]
    upem = font["head"].unitsPerEm
    widths = {name: hmtx[name][0] for name in hmtx.metrics}
    fallback = int(upem * _FALLBACK_ADVANCE_RATIO)
    return widths, upem, fallback


@lru_cache(maxsize=64)
def _cmap(path_str: str) -> dict[int, str]:
    font = TTFont(path_str, fontNumber=0, lazy=True)
    table = font.getBestCmap()
    return dict(table) if table else {}


def measure(text: str, resolved: ResolvedFont, size: float) -> float:
    """Width of *text* set in *resolved* at *size* pixels.

    Falls back to a proportional estimate where no face resolved at all, which is the
    template's own doing and an expected one. A face that resolved and cannot be read raises:
    an estimate there could admit a line the box will not hold, so the render treats it as
    any other fault and falls back to text.
    """
    if not text:
        return 0.0
    if resolved.path is None:
        return len(text) * size * _FALLBACK_ADVANCE_RATIO

    widths, upem, fallback = _metrics(str(resolved.path))
    cmap = _cmap(str(resolved.path))

    total = 0
    for character in text:
        glyph = cmap.get(ord(character))
        total += widths.get(glyph, fallback) if glyph else fallback

    return total * size / upem


def clear_cache() -> None:
    """Drop the memoised index and metrics. Used by tests."""
    font_index.cache_clear()
    _metrics.cache_clear()
    _cmap.cache_clear()
