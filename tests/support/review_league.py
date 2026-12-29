"""A league whose round is in its penalty review, for the tests of a round's review on the change
queue (#439, slice 2).

`review_league(tmp_path, ...)` builds division 11 (Pro) of season 1 on a database built by the
migrations, its round 3 at Silverstone with Liam (101) and Marco (102) in its Feature Race, and its
bot (`league_bot`): the one the entry point's `build` makes, its change queue and change types the
builder's, "now" pinned.

The Discord side is a fake channel per channel id (`channel`), recording every send, delete and
channel deletion in one list of events, in order, each carrying the league's server as its `guild`; the
server creates each text channel asked of it as another such channel, its id kept in `created`;
image generation is off. Attendance is reached
through the hook the builder hands the change types, `bot.attendance_after_review`, here an
`AttendanceDouble` that checks the switch as the real hook does, records each call, and writes its
record on the save it is handed into a table of the test's own (`attendance_recorded`); or, where
the league is given `attendance_hook`, the hook it makes from the bot, the real one among them.
"""
from __future__ import annotations

import itertools
import json
import os
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.framework.models.change import StepFailedOnDiscord
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review.penalty_service import StagedPenalty
from leaguebot.results.services.review.review_state import StagedPardon
from tests.support.change_queue import (
    change_rows,
    http_error,
    league_bot,
    league_queue,
    member_interaction,
    register,
    run_queue,
    seed_server,
    set_guilds,
    step_rows,
    stopped_job,
)
from tests.support.session_posts import record_session_post
from tests.support.teams import seed_team_instances
from tests.support.settings_league import audit_rows, unruled
from tests.support.switches import answer_switch

NOW = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)
SEASON_ID = 1
DIVISION_ID = 11
OTHER_DIVISION_ID = 12
ROUND_ID = 21
LATER_ROUND_ID = 22
#: Round 5 of division 11 (Pro), still to run, where a test seeds it (`a_round_to_come`).
ROUND_TO_COME_ID = 23
RESULTS_CHANNEL = 700
STANDINGS_CHANNEL = 701
SUBMISSION_CHANNEL = 702
VERDICTS_CHANNEL = 704
AMEND_CHANNEL = 705
OLD_RESULTS = 8800
OLD_STANDINGS = 8801
PROMPT = 8900
APPROVAL = 8901
LIAM, MARCO = 101, 102
LIAM_PROFILE, MARCO_PROFILE = 31, 32

#: The ids of the messages sent, far above every id a test plants: a message sent under a planted id
#: would read as the very post it replaces.
_ids = itertools.count(1_000_000)
#: The ids of the channels the server creates, apart from every channel a test names.
_channel_ids = itertools.count(7700)


# ---------------------------------------------------------------------------
# The Discord side
# ---------------------------------------------------------------------------


def channel(channel_id: int, events: list[tuple[str, int, int]]) -> Any:
    """A text channel holding its messages by id, recording each send and delete in *events*.

    `send_fails`, an exception, refuses every send; `fail_when(content, kwargs)`, where it returns
    True, refuses that send alone; `delete_fails` refuses the channel's own deletion, recorded as
    a `delete_channel` event; `message_delete_fails`, an exception, refuses to delete any message
    standing in it, one at a time or in bulk. `messages` maps an id to the message standing, with its
    `content` and `view`; `seed(id, content)` places one as though posted earlier and gives back
    its id, which with `at=` is a snowflake of that time, so its age is read from its id as
    Discord's is (an id seeded without one dates from 2015). A deleted channel drops every
    message it holds, as on Discord; `held_at_deletion` keeps what it held as it went, for a test
    to read what the channel showed before it was deleted.

    The bot may manage the channel's messages. `delete_messages` is Discord's bulk delete: each
    call's ids, in the order given, are kept in `bulk_calls`, and it raises `bulk_fails` where
    that is set, deleting nothing. Otherwise it deletes every message standing among those given,
    each recorded as a `delete` event, and passes over an id already gone, as a bulk request does.
    """
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = channel_id
    channel.mention = f"<#{channel_id}>"
    channel.name = f"channel-{channel_id}"
    channel.messages = {}
    channel.send_fails = None
    channel.fail_when = None
    channel.delete_fails = None
    channel.message_delete_fails = None
    channel.held_at_deletion = {}
    channel.bulk_calls = []
    channel.bulk_fails = None
    channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=True))

    def _message(message_id: int, content: str, view: Any = None) -> Any:
        message = MagicMock()
        message.id = message_id
        message.content = content
        message.view = view
        message.channel = channel
        message.jump_url = f"https://discord.test/{channel_id}/{message_id}"

        async def _edit(**changes: Any) -> Any:
            if message_id not in channel.messages:
                raise http_error(discord.NotFound, status=404, text="Unknown Message")
            for name in ("content", "view"):
                if name in changes:
                    setattr(message, name, changes[name])
            events.append(("edit", channel_id, message_id))
            return message

        async def _delete(*_args: Any, **_kwargs: Any) -> None:
            if message_id not in channel.messages:
                raise http_error(discord.NotFound, status=404, text="Unknown Message")
            if channel.message_delete_fails is not None:
                raise channel.message_delete_fails
            del channel.messages[message_id]
            events.append(("delete", channel_id, message_id))

        message.edit = AsyncMock(side_effect=_edit)
        message.delete = AsyncMock(side_effect=_delete)
        return message

    def seed(message_id: int, content: str = "earlier posting", *,
             at: datetime | None = None) -> int:
        if at is not None:
            message_id = discord.utils.time_snowflake(at) + message_id % (1 << 22)
        channel.messages[message_id] = _message(message_id, content)
        return message_id

    async def _delete_messages(messages: Any, *_args: Any, **_kwargs: Any) -> None:
        ids = [message.id for message in messages]
        channel.bulk_calls.append(ids)
        fault = channel.bulk_fails or channel.message_delete_fails
        if fault is not None:
            raise fault
        for message_id in ids:
            if channel.messages.pop(message_id, None) is not None:
                events.append(("delete", channel_id, message_id))

    async def _send(content: str = "", **kwargs: Any) -> Any:
        if channel.send_fails is not None:
            raise channel.send_fails
        if channel.fail_when is not None and channel.fail_when(content, kwargs):
            raise http_error(status=403, text="Missing Access")
        message = _message(next(_ids), content, kwargs.get("view"))
        channel.messages[message.id] = message
        events.append(("send", channel_id, message.id))
        return message

    async def _fetch(message_id: int) -> Any:
        # A message a member typed (`typed_message`) is found until it is deleted.
        typed = [m for m in getattr(channel, "posted", ()) if m.id == message_id]
        if typed:
            return typed[0]
        if message_id not in channel.messages:
            raise http_error(discord.NotFound, status=404, text="Unknown Message")
        return channel.messages[message_id]

    def _partial(message_id: int) -> Any:
        # A message a member typed (`typed_message`) stands in `posted`, where a test keeps it; one
        # since deleted is gone, and its reactions raise `NotFound`.
        typed = [m for m in getattr(channel, "posted", ()) if m.id == message_id]
        if typed:
            return typed[0]
        found = channel.messages.get(message_id)
        if found is not None:
            return found
        absent = _message(message_id, "")
        for name in ("add_reaction", "remove_reaction", "clear_reaction"):
            setattr(absent, name, AsyncMock(
                side_effect=http_error(discord.NotFound, status=404, text="Unknown Message")
            ))
        return absent

    async def _delete_channel(*_args: Any, **_kwargs: Any) -> None:
        if channel.delete_fails is not None:
            raise channel.delete_fails
        channel.held_at_deletion = dict(channel.messages)
        channel.messages.clear()
        events.append(("delete_channel", channel_id, channel_id))

    channel.seed = seed
    channel.delete = AsyncMock(side_effect=_delete_channel)
    channel.delete_messages = AsyncMock(side_effect=_delete_messages)
    channel.send = AsyncMock(side_effect=_send)
    channel.fetch_message = AsyncMock(side_effect=_fetch)
    channel.get_partial_message = MagicMock(side_effect=_partial)
    return channel


