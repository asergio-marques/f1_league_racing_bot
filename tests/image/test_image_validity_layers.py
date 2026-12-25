"""Unit tests for the validity layer contract — T019, T020.

Written against specs/035-image-module/contracts/validity-layers.md and Constitution
Principle XIV.9. Layer 1 (Resolution) is the only layer implemented in this increment;
its three failure modes must be mutually distinguishable, and a missing directory must
short-circuit rather than produce sixteen identical file-not-found lines.

The four extension-point invariants (stable surface, specific attribution, declared depth,
no silent pass) are tested in this file too, added by T029-T031.
"""
from __future__ import annotations

import pytest

from leaguebot.image.models.image_constants import (
    ASPECTS,
    ASSET_DIRECTORIES,
    TEMPLATE_COLUMNS,
)
from leaguebot.image.models.image_module import (
    STATE_ENABLED,
    STATE_ENABLED_INVALID,
    ImageConfig,
)
from leaguebot.image.models.image_module import LAYER_BOUNDS, LAYER_CATALOGUE, LAYER_RESOLUTION
from leaguebot.image.services.validity.image_validity_service import (
    LayerResult,
    ResolutionLayer,
    TemplateContext,
    evaluate_template,
)

#: One file written to all sixteen template slots, so it must satisfy **every** populated
#: catalogue at once. The round fields are the calendar's (037); the reserve block is the
#: lineup's (038). The lineup's team fields are deliberately absent: they are keyed by the
#: league's own teams and are unknowable with no division in view, which is exactly why
#: Layer 2 enumerates the lineup binding-free (research R4).
VALID_SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675">'
    b'<text id="division_name">D</text>'
    b'<text id="round_1_number">1</text>'
    b'<text id="round_1_country_name">C</text>'
    b'<text id="round_1_race_name">R</text>'
    b'<text id="round_1_date">1 Jan</text>'
    b'<rect id="round_1_vertical_crop_point" x="0" y="675" width="1" height="1"/>'
    b'<g id="round_1_cancelled"/>'
    b'<g id="team_1_group"><text id="team_1_name">T</text>'
    b'<text id="team_1_driver_1_name">N</text></g>'
    b'<g id="reserve_group"><text id="reserve_driver_1_name">N</text></g>'
    b"</svg>"
)

def _results_svg(*row_columns: bytes) -> bytes:
    """A sound results template (039): five whole-graphic fields and one complete row.

    Built per kind rather than shared, because the two results templates are **siblings**
    and a field of the other's row catalogue is a fault of the file (XIV.3, v4.4.0). One
    SVG carrying both kinds' columns would be sound for neither.
    """
    columns = b"".join(b'<text id="row_1_%s">x</text>' % name for name in row_columns)
    return (
        b'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675">'
        b'<text id="division_name">D</text>'
        b'<text id="round_number">1</text>'
        b'<text id="race_name">R</text>'
        b'<text id="session_name">S</text>'
        b'<text id="result_status">F</text>'
        b'<g id="row_1_group">'
        b'<text id="row_1_position">1</text>'
        b'<text id="row_1_driver_name">N</text>'
        b'<text id="row_1_team_name">T</text>'
        b'<image id="row_1_team_image"/>'
        b'<text id="row_1_postrace_penalty">-</text>'
        b'<text id="row_1_appeal_penalty">-</text>'
        b'<text id="row_1_points">0</text>'
        + columns
        + b"</g></svg>"
    )


RESULTS_QUALIFYING_SVG = _results_svg(b"best_lap", b"gap")
RESULTS_RACE_SVG = _results_svg(b"time", b"fastest_lap", b"ingame_penalty")


def _standings_svg(*row_extra: bytes) -> bytes:
    """A sound standings template (040): three whole-graphic fields and one complete row.

    It declares **no round at all**, which is sound: the results grid is an optional unit
    (XIV.3, v4.5.0) and a template declaring none of it draws a classification alone. Built
    per championship, the two being siblings whose row catalogues differ.
    """
    extra = b"".join(b'<text id="row_1_%s">x</text>' % name for name in row_extra)
    return (
        b'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675">'
        b'<text id="division_name">D</text>'
        b'<text id="classification_label">After Round 1</text>'
        b'<text id="result_status">F</text>'
        b'<g id="row_1_group">'
        b'<text id="row_1_position">1</text>'
        b'<text id="row_1_team_name">T</text>'
        b'<image id="row_1_team_image"/>'
        b'<text id="row_1_points">0</text>'
        + extra
        + b"</g></svg>"
    )


STANDINGS_DRIVERS_SVG = _standings_svg(b"driver_name")
STANDINGS_CONSTRUCTORS_SVG = _standings_svg()

#: A sound attendance sheet (041): the two whole-graphic mandatories and one complete row.
#:
#: It declares **no round at all**, which is sound — the grid is an optional unit (XIV.3), and
#: a template declaring none of it draws the totals alone. It declares no position either: the
#: row ordinal of a sheet is a place in the layout and not a datum (XIV.11, v4.6.0).
ATTENDANCE_SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675">'
    b'<text id="division_name">D</text>'
    b'<text id="classification_label">After Round 1</text>'
    b'<g id="row_1_group">'
    b'<text id="row_1_driver_name">N</text>'
    b'<text id="row_1_points">0</text>'
    b"</g></svg>"
)

#: A sound check-in call (041). It declares **no session at all**, which is sound for the same
#: reason, and none of the values a button press can change — which is what makes the type
#: static (XIV.17).
RSVP_SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675">'
    b'<text id="division_name">D</text>'
    b'<text id="round_number">1</text>'
    b'<text id="race_name">R</text>'
    b'<text id="round_format">Normal</text>'
    b'<text id="round_date">1 Jan 2026</text>'
    b'<text id="round_time">20:00 UTC</text>'
    b"</svg>"
)


#: The weather headings every phase graphic must carry (042).
_WEATHER_HEADING = (
    b'<text id="division_name">D</text>'
    b'<text id="phase_description">P</text>'
    b'<text id="round_number">1</text>'
    b'<text id="race_name">R</text>'
)


def _weather_p2_svg(sessions: int) -> bytes:
    """A sound phase 2 template: the heading plus *sessions* complete sessions.

    It declares no slot and no summary — both belong to the phase 3 catalogue alone, and a
    phase 2 template carrying either is the wrong file for its slot (XIV.3, FR-002).
    """
    blocks = b"".join(
        b'<g id="session_%d_group">'
        b'<text id="session_%d_name">S</text>'
        b'<text id="session_%d_slot_type">Mixed</text>'
        b"</g>" % (n, n, n)
        for n in range(1, sessions + 1)
    )
    return (
        b'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675">'
        + _WEATHER_HEADING
        + blocks
        + b"</svg>"
    )


def _weather_p3_svg(sessions: int, slots: int) -> bytes:
    """A sound phase 3 template: *sessions* sessions of *slots* slots apiece.

    The slot count is the floor its slot requires — three for the sprint variant (the feature
    race being the longest session a sprint round holds) and four for the plain one (the
    endurance race). Declaring fewer is refused at every validity moment (XIV.12, v4.7.0).
    """
    blocks = b""
    for n in range(1, sessions + 1):
        cells = b"".join(
            b'<g id="session_%d_slot_%d_group">'
            b'<text id="session_%d_slot_%d_label">Clear</text>'
            b"</g>" % (n, m, n, m)
            for m in range(1, slots + 1)
        )
        blocks += (
            b'<g id="session_%d_group"><text id="session_%d_name">S</text>' % (n, n)
            + cells
            + b"</g>"
        )
    return (
        b'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675">'
        + _WEATHER_HEADING
        + blocks
        + b"</svg>"
    )


WEATHER_P1_SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675">'
    + _WEATHER_HEADING
    + b'<text id="rain_probability">30%</text>'
    + b"</svg>"
)

#: The notice of a mystery round — the heading fields naming who and when, and nothing else.
WEATHER_MYSTERY_SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675">'
    b'<text id="division_name">D</text>'
    b'<text id="round_number">1</text>'
    b"</svg>"
)

