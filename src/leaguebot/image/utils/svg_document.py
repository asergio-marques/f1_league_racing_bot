"""SVG loading, canvas reading and style resolution.

Pure: no database, no Discord. That is what makes the engine unit-testable without a bot.

The template's declared ``width``/``height`` are the authoritative canvas [IMG-TPL-002,
IMG-TPL-003] — the renderer reads it from the root and assumes no fixed canvas for any image
type.
"""
from __future__ import annotations

import asyncio
import dataclasses
import logging
import re
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from lxml import etree

log = logging.getLogger(__name__)

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
#: Templates are authored in Inkscape, whose layer label is the fallback address for a
#: field [IMG-TPL-018 to 020]: a league manager sets the label and never sees the
#: identifier the editor generated.
INKSCAPE_NS = "http://www.inkscape.org/namespaces/inkscape"
NSMAP = {"svg": SVG_NS, "xlink": XLINK_NS, "inkscape": INKSCAPE_NS}

#: A CSS length: leading number, optional unit. Templates declare px or bare numbers;
#: physical units are converted at the CSS 96dpi reference.
_LENGTH_RE = re.compile(r"^\s*(-?[0-9]*\.?[0-9]+)\s*([a-z%]*)\s*$", re.IGNORECASE)

_UNIT_TO_PX = {
    "": 1.0,
    "px": 1.0,
    "pt": 96.0 / 72.0,
    "pc": 16.0,
    "in": 96.0,
    "cm": 96.0 / 2.54,
    "mm": 96.0 / 25.4,
}


class SvgError(Exception):
    """Base for template-level problems (problems, never notices [IMG-PST-007])."""


class SvgParseError(SvgError):
    """The file exists but is not well-formed SVG."""


class SvgNoCanvasError(SvgError):
    """The file parses but its root declares no usable width/height."""


#: Substrings of lxml's message → the fault named in the module's own words.
#:
#: A user is never shown the parser's own text [IMG-TPL-006]. These are the classes a
#: hand-authored file actually hits; anything else falls through to the generic line.
_FAULT_SIGNATURES: tuple[tuple[str, str], ...] = (
    (
        "double hyphen within comment",
        "a comment contains a double hyphen (`--`), which XML does not allow inside one",
    ),
    ("comment not terminated", "a comment is left unclosed"),
    ("opening and ending tag mismatch", "an opening tag and its closing tag do not match"),
    ("premature end of data", "a tag is left unclosed"),
    ("expected '>'", "a tag is malformed and never closed"),
    ("undeclared entity", "an undefined entity is referenced (write `&amp;` for a literal `&`)"),
    ("entityref", "a stray `&` is used where `&amp;` was meant"),
    ("encoding", "the encoding declaration is not one the parser accepts"),
    ("attributes construct error", "an attribute is malformed"),
    ("space required after the public identifier", "the doctype declaration is malformed"),
    ("extra content at the end of the document", "content follows the root element"),
)


def _name_parse_fault(exc: etree.XMLSyntaxError) -> str:
    """Describe *exc* in the module's own words, never the parser's [IMG-TPL-006].

    The raw text goes to the application log so an operator can still reach it; a league
    manager gets a sentence they can act on.
    """
    raw = str(exc)
    log.debug("SVG parse failure (raw parser text): %s", raw)

    lowered = raw.lower()
    line = getattr(exc, "lineno", 0) or 0
    where = f" at line {line}" if line else ""

    for signature, description in _FAULT_SIGNATURES:
        if signature in lowered:
            return f"{description}{where}"

    return f"the file is not well-formed XML{where}"