def is_appeals_prompt(_content: str, kwargs: dict[str, Any]) -> bool:
    return type(kwargs.get("view")).__name__ == "AppealsReviewView"


class AttendanceDouble:
    """The attendance hook the builder hands the change types, as a double.

    Every method does nothing while the league's attendance is off, as the real hook does, and
    `apply_sanction_on` returns its log line and the roles to change where it applied, and None
    where attendance is off; it records each call as ``("apply_sanction", profile)``, as the
    `apply_sanction` it replaces did. `check_sanction` records each profile it checks in
    `checks`, and `change_sanction_roles` each role change in `role_changes`, acting whatever
    attendance's switch; `check_fails` and `roles_fails` (by profile) make them raise. The roles
    named are `SANCTION_ROLES`' for the sanction, and none for a profile in `no_roles`.
    `candidates` are the drivers over a threshold; one whose profile is in `applied` is no longer
    owed. `record_fails`, `sheet_fails` (a list, one per failing try), `apply_fails` and
    `announce_fails` (by profile) and `lineup_fails` (a list, one per failing try) make a call
    raise; so do `recalculate_fails`, raised by `recalculate_on`, and `candidates_fail`, raised
    by `sanction_candidates` while attendance is on, each on every call while it is set.
    `sync_hint` is attendance's own, naming the division and the round it is handed, so a test
    reads the hint the league would, and so is `recalculation_faults`, attendance's reading of an
    amendment's channels, and `check_in_read_on` attendance's plan for a round ended not held.
    `attendance_row_of` reads the driver's attendance row of the round,
    `latest_scored_round` a division's latest round with a recorded total, and `recorded_pardons`
    the round's pardons for the staged review, as attendance's own do, whatever the switch, a read
    writing nothing, and `recorded_pardons_on` the same on the connection it is handed.
    `pardons_of_on` keeps no pardons, and `put_back_pardons_on` writes none,
    `rewrite_pardons_on` having written none to put back. `lineup_as_text` holds, call by call,
    whether `refresh_lineup` was asked for the text. `post_sheet` returns `sheet_posted`, what the
    sheet's posting gives back (none by default). `record_sheet_on` records that the sheet's id was
    to be saved, and writes nothing. `subjects` holds, call by call, the subject round
    `sanction_candidates` was asked for (#722). `sanction_warnings` returns `warnings`, the lines
    of attendance's warning of the sanctions an approval applies (none by default), while the
    league's attendance is on, and records what it was asked in `warnings_asked`.
    """

    def __init__(self, league: "ReviewLeague") -> None:
        self.league = league
        self.calls: list[tuple[Any, ...]] = []
        self.candidates: list[dict[str, Any]] = []
        self.applied: set[int] = set()
        self.record_fails: Exception | None = None
        self.sheet_fails: list[Exception] = []
        self.sheet_posted: dict[str, Any] | None = None
        self.apply_fails: dict[int, Exception] = {}
        self.announce_fails: dict[int, Exception] = {}
        self.lineup_fails: list[Exception] = []
        self.lineup_as_text: list[bool] = []
        self.recalculate_fails: Exception | None = None
        self.candidates_fail: Exception | None = None
        self.checks: list[int] = []
        self.check_fails: dict[int, Exception] = {}
        self.role_changes: list[tuple[int, list[int], list[int]]] = []
        self.roles_fails: dict[int, Exception] = {}
        self.no_roles: set[int] = set()
        self.subjects: list[int] = []
        self.warnings: list[str] = []
        self.warnings_asked: list[dict[str, Any]] = []

    def _calls(self, name: str) -> list[tuple[Any, ...]]:
        return [call for call in self.calls if call[0] == name]

    async def pardons_to_review(self, pardons: Any) -> list[Any]:
        """Every pardon while the league's attendance is on, none while it is off."""
        return list(pardons) if self.league.attendance_on else []

    async def record_on(self, db: Any, round_id: int, division_id: int, pardons: Any,
                        now: Any) -> None:
        if not self.league.attendance_on:
            return
        if self.record_fails is not None:
            raise self.record_fails
        await db.execute(
            "INSERT INTO attendance_recorded (round_id, pardons) VALUES (?, ?)",
            (round_id, len(list(pardons))),
        )
        self.calls.append(("record_on", round_id, division_id))

    async def rewrite_pardons_on(self, db: Any, round_id: int, pardons: Any, now: Any) -> None:
        self.calls.append(("rewrite_pardons_on", round_id))

    async def attendance_row_of(self, round_id: int, division_id: int,
                                profile_id: int) -> dict[str, Any] | None:
        """The driver's attendance row of the round, its ``id`` and ``rsvp_status``; None where
        the driver has none."""
        self.calls.append(("attendance_row_of", round_id, division_id, profile_id))
        async with get_connection(self.league.db_path) as db:
            row = await (await db.execute(
                "SELECT id, rsvp_status FROM driver_round_attendance "
                "WHERE round_id = ? AND division_id = ? AND driver_profile_id = ?",
                (round_id, division_id, profile_id),
            )).fetchone()
        return None if row is None else {"id": row["id"], "rsvp_status": row["rsvp_status"]}

    async def latest_scored_round(self, division_id: int) -> int | None:
        """The division's latest round with a recorded attendance total; None where it has
        none."""
        self.calls.append(("latest_scored_round", division_id))
        async with get_connection(self.league.db_path) as db:
            row = await (await db.execute(
                "SELECT r.id FROM rounds r JOIN driver_round_attendance dra "
                "ON dra.round_id = r.id WHERE r.division_id = ? "
                "AND dra.total_points_after IS NOT NULL "
                "ORDER BY r.round_number DESC LIMIT 1",
                (division_id,),
            )).fetchone()
        return None if row is None else int(row["id"])

    async def recorded_pardons(self, round_id: int) -> list[dict[str, Any]]:
        """The round's pardons, oldest first, each with its attendance row, type, justification,
        grantor, time, and the driver's profile and Discord account."""
        self.calls.append(("recorded_pardons", round_id))
        async with get_connection(self.league.db_path) as db:
            return await self.recorded_pardons_on(db, round_id)

    async def recorded_pardons_on(self, db: Any, round_id: int) -> list[dict[str, Any]]:
        """`recorded_pardons` on *db*, a save's own connection."""
        rows = await (await db.execute(
            "SELECT p.attendance_id, p.pardon_type, p.justification, p.granted_by, "
            "p.granted_at, a.driver_profile_id AS driver_profile_id, "
            "d.discord_user_id AS discord_user_id FROM attendance_pardons p "
            "JOIN driver_round_attendance a ON a.id = p.attendance_id "
            "JOIN driver_profiles d ON d.id = a.driver_profile_id "
            "WHERE a.round_id = ? ORDER BY p.id",
            (round_id,),
        )).fetchall()
        return [dict(row) for row in rows]

    async def check_in_read_on(self, db: Any, target: dict[str, Any]) -> list[Any]:
        """The reading of the round's check-in, planned as attendance's own plans it, while the
        league's attendance is on; nothing while it is off."""
        if not self.league.attendance_on:
            return []
        from leaguebot.attendance.services.check_in import check_in_record

        return list(await check_in_record.read_check_in_on(db, target))

    async def pardons_of_on(self, db: Any, round_id: int) -> list[Any]:
        return []

    async def put_back_pardons_on(self, db: Any, round_id: int, saved: Any) -> None:
        return None

    async def recalculation_faults(self, season_id: int, guild: Any) -> list[str]:
        """Attendance's own reading of the channels an amendment's recalculation posts to, a
        cancelled division's included, while the league's attendance is on; none while it is
        off."""
        if not self.league.attendance_on:
            return []
        from leaguebot.attendance.services.scoring import attendance_recompute

        return await attendance_recompute.recalculation_faults(
            self.league.db_path, season_id, guild, self.league.bot,
            drawing=self.league.bot.image_drawing, cancelled_too=True
        )

    async def recalculate_on(self, db: Any, round_id: int, division_id: int,
                             *, rebuild: bool = True) -> None:
        self.calls.append(("recalculate_on", round_id, division_id))
        if self.recalculate_fails is not None:
            raise self.recalculate_fails

    async def post_sheet(self, round_id: int, division_id: int, *,
                         as_text: bool) -> dict[str, Any] | None:
        if not self.league.attendance_on:
            return None
        self.calls.append(("post_sheet", division_id, as_text))
        if self.sheet_fails:
            raise self.sheet_fails.pop(0)
        return self.sheet_posted

    async def record_sheet_on(self, db: Any, division_id: int, posted: Any) -> None:
        if not self.league.attendance_on:
            return
        self.calls.append(("record_sheet", division_id))

    async def sanction_candidates(
        self, subject_round_id: int, division_id: int
    ) -> list[dict[str, Any]]:
        self.subjects.append(subject_round_id)
        if not self.league.attendance_on:
            return []
        if self.candidates_fail is not None:
            raise self.candidates_fail
        return [dict(c) for c in self.candidates if c["driver_profile_id"] not in self.applied]

    async def sanction_warnings(
        self, division_id: int, *, subject_round_id: int, latest_round_id: int, mode: str,
        pardons: Any = (),
    ) -> list[str]:
        self.warnings_asked.append({
            "division_id": division_id, "subject_round_id": subject_round_id,
            "latest_round_id": latest_round_id, "mode": mode, "pardons": list(pardons),
        })
        if not self.league.attendance_on:
            return []
        return list(self.warnings)

    async def enabled(self) -> bool:
        return self.league.attendance_on

    async def apply_sanction(self, round_id: int, division_id: int, candidate: dict[str, Any],
                             actor: Any) -> str | None:
        if not self.league.attendance_on:
            return None
        profile = candidate["driver_profile_id"]
        self.calls.append(("apply_sanction", profile))
        failure = self.apply_fails.pop(profile, None)
        if failure is not None:
            raise failure
        self.applied.add(profile)
        return f"ATTENDANCE_{candidate['sanction']} | driver_profile_id={profile}"

    async def check_sanction(self, round_id: int, division_id: int,
                             candidate: dict[str, Any]) -> None:
        if not self.league.attendance_on:
            return
        profile = candidate["driver_profile_id"]
        self.checks.append(profile)
        failure = self.check_fails.pop(profile, None)
        if failure is not None:
            raise failure

    async def apply_sanction_on(self, db: Any, round_id: int, division_id: int,
                                candidate: dict[str, Any], *,
                                now: datetime) -> dict[str, Any] | None:
        if not self.league.attendance_on:
            return None
        profile = candidate["driver_profile_id"]
        self.calls.append(("apply_sanction", profile))
        failure = self.apply_fails.pop(profile, None)
        if failure is not None:
            raise failure
        self.applied.add(profile)
        revoke, grant = SANCTION_ROLES[candidate["sanction"]]
        roles = None if profile in self.no_roles else {
            "user_id": candidate["driver_user_id"], "revoke": list(revoke), "grant": list(grant),
        }
        return {"line": f"ATTENDANCE_{candidate['sanction']} | driver_profile_id={profile}",
                "roles": roles}

    async def change_sanction_roles(self, user_id: int, profile_id: int, *, revoke: Any,
                                    grant: Any) -> dict[str, Any]:
        self.role_changes.append((profile_id, list(revoke), list(grant)))
        failure = self.roles_fails.pop(profile_id, None)
        if failure is not None:
            raise failure
        return {}

    async def announce_sanction(self, round_id: int, division_id: int, candidate: dict[str, Any],
                                *, as_text: bool) -> None:
        if not self.league.attendance_on:
            return
        profile = candidate["driver_profile_id"]
        self.calls.append(("announce_sanction", profile))
        failure = self.announce_fails.pop(profile, None)
        if failure is not None:
            raise failure

    async def refresh_lineup(self, division_id: int, *, as_text: bool = False) -> None:
        if not self.league.attendance_on:
            return
        self.calls.append(("refresh_lineup", division_id))
        self.lineup_as_text.append(as_text)
        if self.lineup_fails:
            raise self.lineup_fails.pop(0)

    async def sync_hint(self, division_id: int, round_id: int) -> str:
        from leaguebot.attendance.services.sanctions import attendance_sanctions

        return await attendance_sanctions.sync_hint(self.league.db_path, division_id, round_id)