WEATHER_SVGS = {
    "weather_p1_template": WEATHER_P1_SVG,
    "weather_p2_template": _weather_p2_svg(2),
    "weather_p2_sprint_template": _weather_p2_svg(4),
    "weather_p3_template": _weather_p3_svg(2, 4),
    "weather_p3_sprint_template": _weather_p3_svg(4, 3),
    "weather_mystery_template": WEATHER_MYSTERY_SVG,
}

#: A verdict template: the eight mandatory fields and nothing else. It declares no
#: collection, so there is no member to repeat and nothing to count (043).
VERDICTS_SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675">'
    b'<text id="division_name">D</text>'
    b'<text id="round_number">1</text>'
    b'<text id="session_name">Race</text>'
    b'<text id="verdict_stage">Post-Race Penalty</text>'
    b'<text id="driver_name">A Driver</text>'
    b'<text id="penalty">5 seconds added</text>'
    b'<text id="description">Contact at turn four.</text>'
    b'<text id="justification">Video evidence reviewed.</text>'
    b"</svg>"
)


#: The banner heads a batch of verdicts and names nobody, so the division and the round
#: are the whole of what it must carry. A bare canvas will not do: it is a sibling of the
#: standings and results templates, and the shared VALID_SVG declares their fields.
VERDICT_BANNER_SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="304">'
    b'<text id="division_name">D</text>'
    b'<text id="round_number">1</text>'
    b"</svg>"
)


def sound_bytes(template_key: str) -> bytes:
    """The soundest bytes for *template_key* at the depth its type is checked to."""
    if template_key == "verdicts_template":
        return VERDICTS_SVG
    if template_key == "verdict_banner_template":
        return VERDICT_BANNER_SVG
    if template_key == "results_qualifying_template":
        return RESULTS_QUALIFYING_SVG
    if template_key == "results_race_template":
        return RESULTS_RACE_SVG
    if template_key == "standings_drivers_template":
        return STANDINGS_DRIVERS_SVG
    if template_key == "standings_constructors_template":
        return STANDINGS_CONSTRUCTORS_SVG
    if template_key == "attendance_template":
        return ATTENDANCE_SVG
    if template_key == "rsvp_template":
        return RSVP_SVG
    if template_key in WEATHER_SVGS:
        return WEATHER_SVGS[template_key]
    return VALID_SVG


#: The image types whose catalogue is populated, and to which Layer 2 therefore applies.
#: Every other type is checked to Layer 1 alone and must be *reported* as such (XIV.9.4).
#: As of 052 that is **all sixteen** — the verdict banner was the last to be specified.
POPULATED = {
    "calendar_template",
    "lineup_template",
    "results_qualifying_template",
    "results_race_template",
    "standings_drivers_template",
    "standings_constructors_template",
    "attendance_template",
    "rsvp_template",
    "weather_p1_template",
    "weather_p2_template",
    "weather_p2_sprint_template",
    "weather_p3_template",
    "weather_p3_sprint_template",
    "weather_mystery_template",
    "verdicts_template",
    "verdict_banner_template",
}

#: The key a test *empties* when it needs a type with no catalogue at all. No type is
#: naturally in that state any more, but XIV.9.4's "no silent pass" must still hold for
#: whichever type is specified next, so the behaviour is staged rather than dropped.
UNSPECIFIED_KEY = "verdicts_template"
VIEWBOX_ONLY_SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 600"></svg>'
NO_CANVAS_SVG = b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'
NOT_SVG = b"this is not markup at all"
MALFORMED_SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><g></svg>'
WRONG_ROOT = b'<html><body>nope</body></html>'


def _config(template_directory: str, **overrides) -> ImageConfig:
    values = dict(
        module_enabled=True,
        template_directory=template_directory,
        # Every asset directory, pointed at the **packaged** folder rather than the
        # league one the column actually defaults to. `resources/defaults/` is tracked
        # and identical on every host; `resources/league/` is gitignored and holds
        # whatever the machine running this happens to carry.
        #
        # Derived rather than listed, so an asset class added later arrives here on its
        # own. Listing them is what made the eighth class break five fixtures at once.
        **{
            column: packaged
            for column, (_cmd, _league, packaged) in ASSET_DIRECTORIES.items()
        },
        use_pfp=False,
        pfp_prerender=True,
        pfp_daily=False,
        pfp_daily_time="03:00",
        time_zone="UTC",
        time_format="24H",
        date_format="DDD_DD_MON_YYYY",
        fastest_lap_colour="#A020F0",
        **{column: default for column, default in TEMPLATE_COLUMNS.items()},
    )
    values.update(overrides)
    return ImageConfig(**values)


@pytest.fixture()
def templates(tmp_path):
    """A directory carrying all sixteen templates, each valid."""
    directory = tmp_path / "templates"
    directory.mkdir()
    for key, filename in TEMPLATE_COLUMNS.items():
        (directory / filename).write_bytes(sound_bytes(key))
    return directory


def _evaluate(config, root, template_key):
    return evaluate_template(
        TemplateContext(config=config, template_key=template_key, root=root)
    )


# ── T019: Layer 1's three failure modes are distinguishable ───────────────


def test_all_sixteen_templates_valid_when_present(tmp_path, templates):
    config = _config("templates")
    for template_key in TEMPLATE_COLUMNS:
        report = _evaluate(config, tmp_path, template_key)
        assert report.valid, f"{template_key}: {report.reason}"
        assert report.failed_layer is None
        # All sixteen carry a catalogue as of 052, so Layers 2 and 3 both apply and every
        # sound template reaches the bounds check.
        expected = LAYER_BOUNDS if template_key in POPULATED else LAYER_RESOLUTION
        assert report.depth_checked == expected, template_key


@pytest.mark.parametrize(
    ("template_key", "filename"),
    [
        ("calendar_template", "calendar_template.svg"),
        ("attendance_template", "attendance_template.svg"),
    ],
    ids=["calendar", "attendance"],
)
def test_missing_file_reason(tmp_path, templates, template_key, filename):
    """An invalid report always carries the path searched."""
    (templates / filename).unlink()
    report = _evaluate(_config("templates"), tmp_path, template_key)

    assert not report.valid
    assert report.failed_layer == LAYER_RESOLUTION
    assert report.reason.lower().startswith("file not found")
    assert report.resolved_path is not None
    assert filename in str(report.resolved_path)


def test_unparseable_file_reason_differs_from_missing(tmp_path, templates):
    (templates / "calendar_template.svg").write_bytes(NOT_SVG)
    report = _evaluate(_config("templates"), tmp_path, "calendar_template")

    assert not report.valid
    # Distinguishability is carried by the leading clause. FR-046 forbids surfacing
    # the parser's own text, so the fault is named in the module's words after it.
    assert report.reason.lower().startswith("not a valid svg file")
    assert not report.reason.lower().startswith("file not found")


@pytest.mark.parametrize(
    "markup", [MALFORMED_SVG, WRONG_ROOT], ids=["truncated", "wrong-root"]
)
def test_unparseable_markup_is_a_parse_failure(tmp_path, templates, markup):
    """Truncated markup and a wrong root element are both parse failures."""
    (templates / "lineup_template.svg").write_bytes(markup)
    report = _evaluate(_config("templates"), tmp_path, "lineup_template")

    assert not report.valid
    assert "not a valid svg file" in report.reason.lower()


def test_no_canvas_reason_differs_from_both_others(tmp_path, templates):
    (templates / "verdicts_template.svg").write_bytes(NO_CANVAS_SVG)
    report = _evaluate(_config("templates"), tmp_path, "verdicts_template")

    assert not report.valid
    assert report.reason.lower().startswith("declares no canvas")
    assert not report.reason.lower().startswith("file not found")
    assert not report.reason.lower().startswith("not well-formed")


def test_three_failure_reasons_are_mutually_distinguishable(tmp_path, templates):
    (templates / "calendar_template.svg").unlink()
    (templates / "lineup_template.svg").write_bytes(NOT_SVG)
    (templates / "verdicts_template.svg").write_bytes(NO_CANVAS_SVG)
    config = _config("templates")

    reasons = {
        key: _evaluate(config, tmp_path, key).reason
        for key in ("calendar_template", "lineup_template", "verdicts_template")
    }
    assert len(set(reasons.values())) == 3, reasons