def load_svg(path: Path | str) -> etree._Element:
    """Parse *path* and return its root element.

    Raises :class:`SvgParseError` for anything that is not well-formed SVG. A missing
    file is the caller's to detect — the validity layer distinguishes "not found" from
    "does not parse", and conflating them here would lose that distinction.

    A `str` is accepted as readily as a `Path`; several callers hold the template path as
    one and the annotation used to say otherwise.

    A parse takes long enough on the Raspberry Pi that the bot would answer nothing while it
    ran, so a caller on the event loop that only reads the tree runs the parse in a worker
    thread, and reads it there too, through `off_the_loop`. **Nothing parsed in a worker
    thread leaves it, neither a return value nor an exception:** lxml gives each document the
    name dictionary of the thread that parsed it, and libxml2 does not lock it, so a tree read,
    changed or even freed on the loop while the same pooled thread parses again can corrupt
    memory. An exception counts because its traceback keeps the worker's frames, and the tree
    in them, alive until the loop drops it. So the thread hands back plain data alone (counts,
    names, reports), and a fault as its class and message, raised afresh on the loop. A caller
    that changes the tree does all of its work on it in the one worker thread, from the parse
    to the plain result: the render, which paints a tier's palette into the tree, fills it and
    serialises it, and the fastest-lap contrast measurement, which paints each tier's palette
    into a copy; what each needs of the loop, the palette read, it reads first.

    It must stay pure: it reads the file alone, and touches no database connection and no
    Discord object.
    """
    # A directory is named as unreadable here rather than left to lxml, because which
    # fault lxml reports for one depends on the libxml2 it was linked against. libxml2
    # 2.9 (what Debian's `python3-lxml` uses) opens the directory, reads nothing, and
    # raises XMLSyntaxError "Document is empty" — so the OSError branch below never runs
    # and a directory gets reported as malformed XML instead. Newer libxml2, including
    # the copy bundled in pip's manylinux wheels, raises an I/O error as expected. Deciding
    # it here keeps the fault the same on every host.
    if Path(path).is_dir():
        log.debug("SVG could not be read: %s is a directory", path)
        raise SvgParseError("the file could not be read")

    parser = etree.XMLParser(remove_blank_text=False, resolve_entities=False, huge_tree=False)
    try:
        tree = etree.parse(str(path), parser)
    except etree.XMLSyntaxError as exc:
        raise SvgParseError(_name_parse_fault(exc)) from exc
    except OSError as exc:  # unreadable, a permission problem
        log.debug("SVG could not be read: %s", exc)
        raise SvgParseError("the file could not be read") from exc

    root = tree.getroot()
    if etree.QName(root).localname != "svg":
        raise SvgParseError(
            f"the root element is <{etree.QName(root).localname}>, not <svg>"
        )
    return root


_T = TypeVar("_T")


class TemplateReadError(Exception):
    """A fault in a worker thread whose class cannot be raised afresh from its message alone,
    raised on the loop in its stead, naming that class (`off_the_loop`)."""


@dataclasses.dataclass(frozen=True)
class _Fault:
    """What a worker thread's exception leaves behind: its class, its message and its
    traceback as text, no more. *said* is False where the exception could not say its message,
    which is then its class's name."""

    kind: type[Exception]
    message: str
    trace: str
    said: bool = True

    def rebuilt(self) -> Exception:
        """The exception raised afresh, carrying the message and nothing else of the original:
        no other argument and no attribute (an `OSError`'s `errno` or `filename`) crosses. It
        is of its own class where that is built from the message alone and says it back
        unchanged, as `CapacityError`, `SvgError` and `ValueError` do, so a caller catches the
        class it caught before; otherwise, and where the original could not say its message,
        it is a `TemplateReadError` naming the class. The worker's traceback rides along as a
        note, so the host's log still shows where it was raised."""
        error: Exception = TemplateReadError(f"{self.kind.__name__}: {self.message}")
        if self.said:
            try:
                rebuilt = self.kind(self.message)
            except TypeError:
                pass
            else:
                if type(rebuilt) is self.kind and str(rebuilt) == self.message:
                    error = rebuilt
        error.add_note(f"Raised in a worker thread:\n{self.trace}")
        return error


#: What lxml hands out that belongs to the document it was parsed into.
_PARSED = tuple(
    getattr(etree, name) for name in (
        "_Element", "_ElementTree", "_Attrib", "_ElementIterator", "_ElementMatchIterator",
        "AncestorsIterator", "ElementChildIterator", "ElementDepthFirstIterator",
        "ElementTextIterator", "SiblingsIterator", "iterwalk",
    ) if hasattr(etree, name)
)


