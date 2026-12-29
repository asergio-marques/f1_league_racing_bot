"""The checks a season's review and its confirmations make of the league.

The approval is judged twice: at the press, by the review's workflow, and again when it comes up
to run on the change queue, by the change type, which may import no cog. So every check both make
lives here as a public function, and the review commands, the workflows and the change types all
call it; the same question is then answered the same way wherever it is asked. A check is handed
the services it reads: one reading several of the league's services takes them as keywords named as
the bot carries them, and one reading one or two takes them in order. `not_done_section` is the
reply's list of what a confirmation could not do.

A caller reaches a check through this module (`approval_checks.team_name_problems`), never by
importing it by name, so that a test standing one in replaces it for every caller.
"""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, NamedTuple, TypeVar

import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.core.models.channel_needs import (
    EMBED,
    SEND,
    VIEW,
    Needs,
    WayOut,
    attaching,
    other_ways_out,
    ways_out_of,
)
from leaguebot.core.models.division import Division
from leaguebot.core.models.round import Round, RoundLead, RoundStatus
from leaguebot.core.services.rounds.division_role import grant_refusal
from leaguebot.core.services.seasons.approval_window_service import calendar_faults
from leaguebot.core.services.seasons.confirmation_refusals import Confirmation, read_refusals
from leaguebot.core.services.drivers.server_membership import has_left_server
from leaguebot.core.services.modules.image_drawing import DivisionTeams, ImageDrawing, TeamSeats
from leaguebot.framework.services.switches.module_service import ModuleService, SwitchNotSignedUp
from leaguebot.core.services.seasons.season_service import SeasonService, round_holding
from leaguebot.core.services.drivers.team_service import (
    TeamService, full_name_key, validate_full_name, validate_team_name,
)
from leaguebot.core.utils.asset_slug import normalise
from leaguebot.utils.messages import as_written, discord_ts
from leaguebot.framework.utils.hooks import AwaitedHook

log = logging.getLogger(__name__)


def not_done_section(not_done: list[str]) -> str:
    """What a placements confirmation could not do, as a section of its reply."""
    if not not_done:
        return ""
    return "\n\n⚠️ **Not everything could be done**\n" + "\n".join(
        f"- {line}" for line in not_done
    )


@dataclass(frozen=True)
class DatesRefusal:
    """A calendar holding dates gone by, as a member is told it (*reply*) and as the log's
    refusal line states it (*reason*)."""

    reply: str
    reason: str


def _stamp(moment: datetime) -> str:
    """A Discord dynamic timestamp, full form, of an aware moment. Written here and not imported
    from the weather module's message builder, which core may not reach from a service."""
    return f"<t:{int(moment.timestamp())}:F>"


def date_refusal(
    divisions: list[Any],
    rounds_by_division: dict[int, list[Any]],
    *,
    now: datetime,
    leads: Sequence[RoundLead],
) -> DatesRefusal | None:
    """The refusal for a season whose calendar holds a round already run or inside a window, or
    None where every division's calendar is clean (Gate 2d).

    **Both confirmations of a season's placements ask this**: the press, and the change queue's
    check as the approval comes up to run, where the clock has moved on. One bullet per division,
    and at most two findings within it. Each division's rounds are judged by `calendar_faults`,
    against the *leads* the enabled modules answer (`round_leads_read`).
    """
    problems: list[str] = []
    for division in divisions:
        fault = calendar_faults(
            rounds_by_division[division.id], now=now, leads=leads
        )
        if fault is None:
            continue
        bits = []
        if fault.latest_past is not None:
            bits.append(
                f"Round {fault.latest_past.round_number} has already run "
                f"({_stamp(fault.latest_past.scheduled_at)}), and so has every "
                f"round before it"
            )
        if fault.latest_window is not None:
            bits.append(
                f"Round {fault.latest_window.round_number} is inside its "
                f"{fault.latest_window.label.lower()}, due "
                f"{_stamp(fault.latest_window.fire_at)} "
                f"({fault.latest_window.lead})"
            )
        problems.append(f"- **{division.name}** — " + "; ".join(bits) + ".")
    if not problems:
        return None
    body = "\n".join(problems)
    return DatesRefusal(
        reply=(
            f"❌ Season cannot be approved — its calendar holds dates that have "
            f"already gone by:\n{body}\n"
            f"Move those rounds with `/round amend`, or shorten the windows, then run "
            f"`/season placements-review` again. **Nothing has been approved.**"
        ),
        reason=f"its calendar holds dates that have already gone by:\n{body}",
    )