def test_viewbox_only_template_declares_a_canvas(tmp_path, templates, unspecified):
    (templates / TEMPLATE_COLUMNS[UNSPECIFIED_KEY]).write_bytes(VIEWBOX_ONLY_SVG)
    report = _evaluate(_config("templates"), tmp_path, UNSPECIFIED_KEY)
    assert report.valid
    assert report.depth_checked == LAYER_RESOLUTION


def test_one_bad_template_does_not_affect_the_others(tmp_path, templates):
    (templates / "weather_p1_template.svg").unlink()
    config = _config("templates")

    reports = {k: _evaluate(config, tmp_path, k) for k in TEMPLATE_COLUMNS}
    assert not reports["weather_p1_template"].valid
    assert all(r.valid for k, r in reports.items() if k != "weather_p1_template")


# ── T020: missing directory short-circuits ────────────────────────────────


def test_missing_directory_reported_once_not_sixteen_times(tmp_path):
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    config = _config("templates_that_do_not_exist")
    reports = evaluate_all_templates(config, root=tmp_path)

    assert len(reports) == 16, "every template must still receive a report"
    assert all(not r.valid for r in reports.values())

    reasons = {r.reason for r in reports.values()}
    assert len(reasons) == 1, "one shared directory-level reason, not sixteen"
    assert "director" in reasons.pop().lower()


def test_present_directory_does_not_short_circuit(tmp_path, templates):
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    (templates / "calendar_template.svg").unlink()
    reports = evaluate_all_templates(_config("templates"), root=tmp_path)

    assert len(reports) == 16
    assert not reports["calendar_template"].valid
    assert sum(1 for r in reports.values() if r.valid) == 15


def test_directory_escaping_project_root_is_reported_not_raised(tmp_path):
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    reports = evaluate_all_templates(_config("../../elsewhere"), root=tmp_path)
    assert len(reports) == 16
    assert all(not r.valid for r in reports.values())


# ── ResolutionLayer applies to everything ─────────────────────────────────


def test_resolution_layer_applies_to_every_template():
    layer = ResolutionLayer()
    assert layer.number == LAYER_RESOLUTION
    for template_key in TEMPLATE_COLUMNS:
        assert layer.applies_to(template_key)


# ══════════════════════════════════════════════════════════════════════════
# The four extension-point invariants (Constitution XIV.9) — T029, T030, T031
#
# These are what stop a later session, adding Layer 2 with a field catalogue,
# from having to rewrite this feature rather than extend it.
# ══════════════════════════════════════════════════════════════════════════


class _SyntheticCatalogueLayer:
    """A stand-in Layer 2 that a later session would write for real.

    ``applies_to`` is false for one template, standing in for an image type whose field
    catalogue has not been written yet.
    """

    number = LAYER_CATALOGUE
    name = "Catalogue conformance"

    def __init__(self, skip: set[str] | None = None, fail: set[str] | None = None) -> None:
        self._skip = skip or set()
        self._fail = fail or set()

    def applies_to(self, template_key: str) -> bool:
        return template_key not in self._skip

    def check(self, ctx: TemplateContext) -> LayerResult:
        if ctx.template_key in self._fail:
            return LayerResult(False, "missing field `driver_1_name`")
        return LayerResult(True)


# ── Invariant 2: specific attribution (T029, FR-032) ──────────────────────


def test_specific_attribution_names_weather_phase_and_variant(tmp_path, templates):
    """US3 scenario 3: phase 3 sprint alone is invalid; the other five stay valid."""
    from leaguebot.image.models.image_constants import ASPECT_TEMPLATES, TEMPLATE_LABELS
    from leaguebot.image.services.validity.aspect_status import build_aspect_statuses
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    (templates / "weather_p3_sprint_template.svg").unlink()
    reports = evaluate_all_templates(_config("templates"), root=tmp_path)

    weather_keys = ASPECT_TEMPLATES["weather"]
    assert not reports["weather_p3_sprint_template"].valid
    for key in weather_keys:
        if key != "weather_p3_sprint_template":
            assert reports[key].valid, f"{key} should be unaffected"

    statuses = {s.aspect: s for s in build_aspect_statuses({"weather": True}, reports)}
    weather = statuses["weather"]

    assert weather.state == STATE_ENABLED_INVALID
    assert len(weather.blocking_reasons) == 1
    reason = weather.blocking_reasons[0]

    # The report must name the phase AND the variant, never just "weather".
    assert TEMPLATE_LABELS["weather_p3_sprint_template"] in reason
    assert "phase 3" in reason.lower()
    assert "sprint" in reason.lower()
    assert reason.strip().lower() != "weather"


def test_sprint_and_non_sprint_variants_are_distinguishable(tmp_path, templates):
    from leaguebot.image.models.image_constants import TEMPLATE_LABELS
    from leaguebot.image.services.validity.aspect_status import build_aspect_statuses
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    (templates / "weather_p3_template.svg").unlink()
    reports = evaluate_all_templates(_config("templates"), root=tmp_path)
    statuses = {s.aspect: s for s in build_aspect_statuses({"weather": True}, reports)}
    reason = statuses["weather"].blocking_reasons[0]

    assert TEMPLATE_LABELS["weather_p3_template"] in reason
    assert "non-sprint" in reason.lower()
    # The two phase-3 labels must not collide.
    assert TEMPLATE_LABELS["weather_p3_template"] != TEMPLATE_LABELS["weather_p3_sprint_template"]


@pytest.mark.parametrize(
    ("removed", "sibling", "aspect", "word"),
    [
        # US3 scenario 4: qualifying named specifically, race reported valid.
        ("results_qualifying_template", "results_race_template", "results", "qualifying"),
        # US3 scenario 5: constructors named specifically, drivers reported valid.
        (
            "standings_constructors_template",
            "standings_drivers_template",
            "standings",
            "constructor",
        ),
    ],
    ids=["results-pair", "standings-pair"],
)
def test_specific_attribution_for_a_sibling_pair(
    tmp_path, templates, removed, sibling, aspect, word
):
    """One of a pair named specifically, its sibling reported valid (US3 scenarios 4, 5)."""
    from leaguebot.image.models.image_constants import TEMPLATE_LABELS
    from leaguebot.image.services.validity.aspect_status import build_aspect_statuses
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    (templates / f"{removed}.svg").unlink()
    reports = evaluate_all_templates(_config("templates"), root=tmp_path)

    assert not reports[removed].valid
    assert reports[sibling].valid

    statuses = {s.aspect: s for s in build_aspect_statuses({aspect: True}, reports)}
    reason = statuses[aspect].blocking_reasons[0]
    assert TEMPLATE_LABELS[removed] in reason
    assert word in reason.lower()


def test_every_template_label_is_unique():
    """Attribution is only specific if no two templates share a label."""
    from leaguebot.image.models.image_constants import TEMPLATE_LABELS

    assert len(set(TEMPLATE_LABELS.values())) == len(TEMPLATE_LABELS) == 16


@pytest.mark.parametrize(
    ("template_key", "words"),
    [
        ("attendance_template", "the attendance sheet template"),
        ("results_race_template", "the race results template"),
        ("standings_drivers_template", "the drivers' standings template"),
        ("weather_p2_sprint_template", "the phase 2 (sprint) weather template"),
        ("no_such_template", "the template"),
    ],
    ids=["plain", "results", "standings", "weather", "unknown"],
)
def test_a_template_is_named_in_the_leagues_words(template_key, words):
    """How a sentence names a template, never by its key: a label of two parts is turned about,
    and a key the bot does not know is not shown either."""
    from leaguebot.image.models.image_constants import template_words

    assert template_words(template_key) == words


# ── Invariant 3: declared depth (T030, FR-028b, SC-009) ───────────────────