def _holds_parsed(value: Any, depth: int = 2) -> bool:
    """Whether *value* is something lxml parsed, or holds one within *depth* levels: of a
    tuple, list, set or dict, a dataclass's fields, or an object's attributes and slots.

    Two levels reach a tree in a tuple of counts, an index's dictionary of elements, or a
    report holding one; it costs a few hundred `isinstance` checks for the largest result any
    caller returns (the sixteen templates' reports). A tree held deeper is not looked for here:
    the tests' own check (`tests/support/off_the_loop.py`) walks every result in full.
    """
    if isinstance(value, _PARSED):
        return True
    if depth == 0 or value is None or isinstance(value, (str, bytes, int, float, bool, type)):
        return False
    if isinstance(value, dict):
        parts: list[Any] = [*value.keys(), *value.values()]
    elif isinstance(value, (tuple, list, set, frozenset)):
        parts = list(value)
    elif dataclasses.is_dataclass(value):
        parts = [getattr(value, each.name) for each in dataclasses.fields(value)]
    else:
        parts = list(vars(value).values()) if hasattr(value, "__dict__") else []
        parts += [
            getattr(value, name) for kind in type(value).__mro__
            for name in getattr(kind, "__slots__", ()) if hasattr(value, name)
        ]
    return any(_holds_parsed(part, depth - 1) for part in parts)


def _contained(func: Callable[..., _T], args: tuple[Any, ...]) -> _T | _Fault:
    """Call *func* in the worker thread, keeping its exception there: only its class, its
    message and its traceback's text come out. A result that holds something lxml parsed, as
    far as `_holds_parsed` looks, is a fault too.

    An exception whose message cannot be read (its `__str__` raises) is named by its class, and
    the traceback kept is the one of that failure, which the traceback module writes out, the
    original beneath it, without asking either for a message it cannot give: nothing of
    either leaves the thread but text.
    """
    try:
        value = func(*args)
    except Exception as exc:  # noqa: BLE001 — reported on the loop, as its class and message
        try:
            fault = _Fault(type(exc), str(exc), traceback.format_exc())
        except Exception:  # noqa: BLE001 — its message cannot be read; the traceback says why
            fault = _Fault(type(exc), type(exc).__name__, traceback.format_exc(), said=False)
    else:
        if not _holds_parsed(value):
            return value
        fault = _Fault(TypeError, "a parsed tree may not leave the thread that parsed it", "")
    return fault


async def off_the_loop(func: Callable[..., _T], *args: Any) -> _T:
    """Run *func* on *args* in a worker thread and return what it returns, which must be plain
    data: it may parse a template, and nothing parsed there leaves the thread (`load_svg`).

    An exception it raises is caught in the thread and raised here, on the loop, afresh: of
    the same class, carrying the message and nothing else of the original (`_Fault.rebuilt`),
    with no traceback, cause or context reaching back into the thread; so a caller catches the
    class it caught before. *func* must be pure: it touches no database connection and no
    Discord object.
    """
    outcome = await asyncio.to_thread(_contained, func, args)
    if isinstance(outcome, _Fault):
        raise outcome.rebuilt()
    return outcome


def parse_svg_bytes(data: bytes) -> etree._Element:
    """Parse SVG held in memory. Used by tests and by the fill pipeline."""
    parser = etree.XMLParser(remove_blank_text=False, resolve_entities=False, huge_tree=False)
    try:
        return etree.fromstring(data, parser)
    except etree.XMLSyntaxError as exc:
        raise SvgParseError(_name_parse_fault(exc)) from exc


def length(value: str | None) -> float | None:
    """Convert a CSS length to pixels. Returns None for percentages and nonsense."""
    if value is None:
        return None
    match = _LENGTH_RE.match(value)
    if match is None:
        return None
    magnitude, unit = match.group(1), match.group(2).lower()
    factor = _UNIT_TO_PX.get(unit)
    if factor is None:  # '%' and anything unrecognised
        return None
    return float(magnitude) * factor


def canvas_of(root: etree._Element) -> tuple[int, int]:
    """Return the template's declared canvas in pixels [IMG-TPL-002, IMG-TPL-003].

    Falls back to the ``viewBox`` when width/height are absent or given as percentages,
    because a template sized entirely by viewBox still declares a canvas. Raises
    :class:`SvgNoCanvasError` when neither yields a usable size.
    """
    width = length(root.get("width"))
    height = length(root.get("height"))

    if width is None or height is None:
        view_box = root.get("viewBox")
        if view_box:
            parts = re.split(r"[\s,]+", view_box.strip())
            if len(parts) == 4:
                try:
                    width = width if width is not None else float(parts[2])
                    height = height if height is not None else float(parts[3])
                except ValueError:
                    pass

    if width is None or height is None or width <= 0 or height <= 0:
        raise SvgNoCanvasError(
            "root declares no usable width and height (and no viewBox to fall back on)"
        )

    return int(round(width)), int(round(height))


