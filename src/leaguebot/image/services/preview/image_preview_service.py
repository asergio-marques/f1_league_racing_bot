"""Resolution shared by every `/images test` preview (045).

The withdrawn `/images test <kind>` drew a fabricated "Test Division" and the packaged
artwork, which answered "does this template render at all" rather than the question a
league manager is actually asking — whether *their* template, filled with *their* data,
produces a picture they are happy to post.

Every preview therefore resolves the league's own division and, where the kind pertains to
one, its own round; draws its own teams and seated drivers; and resolves its assets in the
directories the league configured, exactly as the posting path does. Only the outcome data
a league cannot configure in advance is fabricated, and that lives in
:mod:`leaguebot.image.services.preview.image_preview_data`.

Nothing here writes. A preview leaves the league's records exactly as it found them.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

from leaguebot.image.models.image_constants import ASSET_CLASS_TO_COLUMN, PREVIEW_KINDS
from leaguebot.core.models.round import Round, RoundStatus
from leaguebot.core.services.drivers.team_role_service import TeamRoleService
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.image.services.preview.preview_sources import PreviewSources

if TYPE_CHECKING:
    from leaguebot.core.services.seasons.season_service import SeasonService
    from leaguebot.image.services.config.image_config_service import ImageConfigService
    from leaguebot.core.services.modules.image_drawing import ImageDrawing

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class PreviewServices:
    """The services the previews draw through, handed in by the command that asks for one.

    The previews are services and look nothing up on the bot (architecture.md, "How modules
    and core fit together"), so the cog that asks for a preview names what it needs here, once,
    and hands the builders this rather than the bot.
    """

    db_path: str
    season_service: SeasonService
    image_config_service: ImageConfigService
    preview_sources: PreviewSources
    #: The image module's own drawing, asked whether a nationality is accepted.
    drawing: ImageDrawing


# ── Refusal ───────────────────────────────────────────────────────────────

#: The reasons a preview refuses, in the order they are evaluated. A caller reads the
#: reason; a league manager reads the message. Both come from one raise, so the two cannot
#: drift apart across twelve commands.

#: Withdrawn at 046 as a *refusal*. A server holding no season now draws a fabricated
#: league instead, so nothing raises this any more; the name survives only because callers
#: and tests still refer to it.
REASON_NO_SEASON = "no_season"
REASON_NO_DIVISION = "no_division"
REASON_NO_ROUNDS = "no_rounds"
REASON_NO_ROUND = "no_round"
REASON_NO_TEAMS = "no_teams"
REASON_MYSTERY_ROUND = "mystery_round"
REASON_NOT_MYSTERY_ROUND = "not_mystery_round"

#: A season exists, so it must be resolved against, and a required parameter was omitted.
REASON_MISSING_INPUT = "missing_input"

#: No season *and* no configured team, for a kind that draws a roster. Deliberately
#: distinct from REASON_NO_TEAMS: that one says a division holds no team, this one that the
#: server has configured none at all, and a manager must be able to tell them apart.
#:
#: These kinds draw a team or a driver and no seat exists to fabricate a driver into, which
#: is the whole of the reason. It is **not** that a lineup template names its fields after
#: real teams: that was true until v6.0.0 and is not why the refusal stands.
REASON_NO_SERVER_TEAMS = "no_server_teams"


class PreviewRefused(Exception):
    """A preview cannot be drawn, and the configuration is why.

    Raised before any render is attempted, so that a fault of configuration is never
    reported to a manager as a failure to render (FR-015).
    """

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message


# ── Shapes ────────────────────────────────────────────────────────────────


@dataclass
class PreviewDriver:
    """One driver as a preview will draw them.

    ``fabricated`` exists so the reply can say the picture is not showing a real roster.
    A manager who has not yet seated anyone should never mistake invented names for their
    own league's.
    """

    key: int
    display_name: str
    #: The team's full name, which is what a graphic draws (#381).
    team_name: str
    seat_number: int
    #: The team's shorthand, which its artwork is found by, and the key its team is held under.
    team_key: str = ""
    nationality: str | None = None
    fabricated: bool = False


@dataclass
class DirectoryFault:
    """A configured asset directory that could not be resolved.

    The posting path discards this — it resolves each directory inside a bare ``except``
    and simply omits the class — after which the renderer reports the class as *not
    configured*, which is not what happened and gives a manager nothing to act on. A
    preview exists to be acted on, so it keeps the reason (FR-038).
    """

    asset_class: str
    configured_value: str
    reason: str


@dataclass
class PreviewContext:
    """Everything the twelve previews resolve in common.

    The context is deliberately **self-sufficient**: every datum a builder draws is on it,
    and no builder reaches back to the database for something the context could carry.
    That is what lets one context invented wholesale — a league with no row behind it at
    all — flow through all twelve builders unchanged (046).
    """

    season_number: int
    division_id: int
    division_name: str
    division_tier: int
    round: Round | None = None
    #: The division's whole calendar, resolved once. Three builders used to re-query this
    #: by ``division_id``; a fabricated league has no such row, and re-querying would have
    #: drawn it an empty calendar rather than the one it invented.
    rounds: list = field(default_factory=list)
    teams: list = field(default_factory=list)
    drivers: list[PreviewDriver] = field(default_factory=list)
    display_names: dict[str, str] = field(default_factory=dict)
    nationality_collected: bool = True
    asset_directories: dict[str, Path] = field(default_factory=dict)
    directory_faults: list[DirectoryFault] = field(default_factory=list)
    #: Drivers invented into the empty seats of a **real** division (045). The only thing
    #: a preview still invents: a ``fabricated_league`` flag stood beside this until
    #: 2026-09-06, when drawing a whole imaginary league for a season-less server was
    #: withdrawn along with the optional ``division`` and ``round`` parameters that made
    #: it reachable.
    fabricated_drivers: bool = False
    #: The season drawn is still awaiting the confirmation of placements.
    season_pending_approval: bool = False
    #: Seated drivers drawn with no flag where the league collects nationality. A test-mode
    #: mock driver records none, and a manager reading the reply should be told why the
    #: flags are absent rather than left to guess.
    drivers_without_nationality: int = 0

    def required_round(self) -> Round:
        """The round, for a preview drawn for one — every kind marked ``needs_round``.

        `resolve_context` refuses such a preview without a round, and refuses one naming a
        round the division does not hold, so a builder for it always has one. Its absence
        here would be a builder reached around that refusal, and is raised by name (#228).
        """
        if self.round is None:
            raise RuntimeError("a preview drawn for one round was resolved without it")
        return self.round


# ── Fabricated drivers ────────────────────────────────────────────────────

#: Synthetic keys for fabricated drivers, well clear of any real profile id.
_FABRICATED_KEY_BASE = 8_000_000_000_000_000_000

#: Surnames for fabricated drivers. Ordinary lengths, so that the picture a manager judges
#: is the one their own roster would produce.
_FABRICATED_NAMES = (
    "Alvarez", "Bergström", "Castellano", "Dubois", "Eriksson",
    "Fontaine", "Gallagher", "Hoffmann", "Ivanov", "Jankowski",
    "Kowalski", "Lindqvist", "Moretti", "Nakamura", "O'Sullivan",
    "Petrov", "Quintana", "Rasmussen", "Silva", "Tanaka",
    "Ueda", "Vasquez", "Whitfield", "Ximenes", "Yamamoto", "Zieliński",
)

#: Nationalities for fabricated drivers, among those the signup wizard accepts. "Other" is
#: included deliberately: it is what a driver who stated none records, and it resolves an
#: asset like any other, so a preview that never drew it would leave that case unjudged.
_FABRICATED_NATIONALITIES = (
    "British", "Dutch", "French", "Italian", "German",
    "Spanish", "Brazilian", "Japanese", "Other",
)


def _fabricated_driver(
    index: int, team_name: str, seat_number: int, *, collected: bool, team_key: str = ""
):
    """One invented driver. Deterministic in *index*, so a picture is reproducible."""
    from leaguebot.image.services.preview.image_preview_data import LONG_DRIVER_NAME

    # The third fabricated driver carries a name no league controls the length of, so that
    # a template field's bound is exercised without waiting for an unlucky signup.
    if index == 2:
        name = LONG_DRIVER_NAME
    else:
        name = _FABRICATED_NAMES[index % len(_FABRICATED_NAMES)]

    return PreviewDriver(
        key=_FABRICATED_KEY_BASE + index,
        display_name=name,
        team_name=team_name,
        team_key=team_key or team_name,
        seat_number=seat_number,
        nationality=(
            _FABRICATED_NATIONALITIES[index % len(_FABRICATED_NATIONALITIES)]
            if collected
            else None
        ),
        fabricated=True,
    )


# ── Resolution ────────────────────────────────────────────────────────────


async def resolve_context(
    services: PreviewServices,
    division_name: str | None = None,
    *,
    guild=None,
    round_number: int | None = None,
    kind: str | None = None,
    require_rounds: bool = False,
    require_teams: bool = False,
    require_mystery: bool | None = None,
    rng=None,
    now=None,
    driver_names_read: AwaitedHook | None = None,
) -> PreviewContext:
    """Resolve a league's own data for one preview, or refuse and say why.

    *driver_names_read* is the hook signup answers how each driver is named (core's
    `driver_names_read`), handed by the command; none draws every driver by their account alone.
    Whether a nationality is accepted, and so whether a flag is drawn, is asked of
    `services.drawing`.

    The refusals are evaluated in the order the command contract fixes, so that a mistyped
    division is never reported as a missing round and a wrong round number is never
    reported as a missing team list.

    Where the server holds **no season at all**, there is nothing to resolve against and a
    fabricated league is drawn instead (FR-009). The division name and round number are
    disregarded there, and *kind* decides what the fabricated league must satisfy.

    *kind* names the preview, and where it is given the three ``require_*`` flags are read
    from ``PREVIEW_KINDS`` rather than passed. They remain for callers that predate it.

    *require_mystery* is ``None`` where the kind places no constraint on the round's
    format, ``False`` where a mystery round must be refused, and ``True`` where anything
    but a mystery round must be.
    """
    if kind is not None:
        spec = PREVIEW_KINDS[kind]
        require_rounds = kind == "calendar"
        require_teams = bool(spec["draws_roster"])
        require_mystery = spec["format_demanded"]

    # The approved season where there is one, the season pending approval otherwise
    # (FR-001). A season pending approval holds its divisions, rounds, teams, seats and
    # driver assignments in the same tables and the same shape as an approved one, so
    # widening the lookup is the whole of what drawing it takes.
    season = await services.season_service.get_previewable_season()

    if season is None:
        # Refused rather than invented (decided 2026-09-06). A preview used to fabricate a
        # whole league here — divisions, a calendar, teams and drivers — so that a manager
        # with no season could still judge a template. That is withdrawn: `division` and
        # `round` are now required parameters, so Discord refuses the command before the
        # bot is reached, and a preview always draws the league's own data.
        raise PreviewRefused(
            REASON_MISSING_INPUT,
            "⛔ This server holds no season to draw. Set one up with `/season setup` "
            "first — a preview draws your own divisions and rounds.",
        )

    pending_approval = str(getattr(season.status, "value", season.status)) == "SETUP"

    # A season exists, so it must be resolved against and nothing is fabricated to stand in
    # for configuration that is absent (FR-007, FR-008).
    if not (division_name or "").strip():
        raise PreviewRefused(
            REASON_MISSING_INPUT,
            "⛔ This server has a season, so a preview must name which division to "
            "draw. Supply the `division` option.",
        )
    if round_number is None and (
        kind is not None and PREVIEW_KINDS[kind]["needs_round"]
    ):
        raise PreviewRefused(
            REASON_MISSING_INPUT,
            "⛔ This preview is drawn for one round, and this server has a season to "
            "draw it from. Supply the `round` option.",
        )

    divisions = await services.season_service.get_divisions(season.id)
    wanted = (division_name or "").strip().casefold()
    division = next(
        (d for d in divisions if d.name.strip().casefold() == wanted), None
    )
    if division is None:
        known = ", ".join(f"`{d.name}`" for d in divisions) or "none"
        raise PreviewRefused(
            REASON_NO_DIVISION,
            f"⛔ No division named `{division_name}` in the active season. "
            f"This season holds: {known}.",
        )

    context = PreviewContext(
        season_number=season.season_number,
        division_id=division.id,
        division_name=division.name,
        division_tier=division.tier,
        season_pending_approval=pending_approval,
    )

    rounds = await services.season_service.get_division_rounds(division.id)
    context.rounds = rounds

    if require_rounds and not rounds:
        raise PreviewRefused(
            REASON_NO_ROUNDS,
            f"⛔ `{division.name}` holds no configured round, so there is no calendar "
            f"to draw. Add rounds with `/round add` first.",
        )

    if round_number is not None:
        match = next((r for r in rounds if r.round_number == round_number), None)
        if match is None:
            held = (
                ", ".join(str(r.round_number) for r in rounds) if rounds else "none"
            )
            raise PreviewRefused(
                REASON_NO_ROUND,
                f"⛔ `{division.name}` has no round {round_number}. "
                f"It holds rounds: {held}.",
            )
        context.round = match

    # The team read serves the drivers of every kind that draws them, and is two small
    # queries, so it is not worth conditioning on the kind.
    await _load_teams_and_drivers(
        services, context, driver_names_read if driver_names_read is not None else AwaitedHook(), guild=guild
    )

    if require_teams and not [
        t for t in context.teams if not getattr(t, "is_reserve", False)
    ]:
        raise PreviewRefused(
            REASON_NO_TEAMS,
            f"⛔ `{division.name}` holds no team beyond the Reserve team, so there is "
            f"nothing to draw. Add one with `/team add` first.",
        )

    if require_mystery is not None and context.round is not None:
        is_mystery = _format_of(context.round) == "MYSTERY"
        if require_mystery and not is_mystery:
            raise PreviewRefused(
                REASON_NOT_MYSTERY_ROUND,
                f"⛔ Round {round_number} of `{division.name}` is not a mystery round, "
                f"so there is no mystery notice to draw.",
            )
        if not require_mystery and is_mystery:
            raise PreviewRefused(
                REASON_MYSTERY_ROUND,
                f"⛔ Round {round_number} of `{division.name}` is a mystery round, which "
                f"carries no forecast. Use `/images test weather-mystery` for its notice.",
            )

    context.asset_directories, context.directory_faults = await resolve_asset_directories(
        services
    )
    return context


def _is_cancelled(round_obj) -> bool:
    """Whether the round is recorded as cancelled, whatever shape the record carries it in.

    A grid preview draws such a round as the postings do: headed, marked cancelled and with
    nothing fabricated under it, since a cancelled round counted nothing against anybody.
    """
    raw = getattr(round_obj, "status", None)
    return str(getattr(raw, "value", raw)) == RoundStatus.CANCELLED.value


def _format_of(round_obj) -> str:
    """The round's format as a bare string, whatever shape the record carries it in."""
    raw = getattr(round_obj, "format", None)
    return str(getattr(raw, "value", raw) or "NORMAL").upper()


async def _load_teams_and_drivers(
    services: PreviewServices, context: PreviewContext, driver_names_read: AwaitedHook, *, guild=None
) -> None:
    """Read the division's teams and seats, and fill the drivers the preview will draw.

    The team shape mirrors what ``image_lineup_post.build_drawing`` passes to the lineup's
    ``resolve_drawing``, so the preview and the posting path hand the same thing to the
    same function. A league that runs without reserves (core's
    `TeamRoleService.runs_reserves_on`) is given no Reserve team, so none is drawn and no
    reserve is invented for it.
    """
    from leaguebot.core.services.drivers.driver_names import (
        read_nationality_collected,
        season_of_division,
    )

    season_id = await season_of_division(services.db_path, context.division_id)
    from leaguebot.image.services.aspects.image_lineup_post import seated_teams

    teams = await seated_teams(services.db_path, driver_names_read, context.division_id, season_id)
    async with get_connection(services.db_path) as db:
        if not await TeamRoleService.runs_reserves_on(db):
            teams = [team for team in teams if not team.is_reserve]

    context.teams = teams
    context.nationality_collected = await read_nationality_collected(
        services.db_path, services.drawing
    )

    # The first link of the name chain is the account's display name on the server at the
    # moment of generation, which only the guild can answer. Read through the same helper the
    # posting path uses, this loop having been a verbatim copy of that one.
    from leaguebot.image.services.aspects.image_lineup_post import seated_members

    members = seated_members(guild, teams)
    for user_id, member in members.items():
        context.display_names[user_id] = member.display_name

    # A preview draws the portraits a posting would, so it obtains them on the same terms.
    # `context.asset_directories` was resolved by `resolve_context` before this ran.
    from leaguebot.image.services.portraits.driver_portrait_service import refresh_before_render

    await refresh_before_render(
        services.db_path,
        list(members.values()),
        directory=context.asset_directories.get("driver"),
    )

    context.drivers, context.fabricated_drivers = _drivers_from_teams(
        teams, context.display_names, collected=context.nationality_collected
    )

    # A seated driver with no nationality of their own is drawn without a flag, as a
    # posting would draw them (FR-028). Counting them lets the reply say why the flags are
    # missing — a mock driver records one only where `/test-mode roster add` was given one,
    # and a maintainer would otherwise read the blank flags as a broken asset directory.
    if context.nationality_collected:
        context.drivers_without_nationality = sum(
            1
            for driver in context.drivers
            if not driver.fabricated and not driver.nationality
        )


def _drivers_from_teams(
    teams, display_names: dict[str, str], *, collected: bool
) -> tuple[list[PreviewDriver], bool]:
    """The flat driver list, fabricating only where the division has seated nobody.

    The rule is per **division**, not per seat (FR-018, FR-020). A league that has seated
    some of its drivers is drawn as it stands, unoccupied seats included, because that is
    what its posting would look like. A league that has seated none would otherwise draw an
    empty grid that tells it nothing, so every seat is filled with an invented driver.
    """
    from leaguebot.image.services.aspects.image_lineup_service import resolve_driver_name

    seated: list[PreviewDriver] = []
    for team in teams:
        for seat in team.seats:
            if seat.discord_user_id is None and seat.profile_id is None:
                continue
            key = seat.profile_id if seat.profile_id is not None else seat.discord_user_id
            name = resolve_driver_name(
                discord_user_id=seat.discord_user_id,
                display_name=display_names.get(str(seat.discord_user_id)),
                signup_display_name=seat.server_display_name,
                signup_username=seat.discord_username,
                test_display_name=seat.test_display_name,
            )
            seated.append(
                PreviewDriver(
                    key=int(key),
                    display_name=name,
                    team_name=getattr(team, "full_name", "") or team.name,
                    team_key=team.name,
                    seat_number=int(seat.seat_number),
                    nationality=seat.nationality if collected else None,
                    fabricated=False,
                )
            )

    if seated:
        return seated, False

    fabricated: list[PreviewDriver] = []
    index = 0
    for team in teams:
        for seat in team.seats:
            driver = _fabricated_driver(
                index,
                getattr(team, "full_name", "") or team.name,
                int(seat.seat_number),
                collected=collected,
                team_key=team.name,
            )
            fabricated.append(driver)

            # Write the invented driver onto the seat as well. Every type but the lineup
            # draws from the flat list, but the lineup draws the seats themselves, and a
            # seat left unoccupied would render an empty grid — the very thing fabricating
            # a driver exists to avoid.
            seat.discord_user_id = driver.key
            seat.server_display_name = driver.display_name
            seat.discord_username = driver.display_name
            seat.nationality = driver.nationality
            index += 1
    return fabricated, bool(fabricated)


# ── Asset directories ─────────────────────────────────────────────────────

#: Asset class -> the configuration column naming its directory. The same pairing every
#: posting path makes, gathered here once so a preview cannot resolve a different set.
#:
#: **Every** class, derived from the one table that defines them rather than listed
#: (2026-09-02). A preview is a diagnostic: a class missing from here would resolve to nothing
#: and be reported as unconfigured, which is a lie a manager would then act on. Listing them
#: is also what would have to be remembered for a ninth class, and this file is not where
#: anyone would think to look. Sorted for a deterministic order rather than taking the dict's.
ASSET_CLASS_COLUMNS: tuple[tuple[str, str], ...] = tuple(
    sorted(ASSET_CLASS_TO_COLUMN.items())
)


async def resolve_asset_directories(
    services: PreviewServices
) -> tuple[dict[str, Path], list[DirectoryFault]]:
    """The league's own asset directories, and the ones that would not resolve.

    This is the whole of FR-035: a preview resolves what the league configured, never the
    packaged directories the withdrawn command hardcoded. Where a configured path is
    rejected, the reason is kept rather than discarded, so the reply can say which value
    was refused and why instead of calling the class unconfigured (FR-038).
    """
    from leaguebot.image.services.render.image_render_service import resolve_configured_directories

    faults: list[DirectoryFault] = []

    config = await services.image_config_service.get_config()
    if config is None:
        return {}, faults

    # The same resolution the posting paths perform, so a preview cannot resolve a
    # different set of directories from the post it is previewing.
    directories, rejected = resolve_configured_directories(
        config, ASSET_CLASS_COLUMNS, image_type="preview"
    )
    column_of = dict(ASSET_CLASS_COLUMNS)

    def _configured(asset_class: str) -> str:
        return str(getattr(config, column_of[asset_class], "") or "")

    for asset_class, reason in rejected.items():
        faults.append(
            DirectoryFault(
                asset_class=asset_class,
                configured_value=_configured(asset_class),
                reason=reason,
            )
        )

    # A path that resolves but names nothing on disk is reported and still passed on.
    # Containment is all the resolver judges, so this case reaches the renderer as an
    # ordinary directory holding no file, and every asset of the class falls back.
    # Reporting it is the difference between a manager seeing "every flag fell back"
    # and seeing "your flag directory does not exist".
    for asset_class, resolved in directories.items():
        if not resolved.is_dir():
            faults.append(
                DirectoryFault(
                    asset_class=asset_class,
                    configured_value=_configured(asset_class),
                    reason="the configured directory does not exist",
                )
            )

    return directories, faults


# ── The previews ──────────────────────────────────────────────────────────
#
# Each returns ``[(label, template_key, spec_builder), …]`` — one entry per picture the
# kind draws. The builder is handed to the render service, which owns the pipeline.
#
# Every one of them calls the same ``resolve_drawing`` the posting path calls, with the
# league's own values, and hands the league's own directories to ``build_fill_spec``. That
# is the whole of the feature: the preview differs from the post in where the outcome data
# came from, and in nothing else.


async def build_calendar_preview(services: PreviewServices, context: PreviewContext):
    """The calendar of the named division, exactly as configured (FR-016).

    Fabricates nothing: the rounds, their tracks, their formats and their dates are the
    league's own, and the crop falls where its own round count puts it.
    """
    from leaguebot.core.services.rounds.calendar_post_service import tracks_by_name
    from leaguebot.image.services.aspects.image_calendar_service import build_fill_spec, resolve_drawing

    config = await services.image_config_service.get_config()
    rounds = context.rounds
    tracks = await tracks_by_name(services.db_path)

    drawing = resolve_drawing(
        division_name=context.division_name,
        division_tier=context.division_tier,
        season_number=context.season_number,
        rounds=rounds,
        tracks=tracks,
        date_format=getattr(config, "date_format", None),
        time_format=getattr(config, "time_format", None),
        time_zone=getattr(config, "time_zone", None),
    )

    def _spec(root):
        return build_fill_spec(
            drawing, root, asset_directories=context.asset_directories
        )

    return [("Calendar", "calendar_template", _spec)]


async def build_lineup_preview(services: PreviewServices, context: PreviewContext):
    """The lineup of the named division: its own teams, and its own seated drivers.

    Where the division has seated nobody, every seat carries an invented driver — written
    onto the seats during resolution, so the lineup draws them as it draws any other.
    """
    from leaguebot.image.services.aspects.image_lineup_service import build_fill_spec, resolve_drawing

    drawing = resolve_drawing(
        division_name=context.division_name,
        division_tier=context.division_tier,
        season_number=context.season_number,
        teams=context.teams,
        display_names=context.display_names,
        nationality_collected=context.nationality_collected,
    )

    def _spec(root):
        spec = build_fill_spec(
            drawing, root, asset_directories=context.asset_directories
        )
        spec.asset_directory_faults = {
            fault.asset_class: fault.reason for fault in context.directory_faults
        }
        return spec

    return [("Lineup", "lineup_template", _spec)]


# ── Shared by the kinds that fabricate an outcome ─────────────────────────


def _spec_with_faults(build_fill_spec, drawing, context: PreviewContext):
    """A spec builder handing the league's directories, and its rejections, to the filler."""

    def _build(root):
        spec = build_fill_spec(
            drawing, root, asset_directories=context.asset_directories
        )
        spec.asset_directory_faults = {
            fault.asset_class: fault.reason for fault in context.directory_faults
        }
        return spec

    return _build


def _team_keys(context: PreviewContext) -> dict[str, int]:
    """A stable id per team name.

    The results and standings drawings key a team by its id in the division (#375). A
    preview's teams are the division's own or fabricated ones, so their position in the
    division's team list stands in — the identity only has to be consistent between the rows
    and the name map.
    """
    return {team.name: index + 1 for index, team in enumerate(context.teams)}


def _racing_drivers(context: PreviewContext) -> list[PreviewDriver]:
    """The drivers a classification is drawn over: the division's fielded cars.

    A reserve stands in for an absent regular; they do not add a car to the grid. Drawing
    them alongside would give a division of eleven teams twenty-four entries, which is not
    a classification any league would see — and would overflow a template sized for the
    field. The lineup draws them, because a lineup is a roster and not a classification.

    The standings preview needs one back regardless, to draw the reserve row the season's
    own classification can carry: see :func:`_standings_reserve_driver`.
    """
    reserve_teams = {
        team.name for team in context.teams if getattr(team, "is_reserve", False)
    }
    racing = [d for d in context.drivers if (d.team_key or d.team_name) not in reserve_teams]
    return racing or list(context.drivers)


def _standings_reserve_driver(context: PreviewContext) -> PreviewDriver | None:
    """The first seated reserve driver, or None where the division seats no reserve.

    ``_racing_drivers`` excludes the reserve team wholesale, which is right for a single
    round's classification — a reserve did not drive it unless standing in (see
    ``fabricate_standings_round_results``). The season-long standings are a different
    question: ``results_formatter.driver_is_drawn`` already draws a reserve who holds
    points or has taken part, and a preview that never puts one before it never exercises
    that branch at all (#144). The first seated reserve driver is kept back for exactly
    this; the rest of the reserve team is still not a classification entry, for the reason
    ``_racing_drivers`` already gives.

    ``build_standings_preview`` draws them only where they can stand in for a driver in a
    round run (``choose_stand_in``), so that they are never drawn with results no team holds.
    Where reserves alone are seated, ``_racing_drivers`` has already listed every one of them,
    and none is kept back (#911).
    """
    reserve_teams = {
        team.name for team in context.teams if getattr(team, "is_reserve", False)
    }
    if not reserve_teams:
        return None
    return next(
        (d for d in context.drivers if (d.team_key or d.team_name) in reserve_teams), None
    )


def _racing_teams(context: PreviewContext) -> list:
    """The teams a constructor classification is drawn over — every team but the reserve.

    Mirrors :func:`_racing_drivers`: the reserve team stands in for an absent regular and is
    not itself a constructor, so drawing it as one would overflow a template sized for the
    division's real teams.
    """
    return [team for team in context.teams if not getattr(team, "is_reserve", False)]


def _driver_maps(context: PreviewContext, drivers=None):
    """Names, teams and nationalities keyed as the drawings expect them."""
    drivers = list(context.drivers if drivers is None else drivers)
    team_key_of = _team_keys(context)
    names = {d.key: d.display_name for d in drivers}
    teams = {
        team_key_of[d.team_key or d.team_name]: d.team_name
        for d in drivers
        if (d.team_key or d.team_name) in team_key_of
    }
    flags = {d.key: d.nationality for d in drivers}
    return names, teams, flags, team_key_of


async def _race_name(services: PreviewServices, context: PreviewContext) -> str:
    """The grand prix the round is, as the results and standings pictures name it.

    Read from the **track registry** — ``tracks.gp_name`` — and never from the round, which
    records the circuit and not the event run on it, by core's rule for it
    (``track_service.grand_prix_named``): a track the registry does not hold falls back to the
    circuit name rather than to nothing, as ``race_name`` is mandatory on the check-in call and
    a preview is not the place to empty it. The registry is read through the calendar's reader,
    as the rest of the preview reads it.
    """
    from leaguebot.core.services.rounds.calendar_post_service import tracks_by_name
    from leaguebot.core.services.rounds.track_service import grand_prix_named
    from leaguebot.image.models.image_constants import MYSTERY_GRAND_PRIX

    round_obj = context.round
    if round_obj is None:
        return ""
    if _format_of(round_obj) == "MYSTERY":
        return MYSTERY_GRAND_PRIX

    track_name = getattr(round_obj, "track_name", None)
    tracks = await tracks_by_name(services.db_path)
    record = tracks.get(track_name) if track_name else None
    return grand_prix_named(getattr(record, "gp_name", None), track_name)


# ── Check-in call ─────────────────────────────────────────────────────────


async def build_rsvp_preview(services: PreviewServices, context: PreviewContext):
    """The check-in call for the named round. Fabricates nothing.

    The round's own format decides its session list, its own schedule the times, and the
    deadline is the one attendance works out from the league's stored check-in configuration
    (`services.preview_sources`), the module's default where none is stored.
    """
    from leaguebot.image.services.aspects.image_rsvp_service import build_fill_spec, resolve_drawing

    config = await services.image_config_service.get_config()
    round_obj = context.required_round()
    is_mystery = _format_of(round_obj) == "MYSTERY"

    scheduled_at = round_obj.scheduled_at
    drawing = resolve_drawing(
        division_name=context.division_name,
        round_number=round_obj.round_number,
        round_format=_format_of(round_obj),
        scheduled_at=scheduled_at,
        deadline_at=await services.preview_sources.check_in_deadline(scheduled_at),
        track_name=None if is_mystery else getattr(round_obj, "track_name", None),
        race_name=await _race_name(services, context),
        country_name=await _country_of(services, round_obj),
        is_mystery=is_mystery,
        division_tier=context.division_tier,
        season_number=context.season_number,
        date_format=getattr(config, "date_format", None),
        time_format=getattr(config, "time_format", None),
        time_zone=getattr(config, "time_zone", None),
    )

    return [
        ("Check-in call", "rsvp_template", _spec_with_faults(build_fill_spec, drawing, context))
    ]


async def _country_of(services: PreviewServices, round_obj) -> str | None:
    """The country the round is run in — the datum its flag resolves by."""
    if round_obj is None or _format_of(round_obj) == "MYSTERY":
        return None
    from leaguebot.core.services.rounds.calendar_post_service import tracks_by_name

    tracks = await tracks_by_name(services.db_path)
    record = tracks.get(getattr(round_obj, "track_name", None))
    return getattr(record, "country", None) if record else None


# ── Session results ───────────────────────────────────────────────────────


async def build_results_preview(
    services: PreviewServices, context: PreviewContext
):
    """One picture per session the named round is run over (FR-023).

    The drivers are the division's own; the classification over them is fabricated, because
    a round not yet run has none. The sessions and the rows come from the results module,
    through the services' preview sources.
    """
    sources = services.preview_sources
    from leaguebot.image.services.preview.image_preview_data import (
        fabricate_qualifying_rows,
        fabricate_race_rows,
    )
    from leaguebot.image.services.aspects.image_results_service import build_fill_spec

    config = await services.image_config_service.get_config()
    drivers = _racing_drivers(context)
    names, teams, flags, team_key_of = _driver_maps(context, drivers)
    round_obj = context.required_round()

    # The results module works in its own session vocabulary — Sprint/Feature Qualifying
    # and Race — which is not the schedule's (Short/Long/Full). The module says which sessions
    # a round runs *for results*, and it is asked rather than restated. The weather previews
    # take the schedule's vocabulary instead, because that is the one their slot ceilings are
    # keyed by.
    sessions = sources.sample_sessions(_format_of(round_obj))

    requests = []
    for session in sessions:
        is_qualifying = session.is_qualifying
        # A points map by finishing position, generous enough that a mid-field entry still
        # scores and the "conferred no points" case is still reachable at the tail.
        points_map = (
            {1: 3, 2: 2, 3: 1}
            if is_qualifying
            else {n: max(0, 26 - 2 * (n - 1)) for n in range(1, 14)}
        )
        rows = (
            fabricate_qualifying_rows(drivers, team_key_of, points_map, sources=sources)
            if is_qualifying
            else fabricate_race_rows(drivers, team_key_of, points_map, sources=sources)
        )

        drawing = sources.results_drawing(
            session=session,
            is_sprint=_format_of(round_obj) == "SPRINT",
            result_status="FINAL",
            division_name=context.division_name,
            round_number=round_obj.round_number,
            race_name=await _race_name(services, context),
            driver_rows=rows,
            driver_names=names,
            team_names=teams,
            team_keys={
                team_key_of[d.team_key or d.team_name]: (d.team_key or d.team_name)
                for d in drivers
                if (d.team_key or d.team_name) in team_key_of
            },
            nationalities=flags,
            division_tier=context.division_tier,
            season_number=context.season_number,
            fastest_lap_colour=getattr(config, "fastest_lap_colour", None),
            nationality_collected=context.nationality_collected,
        )
        requests.append(
            (
                f"Results — {session.value.replace('_', ' ').title()}",
                drawing.template_key,
                _spec_with_faults(build_fill_spec, drawing, context),
            )
        )
    return requests


# ── Standings ─────────────────────────────────────────────────────────────


async def build_standings_preview(
    services: PreviewServices, context: PreviewContext
):
    """Both championships, as they would stand after the named round (FR-025, FR-026).

    The grid holds the division's own calendar, so its width is the width a league would
    actually see — the case a fabricated calendar could never put a template through.
    Session results for the rounds already run are fabricated over the division's own
    drivers, through the same builders the results preview calls.

    **The totals are placed, not just descended.** ``fabricate_standings_totals`` puts two
    entries level on points and one on none, rather than leaving a fixed ramp to reach
    either by accident of the field's size — which on a normal division it never did (#144).

    **The order is never invented.** It is ``standings_service.order_drivers`` and
    ``order_teams``, taken over those totals and the countback of the grid drawn — the rule a
    posting orders by. Placing the entries in list order instead drew the level pair the wrong
    way round whenever the grid gave the lower of them the better record.

    **The gap needs no reference round and the movement does — so a preview fabricates
    one.** A real reference round has no counterpart here, but the current round is already
    wholly invented, and a fabricated previous round is no different in kind
    (``fabricate_standings_previous_positions``). Passing no ``movements`` at all once
    seemed the honest reading of "no reference round exists", and passing no ``gaps``
    likewise once emptied that column on every row of both championships — both readings
    left a manager judging their template's ``PTS · GAP`` column, and the three movement
    markers, seeing less than a posting would ever show them.

    **One racing driver is drawn holding no seat** (#713), as the qualifying preview deals a row
    with no tyre: a posting draws "Unseated" beside the team folder's fallback badge for a driver
    with points and no seat, and a template judged without one would never show it.

    **The reserve is drawn only where they stand in for a driver** (#911), in the one round
    ``choose_stand_in`` names; where they can stand in for nobody they are left out. A division
    seating reserves alone has every one of them listed, with points and no result.
    """
    sources = services.preview_sources
    from leaguebot.image.services.preview.image_preview_data import (
        choose_stand_in,
        fabricate_standings_previous_positions,
        fabricate_standings_round_results,
        fabricate_standings_totals,
        fabricate_unseated_driver,
    )
    from leaguebot.image.services.aspects.image_standings_service import (
        CONSTRUCTORS_TEMPLATE_KEY,
        DRIVERS_TEMPLATE_KEY,
        RoundHeading,
        build_fill_spec,
    )

    round_obj = context.required_round()
    racing_teams = _racing_teams(context)

    tracks = await _tracks(services)

    headings = []
    round_formats: dict[int, str] = {}
    for ordinal, entry in enumerate(
        sorted(context.rounds, key=lambda r: r.round_number), start=1
    ):
        entry_format = _format_of(entry)
        mystery = entry_format == "MYSTERY"
        track_name = None if mystery else getattr(entry, "track_name", None)
        record = tracks.get(track_name) if track_name else None
        headings.append(
            RoundHeading(
                ordinal=ordinal,
                number=str(entry.round_number),
                track=track_name,
                country=getattr(record, "country", None) if record else None,
                mystery=mystery,
                cancelled=_is_cancelled(entry),
            )
        )
        round_formats[ordinal] = entry_format

    # Only the rounds up to and including the one named have been run, and a round really
    # cancelled has not been run at all: its cells are left empty under its overlay.
    run_ordinals = [
        heading.ordinal
        for heading in headings
        if int(heading.number) <= int(round_obj.round_number) and not heading.cancelled
    ]
    # One reserve driver is kept back so the preview exercises `driver_is_drawn`'s reserve
    # branch at all (#144) — `_racing_drivers` itself stays as the results preview needs it.
    drivers = _racing_drivers(context)
    reserve_driver = _standings_reserve_driver(context)
    fielded = drivers  # those with a car to race, whom the rounds are fabricated over
    if reserve_driver in drivers:
        # Reserves alone are seated, `_racing_drivers` falling back to them: each is listed
        # once, and none has a car to race.
        fielded, reserve_driver = [], None
    elif reserve_driver is not None:
        with_reserve = drivers + [reserve_driver]
        if choose_stand_in(run_ordinals, with_reserve, reserve_driver) is None:
            reserve_driver = None
        else:
            drivers = fielded = with_reserve
    names, teams, flags, team_key_of = _driver_maps(context, drivers)
    round_session_results = fabricate_standings_round_results(
        run_ordinals, round_formats, fielded, team_key_of, reserve_driver=reserve_driver,
        sources=sources,
    )

    # The totals are invented; the order is not. The results module orders them over the grid,
    # exactly as a posting orders what it draws, and works the gaps and movements out.
    racing_teams_with_keys = [team for team in racing_teams if team.name in team_key_of]
    driver_points = dict(
        zip(
            (d.key for d in drivers),
            fabricate_standings_totals(len(drivers), leader=120),
        )
    )
    team_points = dict(
        zip(
            (team_key_of[team.name] for team in racing_teams_with_keys),
            fabricate_standings_totals(len(racing_teams_with_keys), leader=200),
        )
    )
    # One racing driver is drawn holding no seat, as a posting draws a driver who has points and no
    # seat in the division (`fabricate_unseated_driver`); the reserve driver is never the one.
    unseated = fabricate_unseated_driver(
        {d.key: driver_points[d.key] for d in fielded if d is not reserve_driver}
    )
    # A preview stands against no real reference round, so a fabricated one stands in — no
    # different from the current round it already invents. See `fabricate_standings_previous_
    # positions`.
    drivers_drawing, constructors_drawing = sources.standings_drawings(
        drivers=drivers,
        racing_teams=racing_teams,
        reserve_team_names={
            team.name for team in context.teams if getattr(team, "is_reserve", False)
        },
        names=names,
        flags=flags,
        team_key_of=team_key_of,
        reserve_driver=reserve_driver,
        unseated=unseated,
        driver_points=driver_points,
        team_points=team_points,
        round_session_results=round_session_results,
        rounds=headings,
        previous_positions=fabricate_standings_previous_positions,
        shared=dict(
            division_name=context.division_name,
            round_number=round_obj.round_number,
            result_status="FINAL",
            division_tier=context.division_tier,
            season_number=context.season_number,
            race_name=await _race_name(services, context),
            nationality_collected=context.nationality_collected,
        ),
    )

    return [
        (
            "Standings — drivers",
            DRIVERS_TEMPLATE_KEY,
            _spec_with_faults(build_fill_spec, drivers_drawing, context),
        ),
        (
            "Standings — constructors",
            CONSTRUCTORS_TEMPLATE_KEY,
            _spec_with_faults(build_fill_spec, constructors_drawing, context),
        ),
    ]


# ── Attendance sheet ──────────────────────────────────────────────────────


async def build_attendance_preview(services: PreviewServices, context: PreviewContext):
    """The sheet as it would stand after the named round (FR-027, FR-028).

    The grid holds every round of the division's calendar; records are fabricated up to and
    including the named one, and for none after it, so the emptying of a round yet to be run
    can be judged beside those already finalised.

    **The cells are attendance's, the preview only chooses** (#840): the module hands the ways a
    driver's round can go with the points its rule gives each at the league's penalties
    (`attendance_cases`), the preview chooses one for each round of each driver, and the module
    scores the choices (`attendance_scored`), so every cell and total drawn is the module's own
    and none a number its penalties could not give. Among the choices are one round a pardon
    waived in full, drawn as an empty cell, and one reserve distributed into a seat for the
    latest round run, who holds no record before it; a reserve never distributed holds none at
    all and is not drawn, as a posted sheet does not draw one.

    **Whom the sheet marks Sacked is asked of attendance, never decided here** (#840): the
    preview fabricates the totals and hands them to the module's rule, which names each driver
    it would sanction and says whether the round sanctions anyone at all. A round named that is
    itself cancelled is judged at the latest round run, as the sheet a league really sees stands
    after it. Three cases follow:

    - mid-season, the driver standing on the limit is sacked;
    - at the division's last round with an earlier round run, nobody is newly sanctioned: the
      driver on the limit is seated with the mark of the limit reached, and a further driver,
      who reached it at the latest round run before, is still sacked and holds no record after
      that round;
    - at the last round with no earlier round run, nobody is sacked.

    **The driver marked Sacked is drawn holding no seat** (#713), as a posting draws one: a sacked
    driver holds none, and the preview deals that row as the qualifying preview deals a row with
    no tyre, so a template is judged beside "Unseated" and the team folder's fallback badge.
    """
    from leaguebot.image.services.aspects.image_attendance_service import (
        ATTENDANCE_TEMPLATE_KEY,
        DriverRecord,
        RoundHeading,
        build_fill_spec,
        resolve_drawing,
    )
    from leaguebot.image.services.preview.image_preview_data import (
        fabricate_attendance_cases,
    )

    names, _teams, flags, _team_key_of = _driver_maps(context)
    round_obj = context.required_round()
    rounds = context.rounds
    tracks = await _tracks(services)

    headings = []
    for ordinal, entry in enumerate(sorted(rounds, key=lambda r: r.round_number), start=1):
        mystery = _format_of(entry) == "MYSTERY"
        track_name = None if mystery else getattr(entry, "track_name", None)
        record = tracks.get(track_name) if track_name else None
        headings.append(
            RoundHeading(
                ordinal=ordinal,
                number=str(entry.round_number),
                track=track_name,
                country=getattr(record, "country", None) if record else None,
                mystery=mystery,
                cancelled=_is_cancelled(entry),
            )
        )

    # Only the rounds up to and including the one named have been run (FR-027), and a round
    # really cancelled has not: no record is fabricated under its overlay.
    run_ordinals = [
        heading.ordinal
        for heading in headings
        if int(heading.number) <= int(round_obj.round_number) and not heading.cancelled
    ]
    # The round the sheet stands after: the named one, or the latest round run where it is
    # cancelled. Attendance says whether that round sanctions anyone, never the preview.
    live = [int(heading.number) for heading in headings if not heading.cancelled]
    number_of = {heading.ordinal: int(heading.number) for heading in headings}
    judged_at = number_of[run_ordinals[-1]] if run_ordinals else int(round_obj.round_number)
    judged = services.preview_sources.attendance_sanctions_judged_at(judged_at, live)
    # Where nobody is sanctioned at the round, a sanction can only stand from the latest round
    # run before it, and the limit is seeded from the rounds before it so that a driver can have
    # reached it there.
    standing_through = run_ordinals[-2] if not judged and len(run_ordinals) > 1 else None
    reserve_teams = {
        team.name for team in context.teams if getattr(team, "is_reserve", False)
    }
    # The drivers on the limit are the last the rounds are chosen for, and the one sanctioned
    # is drawn holding no seat: so they are drivers of a named team where the division has them,
    # and the reserve team's row, the one a sheet marks by its team, is kept.
    named = [d for d in context.drivers if (d.team_key or d.team_name) not in reserve_teams]
    tail = named[-2:] if standing_through is not None else named[-1:]
    fielded = [d for d in context.drivers if all(d is not t for t in tail)] + tail
    reserve_keys = {
        d.key for d in context.drivers if (d.team_key or d.team_name) in reserve_teams
    }
    # The limit and the totals are chosen together, so that the sheet carries a driver on the
    # limit, two inside the near band and several clear of it however many rounds of the calendar
    # have been run; and attendance's rule scores what is chosen.
    cases = await services.preview_sources.attendance_cases()
    choices = fabricate_attendance_cases(
        fielded,
        run_ordinals,
        cases,
        standing_through=standing_through,
        reserves=frozenset(reserve_keys),
    )
    limit = choices.limit
    scored = await services.preview_sources.attendance_scored(choices.chosen)

    def total_through(key: int, ordinal: int | None = None) -> int:
        """The running total *key* held after round *ordinal*, or after the latest they hold."""
        totals = scored[key][1]
        held = [o for o in totals if ordinal is None or o <= ordinal]
        return totals[max(held)] if held else 0

    # A reserve never distributed into a seat holds no record and is not drawn.
    records = [
        DriverRecord(
            key=driver.key,
            total=total_through(driver.key),
            round_points=dict(scored[driver.key][0]),
            sanction=None,
        )
        for driver in fielded
        if driver.key not in reserve_keys or choices.chosen[driver.key]
    ]
    # Attendance's rule names the drivers sanctioned at the totals as the round stands, and
    # again at the totals the sheet carried at the round a sanction stands from.

    def sanctions_at(totals: dict[int, int], round_number: int) -> dict[int, str]:
        return services.preview_sources.attendance_sanctions(
            totals,
            reserve_keys,
            autoreserve_threshold=None,
            autosack_threshold=limit,
            round_number=round_number,
            live_round_numbers=live,
        )

    owed = sanctions_at({record.key: record.total for record in records}, judged_at)
    if standing_through is not None:
        owed = {
            **owed,
            **sanctions_at(
                {record.key: total_through(record.key, standing_through) for record in records},
                number_of[standing_through],
            ),
        }
    records = [replace(record, sanction=owed.get(record.key)) for record in records]
    # The drawing keeps the order it is handed, so the fabricated rows are put in the order
    # attendance gives its sheet: most points first, drivers level on points by team, then name.
    # A seat is ranked as the sheet ranks it: 1 for a driver of the reserve team, 0 for a named team.
    row_of = {record.key: record for record in records}
    sacked = {key for key, kind in owed.items() if kind == "AUTOSACK"}
    seated = [d for d in context.drivers if d.key in row_of and d.key not in sacked]
    records = [
        row_of[key]
        for key in services.preview_sources.attendance_sheet_order(
            {record.key: record.total for record in records},
            {
                d.key: (1 if (d.team_key or d.team_name) in reserve_teams else 0, d.team_name)
                for d in seated
            },
            {record.key: names[record.key] for record in records},
        )
    ]

    drawing = resolve_drawing(
        division_name=context.division_name,
        round_number=round_obj.round_number,
        records=records,
        display_names=names,
        team_names={d.key: d.team_name for d in seated},
        team_keys={d.key: (d.team_key or d.team_name) for d in seated},
        nationalities=flags,
        rounds=headings,
        # One threshold, because a league can only have one: the two config commands refuse
        # each other, and a preview seeding both would draw a plate and a set of marks no
        # league could ever see.
        autoreserve_threshold=None,
        autosack_threshold=limit,
        division_tier=context.division_tier,
        season_number=context.season_number,
        race_name=await _race_name(services, context),
        nationality_collected=context.nationality_collected,
    )

    return [
        (
            "Attendance sheet",
            ATTENDANCE_TEMPLATE_KEY,
            _spec_with_faults(build_fill_spec, drawing, context),
        )
    ]


async def _tracks(services: PreviewServices):
    from leaguebot.core.services.rounds.calendar_post_service import tracks_by_name

    return await tracks_by_name(services.db_path)


# ── Verdicts ──────────────────────────────────────────────────────────────


async def build_verdict_preview(
    services: PreviewServices, context: PreviewContext
):
    """One picture per verdict case (FR-032 to FR-034).

    The driver is one of the division's own, the session one the named round is run over,
    and the sanction one the module can actually issue — never one it cannot.
    """
    sources = services.preview_sources
    from leaguebot.image.services.preview.image_preview_data import fabricate_verdict_cases
    from leaguebot.image.services.aspects.image_rsvp_service import session_names
    from leaguebot.image.services.aspects.image_verdict_service import (
        VerdictDrawing,
        VerdictKind,
        build_fill_spec,
    )

    round_obj = context.required_round()
    driver = context.drivers[0] if context.drivers else None
    if driver is None:
        return []

    cases = fabricate_verdict_cases(
        driver, list(session_names(_format_of(round_obj)))
    )

    requests = []
    for index, case in enumerate(cases, start=1):
        drawing = VerdictDrawing(
            kind=VerdictKind.PENALTY,
            division_name=context.division_name,
            round_number=round_obj.round_number,
            driver_name=driver.display_name,
            penalty=sources.sanction_text(case["penalty_type"], case["time_seconds"]),
            description=case["description"],
            justification=case["justification"],
            season_number=context.season_number,
            division_tier=context.division_tier,
            race_name=await _race_name(services, context),
            session_name=case["session_name"],
            team_name=driver.team_name,
            driver_nationality=driver.nationality,
            team_slug_source=driver.team_key or driver.team_name,
            nationality_collected=context.nationality_collected,
        )
        requests.append(
            (
                f"Verdict {index} — {drawing.penalty}",
                "verdicts_template",
                _spec_with_faults(build_fill_spec, drawing, context),
            )
        )
    return requests


# ── Verdict banner ────────────────────────────────────────────────────────


async def build_verdict_banner_preview(services: PreviewServices, context: PreviewContext):
    """The banner that heads a batch of verdicts for the named round.

    Fabricates nothing at all, which no other preview can say: a banner draws the season,
    the division and the round, and every one of those is a fact the server already holds.
    It names no driver either, which is why it previews on a server that has signed up
    none — the verdict card beside it opens on `context.drivers[0]` and cannot.

    The grand prix and the country are read the way every posting path reads them, through
    the shared helpers, so a preview cannot disagree with what the bot will post.
    """
    from leaguebot.image.services.aspects.image_verdict_banner_service import build_fill_spec, resolve_drawing

    round_obj = context.round
    if round_obj is None:
        return []

    #  A mystery round is drawn as the banner draws it: the drawing is told so and spells
    #  "Mystery Grand Prix" and the datum "Mystery" itself, so the flag flies with its group.
    drawing = resolve_drawing(
        division_name=context.division_name,
        round_number=round_obj.round_number,
        season_number=context.season_number,
        division_tier=context.division_tier,
        race_name=await _race_name(services, context),
        country_name=await _country_of(services, round_obj),
        mystery=_format_of(round_obj) == "MYSTERY",
    )

    return [
        (
            "Verdict banner",
            "verdict_banner_template",
            _spec_with_faults(build_fill_spec, drawing, context),
        )
    ]


# ── Weather ───────────────────────────────────────────────────────────────


async def build_weather_preview(services: PreviewServices, context: PreviewContext, *, phase: int):
    """One forecast picture for the named round, at *phase* (FR-029 to FR-031).

    Phase 0 is the mystery notice, which holds no session and carries no forecast. The
    template drawn is the one the round's own format calls for.
    """
    from leaguebot.image.services.preview.image_preview_data import fabricate_forecast_values
    from leaguebot.image.services.aspects.image_weather_service import build_fill_spec, resolve_drawing

    round_obj = context.required_round()
    round_format = _format_of(round_obj)
    is_mystery = round_format == "MYSTERY"

    values = fabricate_forecast_values(phase, round_format) if phase in (1, 2, 3) else None

    drawing = resolve_drawing(
        phase=phase,
        division_name=context.division_name,
        round_number=round_obj.round_number,
        round_format=round_format,
        track_name=None if is_mystery else getattr(round_obj, "track_name", None),
        race_name=await _race_name(services, context),
        country_name=await _country_of(services, round_obj),
        values=values,
        division_tier=context.division_tier,
        season_number=context.season_number,
    )

    label = "Mystery notice" if phase == 0 else f"Weather — phase {phase}"
    return [
        (label, drawing.template_key, _spec_with_faults(build_fill_spec, drawing, context))
    ]
