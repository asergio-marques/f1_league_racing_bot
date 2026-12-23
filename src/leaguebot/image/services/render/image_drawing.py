"""The image module's answers to core's drawing protocol.

`ImageDrawing` implements `leaguebot.core.services.modules.image_drawing.ImageDrawing`: the builder
makes one, attaches it to the bot as `bot.image_drawing`, and hands it to
`TemplateCapacityService` and `LineupPoster`, to every change that posts a division's calendar,
to `/driver reassign`'s change, and to the season approval and mid-season confirmation; the
season fingerprint (`take_fingerprint`) is handed it by its callers, and the season review's and
`/team lineup`'s cogs reach it on the bot. So core never imports this module. The capacity
questions ask whether the aspect is drawn at all, whether the template is valid, and whether it
holds that many — answered off the event loop, since parsing and measuring a template takes real
time. ``aspect_wanted`` is the one gate every picture asks, and ``calendar_wanted``/
``draw_calendar`` and ``lineup_wanted``/``draw_lineup`` answer in the same shape: the gate,
the asset directories resolved absolutely, the file named, the render, and the notices handed
back with the picture. ``attach_forecast``, ``attach_check_in_call`` and
``draw_attendance_sheet`` (after ``attendance_wanted``), ``draw_verdict``, ``draw_results`` and ``draw_standings`` draw a weather
forecast's, a check-in call's, an attendance sheet's, a verdict's, a session's results and a round's two standings pictures for the post jobs, which are handed the drawing and write the
lines it hands back (weather's own gate reasons come back as its lines), and ``discard_attachment``
removes a picture once its post is done. ``artwork_signature`` answers what the league's artwork
looks like now, for the fingerprint to digest. ``draw_lineup_for_command`` draws a lineup as a
command's output, ``draw_review_lineup`` draws it for a season review, and ``discard_portraits``
removes the portraits of accounts no longer drawn. A picture drawn inside a job hands its notices
back for the job to record, writing nothing to the log channel itself: the one picture it reports
for is the lineup a command draws, which runs in no job.
"""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    import aiosqlite
    import discord

    from leaguebot.core.services.modules.image_drawing import ImageDrawing as CoreImageDrawing

    from leaguebot.image.models.forecast_values import ForecastValues
    from leaguebot.image.services.aspects.image_attendance_service import AttendanceDrawing
    from leaguebot.image.services.aspects.image_verdict_banner_service import VerdictBannerDrawing
    from leaguebot.image.services.aspects.image_verdict_service import VerdictKind
    from leaguebot.image.models.image_catalogues import FieldCatalogue

from leaguebot.image.models.switch import SWITCH_KEY
from leaguebot.core.models.fault_source import FaultSource, FaultWords
from leaguebot.core.services.modules.image_drawing import (
    CalendarPicture,
    CapacityProblem,
    DivisionTeams,
    Held,
    LineupPicture,
)
from leaguebot.framework.services.switches.module_service import ModuleService, SwitchNotSignedUp
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.framework.utils.interaction_errors import describe_fault
from leaguebot.framework.utils.log_lines import drawn_notices_line
from leaguebot.framework.utils.paths import resolve_within_project_root
from leaguebot.image.models.image_catalogues import (
    catalogue_for,
    declared_capacities,
    reserve_capacity_problem,
    row_capacity_problem,
)
from leaguebot.image.models.image_module import (
    PROBLEM_UNRESOLVED_VALUE,
    DrawingRefused,
    Problem,
    RenderOutcome,
)
from leaguebot.image.models.results_drawing import ResultsDrawing
from leaguebot.image.models.standings_drawing import StandingsDrawing
from leaguebot.image.models.image_constants import (
    ASPECT_LABELS,
    ASSET_DIRECTORIES,
    ASSET_LABELS,
    TEMPLATE_COLUMNS,
    TEMPLATE_LABELS,
)
from leaguebot.image.services.aspects import image_attendance_post
from leaguebot.image.services.aspects.image_attendance_post import (
    ATTENDANCE_ASPECT,
    ATTENDANCE_TEMPLATE_KEY,
)
from leaguebot.image.services.aspects.image_calendar_service import (
    TEMPLATE_KEY as CALENDAR_TEMPLATE_KEY,
    build_fill_spec,
    resolve_drawing,
)
from leaguebot.image.services.aspects import (
    image_results_post,
    image_standings_post,
    image_verdict_banner_post,
    image_verdict_post,
    image_weather_post,
)
from leaguebot.image.services.config.image_config_service import (
    ImageConfigService,
    nationality_accepted,
    read_config_on,
)
from leaguebot.image.services.aspects.image_lineup_post import LINEUP_TEMPLATE_KEY
from leaguebot.image.services.render.image_render_service import (
    ImageRenderService,
    discard_render,
    grouped_notice_lines,
    resolve_configured_directories,
    spec_builder_with_faults,
)
from leaguebot.image.services.aspects import image_rsvp_post
from leaguebot.image.services.aspects.image_rsvp_post import RSVP_ASPECT, RSVP_TEMPLATE_KEY
from leaguebot.image.services.aspects.image_standings_post import (
    CONSTRUCTORS_TEMPLATE_KEY,
    DRIVERS_TEMPLATE_KEY,
    TEMPLATE_KEYS as STANDINGS_TEMPLATE_KEYS,
    StandingsDrawn,
)
from leaguebot.image.services.validity.image_validity_service import (
    ImageValidityService,
    plain_reason,
    plain_remedy,
    templates_of_enabled_aspects,
)
from leaguebot.image.utils.image_naming import stem_for_drawing
from leaguebot.image.utils.svg_document import off_the_loop

log = logging.getLogger(__name__)

_RESERVE_REMEDY = (
    "Enlarge the template, or turn the `lineup` image aspect off with `/images config toggle`."
)
_SHEET_REMEDY = "Enlarge the template, or the sheet would silently drop a driver."
_STANDINGS_REMEDY = "Enlarge the template, or the standings would silently drop a driver."
_DECLARED_REMEDY = (
    "Enlarge that template, or disable the images module, before adding another driver."
)

#: The season review's own remedies (XIV.9): a warning names the one way out, enlarging the
#: template, since the aspect is already on and turning it off would lose the picture outright
#: rather than just the one division it cannot draw.
_REVIEW_REMEDY = "Enlarge the template to draw it."

#: The round guard's own remedy (XIV.12): naming both ways out, since enlarging the template
#: and turning the aspect off are genuinely different decisions a league may reasonably take.
_ROUND_REMEDY = (
    "Enlarge the template, or turn the `calendar` image aspect off with `/images config toggle`."
)

#: The calendar's own aspect.
CALENDAR_ASPECT = "calendar"

#: The standings' own aspect.
STANDINGS_ASPECT = image_standings_post.STANDINGS_ASPECT


def _source_of(outcome: RenderOutcome) -> FaultSource:
    """Where the fault in *outcome*'s problem lies: the league's where there is no problem, and
    for a refusal met before the render, which carries a problem of the league's own kind."""
    return outcome.problem.source if outcome.problem is not None else FaultSource.LEAGUE


def _rows_and_rounds(catalogue: FieldCatalogue, path: Path) -> tuple[int, int]:
    """The rows and the round columns a standings template at *path* draws, nought for
    none.

    Parsed and counted here, in the worker thread the review runs it in, so that the tree
    never leaves the thread that parsed it (`load_svg`). Raises `CapacityError` for a
    template that cannot be counted.
    """
    from leaguebot.image.utils.svg_document import load_svg

    root = load_svg(path)
    return catalogue.capacity(root) or 0, catalogue.column_capacity(root) or 0


def _path_signature(path: Path) -> list:
    """A file's identity for fingerprinting: its name, its size and when it changed.

    Never its content. Hashing sixteen templates and every asset a league supplies would cost
    more than the render this exists to replace, and size-and-mtime catches every edit that is
    not a byte-identical rewrite inside the same second.
    """
    try:
        stat = path.stat()
        return [path.name, stat.st_size, int(stat.st_mtime)]
    except OSError:
        # A file that cannot be read is itself a state worth noticing: it may have been
        # deleted since the review, which is exactly the change this must catch.
        return [path.name, None, None]