#: Suffix marking a removable group [IMG-TPL-033]: the chrome around a field
#: leaves the graphic together with the value it introduces.
GROUP_SUFFIX = "_group"


class FieldIndex:
    """Resolve a field *name* to an element [IMG-TPL-018 to 020].

    Two addresses, in order of authority:

    1. a node whose ``@id`` is the name — normative;
    2. a **layer** whose ``inkscape:label`` is the name — the fallback.

    Only layers are indexed by label. Inkscape writes ``inkscape:label`` on ordinary
    objects too, without the manager choosing them, and sweeping those in would let a
    field name collide with a shape nobody meant to address.

    **Nothing inside ``<defs>`` is indexed.** A gradient, filter, marker or clip path is
    referenced by ``url(#…)`` and therefore *must* carry an identifier, but it is a paint
    the template mixes rather than a place the render puts a value — it is never a field. It
    has to be excluded rather than merely ignored, because ``declared()`` is what the
    catalogue checks a template against: an indexed gradient would be reported as an id the
    catalogue cannot name, and the standings templates would be refused for owning the very
    gradients their highlight chips are painted with.

    Rebuild after any structural change to the tree; a removal invalidates the index
    exactly as it did the dict this class replaces.
    """

    __slots__ = ("by_id", "by_label")

    def __init__(self, root: etree._Element) -> None:
        self.by_id: dict[str, etree._Element] = {}
        self.by_label: dict[str, etree._Element] = {}

        label_attr = f"{{{INKSCAPE_NS}}}label"
        groupmode_attr = f"{{{INKSCAPE_NS}}}groupmode"

        # Held in a set rather than compared by identity value: keeping the proxies alive is
        # what makes lxml's element identity stable for the length of the walk.
        definitions: set[etree._Element] = set()
        for defs in root.iter(f"{{{SVG_NS}}}defs"):
            definitions.update(defs.iter())

        for element in root.iter():
            if element in definitions:
                continue

            element_id = element.get("id")
            if element_id:
                self.by_id.setdefault(element_id, element)

            if element.get(groupmode_attr) != "layer":
                continue
            label = element.get(label_attr)
            if label:
                self.by_label.setdefault(label, element)

    def resolve(self, name: str) -> etree._Element | None:
        """The element addressed by *name*, or None. The identifier wins [IMG-TPL-020]."""
        found = self.by_id.get(name)
        if found is not None:
            return found
        return self.by_label.get(name)

    def group_for(self, name: str) -> etree._Element | None:
        """The removable group wrapping *name*, if the template declares one."""
        return self.resolve(f"{name}{GROUP_SUFFIX}")

    def declared(self) -> set[str]:
        """Every name this template can be addressed by — ids and layer labels alike."""
        return set(self.by_id) | set(self.by_label)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and self.resolve(name) is not None


# ── Style resolution ──────────────────────────────────────────────────────
#
# Needed twice: by the fastest-lap contrast check to read the background a
# template draws behind that field, and by the recolour operation, which is
# merged into inline style precisely *because* a presentation attribute loses to the
# template's own stylesheet. Same resolution, so it lives here once.

_DECLARATION_RE = re.compile(r"([\w-]+)\s*:\s*([^;]+)")
_RULE_RE = re.compile(r"([^{}]+)\{([^{}]*)\}")

#: CSS comments, stripped before rules are parsed. See ``stylesheet`` for why this is not
#: cosmetic: a comma inside a comment silently disables the rule that follows it.
_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)


def declarations(text: str | None) -> dict[str, str]:
    """Parse a CSS declaration block into a dict."""
    if not text:
        return {}
    return {
        name.strip().lower(): value.strip()
        for name, value in _DECLARATION_RE.findall(text)
    }