class PresenceState(Enum):
    """What a check can prove of a channel the league saved."""

    PRESENT = "present"
    GONE = "gone"
    UNUSABLE = "unusable"


@dataclass(frozen=True)
class Presence:
    """The answer of `channel_presence`: *missing* names, in Discord's own words, the permissions
    an unusable channel lacks, and is empty otherwise; *ways_out* holds the way out beside each,
    where the module that asked for it gave one (`channel_needs.ways_out_of`)."""

    state: PresenceState
    missing: tuple[str, ...] = ()
    ways_out: tuple[WayOut, ...] = ()


async def channel_presence(guild: discord.Guild, channel_id: int, needs: Needs) -> Presence:
    """Whether *channel_id* is a channel of *guild* the bot can use as *needs* asks, answering
    only what Discord proves, and raising otherwise.

    The cache is asked first and the API second, the cache holding no channel it has not seen.
    A channel found, in either, is `PRESENT` where the bot holds every permission in *needs*
    there, and `UNUSABLE` naming those it lacks where it does not. A fetch answering NotFound
    proves the channel `GONE`; one Discord refuses the bot proves it `UNUSABLE`, as a channel the
    bot cannot see, lacking View Channel. **Anything else is not an answer** and is raised: a
    server error from the fetch, or a bot member the client cannot read (`guild.me` raises where
    the client has no user yet, #187), is a check that cannot be made. The caller decides what
    that means: `judged_presence` stands aside, which is what a confirmation does.
    """
    channel: discord.abc.GuildChannel | discord.Thread | None = guild.get_channel(channel_id)
    if channel is None:
        try:
            channel = await guild.fetch_channel(channel_id)
        except discord.NotFound:
            return Presence(PresenceState.GONE)
        except discord.Forbidden:
            return Presence(PresenceState.UNUSABLE, (VIEW[1],))
    member = getattr(guild, "me", None)
    if member is None:
        raise RuntimeError("the bot's member in the server cannot be read")
    permissions = channel.permissions_for(member)
    missing = tuple(name for attribute, name in needs if not getattr(permissions, attribute, False))
    if missing:
        return Presence(PresenceState.UNUSABLE, missing, ways_out_of(needs, missing))
    return Presence(PresenceState.PRESENT)


async def judged_presence(guild: discord.Guild, channel_id: int, needs: Needs) -> Presence:
    """`channel_presence`, standing aside where it cannot answer: a check that could not tell
    answers `PRESENT`, logged on the host, and so is never the thing that refuses a season.

    A stated exception [ARC-ERR-021]: only what Discord proves is a fault, whatever the reason
    the question could not be put.
    """
    try:
        return await channel_presence(guild, channel_id, needs)
    except Exception as exc:  # noqa: BLE001 — cannot tell, so not a fault
        log.warning("channel check: could not judge channel %s: %s", channel_id, exc, exc_info=True)
    return Presence(PresenceState.PRESENT)


async def channel_on_server(guild, channel_id: int) -> bool:
    """Whether *channel_id* is still a channel of *guild*, only NotFound answering no.

    Judged by `judged_presence` against View Channel alone: a channel the bot cannot see is still
    on the server, and any failure but NotFound answers yes.
    """
    return (await judged_presence(guild, channel_id, (VIEW,))).state is not PresenceState.GONE


