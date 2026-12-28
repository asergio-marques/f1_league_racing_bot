"""Dataclasses for the Image Module.

``ValidityReport`` and ``RenderOutcome`` have shapes the image specification constrains directly:

* ``ValidityReport.depth_checked`` exists because a template checked only to Layer 1 may
  not be presented as though it had passed a deeper check [IMG-REP-034]. A bare boolean cannot
  express that.
* ``RenderOutcome`` carries ``problem`` and ``notices`` separately because they are
  distinct outcomes [IMG-PST-007, IMG-PST-019]: a problem aborts the render, a notice survives it.
  ``png_paths`` is empty whenever ``problem`` is set, so no caller can receive a partial image or
  mistake a degraded render for a clean one.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from leaguebot.core.models.fault_source import FaultSource, FaultWords


# ── Persisted entities ────────────────────────────────────────────────────


@dataclass
class ImageConfig:
    module_enabled: bool

    # Template location
    template_directory: str
    calendar_template: str
    lineup_template: str
    results_qualifying_template: str
    results_race_template: str
    standings_drivers_template: str
    standings_constructors_template: str
    attendance_template: str
    rsvp_template: str
    weather_p1_template: str
    weather_p2_template: str
    weather_p3_template: str
    weather_p2_sprint_template: str
    weather_p3_sprint_template: str
    weather_mystery_template: str
    verdicts_template: str
    verdict_banner_template: str

    # Asset location
    track_image_directory: str
    team_image_directory: str
    flag_directory: str
    driver_image_directory: str
    marker_directory: str
    weather_icon_directory: str
    tyre_directory: str
    division_logo_directory: str

    # Driver portraits obtained from Discord
    use_pfp: bool
    pfp_prerender: bool
    pfp_daily: bool
    pfp_daily_time: str       # 'HH:MM', read as UTC

    # Presentation preferences
    time_zone: str
    time_format: str          # '12H' | '24H'
    date_format: str          # token; see leaguebot.image.utils.date_formatting.DATE_FORMATS
    fastest_lap_colour: str   # '#RRGGBB'

    # Per-tier template colours. Off by default; nothing the bot ships declares a
    # colour slot, so the feature draws nothing until a league marks up a template of its own.
    #
    # The one field here carrying a default, and it earns it twice over. It matches the SQL
    # `DEFAULT 0`, so the two cannot drift; and a config object assembled somewhere other
    # than from a row — which several callers do — then means "off" rather than raising,
    # which is the only safe reading for a feature flag.
    per_tier_colour_enabled: bool = False

    #: Whether a driver's nationality is accepted at all: given in the signup wizard, or set by
    #: a league manager. On by default, matching the SQL `DEFAULT 1`, so a config object assembled
    #: somewhere other than from a row reads as the league's default, not as a refusal.
    nationality_accepted: bool = True


@dataclass
class ImageAspectToggle:
    aspect: str
    enabled: bool


@dataclass
class RenderNotice:
    """A non-fatal degradation a render survived [IMG-PST-007, IMG-PST-019]."""

    image_type: str
    #: One of the `NOTICE_...` constants of `image_constants`, whose `KIND_WORDS` holds every
    #: kind with the words a league reads for it.
    notice_kind: str
    detail: str
    field_id: str | None = None


# ── Validity layers [IMG-TPL-004, IMG-TPL-015] ────────────────────────────

#: Layer numbers. Layers 1 to 3 are implemented (`LAYERS`); LAYER_TRIAL_RENDER is reserved so
#: that its numbering is settled before its definition arrives.
LAYER_RESOLUTION = 1
LAYER_CATALOGUE = 2       # needs the image type's field catalogue
LAYER_BOUNDS = 3          # needs the catalogue plus which fields are bounded
LAYER_TRIAL_RENDER = 4    # reserved — needs sample data per type

LAYER_NAMES = {
    LAYER_RESOLUTION: "Resolution",
    LAYER_CATALOGUE: "Catalogue conformance",
    LAYER_BOUNDS: "Bounds declaration",
    LAYER_TRIAL_RENDER: "Trial render",
}

# ── Problems [IMG-PST-007, IMG-PST-019] ───────────────────────────────────

#: A problem aborts whatever it is met by. Each kind is distinguishable from every other,
#: because a refused command, a season review and a refused confirmation must each name what is
#: at fault specifically.
PROBLEM_EXTENSION = "EXTENSION"
PROBLEM_NOT_FOUND = "NOT_FOUND"
PROBLEM_NOT_SVG = "NOT_SVG"
PROBLEM_MISSING_MANDATORY_FIELD = "MISSING_MANDATORY_FIELD"
#: Slots of one asset class drawn at shapes that disagree with each other, or a slot
#: claiming to stretch whose class may not [IMG-ART-019, IMG-ART-023]. Its own kind because a
#: shape fault is not a missing field: it reported as one until now, and told a league
#: their drawing was "missing something the bot has to fill in" when nothing was missing.
PROBLEM_ASPECT_DISAGREEMENT = "ASPECT_DISAGREEMENT"
PROBLEM_UNRESOLVED_VALUE = "UNRESOLVED_VALUE"
PROBLEM_UNKNOWN_FIELD = "UNKNOWN_FIELD"
PROBLEM_ASSET_UNRESOLVED = "ASSET_UNRESOLVED"
PROBLEM_CAPACITY_EXCEEDED = "CAPACITY_EXCEEDED"
#: The converter wrote an image larger than Discord accepts: the league can shrink its canvas
#: or artwork. Any other conversion failure is a :data:`PROBLEM_DRAWING_FAULT`.
PROBLEM_RASTERISER = "RASTERISER"
#: The converter is not installed on the machine running the bot. It keeps its words, and only the
#: host can put it right.
PROBLEM_CONVERTER_ABSENT = "CONVERTER_ABSENT"
#: A wrapped field the template gives no leading, or no room, to lay out [IMG-TXT-021 to
#: IMG-TXT-026]. Both are **structural** — read off the template alone — so both are complete at
#: every one of the three validity moments and refuse at each. A `shape-inside` naming a rectangle
#: the template does not declare is the third of that family and reports as
#: :data:`PROBLEM_UNRESOLVED_VALUE`, the field having no extent to be resolved against.
PROBLEM_WRAP_NO_LEADING = "WRAP_NO_LEADING"
PROBLEM_WRAP_NO_EXTENT = "WRAP_NO_EXTENT"
#: The one kind no league can provoke: a render asked for a type the module does not
#: know. It is a Problem rather than an exception so every failure path returns
#: uniformly and no traceback escapes into a Discord surface.
PROBLEM_UNKNOWN_IMAGE_TYPE = "UNKNOWN_IMAGE_TYPE"

#: A fault in the bot met while drawing a graphic: in assembling its data, filling its template
#: or converting it. Like :data:`PROBLEM_UNKNOWN_IMAGE_TYPE` no league can provoke or put it
#: right, so its detail is the kind of fault in plain words and the exception is for the log.
PROBLEM_DRAWING_FAULT = "DRAWING_FAULT"

#: Kinds a user can neither cause nor fix. Their detail is for the log, not the caller.
INTERNAL_PROBLEM_KINDS = frozenset({PROBLEM_UNKNOWN_IMAGE_TYPE, PROBLEM_DRAWING_FAULT})


@dataclass
class Problem:
    """A fatal outcome, structured so it can be rendered into three surfaces.

    The same problem becomes a command rejection, a season-approval refusal and a log
    entry, and each must name the individual template at fault — never a group, never a
    count.
    """

    kind: str
    detail: str
    template_key: str | None = None
    field_id: str | None = None

    @property
    def is_internal(self) -> bool:
        """True when a user could neither have caused this nor act on it."""
        return self.kind in INTERNAL_PROBLEM_KINDS

    @property
    def source(self) -> FaultSource:
        """Where the fault lies: the bot's for an internal kind, the host's where the converter
        is absent, otherwise the league's."""
        if self.kind == PROBLEM_CONVERTER_ABSENT:
            return FaultSource.HOST
        return FaultSource.BOT if self.is_internal else FaultSource.LEAGUE

    @property
    def words(self) -> FaultWords:
        """The problem's detail, marked with where its fault lies, for a line that carries it to a
        posting module, which adds what puts it right."""
        return FaultWords(self.detail, self.source)

    def message(self, label: str | None = None) -> str:
        """The sentence shown to a user.

        An internal problem says only that the graphic could not be produced: echoing a
        detail nobody can act on invites a league to go looking for a fault of their own.
        """
        if self.is_internal:
            return (
                "this image could not be produced — the fault has been recorded for "
                "the bot's operator."
            )
        prefix = f"{label}: " if label else ""
        if self.field_id:
            return f"{prefix}`{self.field_id}` — {self.detail}"
        return f"{prefix}{self.detail}"