def test_declared_depth_follows_each_type_s_catalogue(tmp_path, templates):
    """Depth is what was *applied*, per type — not one number for the whole set."""
    from leaguebot.image.models.image_module import LAYER_TRIAL_RENDER
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    reports = evaluate_all_templates(_config("templates"), root=tmp_path)
    assert all(reports[key].depth_checked == LAYER_BOUNDS for key in POPULATED)
    assert all(
        report.depth_checked == LAYER_RESOLUTION
        for key, report in reports.items()
        if key not in POPULATED
    )
    # A valid report is never described as fully valid: a passing template carries its
    # depth, so a renderer cannot overstate it. The calendar is checked to Layer 3 — the
    # deepest ratified — and still must not read as fully valid: the trial render of
    # Layer 4 is unratified, so its depth stays below it.
    assert reports["calendar_template"].valid is True
    assert reports["calendar_template"].depth_checked < LAYER_TRIAL_RENDER


def test_depth_summary_names_what_was_not_checked(tmp_path, templates):
    """No silent pass: a shallow check must say what it did not do."""
    from leaguebot.image.services.validity.image_validity_service import ImageValidityService, evaluate_all_templates

    reports = evaluate_all_templates(_config("templates"), root=tmp_path)
    summary = ImageValidityService.depth_summary(reports).lower()

    assert "not yet checked" in summary
    # Layer 2 now applies to the calendar, so what remains unchecked is 3 and 4.
    assert "bounds declaration" in summary
    assert "trial render" in summary


# ── Invariant 1: stable surface (T031) ────────────────────────────────────


def test_adding_a_layer_does_not_change_the_report_shape(tmp_path, templates):
    """Registering a Layer 2 changes no field of ValidityReport."""
    import dataclasses

    from leaguebot.image.models.image_module import ValidityReport
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    before = {f.name for f in dataclasses.fields(ValidityReport)}

    reports = evaluate_all_templates(
        _config("templates"),
        root=tmp_path,
        layers=[ResolutionLayer(), _SyntheticCatalogueLayer()],
    )

    after = {f.name for f in dataclasses.fields(ValidityReport)}
    assert before == after
    assert all(isinstance(r, ValidityReport) for r in reports.values())


def test_adding_a_layer_does_not_change_the_command_surface(tmp_path, templates):
    """Registering a Layer 2 adds, removes and renames no command."""
    from leaguebot.image.cogs.image_cog import ImageCog
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    before = {
        "config": {c.name for c in ImageCog.config.commands},
        "template": {c.name for c in ImageCog.template.commands},
    }

    evaluate_all_templates(
        _config("templates"),
        root=tmp_path,
        layers=[ResolutionLayer(), _SyntheticCatalogueLayer()],
    )

    after = {
        "config": {c.name for c in ImageCog.config.commands},
        "template": {c.name for c in ImageCog.template.commands},
    }
    assert before == after


def test_adding_a_layer_does_not_change_the_three_states(tmp_path, templates):
    from leaguebot.image.models.image_module import STATE_DISABLED, STATE_ENABLED, STATE_ENABLED_INVALID
    from leaguebot.image.services.validity.aspect_status import build_aspect_statuses
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    reports = evaluate_all_templates(
        _config("templates"),
        root=tmp_path,
        layers=[ResolutionLayer(), _SyntheticCatalogueLayer()],
    )
    statuses = build_aspect_statuses(dict.fromkeys(ASPECTS, True), reports)

    assert {s.state for s in statuses} <= {
        STATE_ENABLED,
        STATE_DISABLED,
        STATE_ENABLED_INVALID,
    }


def test_a_deeper_layer_failure_is_reported_through_the_same_shape(tmp_path, templates):
    """A Layer 2 failure differs only in `failed_layer` and `reason`."""
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    reports = evaluate_all_templates(
        _config("templates"),
        root=tmp_path,
        layers=[ResolutionLayer(), _SyntheticCatalogueLayer(fail={"lineup_template"})],
    )

    failed = reports["lineup_template"]
    assert failed.valid is False
    assert failed.failed_layer == LAYER_CATALOGUE
    assert failed.depth_checked == LAYER_CATALOGUE
    assert "driver_1_name" in failed.reason
    assert reports["calendar_template"].valid is True


# ── Invariant 4: no silent pass (T031) ────────────────────────────────────


def test_type_without_a_ratified_layer_reports_its_shallower_depth(tmp_path, templates):
    """A template Layer 2 does not apply to is checked to 1 and says so."""
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    reports = evaluate_all_templates(
        _config("templates"),
        root=tmp_path,
        layers=[ResolutionLayer(), _SyntheticCatalogueLayer(skip={"calendar_template"})],
    )

    assert reports["calendar_template"].depth_checked == LAYER_RESOLUTION
    assert reports["lineup_template"].depth_checked == LAYER_CATALOGUE

    # Both are `valid`, but they are not equally well checked — the depth is what
    # keeps the shallower one from being presented as though it passed the deeper check.
    assert reports["calendar_template"].valid
    assert reports["lineup_template"].valid
    assert (
        reports["calendar_template"].depth_checked
        < reports["lineup_template"].depth_checked
    )


def test_layers_run_in_number_order_regardless_of_registration_order(tmp_path, templates):
    """A Layer 1 failure must not be masked by a Layer 2 registered first."""
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    (templates / "calendar_template.svg").unlink()
    reports = evaluate_all_templates(
        _config("templates"),
        root=tmp_path,
        layers=[_SyntheticCatalogueLayer(fail={"calendar_template"}), ResolutionLayer()],
    )

    assert reports["calendar_template"].failed_layer == LAYER_RESOLUTION
    assert reports["calendar_template"].reason.lower().startswith("file not found")


def test_evaluation_stops_at_the_first_failing_layer(tmp_path, templates):
    """A template failing Layer 1 is not then run through Layer 2."""
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    (templates / "verdicts_template.svg").write_bytes(NOT_SVG)
    reports = evaluate_all_templates(
        _config("templates"),
        root=tmp_path,
        layers=[ResolutionLayer(), _SyntheticCatalogueLayer(fail={"verdicts_template"})],
    )

    report = reports["verdicts_template"]
    assert report.failed_layer == LAYER_RESOLUTION
    assert report.depth_checked == LAYER_RESOLUTION
    assert "driver_1_name" not in (report.reason or "")


# ── The third state (FR-031) ──────────────────────────────────────────────


def test_disabled_aspect_reports_disabled_even_when_templates_are_broken(tmp_path, templates):
    from leaguebot.image.models.image_constants import TEMPLATE_LABELS
    from leaguebot.image.models.image_module import STATE_DISABLED
    from leaguebot.image.services.validity.aspect_status import build_aspect_statuses
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    (templates / "calendar_template.svg").unlink()
    reports = evaluate_all_templates(_config("templates"), root=tmp_path)
    statuses = {s.aspect: s for s in build_aspect_statuses({"calendar": False}, reports)}
    calendar = statuses["calendar"]

    assert calendar.state == STATE_DISABLED

    # `blocking_reasons` is what stops an *enabled* aspect, and `/images toggle` reads it
    # on that meaning alone. A disabled aspect explains itself through its own list.
    assert calendar.blocking_reasons == []

    # The cross says why it is off, then what the manager would meet on switching it on —
    # naming the individual template, never the group (FR-032).
    from leaguebot.image.services.validity.aspect_status import (
        PLAIN_ASPECT_OFF,
        PLAIN_WOULD_NEED_FIXING,
    )

    assert len(calendar.disabled_reasons) == 3
    assert calendar.disabled_reasons[0].startswith(PLAIN_ASPECT_OFF)
    assert calendar.disabled_reasons[1] == PLAIN_WOULD_NEED_FIXING
    assert TEMPLATE_LABELS["calendar_template"] in calendar.disabled_reasons[2]

    # Every line says what to do about itself, not merely what is wrong.
    assert "/images config toggle aspect:Calendar" in calendar.disabled_reasons[0]
    assert "/images template calendar" in calendar.disabled_reasons[2]