async def channel_fault(
    guild,
    division_name: str | None,
    value,
    label: str,
    command: str,
    needs: Needs,
) -> str | None:
    """The line saying a division's channel is not set, no longer on the *guild*, or missing
    permissions the bot needs there, or None where it is fine: the one wording every module's
    channel faults and core's own are laid in.

    *value* is the channel's id as the column holds it; *label* is what a league calls the
    channel and *command* sets it. A channel of no division (the server's, as signup's) is
    given as a *division_name* of None, set, and named "The {label}". *needs* is what the
    channel's use asks of the bot, which its module states (`channel_needs`); a channel lacking
    any is named with what it lacks, in Discord's own words, so the league can give the bot them
    or set another. The channel is judged by `judged_presence`, so one that could not be looked
    up for any reason but its absence is not a fault. With no *guild*, only whether it is set is
    judged.
    """
    owner = f"**{division_name}**'s {label}" if division_name is not None else f"The {label}"
    if not value:
        return f"**{division_name}** has no {label} — `{command}`."
    if guild is None:
        return None
    presence = await judged_presence(guild, int(value), needs)
    if presence.state is PresenceState.GONE:
        return f"{owner} is no longer on the server — `{command}`."
    if presence.state is PresenceState.UNUSABLE:
        ways = other_ways_out(presence.missing, presence.ways_out)
        return (
            f"{owner} is missing permissions the bot needs there: "
            f"{', '.join(presence.missing)} — give the bot them{ways}, "
            f"or `{command}`."
        )
    return None


#: What core's two division channels need of the bot as text, by their key in `DIVISION_CHANNELS`:
#: the lineup, an embed or a picture, View Channel, Send Messages and Embed Links, and the calendar,
#: text or a picture, View Channel and Send Messages. Attach Files is added where the picture could
#: attach a file (`core_channel_needs`), and always where the output counts as a picture
#: (`core/services/modules/picture_channels.py`).
DIVISION_CHANNEL_NEEDS: dict[str, Needs] = {
    "lineup": (VIEW, SEND, EMBED),
    "calendar": (VIEW, SEND),
}


async def core_channel_needs(drawing: ImageDrawing) -> dict[str, Needs]:
    """What core's two division channels, `lineup` and `calendar`, need of the bot
    (`DIVISION_CHANNEL_NEEDS`), each also needing Attach Files where the image module answers that
    the picture could attach a file (`calendar_attaches_files`, `lineup_attaches_files`), which core
    asks of it rather than read its configuration."""
    return {
        "lineup": attaching(DIVISION_CHANNEL_NEEDS["lineup"], await drawing.lineup_attaches_files()),
        "calendar": attaching(
            DIVISION_CHANNEL_NEEDS["calendar"], await drawing.calendar_attaches_files()
        ),
    }


#: Core's two division channels, each as (the column of `divisions` holding it, what a league calls
#: it, its key in `core_channel_needs`, which also names the command `/division {key}-channel`
#: that sets it): what `core_division_channel_faults` and core's picture channels read them by.
DIVISION_CHANNELS: tuple[tuple[str, str, str], ...] = (
    ("lineup_channel_id", "lineup channel", "lineup"),
    ("calendar_channel_id", "calendar channel", "calendar"),
)


async def core_division_channel_faults(
    db_path: str,
    drawing: ImageDrawing,
    *,
    divisions: Mapping[int, str],
    guild: Any = None,
) -> dict[int, list[str]]:
    """Each of *divisions*' lineup and calendar channels, in that order, that is not set, not on
    the *guild* or lacking a permission its use needs (`core_channel_needs`), by division id.

    Core's own subscriber of `division_channel_faults_read`, signed up before every module's so
    that a division's lines read core's first. The divisions handed are those the confirmation
    judges (id to name), so a cancelled division is passed over. A division with no fault is
    given an empty list. With no *guild*, only whether each channel is set is judged. Reads only.
    """
    if not divisions:
        return {}
    needs = await core_channel_needs(drawing)
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT id, lineup_channel_id, calendar_channel_id FROM divisions "
            f"WHERE id IN ({', '.join('?' * len(divisions))})",
            tuple(divisions),
        )
        rows = {row["id"]: row for row in await cursor.fetchall()}
    found: dict[int, list[str]] = {}
    for division_id, name in divisions.items():
        row = rows.get(division_id)
        lines: list[str] = []
        for column, label, setting in DIVISION_CHANNELS:
            fault = await channel_fault(
                guild, name, None if row is None else row[column], label,
                f"/division {setting}-channel", needs[setting],
            )
            if fault:
                lines.append(fault)
        found[division_id] = lines
    return found


