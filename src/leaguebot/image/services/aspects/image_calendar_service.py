"""Resolve a division's calendar and project it onto a template (037).

Two steps, deliberately separate:

1. :func:`resolve_drawing` turns a division, its rounds and the track registry into a
   :class:`CalendarDrawing` — every value decided, nothing drawn. The fatal checks live
   here, so they fail before the expensive work and without a template in hand.
2. :func:`build_fill_spec` projects that drawing onto a parsed template, deciding the
   crop and which rounds leave by their group.

The split is what lets the crop arithmetic be tested without a division and the data
resolution without a template.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from leaguebot.image.models.image_catalogues import (
    DIVISION_LOGO_ASSET,
    DIVISION_LOGO_FIELD,
    CapacityError,
    catalogue_for,
)
from leaguebot.core.models.round import RoundStatus
from leaguebot.image.models.image_constants import MYSTERY_DATUM, MYSTERY_GRAND_PRIX
from leaguebot.image.models.image_module import DrawingRefused
from leaguebot.image.utils.date_formatting import format_date_and_time
from leaguebot.image.utils.svg_document import FieldIndex
from leaguebot.image.utils.svg_fill import FillSpec

log = logging.getLogger(__name__)

TEMPLATE_KEY = "calendar_template"

#: The values a round of the mystery format carries. Its track is concealed until the
#: round is run, so the record holds none — but the round is drawn all the same and
#: marked as such, and every mandatory field takes a real value (Constitution XIV.3, and
#: the wip-spec's "A round of the mystery format").
MYSTERY_COUNTRY = MYSTERY_DATUM
MYSTERY_RACE_NAME = MYSTERY_GRAND_PRIX
MYSTERY_TRACK_NAME = MYSTERY_DATUM

#: Round format -> the label placed on ``round_<x>_format``. A normal round's label is
#: blank by design, so a template author decides by the chrome they draw whether it is
#: marked at all; the field is emptied without a word, the blank being the value
#: determined and not one that could not be (``build_fill_spec``'s ``put_format``).
FORMAT_LABELS = {
    "SPRINT": "Sprint",
    "ENDURANCE": "Endurance",
    "MYSTERY": "Mystery",
    "NORMAL": "",
}

_ROUND_PREFIX = "round"


class CalendarDataError(DrawingRefused):
    """A fatal disagreement between a division and what a calendar needs.

    Raised before anything is drawn. The caller turns it into a Problem, which aborts the
    render and — for an uncommanded posting — falls back to the textual calendar.
    """


@dataclass(frozen=True)
class CalendarRound:
    """One round, every value already decided."""

    ordinal: int
    number: str
    format_label: str
    date_text: str
    time_text: str
    country_name: str
    race_name: str
    track_name: str
    image_datum: str
    #: Whether the round was called off, which keeps its ``round_<x>_cancelled`` overlay.
    cancelled: bool = False


@dataclass(frozen=True)
class CalendarDrawing:
    """One division's calendar, resolved and ready to project onto a template."""

    division_name: str
    division_tier: str | None
    season_number: str | None
    rounds: list[CalendarRound] = field(default_factory=list)

    @property
    def round_count(self) -> int:
        return len(self.rounds)


# ── 1. Resolution ─────────────────────────────────────────────────────────


def _zone(name: str | None):
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        log.warning("calendar: unknown time zone %r, falling back to UTC", name)
        return ZoneInfo("UTC")


def _format_moment(
    moment: datetime, date_format: str | None, time_format: str | None, zone_name: str | None
) -> tuple[str, str]:
    """Render *moment* as (date, time) in the configured zone.

    A graphic cannot carry a Discord timestamp, so it carries one zone for every reader
    and says which (Constitution XIV.15).
    """
    return format_date_and_time(moment, _zone(zone_name), date_format, time_format)