#: The roles a sanction names to take back and to give: an autosack the division's and the
#: team's, an autoreserve the team's swapped for the Reserve team's.
SANCTION_ROLES: dict[str, tuple[tuple[int, ...], tuple[int, ...]]] = {
    "AUTOSACK": ((5501, 5502), ()),
    "AUTORESERVE": ((5502,), (5503,)),
}


def candidate(profile: int, driver: int, sanction: str = "AUTORESERVE",
               other_divisions: tuple[int, ...] = ()) -> dict[str, Any]:
    return {"driver_profile_id": profile, "driver_user_id": driver, "sanction": sanction,
            "other_divisions": list(other_divisions)}


class ReviewLeague:
    """The bot with its queue and attendance hook, its channels, and what they saw; the bot is
    there once `build` has run."""

    def __init__(self, db_path: str, *, attendance: bool, attendance_hook: Any = None) -> None:
        self.db_path = db_path
        self.attendance_on = attendance
        self.events: list[tuple[str, int, int]] = []
        self.attendance = AttendanceDouble(self)
        self.attendance_hook = attendance_hook
        #: The ids of the channels the server created, in order; `create_fails`, an exception,
        #: refuses a creation, and `created_fail_when` is each created channel's `fail_when`.
        self.created: list[int] = []
        self.create_fails: Exception | None = None
        self.created_fail_when: Any = None

    async def build(self) -> None:
        """The league's bot (`league_bot`), its attendance hook `attendance`, or the one
        `attendance_hook` makes where the league was given it, with its channels, server and
        queue."""
        db_path = self.db_path
        if self.attendance_hook is None:
            self.bot = await league_bot(db_path, attendance_hook=self.attendance)
        else:
            self.bot = await league_bot(db_path, attendance_hook_of=self.attendance_hook)
        self.channels = {
            cid: channel(cid, self.events)
            for cid in (RESULTS_CHANNEL, STANDINGS_CHANNEL, SUBMISSION_CHANNEL, VERDICTS_CHANNEL,
                        AMEND_CHANNEL)
        }
        self.channels[RESULTS_CHANNEL].seed(OLD_RESULTS, "provisional results")
        self.channels[STANDINGS_CHANNEL].seed(OLD_STANDINGS, "provisional standings")
        self.channels[SUBMISSION_CHANNEL].seed(PROMPT, "penalty review")
        self.channels[SUBMISSION_CHANNEL].seed(APPROVAL, "approve these penalties?")
        known = {self.bot.log_channel.id: self.bot.log_channel,
                 self.bot.interaction_channel.id: self.bot.interaction_channel}

        def _get(cid: int) -> Any:
            return self.channels.get(cid) or known.get(cid)

        async def _fetch(cid: int) -> Any:
            found = _get(cid)
            if found is None:
                raise http_error(discord.NotFound, status=404, text="Unknown Channel")
            return found

        names = {LIAM: "Liam", MARCO: "Marco"}

        def _member(user_id: int) -> Any:
            if user_id not in names:
                return None
            person = MagicMock(spec=discord.Member)
            person.id = user_id
            person.display_name = names[user_id]
            person.mention = f"<@{user_id}>"
            return person

        guild = MagicMock(spec=discord.Guild)
        guild.id = 12408
        guild.get_channel = MagicMock(side_effect=_get)
        guild.get_member = MagicMock(side_effect=_member)
        guild.fetch_member = AsyncMock(side_effect=lambda uid: _member(uid))
        roles: dict[int, Any] = {}

        def _role(role_id: int) -> Any:
            if role_id not in roles:
                roles[role_id] = MagicMock(spec=discord.Role)
                roles[role_id].id = role_id
            return roles[role_id]

        async def _create(name: str, **kwargs: Any) -> Any:
            if self.create_fails is not None:
                raise self.create_fails
            made = channel(next(_channel_ids), self.events)
            made.name = name
            made.category = kwargs.get("category")
            made.overwrites = kwargs.get("overwrites")
            made.guild = guild
            made.fail_when = self.created_fail_when
            self.channels[made.id] = made
            self.created.append(made.id)
            return made

        guild.get_role = MagicMock(side_effect=_role)
        guild.create_text_channel = AsyncMock(side_effect=_create)
        self.bot.interaction_channel.category = MagicMock(
            name="the interaction channel's category"
        )
        self.guild = guild
        for each in self.channels.values():
            each.guild = guild  # as a real text channel carries its server
        self.bot.get_channel = MagicMock(side_effect=_get)
        self.bot.fetch_channel = AsyncMock(side_effect=_fetch)
        self.bot.get_guild = MagicMock(return_value=guild)
        set_guilds(self.bot, [guild])
        # A round ending cancelled asks for its division's calendar again, only where one was
        # posted: this league posts none, so the division is not found and the job drops out.
        self.bot.season_service.get_divisions = AsyncMock(return_value=[])
        answer_switch(self.bot.module_service, "images", False)
        # A round ending cancelled asks each module's notice, only where that module is on; the
        # notices are not what this league's tests are about, so weather and results answer off.
        answer_switch(self.bot.module_service, "weather", False)
        answer_switch(self.bot.module_service, "results", False)
        answer_switch(self.bot.module_service, "attendance", lambda: self.attendance_on)
        league_queue(self.bot, db_path, now=NOW)

    def channel(self, cid: int) -> Any:
        return self.channels[cid]

    def sent_to(self, cid: int) -> list[int]:
        return [mid for kind, ch, mid in self.events if kind == "send" and ch == cid]

    def deleted_in(self, cid: int) -> list[int]:
        return [mid for kind, ch, mid in self.events if kind == "delete" and ch == cid]

    def log(self) -> str:
        return "\n".join(self.bot.log_channel.sent)

    async def switch_attendance(self, on: bool) -> None:
        self.attendance_on = on
        async with get_connection(self.db_path) as db:
            await db.execute("UPDATE attendance_config SET module_enabled = ?", (int(on),))
            await db.commit()