async def division_channel_faults(
    db_path: str,
    season_id: int,
    guild=None,
    *,
    division_channel_faults_read: AwaitedHook,
) -> list[str]:
    """Every channel a division of the season posts to that is not set, not on the server, or
    lacking a permission its use needs.

    **Both confirmations ask this**: the first, and the one mid-season. Nothing
    clears a channel's id when Discord deletes the channel, and no module can be enabled
    once a season is under way, so mid-season every channel is still *set*; the question
    worth asking is whether it is still *there*, and whether the bot can still use it. Asked at
    both, so the two cannot come to disagree about what a division needs.

    A channel is looked for in the cache and then fetched, a fetch answering NotFound
    being the one proof it is gone (`channel_presence`). Any other failure is **not** a fault: a
    check that could not tell must not be what refuses a season. With no *guild*, only whether
    each channel is set is judged. A cancelled division posts nothing and is passed over.

    **Every channel is named through *division_channel_faults_read*, core's own too** (the
    lineup's and the calendar's, `core_division_channel_faults`): core's needs ask the image
    module whether a picture could attach a file, so they are built where that is awaited, and
    this function holds no list of channels, so that the two confirmations, which reach it
    unchanged, cannot disagree about one. A division's lines read in the order the parts signed
    up: core's own, then the modules'.
    """
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT id, name FROM divisions "
            "WHERE season_id = ? AND status != 'CANCELLED' ORDER BY tier",
            (season_id,),
        )
        rows = await cursor.fetchall()

    divisions = {row["id"]: row["name"] for row in rows}
    handed = await division_channel_faults_read.call(divisions=divisions, guild=guild)
    faults: list[str] = []
    for row in rows:
        for module_lines in handed:
            faults.extend(module_lines.get(row["id"], []))
    return faults


def _named(row: Any, signup_names: Mapping[int, str]) -> str:
    """The name an unsettled driver is listed under (see `unsettled_signups`)."""
    return (
        signup_names.get(row["id"])
        or (row["test_display_name"] if row["is_test_driver"] else None)
        or str(row["discord_user_id"])
    )


async def unsettled_signups(
    db_path: str,
    driver_names_read: AwaitedHook,
    *,
    in_code: bool = False,
    guild: discord.Guild | None = None,
) -> list[str]:
    """The signups not yet settled, named: what the review and the confirmation both list.

    Each driver is named by what *driver_names_read* hands back for them, the name signup holds from
    their latest signup, as held and never cleaned as a name drawn in an image is, else, for a fake
    driver, which holds no signup, its test name, else their account.

    The name is plain, for the placements review, which the league's members read. *in_code* gives
    it in code, as written, for a private refusal to confirm.

    A real driver who has left *guild* is said to have left it, whatever their state
    [COR-REV-073], as `has_left_server` judges it; a fake driver never is, and with no *guild*
    nobody is. Discord is asked with no connection open [ARC-DAT-006].
    """
    from leaguebot.core.services.seasons.season_lifecycle_service import UNSETTLED_STATES

    placeholders = ",".join("?" for _ in UNSETTLED_STATES)
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            f"SELECT id, discord_user_id, current_state, is_test_driver, test_display_name "
            f"FROM driver_profiles "
            f"WHERE current_state IN ({placeholders}) "
            f"ORDER BY current_state, discord_user_id",
            (*UNSETTLED_STATES,),
        )
        unsettled_rows = await cursor.fetchall()

    names: dict[int, str] = {}
    for handed in await driver_names_read.call([row["id"] for row in unsettled_rows], None):
        names.update({
            profile_id: signup.name for profile_id, signup in handed.drivers.items() if signup.name
        })

    state_labels = {
        "UNASSIGNED": "not yet placed",
        "PENDING_ADMIN_APPROVAL": "awaiting approval",
        "AWAITING_CORRECTION_PARAMETER": "awaiting approval",
        "PENDING_DRIVER_CORRECTION": "correcting their signup",
    }
    shown = as_written if in_code else str
    lines: list[str] = []
    for row in unsettled_rows:
        line = (
            f"**{shown(_named(row, names))}** — "
            f"{state_labels.get(row['current_state'], row['current_state'])}"
        )
        if not row["is_test_driver"] and await has_left_server(guild, int(row["discord_user_id"])):
            line += ", and has left the server"
        lines.append(line)
    return lines


