"""The check-in call's embed and graphic, its roster, the last notice's text and the reserves' distribution.

`build_rsvp_embed` draws the call and `_checkin_attachment` its graphic, `query_division_roster` lists
the drivers it is for, `silent_full_time_drivers` and `last_notice_content` make the last notice, and
`reserve_distribution_on` places the reserves at the deadline, with `distribution_announcement` its
text. The call, the last notice and the deadline themselves are changes of `check_in_call`,
`check_in_last_notice` and `check_in_deadline`, which use these."""
from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

import aiohttp
import aiosqlite
import discord

from leaguebot.attendance.models.attendance import (
    NO_ANSWER,
    CheckInAnswer,
    RsvpEmbedMessage,
    SeatKind,
)
from leaguebot.attendance.services.check_in.attendance_config_service import (
    AttendanceService,
    derive_checkin_deadline,
)
from leaguebot.core.services.drivers.driver_service import driver_test_names_on
from leaguebot.core.services.drivers.team_role_service import TeamRoleService
from leaguebot.core.services.drivers.team_service import TeamService, team_order_key
from leaguebot.core.services.modules.image_drawing import with_host_remedy
from leaguebot.framework.services.switches.module_service import SwitchNotSignedUp
from leaguebot.core.services.seasons.season_service import division_round_states_on, round_facts_on
from leaguebot.results.services.standings.standings_service import team_positions_in_round_on
from leaguebot.framework.utils.channels import as_text_channel
from leaguebot.framework.db.database import get_connection
from leaguebot.core.models.round import RoundFormat
from leaguebot.framework.utils.league_bot import LeagueBot
from leaguebot.framework.utils.league_server import LeagueView

if TYPE_CHECKING:
    from leaguebot.image.services.render.image_drawing import ImageDrawing

log = logging.getLogger(__name__)

# ── Status indicator strings ──────────────────────────────────────────────────

_STATUS_INDICATOR = {
    NO_ANSWER: "()",
    CheckInAnswer.ACCEPTED: "(✅)",
    CheckInAnswer.TENTATIVE: "(❓)",
    CheckInAnswer.DECLINED: "(❌)",
}


# ── Embed builder ─────────────────────────────────────────────────────────────


def build_rsvp_embed(
    season_number: int,
    round_number: int,
    track_name: str | None,
    scheduled_at: datetime,
    round_format: RoundFormat,
    teams: list[dict],
) -> discord.Embed:
    """Build the RSVP embed for a round.

    Args:
        season_number: Integer season number for the embed title.
        round_number:  Integer round number for the embed title.
        track_name:    Canonical track name, or None for Mystery rounds.
        scheduled_at:  Round start datetime (UTC-aware).
        round_format:  RoundFormat enum value.
        teams:         Ordered list of dicts with keys:
                           - name (str): team display name
                           - is_reserve (bool): True for the Reserve team
                           - drivers (list of dict):
                               - display_str (str): mention or test name
                               - rsvp_status (str): NO_RSVP/ACCEPTED/TENTATIVE/DECLINED

    Returns:
        A discord.Embed ready to be posted or used to edit an existing message.
    """
    track_display = track_name or "Mystery"
    title = f"Season {season_number} Round {round_number} — {track_display}"

    # Dynamic Discord timestamp (full date + time format)
    unix_ts = int(scheduled_at.timestamp())
    timestamp_str = f"<t:{unix_ts}:F>"

    event_type = round_format.label

    embed = discord.Embed(title=title, color=discord.Color.red())
    embed.add_field(name="📅 Date", value=timestamp_str, inline=True)
    embed.add_field(name="📍 Location", value=track_display, inline=True)
    embed.add_field(name="🏁 Event Type", value=event_type, inline=True)

    # Per-team roster section
    roster_lines: list[str] = []
    for team in teams:
        team_name = team["name"]
        prefix = "*(Reserve)* " if team.get("is_reserve") else ""
        roster_lines.append(f"**{prefix}{team_name}**")
        drivers = team.get("drivers", [])
        if drivers:
            for d in drivers:
                indicator = _STATUS_INDICATOR.get(d["rsvp_status"], "()")
                roster_lines.append(f"  {d['display_str']} {indicator}")
        else:
            roster_lines.append("  *(no drivers)*")

    _FIELD_MAX = 1024
    if roster_lines:
        chunk: list[str] = []
        chunk_len = 0
        first_field = True
        for line in roster_lines:
            # +1 for the newline separator
            addition = len(line) + (1 if chunk else 0)
            if chunk and chunk_len + addition > _FIELD_MAX:
                embed.add_field(
                    name="🧑‍🤝‍🧑 Driver Roster" if first_field else "\u200b",
                    value="\n".join(chunk),
                    inline=False,
                )
                first_field = False
                chunk = [line]
                chunk_len = len(line)
            else:
                chunk.append(line)
                chunk_len += addition
        if chunk:
            embed.add_field(
                name="🧑‍🤝‍🧑 Driver Roster" if first_field else "\u200b",
                value="\n".join(chunk),
                inline=False,
            )

    return embed