async def make_db(
    tmp_path: Any, *, attendance: bool, config_name: str | None, round_status: str,
    verdicts_channel: bool, other_division: bool, appeals_prompt: int | None,
) -> str:
    """Division 11 (Pro) of season 1. Its round 3 at Silverstone awaits its report verdicts, the
    review open in its submission channel with its prompt; Liam (101) won its Feature Race and
    Marco (102) came second, the results and the standings posted provisionally. Round 4 is final,
    its standings posted. Division 12 (Am) is another division of the season, where
    *other_division* is set.

    *round_status* is round 3's; the division has its verdicts channel where *verdicts_channel* is
    set; *appeals_prompt* is the appeals prompt the channel records, where one is given (a column
    #439 adds)."""
    db_path = os.path.join(str(tmp_path), "report_approval.db")
    await run_migrations(db_path)
    await seed_server(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status) "
            "VALUES (?, 1, '2026-01-01', 'ACTIVE')",
            (SEASON_ID,),
        )
        divisions = [(DIVISION_ID, "Pro", 1)]
        if other_division:
            divisions.append((OTHER_DIVISION_ID, "Am", 2))
        for division_id, name, tier in divisions:
            await db.execute(
                "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
                "VALUES (?, ?, ?, ?, 555)",
                (division_id, SEASON_ID, name, tier),
            )
        await seed_team_instances(db, DIVISION_ID, 3001)
        for round_id, number, track, status in (
            (ROUND_ID, 3, "Silverstone", round_status),
            (LATER_ROUND_ID, 4, "Spa", "FINAL"),
        ):
            await db.execute(
                "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, "
                "track_name, status) VALUES (?, ?, ?, '2026-02-01T18:00:00+00:00', 'NORMAL', "
                "?, ?)",
                (round_id, DIVISION_ID, number, track, status),
            )
        await db.execute(
            "INSERT INTO division_results_config (division_id, results_channel_id, "
            "standings_channel_id, reserves_in_standings, penalty_channel_id) "
            "VALUES (?, ?, ?, 1, ?)",
            (DIVISION_ID, RESULTS_CHANNEL, STANDINGS_CHANNEL,
             str(VERDICTS_CHANNEL) if verdicts_channel else None),
        )
        session = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status, "
            "config_name) VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE', ?)",
            (ROUND_ID, DIVISION_ID, config_name),
        )
        await record_session_post(
            db, ROUND_ID, DIVISION_ID, "FEATURE_RACE", OLD_RESULTS, message_ids=[OLD_RESULTS]
        )
        for position, (profile, driver, points) in enumerate(
            ((LIAM_PROFILE, LIAM, 25), (MARCO_PROFILE, MARCO, 18)), start=1,
        ):
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
                "VALUES (?, ?, 'ASSIGNED')",
                (profile, str(driver)),
            )
            await db.execute(
                "INSERT INTO race_session_results (session_result_id, driver_user_id, "
                "team_instance_id, finishing_position, outcome, base_time_ms, points_awarded, "
                "driver_profile_id) VALUES (?, ?, 3001, ?, 'CLASSIFIED', ?, ?, ?)",
                (session.lastrowid, driver, position, 3_600_000 + position * 1000, points,
                 profile),
            )
        for round_id, message_id in ((ROUND_ID, OLD_STANDINGS), (LATER_ROUND_ID, None)):
            await db.execute(
                "INSERT INTO driver_standings_snapshots (round_id, division_id, driver_user_id, "
                "standing_position, total_points) VALUES (?, ?, ?, 1, 25)",
                (round_id, DIVISION_ID, LIAM),
            )
            if message_id is not None:
                await db.execute(
                    "INSERT INTO round_standings_posts (round_id, division_id, "
                    "standings_message_id) VALUES (?, ?, ?)",
                    (round_id, DIVISION_ID, message_id),
                )
        await db.execute(
            "INSERT INTO round_submission_channels (round_id, channel_id, created_at, "
            "in_penalty_review, results_posted, prompt_message_id) "
            "VALUES (?, ?, '2026-02-01T20:00:00+00:00', 1, 1, ?)",
            (ROUND_ID, SUBMISSION_CHANNEL, PROMPT),
        )
        await db.execute(
            "INSERT OR REPLACE INTO attendance_config (id, module_enabled) VALUES (1, ?)",
            (int(attendance),),
        )
        await db.execute("CREATE TABLE attendance_recorded (round_id INTEGER, pardons INTEGER)")
        if appeals_prompt is not None:
            await db.execute(
                "UPDATE round_submission_channels SET appeals_prompt_message_id = ?",
                (appeals_prompt,),
            )
        await db.commit()
    return db_path