def divisions_without_rounds(
    divisions: Sequence[Division], rounds_of: Mapping[int, Sequence[Round]]
) -> list[str]:
    """The names of the divisions in *divisions* with no round in *rounds_of*, keyed by the
    division's id, in the order given: a season is approved only with a round in every one."""
    return [division.name for division in divisions if not rounds_of[division.id]]


def duplicate_round_times(
    divisions: Sequence[Division], rounds_of: Mapping[int, Sequence[Round]]
) -> list[str]:
    """One line for each division in *divisions* holding two rounds at the same moment, naming
    the first moment repeated, in the order given: no two rounds of a division may share one.
    A cancelled round holds no moment (`round_holding`), so it clashes with none."""
    problems: list[str] = []
    for division in divisions:
        earlier: list[Round] = []
        for round_ in rounds_of[division.id]:
            # A cancelled round holds no moment, so it is not itself refused; `round_holding`
            # passes over it where it stands among the earlier rounds.
            if (
                round_.status != RoundStatus.CANCELLED.value
                and round_holding(earlier, round_.scheduled_at) is not None
            ):
                problems.append(
                    f"**{division.name}** has multiple rounds scheduled at "
                    f"{discord_ts(round_.scheduled_at)}"
                )
                break
            earlier.append(round_)
    return problems


async def team_name_problems(team_service: TeamService, season_id: int | None) -> list[str]:
    """Every team whose shorthand or full name breaks the rules a team's names are held to.

    Checks the server's team configuration and every division of the season under
    setup, naming **every** offending team rather than stopping at the first — a
    manager fixing them one review at a time is a manager the check is failing. Each
    team's shorthand is held to ``validate_team_name`` against the shorthands and the full names
    of the teams before it in its scope, and its full name to ``validate_full_name`` against
    their full names and shorthands, the Reserve team left out of both. The later team of a
    clashing pair is the one named, and a team's own two names are never compared with each
    other. Every line names its team by its full name, quoted as it stands, as every review
    names a team.

    **Not gated on the image module.** The normalised shorthand is the filename under
    which every graphic that draws a badge seeks that team's image, and
    both names are held to their rules as an invariant of teams rather than as an image-module
    concern [COR-CFG-012, COR-TEA-021].

    Only a season in SETUP reaches here, so an already-approved season is never
    re-validated.

    A stated exception [ARC-ERR-021]: the check only keeps a team's names from breaking the
    naming rules, so where the teams cannot be read it finds nothing wrong, and each review
    and confirmation that checks the names carries on with them unchecked. The fault goes to
    the host's log alone.
    """
    problems: list[str] = []
    try:
        scopes: list[tuple[str, list[tuple[str, str]]]] = [(
            "the server's team list",
            [
                (team.name, team.full_name)
                for team in await team_service.get_default_teams() if not team.is_reserve
            ],
        )]
        if season_id is not None:
            scopes.extend(
                (f"division **{division_name}**", names)
                for division_name, names in await team_service.division_race_team_names(season_id)
            )
        for label, teams in scopes:
            seen: dict[str, str] = {}
            seen_short: dict[str, str] = {}
            seen_full: dict[str, str] = {}
            for name, full_name in teams:
                # A team's own two names are judged before either is recorded, so they are
                # never compared with each other.
                fault = validate_team_name(name, seen, seen_full)
                if fault is not None:
                    problems.append(f"{label}: the shorthand of team {full_name}: {fault}")
                fault = validate_full_name(full_name, seen_full, seen_short)
                if fault is not None:
                    problems.append(f"{label}: the full name of team {full_name}: {fault}")
                key = normalise(name or "")
                if key:
                    seen.setdefault(key, name)
                seen_short.setdefault(full_name_key(name), name)
                seen_full.setdefault(full_name_key(full_name), full_name)
    except Exception as exc:  # noqa: BLE001 — a stated exception, see the docstring
        log.error("season: team name check failed: %s", exc, exc_info=True)
        return []
    return problems