def resolve_drawing(
    *,
    division_name: str,
    division_tier: str | int | None,
    season_number: str | int | None,
    rounds: Sequence,
    tracks: Mapping[str, object],
    date_format: str | None = None,
    time_format: str | None = None,
    time_zone: str | None = None,
) -> CalendarDrawing:
    """Resolve every value a calendar draws, or raise :class:`CalendarDataError`.

    *rounds* are objects carrying ``round_number``, ``format``, ``track_name`` and
    ``scheduled_at``. *tracks* maps a track name to a record carrying ``country``,
    ``gp_name`` and ``name``.

    The track registry is joined **by name**: rounds record a track's name, not an id
    (see specs/037-calendar-image-generation/research.md § R7). A name matching no record
    leaves the mandatory country and grand prix name undeterminable, which is fatal.
    """
    ordered = sorted(rounds, key=lambda r: r.round_number)
    if not ordered:
        raise CalendarDataError(
            f"the division `{division_name}` holds no round at all, so there is no "
            f"calendar to draw"
        )

    resolved: list[CalendarRound] = []
    for entry in ordered:
        format_name = getattr(entry.format, "value", entry.format)
        is_mystery = format_name == "MYSTERY"

        # A real round's track may record neither, which is refused below.
        country: str | None
        race_name: str | None
        if is_mystery:
            country, race_name, track_name = (
                MYSTERY_COUNTRY,
                MYSTERY_RACE_NAME,
                MYSTERY_TRACK_NAME,
            )
            datum = MYSTERY_DATUM
        else:
            name = entry.track_name
            record = tracks.get(name) if name else None
            if record is None:
                raise CalendarDataError(
                    f"round {entry.round_number} of `{division_name}` names the track "
                    f"`{name}`, which matches no track on this server. Its country and "
                    f"grand prix name cannot be determined."
                )
            country = getattr(record, "country", None)
            race_name = getattr(record, "gp_name", None)
            track_name = name
            datum = name
            if not country or not race_name:
                raise CalendarDataError(
                    f"the track `{name}` records no "
                    f"{'country' if not country else 'grand prix name'}, which round "
                    f"{entry.round_number} of `{division_name}` needs."
                )

        date_text, time_text = _format_moment(
            entry.scheduled_at, date_format, time_format, time_zone
        )

        resolved.append(
            CalendarRound(
                ordinal=entry.round_number,
                number=str(entry.round_number),
                format_label=FORMAT_LABELS.get(format_name, ""),
                date_text=date_text,
                time_text=time_text,
                country_name=country,
                race_name=race_name,
                track_name=track_name,
                image_datum=datum,
                cancelled=getattr(entry, "status", None) == RoundStatus.CANCELLED.value,
            )
        )

    return CalendarDrawing(
        division_name=division_name,
        division_tier=None if division_tier is None else str(division_tier),
        season_number=None if season_number is None else str(season_number),
        rounds=resolved,
    )


# ── 2. Projection onto a template ─────────────────────────────────────────


def _round_fields_declared(declared: Iterable[str], ordinal: int) -> list[str]:
    """Every id the template declares bearing *ordinal*, group included."""
    pattern = re.compile(rf"^{_ROUND_PREFIX}_{ordinal}(?:_.*)?$")
    return sorted(name for name in declared if pattern.match(name))