async def review_league(
    tmp_path: Any, *, attendance: bool = False, config_name: str | None = "Standard",
    round_status: str = "AWAITING_REPORT_VERDICTS", verdicts_channel: bool = True,
    other_division: bool = True, appeals_prompt: int | None = None,
    attendance_hook: Any = None,
) -> ReviewLeague:
    """The league of `make_db`, its bot built with a real queue and the real change types.

    *attendance_hook*, where given, makes attendance's hook from the bot and the database path
    (`league_bot`'s *attendance_hook_of*), so that the change types are registered holding it,
    in place of `AttendanceDouble`."""
    db_path = await make_db(
        tmp_path, attendance=attendance, config_name=config_name, round_status=round_status,
        verdicts_channel=verdicts_channel, other_division=other_division,
        appeals_prompt=appeals_prompt,
    )
    league = ReviewLeague(db_path, attendance=attendance, attendance_hook=attendance_hook)
    await league.build()
    return league


def penalty(driver: int, seconds: int = 5) -> StagedPenalty:
    return StagedPenalty(
        driver_user_id=driver,
        session_type=SessionType.FEATURE_RACE,
        penalty_type="TIME",
        penalty_seconds=seconds,
        description="Corner cutting",
        justification="Turn 4, lap 12",
    )


def pardon() -> StagedPardon:
    return StagedPardon(
        driver_user_id=MARCO, driver_profile_id=MARCO_PROFILE, attendance_id=41,
        pardon_type="NO_RSVP", justification="Told us in advance", grantor_id=77,
    )