def merge_style(element: etree._Element, updates: dict[str, str | None]) -> None:
    """Merge *updates* into the element's inline ``style`` (`docs/design/image_module.md`, "The
    template model").

    Merged, not replaced: overwriting ``style`` would discard whatever else the template
    declared on the same element. A value of ``None`` drops the declaration.

    Note that dropping an inline declaration does not undo one the template's own
    stylesheet makes — inline is the strongest source, so a property that must be
    cancelled is written with an explicit neutral value rather than removed.

    Inline is the strongest source, which is why two callers need it and it lives here
    rather than in either of them: :mod:`leaguebot.image.utils.svg_fill` writes a data-driven recolour this
    way because it must beat the template's stylesheet, and
    :mod:`leaguebot.image.utils.svg_palette` writes a gradient stop this way because Inkscape will not apply
    a class rule to a ``<stop>`` at all.
    """
    current = declarations(element.get("style"))
    for name, value in updates.items():
        if value is None:
            current.pop(name, None)
        else:
            current[name] = value
    if current:
        element.set("style", ";".join(f"{n}:{v}" for n, v in current.items()))
    elif element.get("style") is not None:
        del element.attrib["style"]


class Stylesheet(dict[str, dict[str, str]]):
    """A template's ``<style>`` rules keyed by selector, and the order they were declared in.

    Still the mapping every reader takes it for — `_highlight_paints` reads the standings
    ink out of it by selector, and `tools/tier_palette.py` a template's slot colours — so it
    extends one rather than replacing it. What a mapping keyed by selector cannot hold is
    the order its rules came in, and the cascade needs that: two class rules of equal
    specificity are settled by which was declared later, property by property, and never by
    the order an element writes its classes. `positions` keeps, for each (selector,
    property), the index of the rule that last declared it, counted across every
    ``<style>`` element in document order.

    Built by :func:`stylesheet` and read, never changed, thereafter — which is what lets
    it remember what each ``class`` attribute resolved to (see :meth:`class_declarations`).
    """

    def __init__(self) -> None:
        super().__init__()
        self.positions: dict[tuple[str, str], int] = {}
        self._by_class: dict[str, dict[str, str]] = {}

    def class_declarations(self, class_attribute: str | None) -> dict[str, str]:
        """What the class rules an element's ``class`` attribute matches declare, merged.

        Each property takes the value of the rule that declared it last. Reading them in
        the order the element lists its classes instead agreed with the drawing only where
        the two orders happened to coincide: `class="colour-fill-plate plate"` beside a
        template's own `.plate` rule was drawn in the tier's colour and read as the
        template's, by the fit engine, Layer 3 and the fastest-lap contrast alike.
        `test_svg_palette_rasterised.py` pins the drawing side.

        **Remembered per attribute, and must be.** Merging in declared order sorts every
        matched declaration, and `computed_style` asks for each element and again for each
        of its ancestors: uncached, that took resolving every element of the busiest league
        template on the Pi from 0.40 s to 0.59 s, in every render. A
        template repeats a handful of class combinations across thousands of elements, so
        remembering them brings it back to 0.42 s (measured side by side, 2026-09-24).
        The dict returned is the one remembered: read it, never change it.
        """
        key = class_attribute or ""
        merged = self._by_class.get(key)
        if merged is None:
            matched = [f".{name}" for name in key.split() if f".{name}" in self]
            merged = {
                name: value
                for _position, name, value in sorted(
                    (self.positions[(selector, name)], name, value)
                    for selector in matched
                    for name, value in self[selector].items()
                )
            }
            self._by_class[key] = merged
        return merged


def stylesheet(root: etree._Element) -> Stylesheet:
    """Collect the template's own ``<style>`` rules, keyed by selector.

    Only the simple selectors a template realistically uses are indexed: ``#id``,
    ``.class`` and bare element names. A selector list is split and each part indexed.
    The order the rules are declared in is kept alongside — see :class:`Stylesheet`.

    **Comments are stripped first, and must be.** A selector group is split on commas, so a
    `/* ... */` comment containing one — which any prose sentence eventually does — splits into
    two false selectors and takes the rule *following* it with it, leaving that rule matching
    nothing at all. The shipped results, lineup, attendance and verdict templates all document
    `.dname` in a comment above it, and every one of those bounds was silently inert until this
    was fixed.
    """
    rules = Stylesheet()
    position = 0
    for style_element in root.iter(f"{{{SVG_NS}}}style"):
        css = _COMMENT_RE.sub(" ", style_element.text or "")
        for selector_group, block in _RULE_RE.findall(css):
            parsed = declarations(block)
            if not parsed:
                continue
            for selector in selector_group.split(","):
                key = selector.strip()
                if key:
                    rules.setdefault(key, {}).update(parsed)
                    for name in parsed:
                        rules.positions[(key, name)] = position
            position += 1
    return rules