_T = TypeVar("_T")
_R = TypeVar("_R")


async def ask_drawing(
    guard: str,
    count: Callable[[], Awaitable[_T | None]],
    ask: Callable[[_T], Awaitable[_R]],
    *,
    nothing: _R,
) -> _R:
    """Read the guard's own count with *count*, *ask* the image module's drawing about
    it, and hand back what it says, or *nothing* where no count applies (None), or
    either step could not run. *guard* names the guard in the host's log.

    One catch for the season's three capacity checks, the review's and the approval's
    (`lineup_problems`, and the review's calendar and attendance warnings). A
    capacity check that cannot run must not block an approval or a season, only a genuine
    over-capacity may, so the fault goes to the host's log in full and the check that asked
    answers as if told nothing was wrong ([ARC-ERR-021], a stated exception beside
    `TemplateCapacityService._ask_drawing`'s). The round guard of `/round add` and the
    round imports is the change type's own (`calendar_round_refusal`).
    """
    try:
        counted = await count()
        if counted is None:
            return nothing
        return await ask(counted)
    except SwitchNotSignedUp:
        raise  # a module that never signed up is a fault in the bot's assembly, not a reading
    except Exception as exc:  # noqa: BLE001 — a stated exception, see the docstring
        log.error("%s capacity check could not run: %s", guard, exc, exc_info=True)
        return nothing


async def lineup_problems(
    season_id: int,
    *,
    season_service: SeasonService,
    team_service: TeamService,
    image_drawing: ImageDrawing,
) -> list[str]:
    """Where the lineup template cannot draw a division of this season.

    Counts each division's race teams, in tier order, and the drivers seated in each —
    an empty seat uncounted, the reserve team unhanded — and asks the drawing. The image
    module measures its own template and answers each problem as a sentence, unchanged.

    A check that cannot run lets the approval through (`ask_drawing`'s stated
    exception, [ARC-ERR-021]).
    """
    async def held() -> list[DivisionTeams]:
        divisions = await season_service.get_divisions(season_id)
        out: list[DivisionTeams] = []
        for division in sorted(divisions, key=lambda d: d.tier):
            entries = await team_service.get_division_teams(division.id)
            teams = tuple(
                TeamSeats(
                    entry["full_name"],
                    sum(
                        1 for seat in entry.get("seats", [])
                        if seat.get("discord_user_id")
                    ),
                )
                for entry in entries
                if not entry.get("is_reserve")
            )
            out.append(DivisionTeams(division.name, teams))
        return out

    return await ask_drawing(
        "season: lineup", held, image_drawing.lineup_review_problems, nothing=[],
    )