async def run_until_done(league: ReviewLeague, job: str) -> None:
    """Run the queue one job at a time until *job* is done, as a stop just after it: the first
    job of that name in the change asked last, not one an earlier change has already finished,
    nor a later one of the same name in the same change (a restart "between two verdicts" stops
    after the first)."""
    for _ in range(40):
        rows = [row for row in await step_rows(league.db_path) if row["name"] == job]
        if rows:
            latest = max(row["change_id"] for row in rows)
            first = next(row for row in rows if row["change_id"] == latest)
            if first["done_at"] is not None:
                return
        await run_queue(league.bot, steps=1)
    raise AssertionError(f"{job} was never done")


async def stopped_at(league: ReviewLeague) -> str | None:
    job = await stopped_job(league.db_path)
    return None if job is None else job["name"]


async def block_queue(league: ReviewLeague, *, lane: str | None = None) -> dict[str, Any]:
    """Ask for a change of the test's own whose one job fails while `holder["fail"]` is set, and
    run the queue, so that the queue is stopped at it. Gives the holder.

    It stops the league lane, or with *lane* a conversation's (`"channel:<id>"`); `"league"` names
    the league's own."""
    from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult, Verdict
    from leaguebot.framework.services.queue.change_types import ChangeType, Step

    holder: dict[str, Any] = {"fail": True}

    async def act(_ctx: Any) -> Any:
        if holder["fail"]:
            raise StepFailedOnDiscord("Missing Access")
        return StepResult()

    async def check(_ctx: Any) -> Any:
        return Verdict.go()

    on_league = lane in (None, "league")
    kind = "test.blocker" if on_league else f"test.blocker:{lane}"
    lanes: dict[str, Any] = {} if on_league else {"lane": lambda _payload: lane}
    register(league.bot, ChangeType(
        kind=kind,
        opening=(PlannedStep("block"),),
        steps={"block": Step("block", StepKind.ACT, act)},
        check=check,
        key=lambda _payload: kind,
        doing=lambda _payload: "Blocking the queue",
        outcome=lambda _ctx: "Unblocked.",
        **lanes,
    ))
    await league.bot.change_queue.ask(
        kind, {}, interaction=member_interaction(league.bot), what="the blocker",
    )
    await run_queue(league.bot)
    job = await stopped_job(league.db_path, lane)
    assert job is not None and job["name"] == "block"
    return holder