def test_disabled_aspect_with_sound_templates_names_only_the_toggle(tmp_path, templates):
    """Nothing awaits it, so the row says why it is off and how to switch it on."""
    from leaguebot.image.services.validity.aspect_status import (
        PLAIN_ASPECT_OFF,
        build_aspect_statuses,
    )
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    reports = evaluate_all_templates(_config("templates"), root=tmp_path)
    statuses = {s.aspect: s for s in build_aspect_statuses({"calendar": False}, reports)}
    reasons = statuses["calendar"].disabled_reasons

    assert len(reasons) == 1
    assert reasons[0].startswith(PLAIN_ASPECT_OFF)
    assert "`/images config toggle aspect:Calendar`" in reasons[0]


def test_the_toggle_remedy_names_a_choice_the_command_actually_offers():
    """The remedy is copied by a manager, so the aspect name has to be a real choice.

    `ASPECT_LABELS` is both what the report prints and what the dropdown shows. If the
    two ever part company the remedy silently starts naming something that cannot be
    picked, and nothing else in the suite would notice.
    """
    from leaguebot.image.cogs.image_cog import ImageCog
    from leaguebot.image.models.image_constants import ASPECT_LABELS

    choices = ImageCog.config_toggle.parameters[0].choices

    assert {c.value: c.name for c in choices} == ASPECT_LABELS


def test_disabled_aspect_names_its_switched_off_source_module(tmp_path, templates):
    """Standings is drawn from the results module, so its absence is what awaits."""
    from leaguebot.image.services.validity.aspect_status import build_aspect_statuses
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    reports = evaluate_all_templates(_config("templates"), root=tmp_path)
    statuses = {
        s.aspect: s
        for s in build_aspect_statuses(
            {"standings": False}, reports, disabled_source_modules={"results"}
        )
    }
    reasons = statuses["standings"].disabled_reasons

    assert len(reasons) == 3
    assert reasons[2].startswith(
        "the results module is switched off, so there'd be nothing to draw"
    )
    # The module is switched on elsewhere, so the remedy names that command and not the
    # image toggle the row above already named.
    assert "`/module enable module_name:results`" in reasons[2]


def test_reasons_are_the_blocking_ones_while_an_aspect_is_enabled(tmp_path, templates):
    """The enabled path is untouched: what a report prints is what it always printed."""
    from leaguebot.image.services.validity.aspect_status import build_aspect_statuses
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    (templates / "calendar_template.svg").unlink()
    reports = evaluate_all_templates(_config("templates"), root=tmp_path)
    statuses = {s.aspect: s for s in build_aspect_statuses({"calendar": True}, reports)}
    calendar = statuses["calendar"]

    assert calendar.state == STATE_ENABLED_INVALID
    assert calendar.disabled_reasons == []
    assert calendar.reasons == calendar.blocking_reasons != []


def test_a_disabled_row_promises_exactly_what_the_enabled_row_reports(tmp_path, templates):
    """One helper feeds both branches, so the promise cannot outlive the fault."""
    from leaguebot.image.services.validity.aspect_status import (
        PLAIN_WOULD_NEED_FIXING,
        build_aspect_statuses,
    )
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    (templates / "calendar_template.svg").unlink()
    reports = evaluate_all_templates(_config("templates"), root=tmp_path)

    off = {s.aspect: s for s in build_aspect_statuses({"calendar": False}, reports)}
    on = {s.aspect: s for s in build_aspect_statuses({"calendar": True}, reports)}

    reasons = off["calendar"].disabled_reasons
    promised = reasons[reasons.index(PLAIN_WOULD_NEED_FIXING) + 1 :]
    assert promised == on["calendar"].blocking_reasons


def test_enabled_aspect_with_valid_templates_reports_enabled(tmp_path, templates):
    from leaguebot.image.services.validity.aspect_status import build_aspect_statuses
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    reports = evaluate_all_templates(_config("templates"), root=tmp_path)
    statuses = {s.aspect: s for s in build_aspect_statuses({"calendar": True}, reports)}

    assert statuses["calendar"].state == STATE_ENABLED
    assert statuses["calendar"].blocking_reasons == []


def test_absent_converter_makes_every_enabled_aspect_invalid(tmp_path, templates):
    from leaguebot.image.services.validity.aspect_status import (
        PLAIN_NO_RASTERISER,
        build_aspect_statuses,
    )
    from leaguebot.image.services.validity.image_validity_service import (
        PLAIN_REMEDY_ASK_OPERATOR,
        evaluate_all_templates,
    )

    reports = evaluate_all_templates(_config("templates"), root=tmp_path)
    statuses = build_aspect_statuses(
        dict.fromkeys(ASPECTS, True), reports, converter_available=False
    )

    assert all(s.state == STATE_ENABLED_INVALID for s in statuses)
    # Named by what it does, not by what it is called: a league manager can act on the
    # one and not on the other. And this is the one fault no command of theirs mends, so
    # the line says so rather than sending them looking for one.
    for status in statuses:
        line = next(r for r in status.blocking_reasons if PLAIN_NO_RASTERISER in r)
        assert PLAIN_REMEDY_ASK_OPERATOR in line
        assert "/images" not in line


def test_all_nine_aspects_are_always_reported(tmp_path, templates):
    from leaguebot.image.services.validity.aspect_status import build_aspect_statuses
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    reports = evaluate_all_templates(_config("templates"), root=tmp_path)
    statuses = build_aspect_statuses({}, reports)

    assert [s.aspect for s in statuses] == list(ASPECTS)
    assert len(statuses) == 9


# ── T014 / T042: Layer 2 (Catalogue conformance), added by 036 ────────────
#
# The binding constraint is Constitution XIV.9's "no silent pass": a layer registered but
# skipped has checked nothing, and neither the report nor the summary may imply otherwise.

from dataclasses import replace as _replace  # noqa: E402

from leaguebot.image.models.image_catalogues import (  # noqa: E402
    CATALOGUES,
    FieldCatalogue,
    RowSpec,
    catalogue_for,
    declared_capacities,
)
from leaguebot.image.services.validity.image_validity_service import (  # noqa: E402
    LAYERS,
    CatalogueLayer,
    ImageValidityService,
    evaluate_all_templates,
)

FIELDED_SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" '
    b'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
    b'width="1200" height="675">'
    b'<text id="season_name">x</text>'
    b'<g inkscape:groupmode="layer" inkscape:label="division_name" id="g1"/>'
    b"</svg>"
)


@pytest.fixture()
def catalogue_override():
    """Install a catalogue for one image type and restore afterwards."""
    saved = dict(CATALOGUES)

    def install(template_key: str, catalogue: FieldCatalogue) -> None:
        CATALOGUES[template_key] = catalogue

    yield install
    CATALOGUES.clear()
    CATALOGUES.update(saved)


@pytest.fixture()
def unspecified(catalogue_override):
    """Empty :data:`UNSPECIFIED_KEY`'s catalogue, standing for a type with none.

    All sixteen catalogues are populated as of 052, so a type checked to Layer 1 alone no
    longer occurs on its own. What that case proves — that Layer 2 *skips* rather than
    passes, and that the depth reported says so — still has to hold for the next type
    specified, so the condition is staged here instead of being deleted with the last
    naturally empty catalogue.
    """
    catalogue_override(UNSPECIFIED_KEY, FieldCatalogue())
    return UNSPECIFIED_KEY


def test_only_the_specified_catalogues_are_populated():
    """037 specifies the calendar and 038 the lineup; thirteen await their own sessions."""
    assert len(CATALOGUES) == len(TEMPLATE_COLUMNS)
    assert all(not CATALOGUES[key].is_empty for key in POPULATED)
    assert all(
        catalogue.is_empty
        for key, catalogue in CATALOGUES.items()
        if key not in POPULATED
    )
    # Neither populated type contributes here. The calendar's capacity is derived from
    # its template and its collection is rounds; the lineup's teams and seats are fixed
    # by the data and diverge rather than overflow, and its one template-fixed
    # collection is the reserve seats. Nor do the two results templates: their row
    # collection is entries, not seated drivers, so it must not bound placement. This
    # map feeds the seated-driver guard, which none of those is.
    assert declared_capacities() == {}