async def image_configuration_faults(image_drawing: ImageDrawing) -> list[str]:
    """The image module's faults that need no division, round, lineup or calendar.

    The rasteriser, every template a switched-on output draws, the per-tier colours and
    the driver portrait settings, each in the image module's own words
    (`ImageDrawing.rasteriser_fault`, `.template_faults`, `.colour_shortfall_problems`,
    `.portrait_fault`; core/services/modules/image_drawing.py). **The one reading of them every
    gate shares**: the configuration review and its confirmation, both placements reviews
    and both confirmations of placements. Each review withholds its button on exactly what
    its confirmation refuses, so a manager is never shown a fault as blocking and then
    let past it.

    A stated exception [ARC-ERR-021]: templates that cannot be read are a fault of their
    own, never a pass, so that fault is let through; the colour and portrait checks stand
    aside on a failure of theirs, since a reader that cannot answer must not be the thing
    that refuses a season. The caller decides whether the module is enabled; this assumes
    it is.
    """
    faults: list[str] = []
    rasteriser_fault = image_drawing.rasteriser_fault()
    if rasteriser_fault is not None:
        faults.append(rasteriser_fault)
    try:
        faults += await image_drawing.template_faults()
    except Exception as exc:  # noqa: BLE001 — a stated exception, see the docstring
        log.error("config review: the templates could not be read: %s", exc, exc_info=True)
        return [*faults, "The image templates could not be read."]
    try:
        faults += [
            f"Tier colour: {problem}"
            for problem in await image_drawing.colour_shortfall_problems()
        ]
    except Exception as exc:  # noqa: BLE001 — a stated exception, see the docstring
        log.error("config review: the per-tier colours could not be read: %s", exc, exc_info=True)
    try:
        portrait_fault = await image_drawing.portrait_fault()
    except SwitchNotSignedUp:
        raise  # a module that never signed up is a fault in the bot's assembly, not a reading
    except Exception as exc:  # noqa: BLE001 — a stated exception, see the docstring
        log.error("config review: the portrait settings could not be read: %s", exc, exc_info=True)
        portrait_fault = None
    if portrait_fault is not None:
        faults.append(portrait_fault)
    return faults


async def mid_season_configuration_faults(
    module_service: ModuleService, image_drawing: ImageDrawing
) -> list[str]:
    """The configuration review's checks that confirming mid-season placements repeats.

    Every check the configuration review makes is made again when placements are confirmed
    mid-season, save those whose answer the season has already settled:

    * the league's two roles and the signup configuration, which confirming the
      configuration fixed;
    * the team names, the team list being fixed with them;
    * the points configurations, recorded upon the season when its placements were first
      confirmed and changed since only by an amendment of the season's points, which
      judges its own table. The review's check reads the server's configurations instead,
      which the season no longer uses — and one removed from the server would refuse
      with a remedy, `/results config detach`, that is refused once a season is
      confirmed.

    What is left is the image module's, whose templates, artwork and settings may all
    change while a season is raced.
    """
    if not await module_service.is_enabled("images"):
        return []
    return await image_configuration_faults(image_drawing)


#: Said by the placements review and its confirmation alike: a season with no division has
#: nothing to race and would never reach Pending completion.
NO_DIVISIONS_REFUSAL = (
    "\u26d4 **This season has no divisions.** Add one with `/division add`."
)


async def season_has_divisions(season_id: int, *, season_service: SeasonService) -> bool:
    """Whether *season_id* holds a division that is not cancelled.

    A season with none has nothing to race, and would never reach Pending completion —
    so its placements are not confirmed.
    """
    divisions = await season_service.get_divisions(season_id)
    return any(division.status != "CANCELLED" for division in divisions)