async def race_rows(db_path: str) -> dict[int, dict[str, Any]]:
    """Each driver's row of the round's race results: its finishing position, penalties and
    points, by driver."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT driver_user_id, finishing_position, postrace_time_penalties_ms, "
            "appeal_time_penalties_ms, points_awarded FROM race_session_results"
        )
        return {row["driver_user_id"]: dict(row) for row in await cursor.fetchall()}


async def a_round_to_come(db_path: str) -> None:
    """Division 11 (Pro) gains round 5, still to run, so that round 4 is not the division's last
    round, at which no sanction applies (#722)."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, "
            "track_name, status) VALUES (?, ?, 5, '2026-03-15T18:00:00+00:00', 'NORMAL', "
            "'Monza', 'NOT_RUN')",
            (ROUND_TO_COME_ID, DIVISION_ID),
        )
        await db.commit()


def attendance_after_review_of(db_path: str) -> Any:
    """Attendance's own share of a round's review, as the builder hands it to results, over the
    database at *db_path*: for a test that reaches a save of results' directly, which asks
    attendance's part of the round through it."""
    from types import SimpleNamespace

    from leaguebot.attendance.services.hooks.attendance_after_review import AttendanceAfterReview

    return AttendanceAfterReview(SimpleNamespace(db_path=db_path), None)


class WarningAttendance:
    """Attendance's own share of a round's review over the database at *db_path*, as
    `attendance_after_review_of` gives it, but for `sanction_warnings`, which gives back *lines*,
    the warning attendance would draw, and records what it was asked in `asked` (#722): for a test
    of where results places the warning, the projection behind it being attendance's to test."""

    def __init__(self, db_path: str, lines: list[str]) -> None:
        self.inner = attendance_after_review_of(db_path)
        self.lines = list(lines)
        self.asked: list[dict[str, Any]] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)

    async def sanction_warnings(
        self, division_id: int, *, subject_round_id: int, latest_round_id: int, mode: str,
        pardons: Any = (),
    ) -> list[str]:
        self.asked.append({
            "division_id": division_id, "subject_round_id": subject_round_id,
            "latest_round_id": latest_round_id, "mode": mode, "pardons": list(pardons),
        })
        return list(self.lines)


async def snapshot_amendment(db_path: str, round_id: int,
                             session_types: list[SessionType], *,
                             now: datetime | None = None, attendance: Any = None) -> None:
    """Record the round as it stands before an amendment's stage one writes, as stage one does,
    for a test that seeds an amendment past stage one: through `snapshot_before_amendment_on`, on
    a connection opened and committed here. The amendment's half-hour runs from *now*: the wall
    clock where the test hands none, as the snapshot read it before the clock was handed in.
    The round's pardons are asked of *attendance*, attendance's own share of the review where the
    test hands none."""
    from leaguebot.results.services.round_amendment import amendment_writes

    async with get_connection(db_path) as db:
        await amendment_writes.snapshot_before_amendment_on(
            db, round_id, session_types, now=now or datetime.now(timezone.utc),
            attendance=attendance or attendance_after_review_of(db_path),
        )
        await db.commit()


async def amend_stage_one(db_path: str, round_id: int, division_id: int, sessions: list[Any],
                          amended_by: int, bot: Any,
                          display_names: Mapping[int, str] | None = None, *,
                          now: datetime | None = None) -> None:
    """Record an amendment's stage one, as its last paste hands it to the league: the round
    snapshotted, each corrected classification written over it, its points applied and the
    standings recomputed, all in one save; nothing posted.

    Through `amend_round_results_on(db, round_id, division_id, sessions, amended_by,
    display_names)`, on a connection opened and committed here: `results.amend.stage_one` runs it
    in its save. That save waits on nothing but its own connection [ARC-DAT-006], so the
    standings names a full tie is settled by are resolved before it and handed in as
    *display_names*, as the stage approvals hand them to `cascade_recompute_from_round_on`; *bot*
    is not used, and the stage's log line is the change's, not the save's. The amendment's
    half-hour runs from *now*: the wall clock where the test hands none, as stage one read it
    before the clock was handed in. The round's pardons are snapshotted through attendance's own
    share of the review."""
    from leaguebot.results.services.round_amendment import amendment_writes

    async with get_connection(db_path) as db:
        await amendment_writes.amend_round_results_on(
            db, round_id, division_id, sessions, amended_by, display_names,
            now=now or datetime.now(timezone.utc),
            attendance=attendance_after_review_of(db_path),
        )
        await db.commit()