def test_layer_two_applies_to_a_populated_catalogue_and_skips_an_empty_one(unspecified):
    """XIV.9.4 — a type checked shallowly must not read as fully valid."""
    layer = CatalogueLayer()
    assert layer.number == LAYER_CATALOGUE
    assert any(isinstance(entry, CatalogueLayer) for entry in LAYERS)
    assert layer.applies_to("calendar_template")
    assert layer.applies_to("lineup_template")
    assert layer.applies_to("results_qualifying_template")
    assert layer.applies_to("results_race_template")
    assert layer.applies_to("attendance_template")
    assert layer.applies_to("rsvp_template")
    assert layer.applies_to("weather_p1_template")
    assert layer.applies_to("weather_p3_sprint_template")
    # Verdicts' catalogue is staged empty, so Layer 2 *skips* rather than passes.
    assert CATALOGUES[UNSPECIFIED_KEY].is_empty
    assert not layer.applies_to(UNSPECIFIED_KEY)


def test_empty_catalogue_leaves_depth_at_layer_one(tmp_path, templates, unspecified):
    """XIV.9.4 — checked to the depth available, never reported as fully valid."""
    report = _evaluate(_config("templates"), tmp_path, UNSPECIFIED_KEY)
    assert report.valid
    assert report.depth_checked == LAYER_RESOLUTION


def test_depth_summary_claims_layer_two_only_where_a_catalogue_exists(
    tmp_path, templates, unspecified
):
    """XIV.9.3 — the summary states the applied depth, and that it is not uniform."""
    reports = evaluate_all_templates(_config("templates"), root=tmp_path)
    summary = ImageValidityService.depth_summary(reports)

    assert "Checked to layer 1" in summary
    assert "resolution" in summary.lower()
    assert "layer 3 where a field catalogue exists" in summary
    # Layers 2 and 3 are no longer *pending* — both have been applied — so neither may be
    # listed among the layers still to come.
    pending = summary.split("Not yet checked:")[-1]
    assert "Catalogue conformance" not in pending
    assert "Bounds declaration" not in pending
    assert "Not yet checked" in summary


def test_populated_catalogue_passes_when_every_mandatory_field_resolves(
    tmp_path, templates, catalogue_override
):
    (templates / "calendar_template.svg").write_bytes(FIELDED_SVG)
    catalogue_override(
        "calendar_template",
        FieldCatalogue(mandatory=frozenset({"season_name", "division_name"})),
    )

    report = _evaluate(_config("templates"), tmp_path, "calendar_template")
    assert report.valid, report.reason
    assert report.depth_checked == LAYER_BOUNDS


def test_layer_two_accepts_a_field_declared_only_as_a_layer_label(
    tmp_path, templates, catalogue_override
):
    """A manager who set a layer label rather than an id has still declared the field."""
    (templates / "calendar_template.svg").write_bytes(FIELDED_SVG)
    catalogue_override(
        "calendar_template", FieldCatalogue(mandatory=frozenset({"division_name"}))
    )

    assert _evaluate(_config("templates"), tmp_path, "calendar_template").valid


def test_populated_catalogue_fails_and_names_the_missing_field(
    tmp_path, templates, catalogue_override
):
    (templates / "calendar_template.svg").write_bytes(FIELDED_SVG)
    catalogue_override(
        "calendar_template",
        FieldCatalogue(mandatory=frozenset({"season_name", "round_count"})),
    )

    report = _evaluate(_config("templates"), tmp_path, "calendar_template")
    assert not report.valid
    assert report.failed_layer == LAYER_CATALOGUE
    assert report.depth_checked == LAYER_CATALOGUE
    assert "round_count" in report.reason
    assert "season_name" not in report.reason  # only what is absent


def test_layer_two_names_every_missing_field_not_a_count(
    tmp_path, templates, catalogue_override
):
    (templates / "calendar_template.svg").write_bytes(FIELDED_SVG)
    catalogue_override(
        "calendar_template",
        FieldCatalogue(mandatory=frozenset({"alpha", "beta", "gamma"})),
    )

    reason = _evaluate(_config("templates"), tmp_path, "calendar_template").reason
    for name in ("alpha", "beta", "gamma"):
        assert name in reason


def test_mixed_depths_are_reported_honestly(tmp_path, templates, catalogue_override, unspecified):
    """Types with a catalogue and types without: the summary must not flatten them."""
    (templates / "calendar_template.svg").write_bytes(FIELDED_SVG)
    catalogue_override(
        "calendar_template", FieldCatalogue(mandatory=frozenset({"season_name"}))
    )

    reports = evaluate_all_templates(_config("templates"), root=tmp_path)
    summary = ImageValidityService.depth_summary(reports)

    assert reports["calendar_template"].depth_checked == LAYER_BOUNDS
    assert reports[UNSPECIFIED_KEY].depth_checked == LAYER_RESOLUTION
    assert "layer 1" in summary and "layer 3" in summary


def test_layer_two_never_runs_when_layer_one_failed(tmp_path, templates, catalogue_override):
    (templates / "calendar_template.svg").write_bytes(NOT_SVG)
    catalogue_override(
        "calendar_template", FieldCatalogue(mandatory=frozenset({"season_name"}))
    )

    report = _evaluate(_config("templates"), tmp_path, "calendar_template")
    assert report.failed_layer == LAYER_RESOLUTION
    assert report.depth_checked == LAYER_RESOLUTION


# ── RowSpec: the id convention and the capacity guard ─────────────────────


def test_rowspec_builds_unpadded_ids_from_one():
    rows = RowSpec(capacity=12, fields=frozenset({"position", "points"}))
    assert rows.row_id(1) == "row_1"
    assert rows.row_id(10) == "row_10"
    assert rows.field_id(3, "points") == "row_3_points"
    assert rows.group_id(7) == "row_7_group"


def test_rowspec_enumerates_only_within_its_capacity():
    rows = RowSpec(capacity=2, fields=frozenset({"position"}))
    assert rows.all_field_ids() == {"row_1_position", "row_2_position"}


def test_capacity_guard_is_inert_while_catalogues_are_empty():
    """XIV.12's mechanism exists; no catalogue declares a capacity, so nothing refuses."""
    assert declared_capacities() == {}
    assert catalogue_for("standings_drivers_template").capacity() is None


def test_capacity_activates_by_data_not_by_code(catalogue_override):
    catalogue_override(
        "standings_drivers_template",
        FieldCatalogue(rows=RowSpec(capacity=12, fields=frozenset({"position"}))),
    )

    assert declared_capacities() == {"standings_drivers_template": 12}
    assert catalogue_for("standings_drivers_template").capacity() == 12


def test_mandatory_row_fields_join_the_mandatory_set(catalogue_override):
    catalogue = FieldCatalogue(
        mandatory=frozenset({"season_name"}),
        rows=RowSpec(
            capacity=2,
            fields=frozenset({"position", "team"}),
            mandatory_fields=frozenset({"position"}),
        ),
    )
    assert catalogue.all_mandatory_ids() == {
        "season_name",
        "row_1_position",
        "row_2_position",
    }
    assert "row_1_team" in catalogue.all_known_ids()
    assert "row_1_team" not in catalogue.all_mandatory_ids()


# ── 039: the results templates at the three verification moments ──────────
#
# The row structure is a property of the template alone, so it is complete at every one
# of the three moments and refuses at each (XIV.9, v4.4.0 — a structural check is neither
# a stand-in check nor a real-data check). The entries of a session are not knowable
# before it is run and are checked only at the render.


@pytest.mark.parametrize(
    ("removed", "field_id"),
    [
        (b'<text id="race_name">R</text>', "race_name"),
        (b'<text id="row_1_points">0</text>', "row_1_points"),
    ],
    ids=["whole-graphic", "row"],
)
def test_a_missing_mandatory_field_is_named(tmp_path, templates, removed, field_id):
    """A missing whole-graphic field and a row missing a mandatory field are both named."""
    (templates / "results_race_template.svg").write_bytes(
        RESULTS_RACE_SVG.replace(removed, b"")
    )
    report = _evaluate(_config("templates"), tmp_path, "results_race_template")
    assert not report.valid
    assert field_id in report.reason