def elements_with_class(root: etree._Element, name: str) -> list[etree._Element]:
    """Every element of the tree whose ``class`` holds *name*, in document order.

    The attribute is split on whitespace and each token matched whole, so `fastest-lap-background`
    is not found inside `fastest-lap-background-dim`. The walk covers the whole tree, ``<defs>``
    and ``<style>`` included: a class on an element that is never drawn is still found, and it is
    for the caller to say whether that matters.
    """
    return [
        element
        for element in root.iter()
        if isinstance(element.tag, str) and name in (element.get("class") or "").split()
    ]


def computed_style(
    element: etree._Element, rules: Stylesheet | None = None
) -> dict[str, str]:
    """Resolve an element's effective declarations, weakest source first.

    Order: presentation attributes, then matching stylesheet rules, then inline
    ``style``. Inline wins, which is why a recolour is written there.
    Among the rules, an element name's lose to a class's and a class's to an id's; among
    class rules, the one declared later wins (see :class:`Stylesheet`).

    A property the element declares nowhere itself is then inherited from its nearest
    ancestor that does declare one, for the properties that inherit in SVG and no others
    (see ``_INHERITED_PROPERTIES``). That walk is what lets a template state its
    ``font-family`` once, on the root ``<svg>`` or on a group, and have it govern the text
    beneath — which is where every shipped template states it, and the only place a league
    re-authoring one would think to look.

    Without the walk such a declaration was invisible here while the rasteriser obeyed it,
    so the module measured against one face and Inkscape drew another, and every wrap and
    shrink-to-fit decision was taken against the wrong metrics. The divergence was silent:
    on a host carrying neither the template's preferred face nor Arial the two happened to
    land on the same substitute, which is why it survived so long on the Pi.
    """
    resolved = _declared_on(element, rules)

    ancestor = element.getparent()
    while ancestor is not None:
        for name, value in _declared_on(ancestor, rules).items():
            if name in _INHERITED_PROPERTIES and name not in resolved:
                resolved[name] = value
        ancestor = ancestor.getparent()

    return resolved


def _declared_on(
    element: etree._Element, rules: Stylesheet | None
) -> dict[str, str]:
    """The declarations *element* carries in its own right, weakest source first."""
    resolved: dict[str, str] = {}

    for name, value in element.attrib.items():
        if name in _PRESENTATION_ATTRIBUTES:
            resolved[name] = value

    if rules:
        tag = etree.QName(element).localname
        if tag in rules:
            resolved.update(rules[tag])
        resolved.update(rules.class_declarations(element.get("class")))
        element_id = element.get("id")
        if element_id and f"#{element_id}" in rules:
            resolved.update(rules[f"#{element_id}"])

    resolved.update(declarations(element.get("style")))
    return resolved


_PRESENTATION_ATTRIBUTES = frozenset(
    {
        "fill",
        "stroke",
        "stroke-width",
        "font-family",
        "font-size",
        "font-weight",
        "font-style",
        "text-anchor",
        "opacity",
        "fill-opacity",
        "letter-spacing",
        "font-variant-numeric",
    }
)

#: Of what this module reads, the properties that inherit in SVG — and no others. A
#: property absent from an element is taken from its nearest ancestor declaring one of
#: these; anything outside the set is read from the element alone.
#:
#: The exclusions are deliberate. ``opacity`` composites a subtree as a whole rather than
#: descending into it, so inheriting it would apply a group's fade a second time to every
#: child. ``inline-size``, ``shape-inside`` and ``max-lines`` bound one field's own box:
#: a group that declared any of them would silently re-bound every field beneath it, and
#: `max-lines` is the module's own vocabulary rather than a CSS property at all.
_INHERITED_PROPERTIES = frozenset(
    {
        "fill",
        "fill-opacity",
        "stroke",
        "stroke-width",
        "font-family",
        "font-size",
        "font-weight",
        "font-style",
        "text-anchor",
        "letter-spacing",
        "font-variant-numeric",
        "line-height",
    }
)