class DrawingRefused(Exception):
    """Base of an error raised on purpose while a picture is drawn, worded for the league and
    something the league can put right: a division with no round to draw, a template that
    declares no slot for what the data holds.

    Of what the render's data build or fill raises, only one of these is the league's to put
    right: the render turns it into a problem, which a caller answers in its own words. Any other
    exception there is a fault in the bot, which the render also returns as a problem by default
    and raises where the caller has no fallback and asks it to (`raise_faults`). A deliberate
    refusal that later becomes reachable inside the data build or fill joins this class then; one
    that does not derive from it is reported as a fault.
    """


# ── Derived types (not persisted) ─────────────────────────────────────────


@dataclass
class ValidityReport:
    """Per-template validity, checked to a declared depth [IMG-REP-034]."""

    template_key: str
    resolved_path: Path | None
    valid: bool
    depth_checked: int
    failed_layer: int | None = None
    reason: str | None = None

    #: Every per-tier colour slot this template marks, empty for a template that
    #: marks none — which is every template the bot ships. Recorded here because Layer 1
    #: has already parsed the file and the alternative is reading all sixteen a second
    #: time to ask one question about them.
    colour_slots: frozenset[str] = frozenset()


@dataclass
class DirectoryReport:
    """Per-asset-directory validity. Same terms as ValidityReport."""

    directory_key: str
    resolved_path: Path | None
    valid: bool
    reason: str | None = None