async def revert_amendment(db_path: str, round_id: int,
                           display_names: Mapping[int, str] | None = None, *,
                           attendance: Any = None) -> bool:
    """Put a round back from its amendment's snapshot, as the amendment's lapse and cancel do;
    gives whether there was anything to put back.

    Through `revert_abandoned_amendment_on`, on a connection opened and committed here: the lapse
    and cancel run it inside their `revert` save. That save waits on nothing but its own connection
    [ARC-DAT-006], so the standings names are resolved before it, by a job of their own, and
    handed in as *display_names*, as the stage approvals hand them to
    `cascade_recompute_from_round_on`; none handed, a full tie is settled by user id. The round's
    pardons are put back through *attendance*, attendance's own share of the review where the
    test hands none."""
    from leaguebot.results.services.round_amendment import amendment_writes

    async with get_connection(db_path) as db:
        reverted = await amendment_writes.revert_abandoned_amendment_on(
            db, round_id, display_names,
            attendance=attendance or attendance_after_review_of(db_path),
        )
        await db.commit()
    return bool(reverted)


async def claim_amendment(db_path: str, round_id: int) -> str | None:
    """Take an open amendment's deadline, as a stage's approval does before it writes; gives the
    deadline taken, or None where there was nothing to claim: through `_claim_amendment_on`, on a
    connection opened and committed here."""
    from leaguebot.results.services.round_amendment import amendment_writes

    async with get_connection(db_path) as db:
        claimed = await amendment_writes._claim_amendment_on(db, round_id)
        await db.commit()
    return claimed


async def one(db_path: str, sql: str, *args: Any) -> Any:
    async with get_connection(db_path) as db:
        row = await (await db.execute(sql, args)).fetchone()
    return None if row is None else row[0]


def logged_drivers(line: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The `affected_drivers` of a log entry's `old=` and `new=` values, in that order (#704)."""
    values = {
        part.strip()[:3]: json.loads(part.strip()[4:])
        for part in line.splitlines() if part.strip().startswith(("old=", "new="))
    }
    return values["old"]["affected_drivers"], values["new"]["affected_drivers"]


async def audited(db_path: str, change_type: str) -> list[dict[str, Any]]:
    """The audit entries of *change_type*, oldest first, their values decoded (`audit_rows`)."""
    return [row for row in await audit_rows(db_path) if row["change_type"] == change_type]


async def points_for_the_places(db_path: str) -> None:
    """Season 1's "Standard" scale pays the first two places as round 3's race was seeded, 25 and
    18, and pole 3, so that a penalty that moves a driver moves the points too."""
    async with get_connection(db_path) as db:
        await db.executemany(
            "INSERT INTO season_points_entries (season_id, config_name, session_type, "
            "position, points) VALUES (?, 'Standard', ?, ?, ?)",
            [(SEASON_ID, "FEATURE_RACE", 1, 25), (SEASON_ID, "FEATURE_RACE", 2, 18),
             (SEASON_ID, "FEATURE_QUALIFYING", 1, 3)],
        )
        await db.commit()


async def liam_on_pole(db_path: str) -> None:
    """Round 3 gains its Qualifying, scored by "Standard": Liam alone, first, on 3 points."""
    async with get_connection(db_path) as db:
        session = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status, "
            "config_name) VALUES (?, ?, 'FEATURE_QUALIFYING', 'ACTIVE', 'Standard')",
            (ROUND_ID, DIVISION_ID),
        )
        await db.execute(
            "INSERT INTO qualifying_session_results (session_result_id, driver_user_id, "
            "team_instance_id, finishing_position, best_lap, points_awarded, driver_profile_id) "
            "VALUES (?, ?, 3001, 1, '1:19.000', 3, ?)",
            (session.lastrowid, LIAM, LIAM_PROFILE),
        )
        await db.commit()


async def a_test_driver(db_path: str, profile: int, name: str) -> None:
    """The driver of *profile* is one test mode created, by the test name *name*."""
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE driver_profiles SET is_test_driver = 1, test_display_name = ? WHERE id = ?",
            (name, profile),
        )
        await db.commit()


def as_read(line: str) -> str:
    """*line* as a league reads it: its mentions without the backticks the log channel puts round
    them, and without the rule drawn beneath it."""
    return unruled(line).replace("`<@", "<@").replace(">`", ">")


async def penalty_records(db_path: str) -> list[dict[str, Any]]:
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT * FROM penalty_records ORDER BY id")
        return [dict(row) for row in await cursor.fetchall()]


async def round_status(db_path: str) -> str:
    return await one(db_path, "SELECT status FROM rounds WHERE id = ?", ROUND_ID)


async def changes_of(db_path: str, kind: str) -> list[dict[str, Any]]:
    return [row for row in await change_rows(db_path) if row["kind"] == kind]


def points_fail() -> Any:
    """Every session's points, recalculated, raise as a fault in the bot would."""
    return patch(
        "leaguebot.results.services.points.scoring._apply_points_in_tx",
        new=AsyncMock(side_effect=RuntimeError("the points could not be calculated")),
    )


#: The written heading over a batch of round 3's verdicts, where image generation is off.
HEADING = "**Season 1 Pro Round 3**"


def verdict_headings(league: ReviewLeague) -> list[int]:
    """The messages sent to the verdicts channel that are the written heading, in order."""
    channel = league.channel(VERDICTS_CHANNEL)
    return [
        mid for mid in league.sent_to(VERDICTS_CHANNEL)
        if getattr(channel.messages.get(mid), "content", None) == HEADING
    ]


def appeals_prompts(league: ReviewLeague) -> list[int]:
    return [
        mid for mid, message in league.channel(SUBMISSION_CHANNEL).messages.items()
        if type(message.view).__name__ == "AppealsReviewView"
    ]