# ── The attendance module gate ────────────────────────────────────────────────
#
# An entry point asks whether the attendance module is enabled before it does anything, and
# returns quietly when it is not. The core specification requires it — "a disabled module shall
# produce nothing ... whatever the path arrives at it, a scheduled job, a restart, or a
# command" — and a gate at the entry point is the only placement that holds for every path.
#
# It is deliberately a gate and **not** a job cancellation (issue #114). Cancelling the three
# RSVP jobs when the module is switched off looks equivalent and is not: only ``/season
# approve`` and a round's amendment ever arm them, and neither re-arms the season's rounds
# once the module is back on, so a cancel loses the season's check-ins for good — the mistake
# issue #117 made for weather, in reverse.
# Gated, the jobs stay booked and fire into nothing, which costs a query each and is
# recoverable. They stay dormant for the rest of the season because ``/module enable
# attendance`` refuses once a season's placements are confirmed; that is the enable guard's business, not
# this gate's, and nothing here should try to compensate for it.


# ── Roster query helper ───────────────────────────────────────────────────────


async def query_division_roster(db_path: str, division_id: int) -> list[dict]:
    """Return ordered team-driver roster for a division.

    Returns a list of team dicts, in the order core lists a division's teams (`team_order_key`):
        {
            "id": int,
            "name": str,
            "is_reserve": bool,
            "drivers": [{"driver_profile_id": int, "discord_user_id": str,
                         "test_display_name": str | None}, ...]
        }

    A league that runs without reserves (`TeamRoleService.runs_reserves_on`) has no Reserve team
    in the list, so its call heads none.
    """
    # A driver whose placement is not yet confirmed is not called to check-in (issue #220),
    # and so holds no attendance row for the round either: core reads such a seat as empty.
    async with get_connection(db_path) as db:
        division_teams = await TeamService.division_teams_on(db, division_id, committed_only=True)
        if not await TeamRoleService.runs_reserves_on(db):
            division_teams = [team for team in division_teams if not team["is_reserve"]]
        names = await driver_test_names_on(
            db,
            [
                int(seat["discord_user_id"])
                for team in division_teams
                for seat in team["seats"]
                if seat["driver_profile_id"] is not None
            ],
        )

    teams: dict[int, dict] = {}
    for team in division_teams:
        teams[team["id"]] = {
            "id": team["id"],
            "name": team["full_name"],
            "is_reserve": team["is_reserve"],
            "drivers": [
                {
                    "driver_profile_id": seat["driver_profile_id"],
                    "discord_user_id": str(seat["discord_user_id"]),
                    "test_display_name": names.get(int(seat["discord_user_id"])),
                }
                for seat in sorted(
                    (s for s in team["seats"] if s["driver_profile_id"] is not None),
                    key=lambda s: s["driver_profile_id"],
                )
            ],
        }
    return list(teams.values())


def _driver_display_str(driver: dict) -> str:
    """Return a display string for a driver — test name or Discord mention."""
    if driver.get("test_display_name"):
        return f"<@{driver['discord_user_id']}> ({driver['test_display_name']})"
    return f"<@{driver['discord_user_id']}>"


def call_failure_text(
    *,
    division_id: int,
    division_name: str,
    season_number: int,
    round_number: int,
    reason: str,
    note: str | None = None,
) -> str:
    """The log channel's line for a check-in call that did not post, with the advice *note*
    replaces where it is given.

    **Why this exists.** A failed call used to reach ``log.error`` alone, which no league can
    see, and the consequence is not a missing message but a silently wrong record: the round
    holds no attendance rows, the penalty pass finds none, and the attendance sheet draws every
    cell of that round empty, which means zero points for everyone.

    **The note names the command that posts the call** (#123), with the division and round
    filled in, so that the advice can be followed; `tests/attendance/
    test_rsvp_call_failure_report.py` pins the name. *note* replaces that advice where it cannot
    be followed (#429): a round whose deadline passed is past what the command will post.
    """
    if note is None:
        note = (
            f"no attendance rows were opened for this round. Once the cause is "
            f"cleared, post the call again with `/attendance post-check-in division: "
            f"{division_name} round: {round_number}`, or the round will count nothing "
            f"against anyone."
        )
    return (
        f"ATTENDANCE | check-in call | NOT POSTED\n"
        f"  season: {season_number}\n"
        f"  division: {division_name} (id={division_id})\n"
        f"  round: {round_number}\n"
        f"  reason: {reason}\n"
        f"  note: {note}"
    )