def test_a_results_template_declaring_no_row_is_refused(tmp_path, templates):
    (templates / "results_race_template.svg").write_bytes(
        b'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675">'
        b'<text id="division_name">D</text>'
        b'<text id="round_number">1</text>'
        b'<text id="race_name">R</text>'
        b'<text id="session_name">S</text>'
        b'<text id="result_status">F</text>'
        b"</svg>"
    )
    report = _evaluate(_config("templates"), tmp_path, "results_race_template")
    assert not report.valid
    assert "no `row` at all" in report.reason


def test_a_gap_in_the_row_numbering_is_refused(tmp_path, templates):
    (templates / "results_race_template.svg").write_bytes(
        RESULTS_RACE_SVG.replace(
            b"</g></svg>", b'</g><text id="row_3_points">0</text></svg>'
        )
    )
    report = _evaluate(_config("templates"), tmp_path, "results_race_template")
    assert not report.valid
    assert "gap" in report.reason


def test_a_siblings_row_field_is_refused_and_named(tmp_path, templates):
    """The wrong file in the slot — one session's columns under another's headings."""
    (templates / "results_race_template.svg").write_bytes(
        RESULTS_RACE_SVG.replace(
            b"</g></svg>", b'<text id="row_1_gap">+0.100</text></g></svg>'
        )
    )
    report = _evaluate(_config("templates"), tmp_path, "results_race_template")
    assert not report.valid
    assert "row_1_gap" in report.reason
    # The refusal names the file actually supplied, not a fixed phrase: the sibling
    # relation now spans a source module (XIV.3, v4.6.0), so "the other kind of results
    # template" would be wrong for an attendance slot.
    assert "wrong file for this slot" in report.reason
    assert "qualifying" in report.reason.lower()


def test_the_qualifying_template_refuses_a_race_field(tmp_path, templates):
    (templates / "results_qualifying_template.svg").write_bytes(
        RESULTS_QUALIFYING_SVG.replace(
            b"</g></svg>", b'<text id="row_1_ingame_penalty">-</text></g></svg>'
        )
    )
    report = _evaluate(_config("templates"), tmp_path, "results_qualifying_template")
    assert not report.valid
    assert "row_1_ingame_penalty" in report.reason


def test_an_identifier_belonging_to_no_catalogue_is_not_a_fault(tmp_path, templates):
    """A hand-authored SVG carries ids on every node; only catalogued ones are fields."""
    (templates / "results_race_template.svg").write_bytes(
        RESULTS_RACE_SVG.replace(
            b"</g></svg>",
            b'</g><rect id="path4711"/><g id="layer1"/><text id="footer">x</text></svg>',
        )
    )
    report = _evaluate(_config("templates"), tmp_path, "results_race_template")
    assert report.valid, report.reason


def test_the_two_results_templates_are_reported_separately(tmp_path, templates):
    """FR-031 — a report names which of the pair is at fault, never the aspect."""
    from leaguebot.image.services.validity.image_validity_service import evaluate_all_templates

    (templates / "results_qualifying_template.svg").write_bytes(NO_CANVAS_SVG)
    reports = evaluate_all_templates(_config("templates"), root=tmp_path)

    assert not reports["results_qualifying_template"].valid
    assert reports["results_race_template"].valid


# --------------------------------------------------------------------------
# 044 — one shape per class per template (relaxed 2026-09-01), and the two
# types that may draw a circuit map
# --------------------------------------------------------------------------

def _root_with(images, *, stretching=()):
    """An SVG root declaring *images* as (id, width, height).

    Ids named in *stretching* additionally carry ``preserveAspectRatio="none"``.
    """
    from lxml import etree

    ns = "http://www.w3.org/2000/svg"
    root = etree.Element(f"{{{ns}}}svg")
    root.set("width", "600")
    root.set("height", "400")
    for field_id, width, height in images:
        node = etree.SubElement(root, f"{{{ns}}}image")
        node.set("id", field_id)
        if width is not None:
            node.set("width", str(width))
        if height is not None:
            node.set("height", str(height))
        if field_id in stretching:
            node.set("preserveAspectRatio", "none")
    return root


def _flags(*shapes):
    """Flag slots on the calendar, as (width, height) pairs, numbered from one."""
    return [(f"round_{n}_flag", w, h) for n, (w, h) in enumerate(shapes, start=1)]


# ── the shape is the league's to choose ──────────────────────────────────

def test_flag_slots_that_agree_with_each_other_pass_whatever_shape_they_agree_on():
    """The headline of the 2026-09-01 relaxation.

    Every one of these was refused before it, against a table that said flags are 3:2 and
    nothing else. A league drawing all of its flags 2:1 is drawing them correctly: one file
    per country goes into all of them and none of it is letterboxed.
    """
    from leaguebot.image.services.validity.image_validity_service import class_aspect_faults_of

    for shape in ((120, 80), (120, 60), (120, 120), (80, 120), (200, 41)):
        root = _root_with(_flags(shape, shape, shape))
        assert class_aspect_faults_of(root, "calendar_template") == [], shape


def test_a_flag_slot_out_of_step_with_its_siblings_is_refused_and_named():
    from leaguebot.image.services.validity.image_validity_service import class_aspect_faults_of

    root = _root_with(_flags((120, 60), (120, 60), (120, 120)))
    faults = class_aspect_faults_of(root, "calendar_template")

    assert len(faults) == 1
    assert "round_3_flag" in faults[0]
    assert "flag" in faults[0]
    assert "1:1" in faults[0]          # what the odd one out declares
    assert "2:1" in faults[0]          # what the others declare
    assert "letterboxed" in faults[0]


def test_the_majority_sets_the_reference_rather_than_the_first_slot():
    """Document order must not decide it; twenty-three slots outvote the one before them."""
    from leaguebot.image.services.validity.image_validity_service import class_aspect_faults_of

    root = _root_with(_flags((120, 120), *[(120, 60)] * 23))
    faults = class_aspect_faults_of(root, "calendar_template")

    assert len(faults) == 1
    assert "round_1_flag" in faults[0]


def test_a_tie_is_broken_by_field_id_so_the_reference_is_the_same_everywhere():
    """Two shapes, one slot each. Either could be called the odd one out, so it must not
    depend on which the parser handed over first — the suite runs on three unlike hosts."""
    from leaguebot.image.services.validity.image_validity_service import class_aspect_faults_of

    forwards = class_aspect_faults_of(
        _root_with(_flags((120, 60), (120, 120))), "calendar_template"
    )
    backwards = class_aspect_faults_of(
        _root_with([("round_2_flag", 120, 120), ("round_1_flag", 120, 60)]),
        "calendar_template",
    )
    assert len(forwards) == 1
    assert forwards == backwards
    assert "round_2_flag" in forwards[0]


def test_two_classes_on_one_template_need_not_agree_with_each_other():
    """The constraint is within a class, never across two — flags and maps still differ."""
    from leaguebot.image.services.validity.image_validity_service import class_aspect_faults_of

    root = _root_with(
        _flags((120, 60), (120, 60))
        + [("round_1_image", 120, 120), ("round_2_image", 120, 120)]
    )
    assert class_aspect_faults_of(root, "calendar_template") == []


def test_a_class_drawing_a_single_slot_has_nothing_to_disagree_with():
    from leaguebot.image.services.validity.image_validity_service import class_aspect_faults_of

    root = _root_with([("round_1_flag", 200, 41)])
    assert class_aspect_faults_of(root, "calendar_template") == []


def test_authoring_noise_inside_the_tolerance_passes():
    """120.00001 / 80 is what Inkscape writes, and is not exactly 1.5 in binary floating
    point. An exact comparison would reject every template a human drew."""
    from leaguebot.image.services.validity.image_validity_service import class_aspect_faults_of

    root = _root_with(_flags((120, 80), (120.00001, 80)))
    assert class_aspect_faults_of(root, "calendar_template") == []