def build_fill_spec(
    drawing: CalendarDrawing,
    root,
    *,
    asset_directories: Mapping[str, Path] | None = None,
) -> FillSpec:
    """Project *drawing* onto *root*, deciding the crop and what leaves beside it.

    Raises :class:`CalendarDataError` where the template cannot be counted. Overflow is
    **not** raised here: it is reported through ``row_count`` so the render service issues
    the capacity problem in one place, with the count, capacity and template named.

    *asset_directories* is the ``{asset class: directory}`` map every other graphic's
    builder takes, and is taken here for the same reason: it is what
    ``image_render_service.spec_builder_with_faults`` hands a builder, so a calendar that
    named its two directories as separate keyword arguments could not be routed through
    the shared helper and resolved them by hand instead. That hand-rolled resolution
    produced *relative* paths where every other path produced absolute ones, and a
    relative href reaches the rasteriser as a file it cannot find — see
    ``leaguebot.image.utils.svg_fill._as_href``.
    """
    catalogue = catalogue_for(TEMPLATE_KEY)
    index = FieldIndex(root)
    declared = index.declared()

    try:
        capacity = catalogue.capacity(root) or 0
    except CapacityError as exc:
        raise CalendarDataError(str(exc)) from exc

    drawn = drawing.rounds[:capacity]
    final_ordinal = drawn[-1].ordinal if drawn else 0

    text: dict[str, str] = {}
    empty: list[str] = []
    empty_quietly: list[str] = []
    image_data: dict[str, tuple[str, str]] = {}

    def put(field_id: str, value: str) -> None:
        """Fill where declared; empty rather than dash where the value does not apply."""
        if field_id not in declared:
            return
        if value:
            text[field_id] = value
        else:
            empty.append(field_id)

    def put_format(field_id: str, value: str) -> None:
        """Fill the format label where declared; empty it quietly where it is blank.

        A blank format label is the value determined, not one that could not be: the
        label of a normal round is blank by design, so that the template's chrome decides
        whether an ordinary round is marked. A field the data determine to be empty "is no
        error at all ... nothing shall be reported" (image spec, on a field determined to
        be empty), so it goes to ``empty_quietly`` and raises no notice.
        """
        if field_id not in declared:
            return
        if value:
            text[field_id] = value
        else:
            empty_quietly.append(field_id)

    put("division_name", drawing.division_name)

    # A league's own template may carry its division's logo, keyed on the division's name
    # (2026-09-02). Nothing the bot ships declares the slot, so this is inert until a league
    # draws one into a template of its own -- and a division with no artwork gets the packaged
    # blank, silently, which is the ordinary state rather than a gap worth reporting.
    if DIVISION_LOGO_FIELD in declared:
        image_data[DIVISION_LOGO_FIELD] = (DIVISION_LOGO_ASSET, drawing.division_name)
    put("season_number", drawing.season_number or "")
    put("division_tier", drawing.division_tier or "")

    for entry in drawn:
        prefix = f"{_ROUND_PREFIX}_{entry.ordinal}"
        put(f"{prefix}_number", entry.number)
        put(f"{prefix}_country_name", entry.country_name)
        put(f"{prefix}_race_name", entry.race_name)
        put(f"{prefix}_track_name", entry.track_name)
        put_format(f"{prefix}_format", entry.format_label)
        put(f"{prefix}_date", entry.date_text)
        put(f"{prefix}_time", entry.time_text)
        # A round is pictured two ways and the template chooses, round by round: the
        # country flag, the circuit map, both, or neither (044, XIV.13). Each is optional
        # and answers its own miss with its own class's fallback — a flag that does not
        # resolve never draws the map, and the reverse.
        #
        # A mystery round conceals its track and thereby its country, and both data are
        # already the ``Mystery`` literal by the resolution above, so each class resolves
        # its own ``mystery.svg`` with no special case here.
        if f"{prefix}_flag" in declared:
            image_data[f"{prefix}_flag"] = ("flag", entry.country_name)
        if f"{prefix}_image" in declared:
            image_data[f"{prefix}_image"] = ("track", entry.image_datum)

    # The overlay a cancelled round is drawn under (#175). Every calendar template declares
    # one per round; it stays over a round called off and leaves every other, so a round
    # still to be raced is drawn exactly as it was before the overlay existed.
    remove: list[str] = [
        f"{_ROUND_PREFIX}_{entry.ordinal}_cancelled"
        for entry in drawn
        if not entry.cancelled
        and f"{_ROUND_PREFIX}_{entry.ordinal}_cancelled" in declared
    ]

    # Rounds the template declares beyond the division's last. The crop removes whatever
    # is drawn *below* the cut; whatever stands *beside* the final round is above it and
    # must leave by its group. The two divide the work between them.
    off_canvas: set[str] = set()
    crop_id = f"{_ROUND_PREFIX}_{final_ordinal}_vertical_crop_point"
    crop_y = _y_of(index, crop_id)

    for ordinal in range(final_ordinal + 1, capacity + 1):
        group_id = f"{_ROUND_PREFIX}_{ordinal}_group"
        # Every field of a round the division does not hold leaves the canvas one way or
        # the other, so none of them is an unresolved field (Constitution XIV.3).
        off_canvas.update(_round_fields_declared(declared, ordinal))
        if not _any_field_above(index, ordinal, crop_y):
            continue  # below the cut — the crop removes it
        if group_id in declared:
            remove.append(group_id)
        else:
            remove.extend(
                name
                for name in _round_fields_declared(declared, ordinal)
                if name not in remove
            )

    spec = FillSpec(
        root=root,
        image_type=TEMPLATE_KEY,
        text=text,
        empty=empty,
        empty_quietly=empty_quietly,
        remove=remove,
        off_canvas=off_canvas,
        crop=crop_id if crop_id in declared else None,
        # Only the template's *last* declared round is expected to crop at the canvas
        # height. A division drawn shorter crops higher by design, and must raise nothing.
        crop_is_final=final_ordinal == capacity,
        row_count=drawing.round_count,
        image_data=image_data,
        catalogue=catalogue,
    )
    # Each class draws from its own configured directory, and never from the other's
    # (044). A flag that does not resolve draws the flag directory's fallback, never a
    # circuit map, and the reverse. Only the classes this graphic draws are taken from
    # the map, so a caller handing over the whole configuration cannot widen what the
    # calendar reaches for.
    #
    # **The set must name every class this builder puts into `image_data`** (2026-09-02).
    # This is the only builder that narrows the map -- the other seven pass it through
    # whole -- and narrowing it without the division logo populated the field and then
    # removed the directory it resolves in, so `svg_fill` reported the class as "not
    # configured" and abandoned every calendar render of any league whose template declared
    # the slot. A field written above and a class named here are two halves of one
    # statement; changing either alone is what breaks it.
    directories = {
        asset_class: directory
        for asset_class, directory in (asset_directories or {}).items()
        if asset_class in ("track", "flag", DIVISION_LOGO_ASSET) and directory is not None
    }
    if directories:
        spec.asset_directories = directories
    return spec


def _y_of(index: FieldIndex, field_id: str) -> float | None:
    # Reuses the fill pipeline's own geometry so the crop decision here and the cut there
    # cannot disagree about where a node sits.
    from leaguebot.image.utils.svg_fill import _element_y

    element = index.resolve(field_id)
    return None if element is None else _element_y(element)


def _any_field_above(index: FieldIndex, ordinal: int, crop_y: float | None) -> bool:
    """True where any field of *ordinal* sits at or above the cut.

    With no crop point resolved there is nothing to be above, so the round is treated as
    standing beside the final one and is removed — the safer reading, since leaving it
    would draw a round the division does not hold.
    """
    if crop_y is None:
        return True
    for name in _round_fields_declared(index.declared(), ordinal):
        element = index.resolve(name)
        if element is None:
            continue
        y = _y_of(index, name)
        if y is not None and y < crop_y:
            return True
    return False