async def _checkin_attachment(
    drawing: ImageDrawing,
    service: AttendanceService,
    *,
    division_id: int,
    division_name: str,
    division_tier,
    season_number,
    round_number,
    round_format,
    scheduled_at,
    track_name,
    race_name,
    country_name,
    faults: list[str] | None = None,
    then: str = "the next check-in call is posted with its picture",
) -> tuple[discord.File | None, tuple[str, ...]]:
    """The check-in graphic to attach, or None to post the call without one, and the lines the
    image module's drawing handed back, for the call's job to write.

    Every failure returns None and the call posts exactly as the textual flow composes it —
    role mention, embed, three buttons — because a graphic that displaces nothing has no text
    to restore (XIV.7). The round's attendance rows are opened afterwards either way.

    The full error of each fault goes to the host's log, and a clause saying what was left out is
    added to *faults*, if given, for the call's job to write as a line (architecture.md, "Errors
    and failures", place 6). The deadline the graphic draws is worked out here, from the division's
    configured hours, and handed to the drawing. *then* says what posts the picture next, for the
    line of a picture not drawn for want of Inkscape.
    """
    try:
        deadline_hours = None
        try:
            config = await service.get_config()
            deadline_hours = getattr(config, "rsvp_deadline_hours", None)
        except Exception:  # noqa: BLE001 — the deadline is optional on the graphic
            log.warning(
                "_checkin_attachment: the RSVP deadline could not be read for division %d, so the "
                "check-in graphic is drawn without it", division_id, exc_info=True,
            )
            if faults is not None:
                faults.append(
                    "the deadline could not be read, so the check-in graphic is drawn without it"
                )

        deadline_at = (
            derive_checkin_deadline(scheduled_at, deadline_hours)
            if deadline_hours is not None and scheduled_at is not None else None
        )
        attachment, drawn = await drawing.attach_check_in_call(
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
        return attachment, tuple(
            with_host_remedy(line, then=then)
            for line in drawn
        )
    except SwitchNotSignedUp:
        raise
    except Exception as exc:  # noqa: BLE001 — the call must post whatever happens here
        log.error(
            "_checkin_attachment: the check-in graphic could not be drawn for division %d: %s",
            division_id, exc, exc_info=True,
        )
        if faults is not None:
            faults.append(
                "the graphic could not be drawn, so the call is posted without it: "
                f"{drawing.drawing_fault(exc)}"
            )
        return None, ()


#: What a failed call's report says where no call stands but answers to an earlier one are
#: kept for the round, as after an amendment took its call down: they count, so "no attendance
#: rows were opened" would be untrue.
ANSWERS_KEPT = (
    "answers given to an earlier call of this round are kept, and count if the call is posted "
    "before the check-in deadline; past it they are cleared. Once the cause is cleared, post "
    "the call by hand with `/attendance post-check-in division: {division} round: {round}`."
)


#: What a send that timed out adds to the stop notice: it may have landed.
MAY_HAVE_LANDED = (
    "; it may have reached Discord all the same: the bot posts it again on its next try, and any "
    "second copy is to be deleted by hand"
)


def left_for_the_queue(
    earlier: bool, answers_kept: bool, vanished: bool, timed_out: bool = False
) -> str:
    """What a call that could not be posted leaves for the round, as the stop notice of the change
    queue says it (owner, 2026-10-11: "Notice says what's left"), read as `failure_note` is for
    the log channel's report.

    *earlier*: the earlier call still stands, with its answers. *vanished*: it was dropped as
    nobody could see it. *answers_kept*: no call stands but answers to an earlier one are kept.
    None of them: no call stands and no attendance rows are open. *timed_out* adds that the send
    may have landed all the same, so that the bot's next try may post a second copy."""
    if vanished:
        left = (
            "no call for this round can be seen, its message or its channel gone, so its record "
            "was dropped; the answers given to it are kept, and count if this call is posted "
            "before the check-in deadline"
        )
    elif earlier:
        left = (
            "the earlier call still stands, and the answers given to it count, those of drivers "
            "no longer of the division excepted"
        )
    elif answers_kept:
        left = (
            "no call stands; the answers given to the earlier call are kept, and count if this "
            "call is posted before the check-in deadline"
        )
    else:
        left = (
            "no call stands, and no attendance rows are open for this round until this call "
            "is posted; the round will count nothing against anyone until then"
        )
    return left + MAY_HAVE_LANDED if timed_out else left


async def _call_vanished(bot: LeagueBot, call: RsvpEmbedMessage) -> bool:
    """Whether nobody can see *call* any more: its channel gone, or its own message deleted, as
    a take-down that deleted the call but not its last notice leaves it. Discord failing to say,
    or the connection to it failing (a timeout, a dropped connection, the network), is not
    taken for gone: the call is left standing, as when the post alone is refused."""
    channel = as_text_channel(bot.get_channel(int(call.channel_id)))
    if channel is None:
        return True
    try:
        await channel.fetch_message(int(call.message_id))
    except discord.NotFound:
        return True
    except (discord.HTTPException, aiohttp.ClientError, OSError):  # a timeout is an OSError
        return False
    return False


async def _answers_kept(db_path: str, round_id: int) -> bool:
    """Whether any check-in answer is recorded for *round_id*."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT 1 FROM driver_round_attendance WHERE round_id = ? LIMIT 1", (round_id,)
        )
        return await cursor.fetchone() is not None


async def recorded_answers_on(
    db: aiosqlite.Connection, round_id: int, division_id: int
) -> dict[int, str]:
    """The answers held for *round_id* of *division_id*, a driver profile id to its
    ``rsvp_status``, read on the handed-in connection `db`.

    The call about to be posted draws these (`roster_embed_teams`): an answer kept from an earlier
    call, or from one taken down, is carried over (attendance spec, a repost), so the call must
    show it as the redraw of a press does."""
    cursor = await db.execute(
        "SELECT driver_profile_id, rsvp_status FROM driver_round_attendance "
        "WHERE round_id = ? AND division_id = ?",
        (round_id, division_id),
    )
    return {r["driver_profile_id"]: r["rsvp_status"] for r in await cursor.fetchall()}


# ── reopen_check_in_on ────────────────────────────────────────────────────────


async def reopen_check_in_on(db: aiosqlite.Connection, round_id: int) -> None:
    """Reopen a round's check-in on *db*, committing nothing.

    `/round amend` on the change queue writes everything an amendment changes in one save. Where
    the amended moment leaves the check-in open again, what attendance resets is attendance's
    own, so attendance writes it on the connection the save hands it.

    A round whose check-in had been taken down a day after it is so no longer (#425), and the
    reserves are placed no longer (#429): the answers carry over to the call that replaces the
    old one, but the distribution was made against the old one, and the new call's own deadline
    makes it afresh. Left standing, a reserve that deadline puts on standby would keep the old
    team, and be charged as a no-show for not racing in it.
    """
    await db.execute("UPDATE rounds SET checkin_cleared = 0 WHERE id = ?", (round_id,))
    await db.execute(
        "UPDATE driver_round_attendance "
        "SET assigned_team_id = NULL, is_standby = 0 WHERE round_id = ?",
        (round_id,),
    )


# ── clear_check_in_answers_on ─────────────────────────────────────────────────


async def clear_check_in_answers_on(db: aiosqlite.Connection, round_id: int) -> None:
    """Delete a round's check-in answers on *db*, and the reserve placements made on them,
    committing nothing.

    For a round whose call is given up, its deadline having passed with no call standing, at
    start-up or by an amendment that took the old call down (owner, 2026-10-09: "Clear the
    answers, keep the line true", "Yes, clear them"). Any answers left were given to a call that
    no longer stands, and any placements made from them, by a deadline run meanwhile, against
    it: left, the round would charge a driver with not answering, or a reserve with not racing,
    for a check-in the log channel has said opened no attendance rows and counts nothing against
    anyone. A placement is a column of its answer's row, so it goes with it.
    """
    await db.execute("DELETE FROM driver_round_attendance WHERE round_id = ?", (round_id,))


def _seat_order(division_teams: Sequence[Mapping[str, Any]]) -> dict[int, int]:
    """Each seated driver's place in the order a notice names drivers in: team by team, as core
    lists a division's teams (`team_order_key`) and the check-in call above the notice does,
    then by seat number (`test_the_last_notice_names_the_silent_drivers_in_seat_order`)."""
    seats = sorted(
        (
            team_order_key(team["is_reserve"], team["full_name"], team["name"]),
            int(seat["seat_number"]),
            int(seat["driver_profile_id"]),
        )
        for team in division_teams
        for seat in team["seats"]
        if seat["driver_profile_id"] is not None
    )
    return {profile_id: place for place, (_team, _seat, profile_id) in enumerate(seats)}


async def silent_full_time_drivers(
    db_path: str, round_id: int, division_id: int
) -> list[dict[str, Any]]:
    """The full-time drivers of *division_id* still at ``NO_RSVP`` for *round_id*, with their
    Discord ids and any test display name. A reserve is asked, not required, so is never named.

    A driver is full-time where they hold a seat of a team that is not the reserve team and their
    placement names a seat of the division: the seat holders, filtered by placement."""
    async with get_connection(db_path) as db:
        cur = await db.execute(
            "SELECT driver_profile_id FROM driver_round_attendance "
            "WHERE round_id = ? AND division_id = ? AND rsvp_status = ? ORDER BY id",
            (round_id, division_id, NO_ANSWER),
        )
        silent = [int(row["driver_profile_id"]) for row in await cur.fetchall()]
        placed = {p.profile_id for p in await TeamService.placed_drivers_on(db, division_id)}
        full_time = {
            h.profile_id: h
            for h in await TeamService.seat_holders_on(db, division_id)
            if h.profile_id in placed and not h.is_reserve
        }
        order = _seat_order(await TeamService.division_teams_on(db, division_id))
        drivers = sorted(
            (full_time[profile_id] for profile_id in silent if profile_id in full_time),
            key=lambda holder: order.get(holder.profile_id, len(order)),
        )
        names = await driver_test_names_on(db, [d.discord_user_id for d in drivers])
    return [
        {"discord_user_id": str(d.discord_user_id), "test_display_name": names.get(d.discord_user_id)}
        for d in drivers
    ]


def last_notice_content(silent: Sequence[Mapping[str, Any]], unix_ts: int) -> str:
    """The last notice's text: the reminder naming each of the *silent* drivers, or, where
    everyone has answered, the visibility notice. *unix_ts* is the race, as Discord renders it."""
    if not silent:
        return (
            f"✅ All drivers have responded. The race is <t:{unix_ts}:R> — "
            f"please review your attendance if anything has changed."
        )
    mentions: list[str] = []
    for r in silent:
        if r["test_display_name"]:
            mentions.append(f"<@{r['discord_user_id']}> ({r['test_display_name']})")
        else:
            mentions.append(f"<@{r['discord_user_id']}>")
    return (
        f"⏰ **RSVP Reminder** — the race is <t:{unix_ts}:R>. "
        f"Please confirm your attendance:\n" + " ".join(mentions)
    )


def _answered_by(answered_at: object, moment: datetime) -> bool:
    """Whether an answer given at *answered_at* (as stored) was given by *moment*. An answer with
    no time recorded counts: nothing says it came late."""
    if answered_at is None:
        return True
    given = datetime.fromisoformat(str(answered_at))
    if given.tzinfo is None:
        given = given.replace(tzinfo=timezone.utc)
    return given <= moment


async def _answers_on(
    db: aiosqlite.Connection, round_id: int, division_id: int
) -> list[aiosqlite.Row]:
    """Every answer of *round_id* in *division_id*, the earliest acceptance first."""
    cur = await db.execute(
        """
        SELECT id AS dra_id, driver_profile_id, rsvp_status, accepted_at
          FROM driver_round_attendance
         WHERE round_id = ? AND division_id = ?
         ORDER BY accepted_at ASC, id ASC
        """,
        (round_id, division_id),
    )
    return list(await cur.fetchall())


def _team_rows(
    division_teams: Sequence[Mapping[str, Any]],
    answers: Sequence[aiosqlite.Row],
    positions: Mapping[int, int],
) -> list[dict[str, Any]]:
    """One row for each full-time team of the division: its seats, the answers its seated drivers
    hold counted by kind, and its place in *positions* (team id to constructors' position). A team
    with no driver still has its row."""
    statuses_of: dict[int, list[str]] = {}
    for each in answers:
        statuses_of.setdefault(each["driver_profile_id"], []).append(each["rsvp_status"])
    team_rows = []
    for team in division_teams:
        if team["is_reserve"]:
            continue
        held = [
            status
            for seat in team["seats"]
            if seat["driver_profile_id"] is not None
            for status in statuses_of.get(seat["driver_profile_id"], [])
        ]
        team_rows.append({
            "team_id": team["id"],
            "team_name": team["full_name"],
            "max_seats": team["max_seats"],
            "no_rsvp_count": held.count(NO_ANSWER),
            "declined_count": held.count(CheckInAnswer.DECLINED),
            "tentative_count": held.count(CheckInAnswer.TENTATIVE),
            "accepted_count": held.count(CheckInAnswer.ACCEPTED),
            "total_drivers": len(held),
            "standing_position": positions.get(team["id"]),
        })
    return team_rows


async def reserve_distribution_on(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    *,
    teams: Sequence[Mapping[str, Any]],
    answered_by: datetime | None = None,
) -> tuple[list[tuple[int, int]], list[int]]:
    """Work out the reserve placements of *round_id* in *division_id*: the (answer, team) pairs
    placed and the answers put on standby. Reads the answers on *db*, writes nothing.

    *teams* are the division's teams and seats as `TeamService.division_teams_on` gave them, for
    committed seats only, when the deadline's job was asked, which the placement goes by whenever
    it runs: the seats are never read here, so a deadline run late places against the seats it
    fell due on. A seat held on a placement not yet committed is therefore empty, a vacancy, and
    its driver is never placed as a reserve.

    With *answered_by*, only an answer given by that moment is placed (a check-in's deadline
    places the reserves on the answers as they stood at the deadline: an answer saved after it,
    its turn on the change queue having waited, is left out). The attendance module's gate is the
    caller's, as it is for the whole of a deadline.

    Algorithm (FR-018 – FR-024):
    1. Collect accepted reserves ordered by accepted_at ASC.
    2. Rank non-Reserve candidate teams by priority tier (FR-020), then tie-break (FR-021).
    3. Assign reserves to vacancies one-by-one; remaining reserves become standby.
    """
    # Accepted reserves ordered by accepted_at ASC (FR-022 / FR-019)
    reserve_profiles = {
        seat["driver_profile_id"]
        for team in teams
        if team["is_reserve"]
        for seat in team["seats"]
        if seat["driver_profile_id"] is not None
    }
    answers = await _answers_on(db, round_id, division_id)
    accepted_reserves = [
        each for each in answers
        if each["rsvp_status"] == CheckInAnswer.ACCEPTED and each["driver_profile_id"] in reserve_profiles
    ]

    if answered_by is not None:
        accepted_reserves = [
            each for each in accepted_reserves if _answered_by(each["accepted_at"], answered_by)
        ]

    if not accepted_reserves:
        log.info("reserve_distribution_on: no accepted reserves for round %d / division %d", round_id, division_id)
        # Still written by the caller: an earlier run of this round may have seated a reserve
        # since withdrawn.
        return [], []

    # Candidate teams: non-Reserve teams in division (FR-020).
    # Tiering and tie-breaks are applied below in _static_tier / _current_sort_key.
    # A team with zero FT drivers still appears.
    # The constructors' standings going into the round: after the latest earlier round of the
    # division, none where there is no such round.
    earlier = [each for each in await division_round_states_on(db, division_id) if each < round_id]
    positions = await team_positions_in_round_on(db, max(earlier)) if earlier else {}
    team_rows = _team_rows(teams, answers, positions)

    def _static_tier(t) -> int:
        """Tier based solely on RSVP/seat state, used for eligibility filtering."""
        if t["total_drivers"] == 0:
            return 1  # all FT seats physically vacant
        elif t["declined_count"] > 0:
            return 2
        elif t["no_rsvp_count"] > 0:
            return 3
        elif t["total_drivers"] < t["max_seats"]:
            return 4  # at least one FT seat physically vacant (partial)
        elif t["tentative_count"] > 0:
            return 6
        else:
            return 99  # all ACCEPTED and fully staffed — excluded

    candidate_teams = sorted(team_rows, key=lambda t: (_static_tier(t), t["team_name"].lower()))
    # Only teams with at least one vacancy (ACCEPTED seats are never counted)
    candidate_teams = [t for t in candidate_teams if _static_tier(t) < 99]

    # Vacancy = NO_RSVP + DECLINED + TENTATIVE + physically empty seats.
    # ACCEPTED seats are excluded — they are filled and not available.
    team_vacancy: dict[int, int] = {}
    for t in candidate_teams:
        rsvp_vacancies = t["no_rsvp_count"] + t["declined_count"] + t["tentative_count"]
        empty_seats = max(0, t["max_seats"] - t["total_drivers"])
        team_vacancy[t["team_id"]] = rsvp_vacancies + empty_seats

    # Assign reserves to vacancies, re-sorting before each allocation.
    # Priority tiers (re-evaluated per round):
    #   1 — all FT seats physically vacant (total_drivers == 0)
    #   2 — ≥1 DECLINED full-time driver
    #   3 — ≥1 NO_RSVP full-time driver
    #   4 — ≥1 physically vacant FT seat (partial: some drivers assigned)
    #   5 — already received ≥1 reserve this round (second+ fill); teams from tiers 1–4
    #       are demoted here so every needy team gets its first reserve before any team
    #       receives a second one.  TENTATIVE-only teams stay at tier 6.
    #   6 — ≥1 TENTATIVE full-time driver
    # Tie-break within a tier: constructors' standings position (lowest-placed team
    # first, unranked teams last) → team name.
    assignments: list[tuple[int, int]] = []  # (dra_id, team_id)
    standby_ids: list[int] = []
    reserves_assigned: dict[int, int] = {t["team_id"]: 0 for t in candidate_teams}

    def _current_sort_key(t) -> tuple:
        tid = t["team_id"]
        static = _static_tier(t)
        # Demote to tier 5 once a reserve has been placed, but never below tier 6
        # so TENTATIVE-only teams that already received a reserve don't leap ahead
        # of fresh TENTATIVE teams.
        tier = max(5, static) if reserves_assigned[tid] >= 1 else static
        # "Lowest positioned" = furthest down the constructors' table, so a larger
        # standing_position wins.  Teams with no snapshot yet sort last (positions
        # are 1-based, so the 0 sentinel always follows a negated real position).
        pos = -t["standing_position"] if t["standing_position"] is not None else 0
        name = t["team_name"].lower()
        return (tier, pos, name)

    for reserve in accepted_reserves:
        dra_id = reserve["dra_id"]
        eligible = [t for t in candidate_teams if team_vacancy[t["team_id"]] > 0]
        if not eligible:
            standby_ids.append(dra_id)
            continue
        eligible.sort(key=_current_sort_key)
        team_id = eligible[0]["team_id"]
        assignments.append((dra_id, team_id))
        team_vacancy[team_id] -= 1
        reserves_assigned[team_id] += 1


    return assignments, standby_ids


async def teams_still_short_on(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    assignments: Sequence[tuple[int, int]],
    *,
    teams: Sequence[Mapping[str, Any]],
) -> list[str]:
    """The full names of the teams of *division_id* still short once *assignments* (the
    (answer, team) pairs `reserve_distribution_on` placed) stand, in `team_order_key`'s order.
    Reads on *db*, writes nothing.

    A team's gaps are its drivers who declined, its drivers who never answered and its empty
    seats. A tentative driver is not one: the team is not named for them, though the placement
    algorithm counts them a vacancy. A team is short where its gaps outnumber the reserves placed
    in it; the reserve team never is. Worked out on the answers the placement was, and carried to
    the post, so that what the post says is what the placement did. *teams* are the committed seats
    the placement went by, read when the deadline's job was asked: a seat held on a placement not
    yet committed is empty, and so a gap.
    """
    answers = await _answers_on(db, round_id, division_id)
    placed_in: dict[int, int] = {}
    for _answer, team_id in assignments:
        placed_in[team_id] = placed_in.get(team_id, 0) + 1
    short = [
        row
        for row in _team_rows(teams, answers, {})
        if row["no_rsvp_count"] + row["declined_count"]
        + max(0, row["max_seats"] - row["total_drivers"])
        > placed_in.get(row["team_id"], 0)
    ]
    shorthand_of = {team["id"]: team["name"] for team in teams}
    short.sort(
        key=lambda row: team_order_key(False, row["team_name"], shorthand_of[row["team_id"]])
    )
    return [row["team_name"] for row in short]


async def retake_seats_on(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    teams: Sequence[Mapping[str, Any]],
) -> None:
    """Record, on *db* and committing nothing, the seat each driver holds at the deadline on every
    attendance row the round's call holds in *division_id*: `FULL_TIME` for a driver seated in a
    named team, `RESERVE` for one in the Reserve team and `NOT_SEATED` for one holding no seat in
    the division. *teams* are the division's teams read for committed seats only, when the
    deadline's job was asked: a driver whose placement is not yet committed holds no seat.

    Every scoring of the round goes by what is recorded here, whatever seat the driver holds
    later, so the record is taken once, with the distribution in the one save. A row is never
    opened (a driver placed after the call who never answered has none), and one is never
    deleted: a driver called who holds no seat keeps their row and its answers, and scoring
    ignores it. A call posted again by an amendment has its own deadline, whose run retakes the
    seats, so the latest run stands.
    """
    held = {
        int(seat["driver_profile_id"]): (
            SeatKind.RESERVE if team["is_reserve"] else SeatKind.FULL_TIME
        )
        for team in teams
        for seat in team["seats"]
        if seat["driver_profile_id"] is not None
    }
    cursor = await db.execute(
        "SELECT id, driver_profile_id FROM driver_round_attendance "
        "WHERE round_id = ? AND division_id = ?",
        (round_id, division_id),
    )
    for row in await cursor.fetchall():
        kind = held.get(int(row["driver_profile_id"]), SeatKind.NOT_SEATED)
        await db.execute(
            "UPDATE driver_round_attendance SET seat_kind = ? WHERE id = ?", (kind.value, row["id"])
        )


async def write_distribution_on(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    assignments: list[tuple[int, int]],
    standby_ids: list[int],
    *,
    at: datetime,
) -> None:
    """Replace the round's placements in *division_id* with *assignments* and *standby_ids* on
    *db*, committing nothing.

    Every placement of the round in the division is cleared, then the new ones written, so no
    reader ever sees a reserve holding both a team and a standby place, or a team from a run that
    no longer stands. The call is marked as run (`deadline_run_at`, at *at*) in the same
    write.

    **Each run is the whole answer** (#429). A round's distribution can run more than once —
    again after an amendment posts its call again, and again at a restart where its
    announcement never posted — and the answers, the roster or both may have moved in between,
    so the run clears every placement of the round in the division before it writes the new
    ones, the run finding no reserve accepted included: a reserve the last run seated and this
    one does not holds no team. Every reader takes a team to mean the reserve was sent to
    race, and scoring would charge one left on standby as a no-show.
    """
    await db.execute(
        "UPDATE driver_round_attendance SET assigned_team_id = NULL, is_standby = 0 "
        "WHERE round_id = ? AND division_id = ?",
        (round_id, division_id),
    )
    await db.execute(
        "UPDATE rsvp_embed_messages SET deadline_run_at = ? "
        "WHERE round_id = ? AND division_id = ?",
        (at.isoformat(), round_id, division_id),
    )
    for dra_id, team_id in assignments:
        await db.execute(
            "UPDATE driver_round_attendance SET assigned_team_id = ?, is_standby = 0 WHERE id = ?",
            (team_id, dra_id),
        )
    for dra_id in standby_ids:
        await db.execute(
            "UPDATE driver_round_attendance SET is_standby = 1 WHERE id = ?",
            (dra_id,),
        )


# ── Internal helpers ──────────────────────────────────────────────────────────


def roster_embed_teams(
    roster: Sequence[Mapping[str, Any]], answers: Mapping[int, str]
) -> list[dict[str, Any]]:
    """The teams of an RSVP embed drawn from *roster*, each driver showing the answer held for
    them in *answers* (driver profile id to ``rsvp_status``) and ``NO_RSVP`` where none is."""
    return [
        {
            "name": team["name"],
            "is_reserve": team["is_reserve"],
            "drivers": [
                {
                    "display_str": _driver_display_str(d),
                    "rsvp_status": answers.get(d["driver_profile_id"], NO_ANSWER),
                }
                for d in team["drivers"]
            ],
        }
        for team in roster
    ]


async def _rebuild_embed_for_round(
    round_id: int, division_id: int, db_path: str, service: AttendanceService
) -> discord.Embed:
    """Rebuild the RSVP embed using current DB state for *round_id* / *division_id*, *service*
    being attendance's."""
    async with get_connection(db_path) as db:
        facts = await round_facts_on(db, round_id)

    if facts is None:
        return discord.Embed(title="RSVP", color=discord.Color.red())

    dra_rows = await service.get_attendance_rows(round_id, division_id)
    status_map: dict[int, str] = {r.driver_profile_id: r.rsvp_status for r in dra_rows}

    roster = await query_division_roster(db_path, division_id)
    embed_teams = roster_embed_teams(roster, status_map)

    return build_rsvp_embed(
        season_number=facts.season_number,
        round_number=facts.round_number,
        track_name=facts.track_name,
        scheduled_at=facts.scheduled_at,
        round_format=facts.format,
        teams=embed_teams,
    )


def _still_short_names(short: Sequence[str]) -> str:
    return ", ".join(f"**{name}**" for name in short)


def no_reserve_notice(short: Sequence[str]) -> str:
    """The post of a deadline that placed no reserve: that every seat is filled where no team is
    in *short* (the full names `teams_still_short_on` gave), else the teams still short."""
    if not short:
        return "✅ **Reserve Distribution** — No reserves were placed; all seats are filled."
    return (
        "⚠️ **Reserve Distribution** — No reserve accepted, so none was placed. "
        f"Still short: {_still_short_names(short)}."
    )


async def distribution_announcement(
    db_path: str,
    round_id: int,
    division_id: int,
    short: Sequence[str] = (),
    *,
    teams: Sequence[Mapping[str, Any]],
) -> tuple[str, list[int]] | None:
    """The reserve distribution announcement of *round_id* (FR-025 / FR-026) and the Discord ids
    of the drivers it names, or None where no reserve accepted (no announcement then).

    Composed from the placements as they stand when it is posted, and from the seats the
    placement went by: *teams* are the committed seats read when the deadline's job was asked, so
    a driver moved since is named against the team they held then, and one whose placement was not
    yet committed is named nowhere. A last line names the teams in *short* (the
    full names `teams_still_short_on` gave at placement) as still short."""
    async with get_connection(db_path) as db:
        cur = await db.execute(
            """
            SELECT driver_profile_id, assigned_team_id, is_standby
              FROM driver_round_attendance
             WHERE round_id = ? AND division_id = ? AND rsvp_status = ?
             ORDER BY id
            """,
            (round_id, division_id, CheckInAnswer.ACCEPTED),
        )
        accepted = await cur.fetchall()
        reserves = {
            seat["driver_profile_id"]: int(seat["discord_user_id"])
            for team in teams
            if team["is_reserve"]
            for seat in team["seats"]
            if seat["driver_profile_id"] is not None
        }
        names = await driver_test_names_on(db, list(reserves.values()))
    team_names = {team["id"]: team["full_name"] for team in teams}
    order = _seat_order(teams)
    eligible_rows = [
        {
            "assigned_team_id": each["assigned_team_id"],
            "is_standby": each["is_standby"],
            "discord_user_id": reserves[each["driver_profile_id"]],
            "test_display_name": names.get(reserves[each["driver_profile_id"]]),
            "team_name": team_names.get(each["assigned_team_id"]),
        }
        for each in sorted(
            accepted, key=lambda row: order.get(row["driver_profile_id"], len(order))
        )
        if each["driver_profile_id"] in reserves
    ]

    if not eligible_rows:
        log.info(
            "distribution_announcement: no eligible accepted reserves for "
            "round %d / division %d — no announcement (FR-026)",
            round_id, division_id,
        )
        return None  # FR-026: no announcement if no eligible reserves

    lines = ["📋 **Reserve Distribution Results**"]
    for row in eligible_rows:
        driver_str = f"<@{row['discord_user_id']}> ({row['test_display_name']})" if row["test_display_name"] else f"<@{row['discord_user_id']}>"
        if row["is_standby"]:
            lines.append(f"  {driver_str} — **Standby** (no vacancy available)")
        elif row["assigned_team_id"] is not None:
            lines.append(f"  {driver_str} → **{row['team_name']}**")
        else:
            lines.append(f"  {driver_str} — no assignment")
    if short:
        lines.append(f"⚠️ Still short: {_still_short_names(short)}.")

    return "\n".join(lines), [int(row["discord_user_id"]) for row in eligible_rows]