def test_a_slot_declaring_no_usable_dimensions_defers_rather_than_dividing_by_zero():
    from leaguebot.image.services.validity.image_validity_service import class_aspect_faults_of

    for images in (
        [("round_1_flag", 120, 80), ("round_2_flag", None, None)],
        [("round_1_flag", 120, 80), ("round_2_flag", 120, 0)],
    ):
        assert class_aspect_faults_of(_root_with(images), "calendar_template") == []


def test_an_unknown_field_is_not_judged():
    from leaguebot.image.services.validity.image_validity_service import class_aspect_faults_of

    root = _root_with([("not_a_catalogue_field", 120, 120)])
    assert class_aspect_faults_of(root, "calendar_template") == []


# ── what is deliberately NOT checked: agreement between templates ────────

def test_two_templates_may_disagree_with_each_other_about_a_class(tmp_path):
    """A decided gap, not an oversight (2026-09-01) — do not "fix" this test.

    `flag` is drawn by fifteen of the sixteen templates from one file per country, so a
    league shaping flags 3:2 on the calendar and 2:1 on the standings genuinely does get that
    file letterboxed on one of them, and is not told. Checking it would refuse the first file
    of any re-shaping — the other thirteen would still disagree with it — and a league could
    never move a class off the shape it started on. The gap is documented to leagues instead.
    """
    from leaguebot.image.services.validity.image_validity_service import class_aspect_faults_of

    calendar = _root_with(_flags((120, 80), (120, 80)))
    standings = _root_with([("round_1_flag", 120, 60), ("round_2_flag", 120, 60)])

    assert class_aspect_faults_of(calendar, "calendar_template") == []
    assert class_aspect_faults_of(standings, "standings_drivers_template") == []


# ── only a marker slot may declare that it stretches ─────────────────────

def test_a_marker_slot_may_stretch_and_its_shape_is_then_not_judged():
    from leaguebot.image.services.validity.image_validity_service import (
        class_aspect_faults_of,
        stretch_faults_of,
    )

    marks = [("round_1_background", 36, 24), ("round_2_background", 300, 10)]
    root = _root_with(marks, stretching=[field for field, _w, _h in marks])

    assert stretch_faults_of(root, "attendance_template") == []
    assert class_aspect_faults_of(root, "attendance_template") == []


def test_the_marker_class_is_not_held_to_one_shape_even_when_it_does_not_stretch():
    """Decided 2026-09-01: it carries several kinds of marker, so there is no shape for it
    to agree on. The 64 x 64 arrows sit in the same class as the marks."""
    from leaguebot.image.services.validity.image_validity_service import class_aspect_faults_of

    root = _root_with(
        [("round_1_position_change", 64, 64), ("round_2_position_change", 128, 64)]
    )
    assert class_aspect_faults_of(root, "standings_drivers_template") == []


def test_a_slot_of_a_class_that_does_not_stretch_may_not_say_that_it_does():
    """Refused on the declaration alone, whatever shape sits beside it.

    This is the case the old code could not catch. It refused the *exemption* and then
    compared the shape against a table, so a stretching slot that happened to match the table
    passed. With the shape now taken from the template, a lineup whose portrait slots all
    stretch agrees with itself perfectly and would draw every face in the league squashed.
    """
    from leaguebot.image.services.validity.image_validity_service import stretch_faults_of

    cases = [
        ("lineup_template", "team_1_driver_1_image", 100, 50),   # wrong shape and stretching
        ("lineup_template", "team_1_driver_1_image", 120, 120),  # right shape, still refused
        ("calendar_template", "round_1_flag", 120, 80),
        ("lineup_template", "team_1_image", 120, 120),
    ]
    for template_key, field_id, width, height in cases:
        root = _root_with([(field_id, width, height)], stretching=[field_id])
        faults = stretch_faults_of(root, template_key)
        assert len(faults) == 1, (template_key, field_id, width, height)
        assert field_id in faults[0]
        assert "only a marker slot" in faults[0]


def test_a_uniformly_stretching_portrait_set_is_caught_by_the_stretch_check_alone():
    """The loophole spelled out: the shape check has nothing to say about these."""
    from leaguebot.image.services.validity.image_validity_service import (
        class_aspect_faults_of,
        stretch_faults_of,
    )

    slots = [(f"team_1_driver_{n}_image", 100, 50) for n in (1, 2)]
    root = _root_with(slots, stretching=[field for field, _w, _h in slots])

    assert class_aspect_faults_of(root, "lineup_template") == []
    assert len(stretch_faults_of(root, "lineup_template")) == 2


def test_the_attendance_marks_stretch_and_the_arrows_beside_them_do_not():
    """One class, two kinds of slot, and only the marks say they stretch."""
    from leaguebot.image.services.validity.image_validity_service import stretch_faults_of

    root = _root_with(
        [("round_1_background", 36, 24), ("round_1_position_change", 64, 64)],
        stretching=["round_1_background"],
    )
    assert stretch_faults_of(root, "attendance_template") == []


# ── the fault reaches a league as a shape fault, not a missing field ─────

def test_a_shape_fault_is_reported_as_its_own_kind():
    """It read as "the drawing is missing something the bot has to fill in" until now,
    which told a manager to look for a field when nothing was missing."""
    from leaguebot.image.models.image_module import PROBLEM_ASPECT_DISAGREEMENT, ValidityReport
    from leaguebot.image.services.validity.image_validity_service import (
        ASPECT_FAULT_PREFIX,
        PLAIN_ASPECT_DISAGREEMENT,
        _problem_kind_for,
        plain_reason,
        plain_remedy,
    )
    from leaguebot.image.models.image_module import LAYER_CATALOGUE

    report = ValidityReport(
        template_key="calendar_template",
        resolved_path=None,
        valid=False,
        depth_checked=2,
        failed_layer=LAYER_CATALOGUE,
        reason=ASPECT_FAULT_PREFIX + "`round_3_flag` draws the flag class at 1:1",
    )

    assert _problem_kind_for(report) == PROBLEM_ASPECT_DISAGREEMENT
    assert plain_reason(report) == PLAIN_ASPECT_DISAGREEMENT
    assert "shape" in PLAIN_ASPECT_DISAGREEMENT
    assert "/images template calendar" in plain_remedy(report)


def test_the_marker_never_reaches_the_manager_who_named_the_file(tmp_path):
    """`check_template` answers with the precise sentence; the prefix is machinery.

    A manager naming a file is looking at that file, in the moment they can fix it, so this
    surface still speaks precisely rather than plainly — and "aspect: " in front of the
    sentence would be the module talking to itself.
    """
    from lxml import etree

    from leaguebot.image.models.image_module import PROBLEM_ASPECT_DISAGREEMENT
    from leaguebot.image.services.validity.image_validity_service import ASPECT_FAULT_PREFIX, check_template

    directory = tmp_path / "templates"
    directory.mkdir()
    root = _root_with(_flags((120, 80), (120, 120)))
    (directory / "calendar.svg").write_bytes(etree.tostring(root))

    config = _config(str(directory), calendar_template="calendar.svg")
    problem = check_template(config, "calendar_template", root=tmp_path)

    assert problem is not None
    assert problem.kind == PROBLEM_ASPECT_DISAGREEMENT
    assert not problem.detail.startswith(ASPECT_FAULT_PREFIX)
    assert "round_2_flag" in problem.detail


def test_only_the_calendar_and_check_in_may_declare_a_circuit_map():
    from leaguebot.image.services.validity.image_validity_service import map_bearing_faults_of

    for template_key in ("calendar_template", "rsvp_template"):
        root = _root_with([("track_image", 120, 120)] if template_key == "rsvp_template"
                          else [("round_1_image", 120, 120)])
        assert map_bearing_faults_of(root, template_key) == []


def test_a_standings_template_declaring_a_circuit_map_is_refused():
    from leaguebot.image.services.validity.image_validity_service import map_bearing_faults_of

    root = _root_with([("round_1_image", 120, 120)])
    faults = map_bearing_faults_of(root, "standings_drivers_template")
    assert len(faults) == 1
    assert "round_1_image" in faults[0]
    assert "country flag" in faults[0]