def _directory_signature(directory: Path) -> list:
    """Every file directly in *directory*, sorted by name.

    Sorted rather than in whatever order the filesystem yields, so two hosts holding the same
    artwork agree. Not recursive: an asset class is a flat folder of files.
    """
    try:
        entries = sorted(
            (p for p in directory.iterdir() if p.is_file()), key=lambda p: p.name
        )
    except OSError:
        return []
    return [_path_signature(p) for p in entries]


class ImageDrawing:
    """Core's drawing protocol, implemented over the image module's own services."""

    def __init__(
        self,
        modules: ModuleService,
        config: ImageConfigService,
        validity: ImageValidityService,
        *,
        renderer: ImageRenderService,
        post_log: Callable[[str], Awaitable[object]],
        db_path: str,
        driver_names_read: AwaitedHook | None = None,
    ) -> None:
        self._modules = modules
        self._config = config
        self._validity = validity
        self._renderer = renderer
        self._post_log = post_log
        #: The database the lineup's, the verdict's, the results' and the standings' drawings
        #: read: the division, its committed seats, the names and whether nationality is
        #: collected. Required like `renderer` and `post_log`, even though the calendar and the
        #: capacity questions read none of it, so that a drawing is never built unable to do
        #: what it is asked.
        self._db_path = db_path
        #: The hook signup answers how each driver is named and whether nationality is collected
        #: (core's `driver_names_read`), which the verdict, results, standings and lineup pictures
        #: read their drivers through. Optional, as the capacity and calendar questions use none:
        #: an empty one names every driver by their account alone, with flags.
        self._driver_names_read = (
            driver_names_read if driver_names_read is not None else AwaitedHook()
        )

    @staticmethod
    def drawing_fault(error: Exception) -> str:
        """The words for the fault *error* is, as a picture's line or a posting's reports it.

        A `DrawingRefused` is the league's to put right and keeps its own words. Anything else
        met while drawing is a fault in the bot, named by its kind alone and marked as the bot's
        (`FaultWords`), its detail being in the host's log, where the caller has written it.
        """
        if isinstance(error, DrawingRefused):
            return str(error)
        return FaultWords(describe_fault(error), FaultSource.BOT)

    async def _drawn_template(self, aspect: str, template_key: str) -> Path | None:
        """The template's path where the module and *aspect* are both drawn and the template
        is valid, else None.

        For the questions that gate what is actually posted: a graphic that will not be drawn
        has no capacity to outgrow.
        """
        if not await self._modules.is_enabled(SWITCH_KEY):
            return None
        return await self._reviewed_template(aspect, template_key)

    async def _reviewed_template(self, aspect: str, template_key: str) -> Path | None:
        """The template's path where *aspect* is drawn and the template is valid, else None —
        not gated on the module.

        For the review's warnings: they report a template that cannot draw the season
        whether or not the images module itself ends up posting anything, since the warning
        is about what the artwork declares, not what is drawn this time (as
        `standings_review_problems` is gated already).
        """
        toggles = await self._config.get_toggles()
        if not toggles.get(aspect):
            return None
        reports = await self._validity.template_reports()
        report = reports.get(template_key)
        if report is None or not report.valid:
            return None
        return report.resolved_path

    async def reserve_capacity_problem(self, reserves: int) -> CapacityProblem | None:
        path = await self._drawn_template("lineup", LINEUP_TEMPLATE_KEY)
        if path is None:
            return None
        # Imported here, not at module level, so a test's `monkeypatch.setattr` on
        # `svg_document.load_svg` is picked up: a name bound at import time would keep the
        # unpatched function (as this module's review questions do, for the same reason).
        from leaguebot.image.utils.svg_document import load_svg

        problem = await off_the_loop(
            lambda: reserve_capacity_problem(load_svg(path), reserves)
        )
        if problem is None:
            return None
        return CapacityProblem(problem=problem, remedy=_RESERVE_REMEDY)

    async def sheet_capacity_problem(self, drivers: int) -> CapacityProblem | None:
        path = await self._drawn_template(ATTENDANCE_ASPECT, ATTENDANCE_TEMPLATE_KEY)
        if path is None:
            return None
        from leaguebot.image.utils.svg_document import load_svg

        problem = await off_the_loop(
            lambda: row_capacity_problem(ATTENDANCE_TEMPLATE_KEY, load_svg(path), drivers)
        )
        if problem is None:
            return None
        return CapacityProblem(problem=problem, remedy=_SHEET_REMEDY)

    async def standings_capacity_problem(self, drivers: int) -> CapacityProblem | None:
        path = await self._drawn_template("standings", DRIVERS_TEMPLATE_KEY)
        if path is None:
            return None
        from leaguebot.image.utils.svg_document import load_svg

        problem = await off_the_loop(
            lambda: row_capacity_problem(DRIVERS_TEMPLATE_KEY, load_svg(path), drivers)
        )
        if problem is None:
            return None
        return CapacityProblem(problem=problem, remedy=_STANDINGS_REMEDY)

    async def declared_capacity_problem(self, drivers: int) -> CapacityProblem | None:
        if not await self._modules.is_enabled(SWITCH_KEY):
            return None
        capacities = declared_capacities()
        if not capacities:
            return None
        smallest = min(capacities.values())
        if drivers <= smallest:
            return None
        template_key = min(capacities, key=lambda key: capacities[key])
        label = TEMPLATE_LABELS.get(template_key, template_key)
        problem = (
            f"This would seat {drivers} drivers in the division, but the "
            f"**{label}** image template provides only {smallest} rows"
        )
        return CapacityProblem(problem=problem, remedy=_DECLARED_REMEDY)

    # ── The season review's capacity questions ──────────────────────────────

    async def lineup_review_problems(self, divisions: list[DivisionTeams]) -> list[str]:
        """Not gated on the `lineup` aspect (FR-023): this reports a template that cannot
        draw the season, a fault whether or not that graphic is posted, and gated on the
        module alone — a league with no templates configured has nothing to measure."""
        if not await self._modules.is_enabled(SWITCH_KEY):
            return []
        reports = await self._validity.template_reports()
        report = reports.get(LINEUP_TEMPLATE_KEY)
        if report is None or not report.valid or report.resolved_path is None:
            # An unusable template is already reported by the review's own render, which
            # withholds the approve button; naming it twice would tell a manager nothing new.
            return []

        from leaguebot.image.utils.svg_document import FieldIndex, load_svg

        def measure(path: Path) -> tuple[int, Any]:
            # Parsed and read in one worker thread: the tree never leaves it (`load_svg`).
            root = load_svg(path)
            catalogue = catalogue_for(LINEUP_TEMPLATE_KEY)
            return catalogue.capacity(root) or 0, FieldIndex(root).declared()

        blocks, declared = await off_the_loop(measure, report.resolved_path)
        catalogue = catalogue_for(LINEUP_TEMPLATE_KEY)
        nest = catalogue.rows.nested if catalogue.rows is not None else None

        problems: list[str] = []
        for division in divisions:
            teams = division.teams
            if len(teams) > blocks:
                dropped = ", ".join(f"**{team.name}**" for team in teams[blocks:][:8])
                problems.append(
                    f"division **{division.name}** fields {len(teams)} teams but the "
                    f"lineup template declares {blocks} "
                    f"{'block' if blocks == 1 else 'blocks'}; {dropped} would be dropped"
                )
                continue

            if nest is None:
                continue
            for ordinal, team in enumerate(teams, start=1):
                slots = nest.declared_capacity(f"team_{ordinal}", declared)
                if team.seated > slots:
                    problems.append(
                        f"division **{division.name}**: **{team.name}** seats "
                        f"{team.seated} drivers but block {ordinal} of the lineup "
                        f"template declares {slots} seat "
                        f"{'slot' if slots == 1 else 'slots'}"
                    )
        return problems

    async def round_capacity_problem(self, would_hold: int) -> CapacityProblem | None:
        """The round guard (XIV.12): naming both ways out, since enlarging the template and
        turning the `calendar` aspect off are genuinely different decisions."""
        path = await self._drawn_template(CALENDAR_ASPECT, CALENDAR_TEMPLATE_KEY)
        if path is None:
            return None
        from leaguebot.image.utils.svg_document import load_svg

        capacity = await off_the_loop(
            lambda: catalogue_for(CALENDAR_TEMPLATE_KEY).capacity(load_svg(path))
        )
        if not capacity or would_hold <= capacity:
            return None
        problem = (
            f"That would give the division {would_hold} rounds, but the configured "
            f"calendar template draws {capacity}"
        )
        return CapacityProblem(problem=problem, remedy=_ROUND_REMEDY)

    async def calendar_review_problem(self, longest: Held) -> CapacityProblem | None:
        """The review's warning (XIV.9): the calendar is posted as text rather than not at
        all, so the division holding the longest calendar is named, never refused.

        Gated on the `calendar` aspect and a valid template, not on the module: the warning
        is about what the configured template declares, whether or not a calendar is drawn
        this time (`_reviewed_template`)."""
        path = await self._reviewed_template(CALENDAR_ASPECT, CALENDAR_TEMPLATE_KEY)
        if path is None:
            return None
        from leaguebot.image.utils.svg_document import load_svg

        capacity = await off_the_loop(
            lambda: catalogue_for(CALENDAR_TEMPLATE_KEY).capacity(load_svg(path))
        )
        if not capacity or longest.count <= capacity:
            return None
        problem = (
            f"Calendar template draws {capacity} round(s); `{longest.name}` holds "
            f"{longest.count}. That division's calendar cannot be drawn as an image and "
            f"will be posted as text"
        )
        return CapacityProblem(problem=problem, remedy=_REVIEW_REMEDY)

    async def sheet_review_problem(self, longest: Held) -> CapacityProblem | None:
        """The sheet's round columns against the season's longest calendar (XIV.9). A
        template drawing no round grid at all is a legitimate choice (XIV.3), not a problem.

        Gated on the `attendance` aspect and a valid template, not on the module
        (`_reviewed_template`), as `calendar_review_problem` is."""
        path = await self._reviewed_template(ATTENDANCE_ASPECT, ATTENDANCE_TEMPLATE_KEY)
        if path is None:
            return None
        from leaguebot.image.utils.svg_document import load_svg

        declared = await off_the_loop(
            lambda: catalogue_for(ATTENDANCE_TEMPLATE_KEY).column_capacity(load_svg(path))
        )
        if not declared or longest.count <= declared:
            return None
        problem = (
            f"Attendance sheet template draws {declared} round column(s); "
            f"`{longest.name}` holds {longest.count}. That division's sheet cannot be "
            f"drawn as an image and will be posted as text"
        )
        return CapacityProblem(problem=problem, remedy=_REVIEW_REMEDY)

    async def standings_review_problems(
        self, drivers: Held, teams: Held, longest: Held
    ) -> list[CapacityProblem]:
        """The two standings templates against the season (FR-043, FR-045): each reported
        apart, never as one pair — a manager told 'the standings template' would not know
        which to enlarge. An uncountable template is skipped on its own; the other is still
        answered."""
        if not await self._config.is_aspect_enabled(STANDINGS_ASPECT):
            return []
        reports = await self._validity.template_reports()

        from leaguebot.image.models.image_catalogues import CapacityError

        problems: list[CapacityProblem] = []
        for template_key, held in (
            (DRIVERS_TEMPLATE_KEY, drivers),
            (CONSTRUCTORS_TEMPLATE_KEY, teams),
        ):
            report = reports.get(template_key)
            if report is None or not report.valid or not report.resolved_path:
                continue
            label = TEMPLATE_LABELS.get(template_key, template_key)
            catalogue = catalogue_for(template_key)

            try:
                declared_rows, declared_rounds = await off_the_loop(
                    _rows_and_rounds, catalogue, report.resolved_path
                )
            except CapacityError:
                continue  # an uncountable template is skipped; the other is still answered

            if declared_rows and held.count > declared_rows:
                problems.append(CapacityProblem(
                    problem=(
                        f"**{label}** draws {declared_rows} row(s); `{held.name}` holds "
                        f"{held.count}. That division's standings cannot be drawn as an "
                        f"image and will be posted as text"
                    ),
                    remedy=_REVIEW_REMEDY,
                ))

            # Nought round columns means the template draws no season grid, which is a
            # legitimate choice (XIV.3) and never a divergence.
            if declared_rounds and longest.count > declared_rounds:
                problems.append(CapacityProblem(
                    problem=(
                        f"**{label}** draws {declared_rounds} round column(s); "
                        f"`{longest.name}` holds {longest.count}. That division's "
                        f"standings cannot be drawn as an image and will be posted as text"
                    ),
                    remedy=_REVIEW_REMEDY,
                ))
        return problems

    async def checkin_review_problem(self, sessions: int) -> CapacityProblem | None:
        """The check-in call's sessions against the season's most demanding round (XIV.9).

        Gated on the `rsvp` aspect and a valid template, not on the module
        (`_reviewed_template`), as `calendar_review_problem` is."""
        path = await self._reviewed_template(RSVP_ASPECT, RSVP_TEMPLATE_KEY)
        if path is None:
            return None
        from leaguebot.image.utils.svg_document import load_svg

        declared = await off_the_loop(
            lambda: catalogue_for(RSVP_TEMPLATE_KEY).capacity(load_svg(path))
        )
        if not declared or sessions <= declared:
            return None
        problem = (
            f"Check-in template names {declared} session(s); this season holds a round "
            f"run over {sessions}. That call cannot be drawn as an image and will be "
            f"posted without one"
        )
        return CapacityProblem(problem=problem, remedy=_REVIEW_REMEDY)

    async def _gate(self, aspect: str, template_key: str | None = None) -> tuple[bool, str | None]:
        """Whether *aspect* is drawn, and why not where a picture that was due is not: the same
        questions as `aspect_wanted`, raising the fault that kept a switch from being read.

        The reason is None wherever no picture was due (the module or *aspect* off) and otherwise
        the template's own reason. For the one aspect that says why it is not drawn, weather;
        every other asks `aspect_wanted`, which answers a fault as text.
        """
        if not await self._modules.is_enabled(SWITCH_KEY):
            return False, None
        if not (await self._config.get_toggles()).get(aspect):
            return False, None
        if template_key is None:
            return True, None
        report = (await self._validity.template_reports()).get(template_key)
        if report is not None and report.valid:
            return True, None
        return False, (getattr(report, "reason", None) or f"{template_key} is not valid")

    # ── The weather forecast ─────────────────────────────────────────────────

    async def _weather_gate(self, template_key: str | None) -> tuple[bool, str | None]:
        """`_gate` for the weather aspect, a switch that cannot be read being a reason like any
        other: recorded in full in the host's log, and handed back as the line's reason. A switch
        nobody signed up for (`SwitchNotSignedUp`) is a fault in the bot's assembly and is raised,
        as `aspect_wanted` raises it."""
        try:
            return await self._gate(image_weather_post.WEATHER_ASPECT, template_key)
        except SwitchNotSignedUp:
            raise  # a module that never signed up is a fault in the bot's assembly, not a reading
        except Exception as exc:  # noqa: BLE001 — never break a posting on this reader
            log.error("weather: enablement check failed: %s", exc, exc_info=True)
            return False, f"it could not be read whether a picture is due: {describe_fault(exc)}"

    async def attach_forecast(
        self, round_id: int, phase: int, *, values: ForecastValues
    ) -> tuple[discord.File | None, tuple[str, ...]]:
        """The ``discord.File`` a weather occasion rides on, or None to post the text, and the
        lines saying why a picture that was due was not drawn.

        The one entry point the weather post job calls, handing the *values* the forecast's words
        were composed as. Phase 0 is the mystery round's notice: its line names it the notice,
        never a phase, without reading the round, and its picture is drawn on phase 1's footing.
        Every reason a graphic is not drawn (the module off, the aspect off, the template invalid,
        the round unreadable, the render failed) hands back no file, and the caller posts the
        textual forecast it was going to post anyway (XIV.7).

        The two switches are asked before anything else is read, so that a picture that was not due
        (the module or its weather aspect off) says nothing, whatever else could not be read. A
        switch that cannot be read is a reason like any other, its line naming the forecast where
        the round can be read and only its phase (or the notice) where it cannot. Every other
        reason, and every notice the render gave, is handed back as a line for the log channel,
        which the caller writes in its own save, naming the forecast it pertains to (FR-059).

        There are two catch-alls. The outer is around the drawing, a graphic riding on a post
        (architecture.md, "A catch-all error handler", place 6): a fault in any of it is a line,
        never a break in the forecast. The inner is around reading the round to name the line of
        a switch that could not be read (place 3, naming something in a line must not fail the
        line): a round that cannot be read leaves the line naming the phase, or the notice, alone,
        and the switch's reason still reaches it. Neither takes a switch nobody signed up for
        (`SwitchNotSignedUp`) for a fault of the drawing: it is raised, as `aspect_wanted` raises it.
        """
        import discord

        weather = image_weather_post
        drawn_phase = 1 if phase == 0 else phase  # the notice is drawn on phase 1's footing
        what = weather.phase_name(phase)
        try:
            due, why = await self._weather_gate(None)
            if not due:
                if why is None:
                    return None, ()
                try:  # a switch that could not be read still names the forecast it was read for
                    named = await weather.build_drawing_for_round(
                        self._db_path, round_id, drawn_phase, values=values
                    )
                    if named is not None:
                        what = weather.named(named, phase)
                except Exception as exc:  # noqa: BLE001 — the line then names no more than the phase or the notice
                    log.error(
                        "weather: could not name round %s for a line: %s", round_id, exc,
                        exc_info=True,
                    )
                return None, (weather.fault(what, why),)

            drawing = await weather.build_drawing_for_round(
                self._db_path, round_id, drawn_phase, values=values
            )
            if drawing is None:
                return None, (weather.fault(what, "the round could not be found"),)

            what = weather.named(drawing, phase)
            due, why = await self._weather_gate(drawing.template_key)
            if not due:
                return None, () if why is None else (weather.fault(what, why),)

            render = await weather.render_forecast(self._config, self._renderer, drawing)
            lines = weather.lines_of(what, render)
            if render.png is None:  # `render.draws`, in a form the type check can follow
                return None, lines

            return discord.File(str(render.png), filename=Path(render.png).name), lines
        except SwitchNotSignedUp:
            raise  # a module that never signed up is a fault in the bot's assembly, not a reading
        except Exception as exc:  # noqa: BLE001 — a graphic never breaks a forecast
            log.error(
                "weather: could not attach a graphic to round %s: %s", round_id, exc, exc_info=True
            )
            return None, (weather.fault(what, self.drawing_fault(exc)),)

    # ── The check-in call ────────────────────────────────────────────────────

    async def attach_check_in_call(
        self,
        *,
        division_name: str,
        round_number: Any,
        round_format: Any,
        scheduled_at: Any,
        track_name: str | None,
        race_name: str | None = None,
        country_name: str | None = None,
        season_number: Any = None,
        division_tier: Any = None,
        deadline_at: Any = None,
    ) -> tuple[discord.File | None, tuple[str, ...]]:
        """The ``discord.File`` a check-in call rides on, or None to post the call without one,
        and the lines saying what the drawing had to report.

        The one entry point the check-in call's post job calls, handing the *deadline_at* it
        computed. Every reason a call carries no picture (the module off, the aspect off, the
        template invalid, the render failed) hands back no file, and the call is posted exactly as
        the textual flow composes it (XIV.7). The lines are the render's notices, named for the
        call they pertain to, and the fault of a picture that was due and not drawn, headed by
        the toggle's name; the caller writes them in its own save (architecture.md, "Errors and
        failures").

        A stated exception to the gates: one that cannot be read answers no picture and no line
        (`aspect_wanted`). The catch-all is around the drawing, a graphic riding on a post
        (architecture.md, "A catch-all error handler", place 6): a fault in any of it is a line,
        never a break in the call or in opening the round's attendance rows (XIV.7); a switch
        nobody signed up for (`SwitchNotSignedUp`) is not one, being a fault in the bot's assembly,
        and is raised, as `aspect_wanted` raises it.
        """
        what = image_rsvp_post.describe(
            season_number=season_number, division_name=division_name, round_number=round_number
        )
        try:
            if not await self.aspect_wanted(RSVP_ASPECT, RSVP_TEMPLATE_KEY):
                return None, ()
            return await image_rsvp_post.render_check_in(
                self._config,
                self._renderer,
                what,
                division_name=division_name,
                round_number=round_number,
                round_format=round_format,
                scheduled_at=scheduled_at,
                track_name=track_name,
                race_name=race_name,
                country_name=country_name,
                season_number=season_number,
                division_tier=division_tier,
                deadline_at=deadline_at,
            )
        except SwitchNotSignedUp:
            raise  # a module that never signed up is a fault in the bot's assembly, not a reading
        except Exception as exc:  # noqa: BLE001 — the call must post whatever happens here
            log.error("rsvp: the check-in graphic could not be drawn: %s", exc, exc_info=True)
            return None, (image_rsvp_post.fault(what, self.drawing_fault(exc)),)

    # ── The attendance sheet ─────────────────────────────────────────────────

    async def check_in_wanted(self) -> bool:
        """Whether this league conveys the check-in call as a picture: the module and the `rsvp`
        aspect must be on, and a valid template configured (`aspect_wanted`). Asked by the part of
        attendance that redraws the pictures of the calls standing, which draws nothing where the
        league draws none."""
        return await self.aspect_wanted(RSVP_ASPECT, RSVP_TEMPLATE_KEY)

    async def attendance_wanted(self) -> bool:
        """Whether this league conveys a division's attendance sheet as a picture: the module and
        the `attendance` aspect must be on, and a valid template configured (`aspect_wanted`).
        Asked before anything is read for the sheet, so that a league that draws none is never
        stopped by a read it does not need."""
        return await self.aspect_wanted(ATTENDANCE_ASPECT, ATTENDANCE_TEMPLATE_KEY)

    async def draw_attendance_sheet(
        self, drawing: AttendanceDrawing, *, what: str
    ) -> tuple[discord.File | None, tuple[str, ...]]:
        """The ``discord.File`` a division's attendance sheet rides on, or None to post the text,
        and the lines saying what the drawing had to report.

        The gate already asked through `attendance_wanted`, and *what* naming the sheet the lines
        pertain to ("Season 3 Pro — attendance after round 3"). The lines are the render's notices
        and the fault of a picture that was due and not drawn, headed by the toggle's name; the
        caller writes them in its own save (architecture.md, "Errors and failures"). The sheet's
        rows are its caller's, resolved in *drawing*.

        The catch-all is around the drawing alone, a graphic riding on a post (architecture.md,
        "A catch-all error handler", place 6): a fault in any of it is a line, never a break in
        the posting or in the sanctions enforced beside it (XIV.7); a switch nobody signed up for
        (`SwitchNotSignedUp`) is not one, being a fault in the bot's assembly, and is raised.
        """
        import discord

        try:
            render = await image_attendance_post.render_sheet(self._config, self._renderer, drawing)
            lines = image_attendance_post.lines_of(what, render)
            if render.png is None:  # `render.draws`, in a form the type check can follow
                return None, lines
            return discord.File(str(render.png), filename=Path(render.png).name), lines
        except SwitchNotSignedUp:
            raise  # a module that never signed up is a fault in the bot's assembly, not a reading
        except Exception as exc:  # noqa: BLE001 — the sheet must post whatever happens here
            log.error("attendance: the sheet's graphic could not be drawn: %s", exc, exc_info=True)
            return None, (image_attendance_post.fault(what, self.drawing_fault(exc)),)

    # ── The verdict ──────────────────────────────────────────────────────────

    async def draw_verdict(
        self,
        *,
        guild: Any,
        db_path: str,
        round_id: int,
        kind: VerdictKind,
        season_number: Any,
        division_name: str,
        round_number: Any,
        session_label: str | None,
        driver_name: str,
        driver_discord_id: int,
        penalty_description: str,
        description_text: str,
        justification_text: str,
        team_name: str | None = None,
        team_key: str | None = None,
    ) -> tuple[discord.File | None, tuple[str, ...]]:
        """The ``discord.File`` one verdict rides on, or None to post the text, and the lines
        saying what the drawing had to report.

        None, and no line, where the league draws no verdict (`aspect_wanted`: the module, the
        `verdicts` aspect and a valid template). Otherwise what the verdict says is resolved
        (*guild* being where a steward's mention is resolved against), drawn, and its render's
        notices and the fault of a picture that was due and not drawn handed back as lines headed
        by the toggle's name, for the job that posts the verdict to write (architecture.md,
        "Errors and failures").

        A fault in resolving or in the resolution of the directories is raised, for the post to
        name as the reason the text stands; a switch nobody signed up for (`SwitchNotSignedUp`) is
        raised, as everywhere.
        """
        import discord

        if not await self.aspect_wanted(
            image_verdict_post.VERDICTS_ASPECT, image_verdict_post.VERDICTS_TEMPLATE_KEY
        ):
            return None, ()
        drawing = await image_verdict_post.build_drawing(
            guild=guild, db_path=db_path, driver_names_read=self._driver_names_read,
            drawing=self, round_id=round_id, kind=kind,
            season_number=season_number, division_name=division_name,
            round_number=round_number, session_label=session_label, driver_name=driver_name,
            driver_discord_id=driver_discord_id, penalty_description=penalty_description,
            description_text=description_text, justification_text=justification_text,
            team_name=team_name, team_key=team_key,
        )
        render = await image_verdict_post.render_verdict(self._config, self._renderer, drawing)
        what = image_verdict_post.describe(
            division_name=division_name, round_number=round_number, session_name=session_label,
            driver_name=driver_name, season_number=season_number,
        )
        lines = image_verdict_post.lines_of(what, render)
        if render.png is None:  # `render.draws`, in a form the type check can follow
            return None, lines
        return discord.File(str(render.png), filename=Path(render.png).name), lines

    # ── The verdict banner ───────────────────────────────────────────────────

    async def draw_banner(
        self, drawing: VerdictBannerDrawing
    ) -> tuple[discord.File | None, tuple[str, ...]]:
        """The ``discord.File`` the banner over a batch of verdicts rides on, or None to head the
        batch in words, and the lines saying what the drawing had to report.

        None, and no line, where the league draws no banner (`aspect_wanted`: the module, the
        `verdict_banner` aspect and a valid template). Otherwise the render's notices and the fault
        of a picture that was due and not drawn are handed back as lines headed by the toggle's
        name, for the job that posts the heading to write (architecture.md, "Errors and
        failures"); every batch is headed whatever happens here (STW-VER-026, STW-VER-027).

        The catch-all is around the drawing alone, a graphic riding on a post (architecture.md,
        "A catch-all error handler", place 6): a fault in any of it is a line, never a batch left
        unheaded; a switch nobody signed up for (`SwitchNotSignedUp`) is not one, being a fault in
        the bot's assembly, and is raised.
        """
        import discord

        banner = image_verdict_banner_post
        if not await self.aspect_wanted(banner.BANNER_ASPECT, banner.BANNER_TEMPLATE_KEY):
            return None, ()
        what = banner.describe(
            division_name=drawing.division_name, round_number=drawing.round_number,
            season_number=drawing.season_number,
        )
        try:
            render = await banner.render_banner(self._config, self._renderer, drawing)
            lines = banner.lines_of(what, render)
            if render.png is None:  # `render.draws`, in a form the type check can follow
                return None, lines
            return discord.File(str(render.png), filename=Path(render.png).name), lines
        except SwitchNotSignedUp:
            raise  # a module that never signed up is a fault in the bot's assembly, not a reading
        except Exception as exc:  # noqa: BLE001 — a banner never costs a batch its heading
            log.error("verdict banner: the graphic could not be drawn: %s", exc, exc_info=True)
            return None, (banner.fault(what, self.drawing_fault(exc)),)

    # ── A session's results ──────────────────────────────────────────────────

    async def draw_results(
        self, drawing: ResultsDrawing
    ) -> tuple[discord.File | None, tuple[str, ...]]:
        """The ``discord.File`` one session's results ride on, and the lines saying what the
        drawing had to report, for the job that posts the results to write.

        What is drawn is the *drawing* the results module composed, after it asked
        `aspect_wanted` (the module, the `results` aspect and a valid template for the session's
        own template, so that a sound qualifying template still draws while a faulty race
        template falls back to text) and found the picture due. The drawing is rendered, and its
        render's notices and the problem of a picture that was due and not drawn are handed back
        as lines headed by the toggle's name and naming the session by its season, division and
        round (image spec, render notices). None for the file where the render posts no image.

        A fault in resolving the directories or building the fill is raised, for the post to name
        as the reason the text stands; a switch nobody signed up for (`SwitchNotSignedUp`) is
        raised, as everywhere.
        """
        import discord

        decision = await image_results_post.render_png(self._config, self._renderer, drawing)
        season = f"Season {drawing.season_number} " if drawing.season_number is not None else ""
        what = (
            f"{season}{drawing.division_name} round {drawing.round_number}"
            f" — {drawing.session_name}"
        )
        lines = image_results_post.lines_of(what, decision)
        if not decision.posts_image:
            return None, lines
        png = decision.png_paths[0]
        return discord.File(str(png), filename=png.name), lines

    # ── A round's two championships ──────────────────────────────────────────

    async def draw_standings(
        self, drawings: Mapping[str, StandingsDrawing], *, subject: str
    ) -> StandingsDrawn:
        """The pictures a round's two championships ride on, for the standings to post, and the
        lines saying what the drawing had to report.

        What is drawn is the *drawings* the results module composed, keyed by championship
        ("drivers", "constructors"), after it asked `aspect_wanted` for each template (so that a
        sound drivers template still draws while a faulty constructors template falls back to
        text: the unit of failure is one graphic, XIV.4) and found a picture due: a championship
        it did not hand in is not drawn. Each is drawn on its own: its render's notices and the
        problem of a picture that was due and not drawn come back as lines headed by the toggle's
        name and naming *subject*, what the standings are of, and a championship that did not
        draw has no file.

        A fault in resolving the directories or the fill of one is raised, for the post to name
        as the reason the text stands, and the picture of the other championship, if already
        drawn, is discarded first; a switch nobody signed up for (`SwitchNotSignedUp`) is
        raised, as everywhere.
        """
        import discord

        lines: list[str] = []
        files: dict[str, discord.File] = {}
        try:
            for championship in STANDINGS_TEMPLATE_KEYS:
                drawing = drawings.get(championship)
                if drawing is None:
                    continue
                what = f"{subject} — {championship} standings"
                decision = await image_standings_post.render_png(
                    self._config, self._renderer, drawing
                )
                lines.extend(image_standings_post.lines_of(what, decision))
                if decision.posts_image:
                    png = decision.png_paths[0]
                    files[championship] = discord.File(str(png), filename=png.name)
        except BaseException:
            # Nothing will post what was drawn before the fault: its file goes with it.
            self.discard_attachment(*files.values())
            raise
        return StandingsDrawn(
            applicable=True, drivers=files.get("drivers"),
            constructors=files.get("constructors"), lines=tuple(lines),
        )

    def discard_attachment(self, *attachments: discord.File | None) -> None:
        """Close a picture drawn for a post and delete the file behind it, once the post has been
        sent or has failed."""
        from leaguebot.image.services.render.image_render_service import discard_attachment

        discard_attachment(*attachments)

    # ── The calendar ───────────────────────────────────────────────────────

    async def aspect_wanted(self, aspect: str, template_key: str | None = None) -> bool:
        """Whether *aspect* is drawn: the one gate every picture asks (architecture.md, "A
        catch-all error handler").

        With no *template_key* the two switches alone are asked, the module and the aspect, so
        that nothing is read for a picture before it is known to be due; with one, the template
        behind the aspect must be valid as well, each template being the unit of failure
        (XIV.4). A switch nobody signed up for (`SwitchNotSignedUp`) is a fault in the bot's
        assembly and is raised, never read as off.

        A stated exception: a gate that cannot be read must never lose a league its picture's
        text, so a fault here answers False, falling to the text, and is recorded in full, with
        its traceback, in the host's log only — never the log channel, since nothing was drawn
        to report a notice about.

        *Rejected:* treating a gate that cannot be read as a picture that could not be drawn: it
        would add a line to the log channel, and refuse a command, for a fault in reading a
        switch.
        """
        try:
            if template_key is None:
                if not await self._modules.is_enabled(SWITCH_KEY):
                    return False
                return await self._config.is_aspect_enabled(aspect)
            return await self._drawn_template(aspect, template_key) is not None
        except SwitchNotSignedUp:
            raise  # a module that never signed up is a fault in the bot's assembly, not a reading
        except Exception:  # noqa: BLE001 — a stated exception, see the docstring
            log.exception("%s: could not read the image gates", aspect)
            return False

    async def aspect_attaches_files(self, aspect: str) -> bool:
        """Whether *aspect* could cause a file to be attached to a posting on this server.

        **This deliberately does NOT check template validity, and must not be "fixed" to.** That
        is the one thing separating it from the gate every picture asks, `aspect_wanted` with a
        template, which asks whether a *particular* template is valid. That is the right grain
        for its question, which is whether **this** graphic draws or falls back to text. It is
        the wrong grain for this one.

        The reason is that the two questions change on different clocks. Template validity moves
        whenever a league edits its artwork; a permission does not. A check built on validity
        would let a permission requirement appear and vanish as a league worked on its own SVGs,
        so the same amendment would be refused on Tuesday and accepted on Wednesday for reasons
        having nothing to do with the permission it was actually about. What is asked here is the
        stable question, *could this channel ever be sent a file*, and it is answered by the
        module switch and the aspect toggle, which are what a league sets once and leaves set.

        The over-approximation is deliberate and is the safe direction. A league with the module
        on and the aspect on, but without Attach Files, cannot receive the graphics it has asked
        for; being told so is right, even though a broken template would have fallen back to text
        and limped on regardless.

        **Why the image module answers it rather than the caller** (#187). The callers are the
        pre-flight checks of results' reposting and attendance's recalculation, which are handed
        this drawing and ask it; a posting service may hand an occasion to the image module and
        act on what it returns, but may not read the image module's configuration.

        A switch that cannot be read answers False, as `aspect_wanted` does, so that a pre-flight
        is never refused for a fault reading it, the permission it guards being only an additional
        requirement on top of the three a posting needs anyway.

        A stated exception (architecture.md, "A catch-all error handler"): a switch nobody signed
        up for (`SwitchNotSignedUp`) answers False here too, though every other reader that stands
        aside lets it through. This question is asked by a command's pre-flight, ahead of the jobs
        that draw; the picture's own gate, asked when the job draws, raises it there and stops
        the job, where a manager sees it with the rest of the queue
        (`test_a_switch_nobody_signed_up_for_answers_no_and_is_left_to_the_job`).
        """
        try:
            return await self.aspect_wanted(aspect)
        except SwitchNotSignedUp:
            return False  # a stated exception: the job's own gate raises it, see the docstring

    async def calendar_attaches_files(self) -> bool:
        """Whether the calendar could cause a file to be attached to a posting: the answer
        `aspect_attaches_files` gives for the `calendar` aspect, for core's channel checks."""
        return await self.aspect_attaches_files(CALENDAR_ASPECT)

    async def lineup_attaches_files(self) -> bool:
        """Whether the lineup could cause a file to be attached to a posting: the answer
        `aspect_attaches_files` gives for the `lineup` aspect, for core's channel checks."""
        return await self.aspect_attaches_files("lineup")

    async def nationality_accepted_on(self, db: aiosqlite.Connection) -> bool:
        """Whether a driver's nationality is accepted at all, read on *db*
        (core/services/modules/image_drawing.py).

        The nationality switch as stored, whatever the image module's own switch says: it governs
        a league whose module is off, and it is read on the caller's connection, never a second
        one, as the save that asks holds its own. True where the league holds no image
        configuration, the switch's default (`nationality_accepted`).
        """
        return nationality_accepted(await read_config_on(db))

    async def calendar_wanted(self) -> bool:
        """Whether this league conveys its calendar as a picture: both the module and the
        `calendar` aspect must be on (`aspect_wanted`)."""
        return await self.aspect_wanted(CALENDAR_ASPECT)

    async def draw_calendar(
        self, division: Any, rounds: Any, tracks: Any, *, season_number: Any = None,
    ) -> CalendarPicture:
        """Draw *division*'s calendar of *rounds*, named against *tracks*: the two gates
        already asked through `calendar_wanted`, the asset directories resolved absolutely, the
        file named, and the render. The notices come back with the picture, for the job that
        posts it to record among its own lines: the drawing writes nothing to the log channel. A
        round at a track the server does not hold, which the league can put right, comes back as
        the picture's problem in its own words, with no render made."""
        config = await self._config.get_config()

        try:
            drawing = resolve_drawing(
                division_name=division.name,
                division_tier=getattr(division, "tier", None),
                season_number=season_number,
                rounds=rounds,
                tracks=tracks,
                date_format=getattr(config, "date_format", None),
                time_format=getattr(config, "time_format", None),
                time_zone=getattr(config, "time_zone", None),
            )
        except DrawingRefused as exc:
            # The league's to put right (a round at a track the server does not hold), and found
            # before any render: the refusal is the picture's problem in its own words.
            return CalendarPicture(path=None, problem=str(exc))

        # The calendar draws both imagery classes, so it needs both directories (044). They
        # are resolved by the helper every other posting path uses, which anchors them to the
        # project root and keeps the reason any rejection was made. Resolving them by hand
        # produced *relative* paths, which resolve against the temporary directory the
        # rasteriser reads the SVG from rather than against the project — so every circuit map
        # and every country flag a league supplied was silently absent from the drawing, while
        # the packaged `mystery.svg`, resolved absolutely, appeared beside them.
        directories, directory_faults = resolve_configured_directories(
            config,
            (("track", "track_image_directory"), ("flag", "flag_directory")),
            image_type=CALENDAR_TEMPLATE_KEY,
        )

        outcome = await self._renderer.render(
            CALENDAR_TEMPLATE_KEY,
            spec_builder_with_faults(build_fill_spec, drawing, directories, directory_faults),
            filename_stem=stem_for_drawing(drawing, CALENDAR_TEMPLATE_KEY),
            division_name=drawing.division_name,
        )

        problem = outcome.problem.detail if outcome.problem is not None else None
        notices = tuple(grouped_notice_lines(outcome.notices))
        path = outcome.png_paths[0] if outcome.png_paths else None
        return CalendarPicture(
            path=path, problem=problem, notices=notices, fault_source=_source_of(outcome)
        )

    # ── The lineup ───────────────────────────────────────────────────────────

    async def lineup_wanted(self) -> bool:
        """Whether this league conveys its lineup as a picture: both the module and the
        `lineup` aspect must be on, and a valid template configured (`aspect_wanted`)."""
        return await self.aspect_wanted("lineup", LINEUP_TEMPLATE_KEY)

    async def _render_lineup(
        self, guild: Any, division_id: int, *,
        include_uncommitted: bool = False, obtain_missing_portraits: bool = False,
        raise_faults: bool = False,
    ) -> Any:
        """The gates already asked through `lineup_wanted`, the division's seats read from the
        database, the portraits refreshed at the league's own trigger, and the render: what
        every lineup drawn needs before they part. Nothing is reported to the log channel here:
        each caller hands the notices back or reports them, as it runs in a job or not. Hands
        back the division row and the render's outcome, for each to word the problem its own
        way. A refusal the league can put right, met before the render (the division is gone,
        a team too long for its slot), comes back as the outcome's problem with no division and
        no render made.

        *include_uncommitted* draws a placement not yet confirmed in, which the lineup of record
        leaves out (#220), and is for a mid-season review. *obtain_missing_portraits* obtains
        the portrait of each seated driver who has none, whichever update trigger the league
        chose, and is for a season review alone. *raise_faults* has the render raise a fault in
        the bot rather than return it as a problem, for a caller with no text to fall back to
        (`/team lineup`, the review's lineup).
        """
        from leaguebot.image.services.portraits.driver_portrait_service import refresh_before_render
        from leaguebot.image.services.aspects.image_lineup_post import build_drawing
        from leaguebot.image.services.aspects.image_lineup_service import (
            build_fill_spec as build_lineup_fill_spec,
        )

        try:
            _division, drawing, members = await build_drawing(
                self._db_path, self._driver_names_read, guild, division_id,
                drawing=self, include_uncommitted=include_uncommitted,
            )
        except DrawingRefused as exc:
            # The league's to put right, and found before any render: the refusal is the
            # picture's problem in its own words, as the render gives one of its own.
            return None, RenderOutcome(
                problem=Problem(
                    kind=PROBLEM_UNRESOLVED_VALUE, detail=str(exc), template_key=LINEUP_TEMPLATE_KEY
                )
            )

        config = await self._config.get_config()
        directories, directory_faults = resolve_configured_directories(
            config,
            (
                ("team", "team_image_directory"),
                ("flag", "flag_directory"),
                ("driver", "driver_image_directory"),
            ),
            image_type=LINEUP_TEMPLATE_KEY,
        )

        await refresh_before_render(
            self._db_path,
            members,
            config=config,
            directory=directories.get("driver"),
            obtain_missing=obtain_missing_portraits,
        )

        outcome = await self._renderer.render(
            LINEUP_TEMPLATE_KEY,
            spec_builder_with_faults(
                build_lineup_fill_spec, drawing, directories, directory_faults
            ),
            filename_stem=stem_for_drawing(drawing, LINEUP_TEMPLATE_KEY),
            division_name=drawing.division_name,
            raise_faults=raise_faults,
        )
        return _division, outcome

    async def draw_lineup(self, guild: Any, division_id: int) -> LineupPicture:
        """Draw *division_id*'s lineup in *guild*, as the lineup of record, which is drawn inside
        the lineup job: the problem, where one is met, is its bare detail — the words the text
        lineup's fallback line carries — and the notices come back for the job to record."""
        _division, outcome = await self._render_lineup(guild, division_id)

        problem = outcome.problem.detail if outcome.problem is not None else None
        notices = tuple(grouped_notice_lines(outcome.notices))
        path = outcome.png_paths[0] if outcome.png_paths else None
        return LineupPicture(
            path=path, problem=problem, notices=notices, fault_source=_source_of(outcome)
        )

    async def draw_lineup_for_command(
        self, guild: Any, division_id: int, *, named: str, what: str,
    ) -> LineupPicture:
        """Draw *division_id*'s lineup in *guild*, as a command's output: the problem, where
        one is met, names the lineup and the field at fault before the detail, and an internal
        fault, which no league can act on, is never detailed (`Problem.message`).

        The command runs in no job, so its notices are reported to the log channel in one
        message before this returns, opening with *named*, the member who ran the command, and
        *what*, the command, as every job line does, then naming the lineup and the division,
        as well as handed back for its own output, with the link to that message
        (`LineupPicture.log_link`), or None where no message was posted. (`post_log` contains
        its own failures.)"""
        division, outcome = await self._render_lineup(guild, division_id, raise_faults=True)

        log_link: str | None = None
        if outcome.notices:
            logged = await self._post_log(
                drawn_notices_line(
                    named, what, f"lineup — {division.name}",
                    grouped_notice_lines(outcome.notices),
                )
            )
            jump_url = getattr(logged, "jump_url", None)
            log_link = jump_url if isinstance(jump_url, str) and jump_url else None
        problem = outcome.problem.message("the lineup") if outcome.problem is not None else None
        notices = tuple(grouped_notice_lines(outcome.notices))
        path = outcome.png_paths[0] if outcome.png_paths else None
        return LineupPicture(
            path=path, problem=problem, notices=notices, log_link=log_link,
            fault_source=_source_of(outcome),
        )

    async def draw_review_lineup(
        self, guild: Any, division_id: int, *, include_uncommitted: bool,
    ) -> LineupPicture:
        """Draw *division_id*'s lineup in *guild* for a season review, which is drawn inside the
        review's job: each seated driver's missing portrait obtained, and the uncommitted
        drivers drawn in where *include_uncommitted*. A commanded drawing rejects rather than
        falling back (Constitution XIV.7), so a refusal the league can put right comes back as
        the problem's words after "❌", and a lineup not drawn at all (a switch off, no server)
        with no words. A fault in the bot is raised as it is, for the review's job to word by its
        kind. The notices come back for the job to record."""
        if guild is None or not await self.lineup_wanted():
            return LineupPicture(path=None, problem=None)
        _division, outcome = await self._render_lineup(
            guild, division_id,
            include_uncommitted=include_uncommitted, obtain_missing_portraits=True,
            raise_faults=True,
        )
        notices = tuple(grouped_notice_lines(outcome.notices))
        if outcome.problem is not None:
            return LineupPicture(
                path=None, problem=f"❌ {outcome.problem.message('the lineup')}", notices=notices,
                fault_source=outcome.problem.source,
            )
        path = outcome.png_paths[0] if outcome.png_paths else None
        return LineupPicture(path=path, problem=None, notices=notices)

    def discard_picture(self, path: Path | None) -> None:
        """Release a drawn calendar's or lineup's file, whichever way its posting ended."""
        discard_render(path)

    async def discard_portraits(self, user_ids: Any) -> int:
        """Remove the portraits obtained for *user_ids*, through
        `driver_portrait_service.discard_portraits`."""
        from leaguebot.image.services.portraits.driver_portrait_service import discard_portraits

        return await discard_portraits(self._db_path, self._config, user_ids)

    async def artwork_signature(self) -> list:
        """What the league's artwork looks like now, for the season fingerprint's "artwork" area
        (core/services/modules/image_drawing.py).

        A stated exception (architecture.md, "A catch-all error handler"): a configured directory
        that cannot be resolved is signed `[column, value, "unresolvable"]`, with a warning to
        the host's log, and the rest is still signed.

        *Rejected:* narrowing the catch to the errors it expects by name: a fault of any other
        kind would then empty the whole fingerprint, and the review would read as changed in
        every area, when the one part that cannot be resolved must not cost the rest their own
        signature.
        """
        config = await self._config.get_config()
        if config is None:
            return []

        signature: list = []

        directory = getattr(config, "template_directory", None)
        if directory:
            try:
                root = resolve_within_project_root(directory)
                for column in sorted(TEMPLATE_COLUMNS):
                    filename = getattr(config, column, None)
                    if filename:
                        signature.append([column, _path_signature(root / filename)])
            except Exception:  # noqa: BLE001 — a stated exception, see the docstring
                log.warning(
                    "artwork signature: the template directory %s could not be read", directory,
                    exc_info=True,
                )
                signature.append(["template_directory", directory, "unresolvable"])

        for column in sorted(ASSET_DIRECTORIES):
            value = getattr(config, column, None)
            if not value:
                continue
            try:
                signature.append(
                    [column, _directory_signature(resolve_within_project_root(value))]
                )
            except Exception:  # noqa: BLE001 — a stated exception, see the docstring
                log.warning(
                    "artwork signature: the %s directory %s could not be read", column, value,
                    exc_info=True,
                )
                signature.append([column, value, "unresolvable"])

        return signature

    # ── What the season reviews ask of the image configuration ──────────────

    def rasteriser_fault(self) -> str | None:
        """What is wrong with the host's drawing program, in these words, or None where there is
        nothing wrong (core/services/modules/image_drawing.py)."""
        from leaguebot.image.services.render.image_render_service import (
            CONVERTER_NAME,
            converter_available,
        )

        if converter_available():
            return None
        return f"{CONVERTER_NAME} is not installed on this host."

    async def review_section(self) -> list[str]:
        """Both season reviews' image section, beneath core's own heading
        (core/services/modules/image_drawing.py): built from the same `AspectStatus` list
        `/images config view` renders, so a divergence between the two surfaces is impossible
        by construction. Template detail is summarised rather than repeated in full — a season
        review is already long, and `/images config view` is where the sixteen lines belong.

        Keeps no blank line among its lines and indents each reason beneath its output (outputs
        and the other entries at two spaces, a reason at six), because the two reviews divide a
        long section between its entries (records mode of `chunk_message`), which keeps an
        output with its reasons only while every reason is indented deeper than its output. For the
        same indent, no line is a "- " bullet: Discord nests an indented one, and draws the entries
        after it inside its list.
        `test_the_review_section_states_each_aspect_template_folder_and_the_depth_checked` pins
        the section's lines; no test divides the real section, the reviews' tests standing in a
        section of their own.

        Lets a fault reading the configuration out, for the caller to state the section as
        unreadable in its own words.
        """
        from leaguebot.image.models.image_module import STATE_DISABLED, STATE_ENABLED

        lines: list[str] = []

        # Imported here, not at module level, so a test's `monkeypatch.setattr` on
        # `image_render_service.converter_available` is picked up (as `rasteriser_fault`'s
        # own import is, for the same reason).
        from leaguebot.image.services.render.image_render_service import (
            CONVERTER_NAME,
            converter_available,
        )

        if not converter_available():
            lines.append(
                f"  ⛔ {CONVERTER_NAME} is not installed on this host — "
                f"no image will be generated until it is."
            )

        statuses = await self._validity.aspect_statuses()
        reports = await self._validity.template_reports()
        directories = await self._validity.directory_reports()
        config = await self._config.get_config()

        icons = {STATE_ENABLED: "✅", STATE_DISABLED: "❌"}
        for status in statuses:
            icon = icons.get(status.state, "⚠️")
            lines.append(f"  {icon} {ASPECT_LABELS[status.aspect]}")
            for reason in status.reasons:
                lines.append(f"      ↳ {reason}")

        invalid = [r for r in reports.values() if not r.valid]
        lines.append(
            f"  Templates: {len(reports) - len(invalid)}/{len(reports)} resolve"
        )

        # FR-008: name each one. A count tells a manager nothing about what to fix, and
        # this is the report they read before approving — the approval refuses on the
        # same findings, so seeing them here is what lets them act first.
        #
        # Split by whether the aspect drawing the template is switched on, because that
        # is what decides whether the fault stops the season. The confirmation of placements
        # blocks on exactly the first list (`template_faults`), so the heading is a promise
        # the gate keeps rather than a guess. A template beneath a
        # switched-off aspect is still named: it is a real fault a manager will meet the
        # moment they switch that aspect on, and finding it then — after the season is
        # running — is worse than reading it here.
        if invalid:
            drawn = templates_of_enabled_aspects(await self._config.get_toggles())

            def _detail(report) -> str:
                label = TEMPLATE_LABELS.get(report.template_key, report.template_key)
                return (
                    f"      **{label}**: {plain_reason(report)}. "
                    f"{plain_remedy(report)}"
                )

            blocking = [r for r in reports.values() if not r.valid and r.template_key in drawn]
            dormant = [r for r in reports.values() if not r.valid and r.template_key not in drawn]

            if blocking:
                lines.append("  ⛔ These block approval:")
                lines += [_detail(report) for report in blocking]
            if dormant:
                lines.append(
                    "  ⚠️ These do not block approval — the output that draws them is "
                    "switched off, so nothing posts them. Fix them before switching it on:"
                )
                lines += [_detail(report) for report in dormant]

        # FR-033: where the assets are read from. The paths are configuration a manager
        # sets once and then cannot see anywhere in this report, and a graphic that draws
        # placeholders because a folder was renamed looks exactly like one whose artwork
        # is missing. Naming the directory is what separates the two.
        #
        # Summarised, as the templates above are: the path and whether it resolves. The
        # fault and its remedy belong to `/images config view`, which has room for them.
        if config is not None and directories:
            lines.append("  Asset directories:")
            for column, report in directories.items():
                icon = "✅" if report.valid else "⚠️"
                label = ASSET_LABELS.get(column, column)
                lines.append(f"      {icon} {label}: `{getattr(config, column)}`")
            unresolved = sum(1 for r in directories.values() if not r.valid)
            if unresolved:
                # Deliberately not the "↳" the aspect reasons use: that marker belongs to
                # a reason hanging off one of the eight aspects, and `/images config view`
                # is compared against this report line for line by
                # `test_season_review_and_config_view_agree`. Borrowing it here would make
                # the two surfaces look divergent when they are not.
                lines.append(
                    f"      ⚠️ {unresolved} of these cannot be read — "
                    f"`/images config view` names the fault."
                )

        lines += await self._portrait_review_lines(config)

        # The nationality switch, read from the stored value, which defaults to on where no
        # configuration is held.
        lines.append(self._nationality_review_line(config))

        lines.append(f"  _{ImageValidityService.depth_summary(reports)}_")
        return lines

    @staticmethod
    def _nationality_review_line(config: Any) -> str:
        """The nationality switch's line as both reviews state it, from the stored *config*
        (None where the league holds none): on where no configuration is held, the switch's
        default (`nationality_accepted`)."""
        icon, state = ("✅", "on") if nationality_accepted(config) else ("❌", "off")
        return f"  {icon} Nationality switch: {state}"

    async def nationality_review_lines(self) -> list[str]:
        """The nationality switch's line, for both season reviews while the image module is off
        (core/services/modules/image_drawing.py): beneath core's `"**Image output**"` heading, the
        one line `review_section` words for it, whatever the module's own switch says, since the
        switch governs a league whose module is off.

        Lets a fault reading the configuration out, for the caller to state the section as
        unreadable in its own words, as `review_section` does.
        """
        return [self._nationality_review_line(await self._config.get_config())]

    async def _portrait_review_lines(self, config: Any) -> list[str]:
        """How driver portraits are being obtained, for `review_section`.

        Always stated, including when the feature is off: a manager reading the review is
        deciding whether the season is configured, and "the bot is not obtaining portraits"
        is an answer to that rather than an absence of one.
        """
        from leaguebot.image.services.config.image_config_service import portrait_configuration_fault

        if config is None or not getattr(config, "use_pfp", False):
            return ["  ❌ Driver portraits from Discord: disabled"]

        triggers = []
        if getattr(config, "pfp_prerender", False):
            triggers.append("before each render")
        if getattr(config, "pfp_daily", False):
            triggers.append(f"daily at {getattr(config, 'pfp_daily_time', '?')} UTC")

        lines = [
            "  ✅ Driver portraits from Discord: enabled"
            + (f" — updated {', and '.join(triggers)}" if triggers else "")
        ]
        fault = portrait_configuration_fault(config)
        if fault is not None:
            lines.append(f"      ⛔ {fault}")
        return lines

    async def template_faults(self) -> list[str]:
        """Every broken template a switched-on output draws (core/services/modules/image_drawing.py).

        Lets a fault reading the templates out, for the caller to refuse on: a check that
        never ran is not a pass.
        """
        reports = await self._validity.template_reports()
        drawn = templates_of_enabled_aspects(await self._config.get_toggles())

        faults: list[str] = []
        for key in sorted(reports):
            report = reports[key]
            if not report.valid and key in drawn:
                label = TEMPLATE_LABELS.get(key, key)
                faults.append(f"Template **{label}**: {plain_reason(report)}.")
        return faults

    async def colour_shortfall_problems(self) -> list[str]:
        """Every per-tier colour a template wants and no tier has set
        (core/services/modules/image_drawing.py), flattened from the same map `/images config view`
        renders, so all three surfaces name the same shortfall in the same words. One answer
        because two surfaces ask it: the review reports what would block an approval and the
        approval refuses on it, so a review that did not look for a missing colour would send a
        manager to an approval that then refused for a fault the review never named.

        Lets a fault reading the shortfall out, for the caller to stand aside on.
        """
        shortfall = await self._validity.colour_shortfall()
        return [
            f"`{template_key}` — {line}"
            for template_key in sorted(shortfall)
            for line in shortfall[template_key]
        ]

    async def portrait_fault(self) -> str | None:
        """The driver-portrait settings fault that would withhold approval, or None
        (core/services/modules/image_drawing.py).

        Lets a fault reading the configuration out, for the caller to stand aside on.
        """
        from leaguebot.image.services.config.image_config_service import portrait_configuration_fault

        if not await self._modules.is_enabled(SWITCH_KEY):
            return None
        config = await self._config.get_config()
        return portrait_configuration_fault(config)


def as_image_drawing(handed: CoreImageDrawing) -> ImageDrawing:
    """The image module's drawing, as image's own class, which the modules that ask image to draw
    are handed: the jobs that post a picture and the checks that a channel can take one.

    `LeagueBot` declares `image_drawing` as core's protocol, which holds only what core asks of
    it; the entry point attaches image's `ImageDrawing`, which answers what the other modules ask
    besides. A cast, true by construction, made here once so that no caller repeats it.
    """
    return cast("ImageDrawing", handed)