# The three states an aspect is shown in [IMG-REP-018].
STATE_ENABLED = "ENABLED"
STATE_DISABLED = "DISABLED"
STATE_ENABLED_INVALID = "ENABLED_INVALID"


@dataclass
class AspectStatus:
    """Per-aspect rollup over the 1, 2 or 6 templates backing it."""

    aspect: str
    state: str
    template_reports: list[ValidityReport] = field(default_factory=list)
    blocking_reasons: list[str] = field(default_factory=list)

    #: Why a DISABLED aspect is off, and what it would meet were it switched on. Kept
    #: apart from ``blocking_reasons``: those are what stop an *enabled* aspect
    #: rendering, and `/images toggle` reads them on that meaning alone.
    disabled_reasons: list[str] = field(default_factory=list)

    @property
    def reasons(self) -> list[str]:
        """Every line a report prints beneath this aspect, whatever its state.

        Both surfaces render this rather than either list, so a state that explains
        itself in one of them explains itself in the other.
        """
        return self.blocking_reasons + self.disabled_reasons


@dataclass
class FillResult:
    """Outcome of filling a template. Reports rather than raises [IMG-TPL-024]."""

    svg: bytes
    canvas: tuple[int, int]
    unresolved: list[str] = field(default_factory=list)
    notices: list[RenderNotice] = field(default_factory=list)


@dataclass
class RenderOutcome:
    """Outcome of a render. ``png_paths`` is empty iff ``problem`` is set."""

    png_paths: list[Path] = field(default_factory=list)
    problem: Problem | None = None
    notices: list[RenderNotice] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.problem is None


class PostingOrigin(Enum):
    """Who asked for a posting — `docs/design/image_module.md`, "A command whose
    picture cannot be drawn".

    Never inferred. The obvious inference, "is there an Interaction in scope?", is wrong
    for a command that schedules later work and for the retry queue re-posting something
    a command originated. Every call site states which it is, and there is no default, so
    a new one cannot fall into the wrong behaviour by omission.
    """

    #: A user ran a command that posts. On a problem: reject, post nothing, tell them.
    COMMANDED = "COMMANDED"

    #: A horizon, the scheduler, startup, the retry queue. On a problem: text fallback.
    SCHEDULED = "SCHEDULED"