async def division_role_faults(
    db_path: str, season_id: int, guild: discord.Guild | None
) -> list[str]:
    """Every division of the season whose role its drivers could not be given [COR-CNF-054]: no
    longer on the server, or one the bot cannot grant (`grant_refusal`). One line a division,
    lowest tier first. A cancelled division is passed over. With no *guild* nothing is judged.

    Read from the server's cache of roles, so there is nothing to ask Discord and nothing that
    could fail to answer.
    """
    if guild is None:
        return []
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT name, mention_role_id FROM divisions "
            "WHERE season_id = ? AND status != 'CANCELLED' ORDER BY tier",
            (season_id,),
        )
        rows = await cursor.fetchall()
    faults: list[str] = []
    for row in rows:
        role = guild.get_role(row["mention_role_id"])
        if role is None:
            faults.append(
                f"**{row['name']}**'s role is no longer on the server — `/division amend`."
            )
            continue
        refusal = grant_refusal(role)
        if refusal is not None:
            faults.append(f"**{row['name']}**'s role: {refusal}")
    return faults


class PlacementFaults(NamedTuple):
    """What `placement_confirmation_faults` found, each a list of lines: the signups not settled,
    the divisions' channels at fault and the divisions' roles at fault."""

    unsettled: list[str]
    channels: list[str]
    roles: list[str]


async def placement_confirmation_faults(
    db_path: str,
    season_id: int,
    guild: discord.Guild | None = None,
    *,
    driver_names_read: AwaitedHook,
    division_channel_faults_read: AwaitedHook,
    in_code: bool = False,
) -> PlacementFaults:
    """What stops placements being confirmed that no older gate checks.

    Returns the unsettled signups, named; every channel a division posts to that is not set or no
    longer on the server; and every division's role its drivers could not be given
    (`division_role_faults`). The review and the confirmation read these from this one place —
    mid-season as at the first confirmation. The unsettled are named through
    *driver_names_read*, and each module names its own channels through
    *division_channel_faults_read*. *in_code* and *guild* are `unsettled_signups`'.
    """
    unsettled = await unsettled_signups(db_path, driver_names_read, in_code=in_code, guild=guild)
    channels = await division_channel_faults(
        db_path, season_id, guild, division_channel_faults_read=division_channel_faults_read
    )
    return PlacementFaults(
        unsettled, channels, await division_role_faults(db_path, season_id, guild)
    )


async def configuration_faults(
    season_id: int,
    guild: discord.Guild | None = None,
    *,
    module_service: ModuleService,
    team_service: TeamService,
    confirmation_refused: AwaitedHook,
    configuration_faults_read: AwaitedHook,
    image_drawing: ImageDrawing,
) -> list[str]:
    """Every fault that stops a season's configuration being confirmed.

    The configuration review checks everything that can be checked before the season has
    divisions: every check the placements review makes, save those concerning divisions,
    lineups, calendars and division channels. The placements review makes all of these
    again, the configuration of a module other than signup being free to change in
    between — save the league's two roles, which confirming the configuration fixes
    until the season ends, and so cannot have changed.

    **The league's two roles are signup's to judge**, through *configuration_faults_read*,
    which hands the season and *guild*: signup reads its own switch and settings, so this check
    holds no rule of its. A module that is off hands nothing.

    **One check for the review and the confirmation**, so the button is withheld on
    exactly what the confirmation refuses. Each fault is a line a league manager reads,
    naming what to run to put it right.
    """
    faults: list[str] = []

    # ── Signup ─────────────────────────────────────────────────────────────
    # What a module faults the configuration on before the team names, read through the hook
    # signup signs up to, in the place signup's lines have always stood.
    for handed in await configuration_faults_read.call(season_id, guild):
        faults.extend(handed)

    # ── Team names ─────────────────────────────────────────────────────────
    # The server's list alone: a season in configuration has no division to check.
    faults += [
        f"Team name: {problem}"
        for problem in await team_name_problems(team_service, None)
    ]

    # ── What the modules refuse the configuration on ───────────────────────
    faults += [
        refusal.message
        for refusal in await read_refusals(
            confirmation_refused, season_id, Confirmation.CONFIGURATION, guild=guild
        )
    ]

    # ── Images: rasteriser, templates, colours, portraits ─────────────────
    if await module_service.is_enabled("images"):
        faults += await image_configuration_faults(image_drawing)

    return faults
