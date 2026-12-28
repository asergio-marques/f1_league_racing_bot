"""Resolve and project a weather graphic — one phase of one round of one division.

**One utility serves all six templates.** The three phases and the mystery notice draw one
subject and differ only in which parts of it they carry, so the resolution is parameterised by
phase rather than split six ways.

Nothing here is computed or formatted. The weather module hands the graphic the words of its
forecast, composed as the textual forecast composes them (:class:`ForecastValues`,
[IMG-SHW-003]), so the picture and the message cannot disagree, and the image module imports nothing
of the weather module's. A change to how the forecast words any of them reaches the graphic by the
same stroke, with nothing here to change.

Two rules shape this module:

* the **selecting datum** [IMG-WEA-004] — :func:`weather_template_key` is a pure function of the
  phase and the round's format, and reads nothing else;
* **channel markup is not content** (`docs/design/image_module.md`, "Image is asked only to
  draw") — the summary is handed as a value, unadorned, and never by stripping the italics out of
  the forecast message's own rendering.

The fields the templates may hold are those of [IMG-WEA-005], [IMG-WEA-006], [IMG-WEA-007] and
[IMG-WEA-008].
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from leaguebot.image.models.image_catalogues import (
    DIVISION_LOGO_ASSET,
    DIVISION_LOGO_FIELD,
    CapacityError,
    catalogue_for,
)
from leaguebot.image.models.forecast_values import ForecastValues
from leaguebot.image.models.image_module import DrawingRefused
from leaguebot.image.utils.svg_document import FieldIndex
from leaguebot.image.utils.svg_fill import FillSpec

log = logging.getLogger(__name__)

_SESSION_PREFIX = "session"
_SLOT_PREFIX = "slot"

#: Phase → its template key for a round of every format but the sprint.
_PLAIN_KEYS = {
    1: "weather_p1_template",
    2: "weather_p2_template",
    3: "weather_p3_template",
}

#: Phase → its template key for a round of the sprint format. Phase 1 draws no session, so one
#: template serves every format and the sprint variant does not arise for it.
_SPRINT_KEYS = {
    1: "weather_p1_template",
    2: "weather_p2_sprint_template",
    3: "weather_p3_sprint_template",
}

MYSTERY_TEMPLATE_KEY = "weather_mystery_template"

class WeatherDataError(DrawingRefused):
    """A fatal disagreement between a round and what a weather graphic needs.

    Raised before anything is drawn. A posting no command triggered falls back to the textual
    forecast; a commanded one is rejected and nothing is posted (`docs/design/image_module.md`, "A
    command whose picture cannot be drawn").
    """


def _format_key(round_format: str | None) -> str:
    if round_format is None:
        return "NORMAL"
    raw = getattr(round_format, "value", round_format)
    return str(raw).rsplit(".", 1)[-1].upper()


def weather_template_key(phase: int, round_format: str | None) -> str:
    """The template a phase of a round of *round_format* is drawn from.

    A pure function of its two arguments: the format is the datum that selects among an aspect's
    slots, and the selection is a function of that datum alone.

    Three things it deliberately does **not** do [IMG-WEA-004]:

    * it does not count the sessions the round actually holds. That gives the same answer for
      every format the bot can schedule today and the wrong one the day a format is added: the
      format is the datum, and the session count is a consequence of it;
    * it does not read any configuration beyond the one naming the six templates;
    * it does not fall back to the other slot when the selected one is unconfigured or
      invalid. Drawing a sprint round's four sessions on a canvas authored for two is the
      fault [IMG-TPL-010] exists to catch, reached by the module's own hand.
    """
    key = _format_key(round_format)
    if key == "MYSTERY":
        return MYSTERY_TEMPLATE_KEY
    table = _SPRINT_KEYS if key == "SPRINT" else _PLAIN_KEYS
    try:
        return table[int(phase)]
    except (KeyError, TypeError, ValueError):
        raise WeatherDataError(
            f"there is no weather template for phase {phase!r}; the module draws phases 1, 2 "
            f"and 3 and the notice of a mystery round"
        ) from None


@dataclass(frozen=True)
class SlotDrawing:
    """One in-game weather slot of one session, in the order it was drawn."""

    ordinal: int
    label: str


@dataclass(frozen=True)
class SessionDrawing:
    """One session of the round, in the order the sessions are run."""

    ordinal: int
    name: str
    weather_type: str | None = None
    summary: str | None = None
    slots: list[SlotDrawing] = field(default_factory=list)

    @property
    def slot_count(self) -> int:
        return len(self.slots)


@dataclass(frozen=True)
class WeatherDrawing:
    """One weather graphic, resolved and ready to project onto a template."""

    template_key: str
    phase: int
    division_name: str
    round_number: str
    phase_description: str | None = None
    track_name: str | None = None
    race_name: str | None = None
    country_name: str | None = None
    track_datum: str | None = None
    rain_probability: str | None = None
    division_tier: str | None = None
    season_number: str | None = None
    sessions: list[SessionDrawing] = field(default_factory=list)

    @property
    def session_count(self) -> int:
        return len(self.sessions)

    @property
    def is_mystery(self) -> bool:
        return self.template_key == MYSTERY_TEMPLATE_KEY


# ── 1. Resolution ─────────────────────────────────────────────────────────


def resolve_drawing(
    *,
    phase: int,
    division_name: str,
    round_number: str | int,
    round_format: str | None = None,
    track_name: str | None = None,
    race_name: str | None = None,
    country_name: str | None = None,
    values: ForecastValues | None = None,
    division_tier: str | int | None = None,
    season_number: str | int | None = None,
    template_key: str | None = None,
) -> WeatherDrawing:
    """Resolve every value a weather graphic draws.

    *values* is what the weather module composed and handed: the phase's description, the
    likelihood of rain as text, which Phases 2 and 3 carry though neither of their messages does
    ([IMG-WEA-016, WTH-PST-019], the text path having published it in another message of the same
    flow), and, one per session in the order the sessions are run, its label, weather type and
    slots. Phase 1 and the mystery notice take no session.
    """
    key = template_key or weather_template_key(phase, round_format)

    # A round of the mystery format runs no phase and computes no forecast. Its notice says a
    # forecast is not coming, and carries the heading fields naming who and when — no track,
    # no session, no likelihood [IMG-WEA-008].
    if key == MYSTERY_TEMPLATE_KEY:
        return WeatherDrawing(
            template_key=key,
            phase=phase,
            division_name=division_name,
            round_number=str(round_number),
            division_tier=None if division_tier is None else str(division_tier),
            season_number=None if season_number is None else str(season_number),
        )

    drawn: list[SessionDrawing] = []
    if phase in (2, 3) and values is not None:
        for ordinal, entry in enumerate(values.sessions, start=1):
            drawn.append(
                SessionDrawing(
                    ordinal=ordinal,
                    name=entry.label,
                    weather_type=entry.weather_type or None,
                    summary=entry.summary or None,
                    slots=[
                        SlotDrawing(ordinal=i, label=str(label))
                        for i, label in enumerate(entry.slots, start=1)
                    ],
                )
            )

    return WeatherDrawing(
        template_key=key,
        phase=phase,
        division_name=division_name,
        round_number=str(round_number),
        phase_description=None if values is None else values.description,
        track_name=track_name or None,
        race_name=race_name or None,
        country_name=country_name or None,
        track_datum=track_name or None,
        rain_probability=None if values is None else values.rain_probability,
        division_tier=None if division_tier is None else str(division_tier),
        season_number=None if season_number is None else str(season_number),
        sessions=drawn,
    )


# ── 2. Projection ─────────────────────────────────────────────────────────


def _ids_bearing(declared, stem: str) -> list[str]:
    return sorted(
        name for name in declared if name == stem or name.startswith(f"{stem}_")
    )


def build_fill_spec(
    drawing: WeatherDrawing,
    root,
    *,
    asset_directories: Mapping[str, Path] | None = None,
) -> FillSpec:
    """Project *drawing* onto *root*, deciding what leaves the canvas beside it.

    Raises :class:`WeatherDataError` where the template's sessions or slots cannot be counted
    — a gap in either numbering, or a declaration below the floor its slot requires [IMG-WEA-009 to
    012]. Both are structural faults of the file and are refused at every validity moment;
    meeting one here means the template was changed since it was named.
    """
    catalogue = catalogue_for(drawing.template_key)
    declared = FieldIndex(root).declared()

    try:
        capacity = catalogue.capacity(root) or 0
    except CapacityError as exc:
        raise WeatherDataError(str(exc)) from exc

    text: dict[str, str] = {}
    empty: list[str] = []
    empty_quietly: list[str] = []
    remove: list[str] = []
    image_data: dict[str, tuple[str, str]] = {}
    off_canvas: set[str] = set()

    def put(field_id: str, value: str | None) -> None:
        """A value the graphic must carry; emptied quietly where the data hold none."""
        if field_id not in declared:
            return
        if value:
            text[field_id] = value
        else:
            empty_quietly.append(field_id)

    def put_optional(field_id: str, value: str | None) -> None:
        """An optional value, whose chrome leaves with it where a group is declared.

        A template composing a fixed label around the tier, or a separator between the grand
        prix name and the country, declares the group so that neither is left standing empty
        under a label naming what is not there [IMG-TPL-033].
        """
        if field_id not in declared:
            return
        if value:
            text[field_id] = value
            return
        group_id = f"{field_id}_group"
        if group_id in declared:
            off_canvas.update(_ids_bearing(declared, group_id))
            remove.append(group_id)
        else:
            empty.append(field_id)

    put("division_name", drawing.division_name)

    # The division's logo, where a league's own template declares the slot (2026-09-02).
    if DIVISION_LOGO_FIELD in declared:
        image_data[DIVISION_LOGO_FIELD] = (DIVISION_LOGO_ASSET, drawing.division_name)
    put("round_number", drawing.round_number)

    if not drawing.is_mystery:
        put("phase_description", drawing.phase_description)
        put("race_name", drawing.race_name)
        put_optional("track_name", drawing.track_name)
        put_optional("country_name", drawing.country_name)
        put_optional("rain_probability", drawing.rain_probability)

    put_optional("season_number", drawing.season_number)
    put_optional("division_tier", drawing.division_tier)

    # The round's **country flag**, resolved from the country by the module's slug rule. A
    # forecast heads a round rather than picturing it, so it draws no circuit map: a
    # track-class field is drawn on the calendar and the check-in graphic alone [IMG-ART-038]. The
    # mystery notice declares neither.
    if "track_flag" in declared and not drawing.is_mystery:
        if drawing.country_name:
            image_data["track_flag"] = ("flag", drawing.country_name)
        else:
            group_id = "track_flag_group"
            if group_id in declared:
                off_canvas.update(_ids_bearing(declared, group_id))
                remove.append(group_id)
            else:
                remove.append("track_flag")

    drawn = drawing.sessions[:capacity] if capacity else []
    nested = catalogue.rows.nested if catalogue.rows is not None else None

    for session in drawn:
        stem = f"{_SESSION_PREFIX}_{session.ordinal}"
        put(f"{stem}_name", session.name)
        put(f"{stem}_slot_type", session.weather_type)
        put_optional(f"{stem}_summary", session.summary)

        if f"{stem}_slot_type_icon" in declared:
            if session.weather_type:
                image_data[f"{stem}_slot_type_icon"] = ("weather", session.weather_type)
            else:
                remove.append(f"{stem}_slot_type_icon")

        if nested is None:
            continue

        slot_capacity = nested.declared_capacity(stem, declared)
        for slot in session.slots[:slot_capacity]:
            slot_stem = f"{stem}_{_SLOT_PREFIX}_{slot.ordinal}"
            put(f"{slot_stem}_label", slot.label)
            if f"{slot_stem}_icon" in declared:
                image_data[f"{slot_stem}_icon"] = ("weather", slot.label)

        # Slots the template declares beyond those drawn for this session. Each leaves by its
        # group, and no error is reported: the floor is the greatest the slot's formats can
        # demand, so a shorter session reaching it by removal is the ordinary case and not a
        # degradation.
        for ordinal in range(session.slot_count + 1, slot_capacity + 1):
            slot_stem = f"{stem}_{_SLOT_PREFIX}_{ordinal}"
            group_id = f"{slot_stem}_group"
            off_canvas.update(_ids_bearing(declared, slot_stem))
            if group_id in declared:
                remove.append(group_id)
            else:
                remove.extend(
                    name
                    for name in _ids_bearing(declared, slot_stem)
                    if name not in remove
                )

    # Sessions the template declares beyond the round's own — a plain template drawing a
    # normal round where an endurance round would fill it. Each leaves by its group, taking
    # every field of the session and of its slots with it [IMG-WEA-021].
    for ordinal in range(len(drawn) + 1, capacity + 1):
        stem = f"{_SESSION_PREFIX}_{ordinal}"
        group_id = f"{stem}_group"
        off_canvas.update(_ids_bearing(declared, stem))
        if group_id in declared:
            remove.append(group_id)
        else:
            remove.extend(
                name for name in _ids_bearing(declared, stem) if name not in remove
            )

    spec = FillSpec(
        root=root,
        image_type=drawing.template_key,
        text=text,
        empty=empty,
        empty_quietly=empty_quietly,
        remove=remove,
        off_canvas=off_canvas,
        row_count=drawing.session_count,
        image_data=image_data,
        catalogue=catalogue,
    )
    if asset_directories:
        spec.asset_directories = dict(asset_directories)
    return spec
