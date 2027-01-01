"""A season in Placements, reviewed and ready to approve, for the tests of its approval on the
change queue (#439, slice 4a; slice 4b extends it with an ongoing season and the cancels).

`season_league(tmp_path, ...)` builds season 3 (id 7), in Placements, on a database built by the
migrations. Pro (tier 1, role 801: lineup 600, calendar 601, standings 602, check-in 603,
attendance 604, forecast 605, results 606, verdicts 607) and Am (tier 2, role 802: 700 to 707
alike) each have rounds 1 to 4, round *n* falling 30 × *n* days after "now". Liam (101) and Marco
(102) are seated at Echo (role 811) in Pro, Conor (103) at Golf (role 812) in Am, each
placement not yet committed. Each division's results and standings channels are set in
`division_results_config`, its check-in and attendance channels in `attendance_division_config`.
The season scores on `Standard`, attached and well ordered. The modules are as asked: results on
and the others off unless said otherwise.

"Now" is the host's clock as the league is built, to the second, and is then pinned as the queue's
clock, `league.clock`, which a test moves on (`league.clock.advance`) while the host's is left where
it is. A review is posted at the queue's clock, as its post job stamps it, and its button is the
view the builder's factory makes (`_approve_view_for`), as the queue's post job attaches it.

The bot is `league_bot`'s: the one the entry point's `build` makes, every service and change type
the builder's (`league_queue`). It reads the enabled modules' leads as the builder has it read
them, attendance's settings through `_attendance`, and a real `SeasonCog` holds the season's setup
in memory. Core's round jobs are a double recording each round's leads armed (`arm_leads`) in
`league.armed`; `run_at_once` reads what it was asked to run at once (`run_lead_now`). The
league's server holds every channel above, the review's channel (610) among them, the roles above
and the three drivers; `absent`, `fetch_fails`, `grant_fails` and `roles_gone` make Discord answer
otherwise.

The press's gates read the league as it stands, its team names, lineups and image configuration
among them, and find nothing wrong with it. The image module's rasteriser is judged again when the
approval runs, through the image module's drawing the builder hands it, which reads
`converter_available` when asked; `season_league` points that at `league.rasteriser_on` when handed
*monkeypatch*.

`post_review` posts a review's ✅ Approve prompt, with the season's fingerprint, in the review's
channel; `press_approve` presses it, answering the backup question under test mode with *backup*.

`ongoing_league(tmp_path, ...)` builds the same season as ongoing, for the cancels of slice 4b:
status ACTIVE, stage ONGOING, both divisions ACTIVE, every placement committed and no setup held
in memory. Pro's round 1 is FINAL (raced 30 days ago), round 2 AWAITING_REPORT_VERDICTS (raced 3
days ago), rounds 3 and 4 NOT_RUN; Am's four rounds are NOT_RUN. Round 3's check-in call stands
in Pro's check-in channel (603) as messages 7001 to 7003 (`CALL_MESSAGES`, recorded in
`rsvp_embed_messages`), Liam having accepted and Marco not answered; Pro's calendar was posted as message 6001 in 601
(`CALENDAR_MESSAGE`). The round jobs' double records each round `cancel_round` or `cancel_rounds` is
handed in `league.unarmed` (`cancel_round`'s keyword arguments with it in `league.unarmed_with`),
and gives the jobs it removed of each (`removed_jobs`); it reads the kinds the modules signed up,
and those they keep for a round called off, as core's own round jobs do. `notes_due` moves Pro's
round 3's moment an hour into the past. A
message id in `league.undeletable` is one Discord refuses to delete. `open_submission` opens a
results submission for a round, its channel standing on the server; `cancel_round` and
`cancel_division` run `/round cancel` and `/division cancel` as admin 77 and press the act's button
on the panel each offers (`press_the_act`), giving the press, or the interaction where the command
refused at once; `cancellation_changes` lists the cancellations asked of the queue.

For `/round amend` on the queue (slice 4b, amendment A), `ongoing_league` also takes the weather
horizons (`horizons`, written to `weather_pipeline_config`) and the phases each round has had
performed (`phases_done`, by round id), and the bot reads the amendment's leads as the builder has
it read them. `amend_round` runs `/round amend` as admin 77 and presses the
Confirm it offered, giving the press; `amendment_changes` lists the amendments asked of the queue;
`accept_session` saves a session's results as the wizard does on accepting them; `posted_forecast`
records a phase's forecast as posted, its message standing in the division's forecast channel.

For a season's end on the queue (slice 5), `ongoing_league` also takes *test_mode*, *signups_open*
and *held* (`season_end_extras`): the members holding their division, team and driver roles, each
role taken back recorded in `league.revoked` and refused for a member in `league.revoke_fails`;
each signing-up driver's signup channel standing on the server (`signup_channel`), recording each
closing notice it is sent in `league.notices` and each lock of it in `league.locked`, refusing as
`league.hold_fails` and `league.lock_fails` say, whichever code posts there; and the window's close
raising `league.close_fails`. `approved_unplaced` adds a driver approved and never placed
(`UNASSIGNED`), holding the driver role. `pending_completion_league` builds the season with every
round final and both divisions finished, results accepted for three rounds; `setup_league` the
season before its placements are confirmed, for the abort. `complete_season`, `cancel_season` and
`abort_season` run the three commands as admin 77 and give the interaction, the last two pressing
the act's button on the panel each offers and giving the press where there was one;
`season_end_changes` lists the season's ends asked of the queue; `seed_season_end` puts one in hand
on the queue, as another request would find it, and `SEASON_END_IN_HAND` holds the refusal of a
request about the season while it is. `wizard_state` reads a driver's signup wizard, and
`wizards_recovered` recovers the wizards as the bot does when it starts, recording what it armed or
asked to expire.
"""
from __future__ import annotations

import json
import os
import weakref
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from leaguebot.attendance.services.hooks.attendance_after_review import AttendanceAfterReview
from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.change_queue import (
    SERVER_ID,
    Clock,
    change_rows,
    followup_edits,
    http_error,
    league_bot,
    league_queue,
    member_interaction,
    restart_queue,
    seed_server,
    set_guilds,
    tier_member,
)
from tests.support.division_roles import make_grantable
from tests.support.review_league import channel
from tests.support.undecorate import undecorate

SEASON_ID = 7
SEASON_NUMBER = 3
PRO, AM = 21, 22
PRO_ROLE, AM_ROLE = 801, 802
ECHO, GOLF = 31, 32
ECHO_ROLE, GOLF_ROLE = 811, 812
LIAM, MARCO, CONOR = 101, 102, 103
#: Seeded only with `extra_drivers`: a test driver at Golf.
TEST_DRIVER = 104
#: The league admin who runs the review and presses Approve.
ADMIN_ID = 77
BOT_USER_ID = 4000
#: The channel the review is read in.
REVIEW_CHANNEL = 610
CONFIG = "Standard"


@dataclass(frozen=True)
class Channels:
    lineup: int
    calendar: int
    standings: int
    checkin: int
    attendance: int
    forecast: int
    results: int
    verdicts: int


def _channels(base: int) -> Channels:
    return Channels(*(base + offset for offset in range(8)))


#: Each division's name, tier, role and channels.
DIVISIONS: dict[int, tuple[str, int, int, Channels]] = {
    PRO: ("Pro", 1, PRO_ROLE, _channels(600)),
    AM: ("Am", 2, AM_ROLE, _channels(700)),
}
#: Each team's division, name, full name and role.
TEAMS = {
    ECHO: (PRO, "Echo", "Echo Racing", ECHO_ROLE),
    GOLF: (AM, "Golf", "Golf GP", GOLF_ROLE),
}
#: Each driver's team and seat.
SEATS = {LIAM: (ECHO, 1), MARCO: (ECHO, 2), CONOR: (GOLF, 1)}
NAMES = {LIAM: "Liam", MARCO: "Marco", CONOR: "Conor", TEST_DRIVER: "Tester",
         ADMIN_ID: "Admin"}


def round_id(division_id: int, number: int) -> int:
    """The id of round *number* of *division_id*: 213 is Pro's round 3."""
    return division_id * 10 + number


def _armed_as(leads: tuple[Any, ...]) -> list[str]:
    """What a round's *leads* arm, as `league.armed` names it: `"cleanups"` where every one is a
    clean-up; otherwise `"weather"` for the forecasts with the result submission, `"forecasts"` for
    forecasts armed without it (which no test expects), `"results"` for the submission alone, then
    `"attendance"` for the check-in. A round handed no lead arms nothing."""
    kinds = {lead.kind for lead in leads}
    if not kinds:
        return []
    if all(lead.clean_up for lead in leads):
        return ["cleanups"]
    armed = []
    if any(kind.startswith("weather_p") for kind in kinds):
        armed.append("weather" if "results" in kinds else "forecasts")
    elif "results" in kinds:
        armed.append("results")
    if any(kind.startswith("rsvp_") for kind in kinds):
        armed.append("attendance")
    return armed


def leads_armed(round_jobs: Any) -> list[dict[str, Any]]:
    """What core's round jobs double was handed to arm (`arm_leads`), call by call: the round
    (``rnd``), its leads (``leads``), ``season_number``, ``division_tier`` and ``now``, whether
    handed by position or by name."""
    names = ("rnd", "leads", "season_number", "division_tier", "now")
    return [{**dict(zip(names, call.args)), **call.kwargs}
            for call in round_jobs.arm_leads.call_args_list]


def run_at_once(round_jobs: Any) -> list[tuple[int, str]]:
    """What core's round jobs double was asked to run at once (`run_lead_now`), in order: the
    round's id and the kind of the lead run."""
    runs = []
    for call in round_jobs.run_lead_now.call_args_list:
        handed = {**dict(zip(("rnd", "lead"), call.args)), **call.kwargs}
        runs.append((handed["rnd"].id, handed["lead"].kind))
    return runs


def profile_id(user_id: int) -> int:
    return user_id - 60


class SeasonLeague:
    """The bot with its queue, cog, server and channels, and what they saw; the bot is there once
    build has run."""

    def __init__(self, db_path: str, now: datetime, *, images: bool) -> None:
        self.db_path = db_path
        self.clock = Clock(now)
        self.events: list[tuple[str, int, int]] = []
        #: Every exception a press raised, as the bot's error handler would have caught it.
        self.errors: list[BaseException] = []
        #: Each round's leads armed (`arm_leads`), by the timed work they arm: (which, the round
        #: ids). `"weather"` is the forecasts with the result submission, `"results"` the
        #: submission alone, `"attendance"` the check-in, and `"cleanups"` a raced round's
        #: clean-ups armed alone (`_armed_as`).
        self.armed: list[tuple[str, list[int]]] = []
        #: The roles each member was granted, in order.
        self.granted: dict[int, list[int]] = {}
        self.absent: set[int] = set()
        self.fetch_fails: dict[int, BaseException] = {}
        self.grant_fails: dict[int, BaseException] = {}
        self.roles_gone: set[int] = set()
        self._role_doubles: dict[int, Any] = {}
        self.arming_fails: BaseException | None = None
        self.rasteriser_on = True
        #: The round ids `round_jobs.cancel_round` and `round_jobs.cancel_rounds` were handed
        #: (`ongoing_league`), in order.
        self.unarmed: list[int] = []
        #: Each round `round_jobs.cancel_round` was handed (`ongoing_league`), with the keyword
        #: arguments it was handed, in order.
        self.unarmed_with: list[tuple[int, dict[str, Any]]] = []
        #: Message ids Discord refuses to delete (`ongoing_league`'s check-in call).
        self.undeletable: set[int] = set()
        #: The channels `remove_channel` took off the server, for `restore_channel`.
        self._removed: dict[int, Any] = {}
        #: Each backup question answered: (the answer, how many changes were asked by then).
        self.backup_answers: list[tuple[str, int]] = []
        #: How long each backup question was given to stand, in seconds, in order.
        self.backup_timeouts: list[float | None] = []
        #: The roles each member holds on the server (`ongoing_league`'s *held*), by user id.
        self.roles_held: dict[int, set[int]] = {}
        #: The roles taken back from each member, in order (slice 5).
        self.revoked: dict[int, list[int]] = {}
        #: The reason Discord's audit log was given for each taking back, by user id, in order.
        self.revoke_reasons: dict[int, list[str | None]] = {}
        #: The reason Discord's audit log was given for each giving, by user id, in order.
        self.grant_reasons: dict[int, list[str | None]] = {}
        #: Members whose roles Discord refuses to take back, and what it raises.
        self.revoke_fails: dict[int, BaseException] = {}
        #: Drivers whose signup channel's closing notice Discord refuses, and what it raises.
        self.hold_fails: dict[int, BaseException] = {}
        #: Drivers whose signup channel Discord refuses to lock, and what it raises.
        self.lock_fails: dict[int, BaseException] = {}
        #: Each closing notice posted in a driver's signup channel: (user id, the notice).
        self.notices: list[tuple[int, str]] = []
        #: Each driver whose signup channel was locked (their typing taken away), in order.
        self.locked: list[int] = []
        #: What the signup window's close raises as it records the window closed, if anything.
        self.close_fails: BaseException | None = None
        self.images_on = images

    async def build(self) -> None:
        """The league's bot (`league_bot`), its server, services, cog and queue."""
        from leaguebot.core.cogs.division_cog import DivisionCog
        from leaguebot.core.cogs.round_cog import RoundCog
        from leaguebot.core.cogs.season_cog import SeasonCog
        from leaguebot.framework.services.switches.module_service import ModuleService

        db_path = self.db_path
        round_jobs = MagicMock()
        round_jobs.arm_leads = MagicMock(side_effect=self._arm_leads)
        self.bot = bot = await league_bot(db_path, round_jobs=round_jobs, real_config=True)
        _keep_the_register(round_jobs, db_path)
        ids = [REVIEW_CHANNEL]
        for _name, _tier, _role, chans in DIVISIONS.values():
            ids += list(vars(chans).values())
        self.channels = {cid: self._recording(channel(cid, self.events)) for cid in ids}
        known = {bot.log_channel.id: bot.log_channel,
                 bot.interaction_channel.id: bot.interaction_channel}

        def _get(cid: int | None) -> Any:
            # No id finds no channel, as `Guild.get_channel(None)` gives None.
            if cid is None:
                return None
            return self.channels.get(int(cid)) or known.get(int(cid))

        async def _fetch(cid: int) -> Any:
            found = _get(cid)
            if found is None:
                raise http_error(discord.NotFound, status=404, text="Unknown Channel")
            return found

        self.guild = guild = MagicMock(spec=discord.Guild)
        guild.id = SERVER_ID
        guild.get_channel = MagicMock(side_effect=_get)
        guild.fetch_channel = AsyncMock(side_effect=_fetch)
        guild.get_role = MagicMock(side_effect=self._role)
        guild.get_member = MagicMock(side_effect=self._member_or_none)
        guild.fetch_member = AsyncMock(side_effect=self._fetch_member)
        guild.me = self._member(BOT_USER_ID)
        for each in self.channels.values():
            each.guild = guild
        bot.user.id = BOT_USER_ID
        bot.get_channel = MagicMock(side_effect=_get)
        bot.fetch_channel = AsyncMock(side_effect=_fetch)
        bot.get_guild = MagicMock(return_value=guild)
        set_guilds(bot, [guild])
        bot.attendance_service.get_config_or_defaults = AsyncMock(side_effect=self._attendance)
        bot.attendance_after_review.check_in_read_on = AttendanceAfterReview(
            bot, MagicMock()
        ).check_in_read_on
        bot.image_config_service.get_config = AsyncMock(return_value=None)
        bot.image_config_service.get_toggles = AsyncMock(return_value={})
        bot.image_validity_service.colour_shortfall = AsyncMock(return_value={})
        self.cog = SeasonCog(bot)
        #: The cogs of `/division` and `/round`, the season's setup being the other's.
        self.division_cog = DivisionCog(bot)
        self.round_cog = RoundCog(bot)
        # The season's cog is this league's own; every other name, the two `/driver` cogs among
        # them, is the bot's own answer.
        real_get_cog = bot.get_cog
        bot.get_cog = MagicMock(
            side_effect=lambda name: self.cog if name == "SeasonCog" else real_get_cog(name)
        )
        league_queue(bot, db_path, now=self.clock)

    # ── The Discord side ────────────────────────────────────────────────────────

    @staticmethod
    def _recording(chan: Any) -> Any:
        """*chan*, its sends' contents kept in `texts` and their files in `files`, refused ones
        left out."""
        chan.texts = []
        chan.files = []
        sending = chan.send.side_effect

        async def _send(content: str = "", **kwargs: Any) -> Any:
            message = await sending(content, **kwargs)
            chan.texts.append(content or "")
            chan.files.append(kwargs.get("file") or kwargs.get("files"))
            return message

        chan.send = AsyncMock(side_effect=_send)
        return chan

    def _role(self, role_id: int) -> Any:
        """The one double of role *role_id*, one the bot can grant, or None where it is gone from
        the server.

        One double per id, so that `role in member.roles` holds as it does for a real
        `discord.Role`, which compares by id."""
        if role_id in self.roles_gone:
            return None
        if role_id not in self._role_doubles:
            role = make_grantable(MagicMock(spec=discord.Role))
            role.id = role_id
            self._role_doubles[role_id] = role
        return self._role_doubles[role_id]

    def _member(self, user_id: int) -> Any:
        person = MagicMock(spec=discord.Member)
        person.id = user_id
        person.display_name = NAMES.get(user_id, str(user_id))
        person.name = person.display_name.lower()
        person.mention = f"<@{user_id}>"
        person.bot = user_id == BOT_USER_ID
        person.roles = [role for role in map(self._role, sorted(self.roles_held.get(user_id, ())))
                        if role is not None]
        person.guild = self.guild

        async def _add_roles(*roles: Any, **kwargs: Any) -> None:
            if user_id in self.grant_fails:
                raise self.grant_fails[user_id]
            self.granted.setdefault(user_id, []).extend(role.id for role in roles)
            self.grant_reasons.setdefault(user_id, []).append(kwargs.get("reason"))

        async def _remove_roles(*roles: Any, **kwargs: Any) -> None:
            if user_id in self.revoke_fails:
                raise self.revoke_fails[user_id]
            taken = [role.id for role in roles]
            self.revoked.setdefault(user_id, []).extend(taken)
            self.revoke_reasons.setdefault(user_id, []).append(kwargs.get("reason"))
            self.roles_held[user_id] = self.roles_held.get(user_id, set()) - set(taken)
            self.events.append(("revoke", user_id, len(taken)))

        person.add_roles = AsyncMock(side_effect=_add_roles)
        person.remove_roles = AsyncMock(side_effect=_remove_roles)
        return person

    def _member_or_none(self, user_id: int) -> Any:
        if user_id in self.absent or user_id in self.fetch_fails:
            return None
        return self._member(user_id)

    async def _fetch_member(self, user_id: int) -> Any:
        if user_id in self.absent:
            raise http_error(discord.NotFound, status=404, text="Unknown Member")
        if user_id in self.fetch_fails:
            raise self.fetch_fails[user_id]
        return self._member(user_id)

    def _arm_leads(self, rnd: Any, leads: Any = (), *_args: Any, **kwargs: Any) -> None:
        """`arm_leads`' double: *rnd*'s *leads* noted as the timed work they arm (`_armed_as`)."""
        if self.arming_fails is not None:
            raise self.arming_fails
        for which in _armed_as(tuple(kwargs.get("leads", leads))):
            self._note(which, [rnd.id])

    def _note(self, which: str, round_ids: list[int]) -> None:
        """*which* noted armed for *round_ids*. A result submission armed for rounds whose
        forecasts are armed already is theirs (`"weather"` arms both), whichever is armed first."""
        if which == "results" and any(
            each == "weather" and set(round_ids) <= set(ids) for each, ids in self.armed
        ):
            return
        if which == "weather":
            self.armed[:] = [(each, ids) for each, ids in self.armed
                             if not (each == "results" and set(ids) <= set(round_ids))]
        self.armed.append((which, round_ids))

    async def _attendance(self) -> Any:
        async with get_connection(self.db_path) as db:
            row = await (await db.execute("SELECT * FROM attendance_config WHERE id = 1")).fetchone()
        return SimpleNamespace(**dict(row))

    # ── What the test reads and changes ─────────────────────────────────────────

    def channel(self, cid: int) -> Any:
        return self.channels[cid]

    @property
    def review_channel(self) -> Any:
        return self.channels[REVIEW_CHANNEL]

    def remove_channel(self, cid: int) -> None:
        """The server no longer holds channel *cid*: it was deleted."""
        self._removed[cid] = self.channels.pop(cid)

    def restore_channel(self, cid: int) -> None:
        """Channel *cid*, removed earlier, is on the server again, as it was."""
        self.channels[cid] = self._removed.pop(cid)

    def texts(self, cid: int) -> list[str]:
        """What channel *cid* was sent, in order, its review's own messages included."""
        return list(self.channels[cid].texts)

    def log(self) -> str:
        return "\n".join(self.bot.log_channel.sent)

    async def switch(self, module: str, on: bool) -> None:
        """Turn *module* (weather, results, attendance, images or signup) on or off."""
        await set_module_flag(self.db_path, module, on)
        if module == "images":
            self.images_on = on

    async def set_test_mode(self, on: bool) -> None:
        await self.write("UPDATE server_configs SET test_mode_active = ?", int(on))

    async def write(self, sql: str, *args: Any) -> None:
        """Write to the database directly, as nothing the bot offers would."""
        async with get_connection(self.db_path) as db:
            await db.execute(sql, args)
            await db.commit()

    async def rows(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        async with get_connection(self.db_path) as db:
            return [dict(r) for r in await (await db.execute(sql, args)).fetchall()]

    async def season(self) -> dict[str, Any]:
        return (await self.rows("SELECT * FROM seasons WHERE id = ?", SEASON_ID))[0]

    async def restart(self) -> None:
        """The bot restarted: the review prompts swept as at start-up, a fresh cog holding
        nothing of the season being set up, which it reads from the database, and the queue
        started afresh."""
        from leaguebot.__main__ import _approve_view_for
        from leaguebot.core.cogs.season_cog import SeasonCog
        from leaguebot.core.services.seasons.season_review_changes import recover_expired_review_prompts

        await recover_expired_review_prompts(
            self.bot, approve_view=_approve_view_for(self.bot), queue=self.bot.change_queue)
        self.cog = SeasonCog(self.bot)
        await restart_queue(self.bot)


async def make_db(tmp_path: Any, now: datetime, *, extra_drivers: bool) -> str:
    """The season of the module docstring, on a database built by the migrations."""
    db_path = os.path.join(str(tmp_path), "season_approval.db")
    await run_migrations(db_path)
    await seed_server(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status, stage) "
            "VALUES (?, ?, ?, 'SETUP', 'PLACEMENTS')",
            (SEASON_ID, SEASON_NUMBER, now.date().isoformat()),
        )
        await db.execute(
            "INSERT OR REPLACE INTO results_module_config (id, module_enabled) VALUES (1, 0)"
        )
        await db.execute(
            "INSERT OR REPLACE INTO attendance_config (id, module_enabled) VALUES (1, 0)"
        )
        cursor = await db.execute(
            "INSERT INTO points_config_store (config_name) VALUES (?)", (CONFIG,)
        )
        for position, points in ((1, 25), (2, 18)):
            await db.execute(
                "INSERT INTO points_config_entries (config_id, session_type, position, points) "
                "VALUES (?, 'FEATURE_RACE', ?, ?)",
                (cursor.lastrowid, position, points),
            )
        await db.execute(
            "INSERT INTO season_points_links (season_id, config_name) VALUES (?, ?)",
            (SEASON_ID, CONFIG),
        )
        for division_id, (name, tier, role, chans) in DIVISIONS.items():
            await db.execute(
                "INSERT INTO divisions (id, season_id, name, mention_role_id, tier, status, "
                "lineup_channel_id, calendar_channel_id, forecast_channel_id) "
                "VALUES (?, ?, ?, ?, ?, 'SETUP', ?, ?, ?)",
                (division_id, SEASON_ID, name, role, tier, chans.lineup, chans.calendar,
                 chans.forecast),
            )
            await db.execute(
                "INSERT INTO division_results_config (division_id, results_channel_id, "
                "standings_channel_id, penalty_channel_id) VALUES (?, ?, ?, ?)",
                (division_id, chans.results, chans.standings, str(chans.verdicts)),
            )
            await db.execute(
                "INSERT INTO attendance_division_config (division_id, rsvp_channel_id, "
                "attendance_channel_id) VALUES (?, ?, ?)",
                (division_id, str(chans.checkin), str(chans.attendance)),
            )
            for number in range(1, 5):
                await db.execute(
                    "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
                    "scheduled_at) VALUES (?, ?, ?, 'NORMAL', 'Silverstone', ?)",
                    (round_id(division_id, number), division_id, number,
                     (now + timedelta(days=30 * number)).astimezone(timezone.utc).isoformat()),
                )
        for team_id, (division_id, name, full_name, role) in TEAMS.items():
            await db.execute(
                "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, "
                "is_reserve) VALUES (?, ?, ?, ?, 3, 0)",
                (team_id, division_id, name, full_name),
            )
            await db.execute(
                "INSERT INTO team_role_configs (team_name, role_id, updated_at) VALUES (?, ?, '2031-03-04T05:06:07+00:00')", (name, role)
            )
        seats = dict(SEATS)
        if extra_drivers:
            seats[TEST_DRIVER] = (GOLF, 2)
        for user_id, (team_id, seat) in seats.items():
            division_id = TEAMS[team_id][0]
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state, "
                "is_test_driver) VALUES (?, ?, 'ASSIGNED', ?)",
                (profile_id(user_id), str(user_id), int(user_id == TEST_DRIVER)),
            )
            await db.execute(
                "INSERT INTO signup_records (created_at, season_id, discord_user_id, server_display_name) "
                "VALUES ('2026-01-01T00:00:00+00:00', ?, ?, ?)",
                (SEASON_ID, str(user_id), NAMES[user_id]),
            )
            cursor = await db.execute(
                "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
                "VALUES (?, ?, ?)",
                (team_id, seat, profile_id(user_id)),
            )
            # Every placement is uncommitted until the approval's save commits it.
            await db.execute(
                "INSERT INTO driver_season_assignments (driver_profile_id, season_id, "
                "division_id, team_seat_id, committed) VALUES (?, ?, ?, ?, 0)",
                (profile_id(user_id), SEASON_ID, division_id, cursor.lastrowid),
            )
        await db.commit()
    return db_path


async def season_league(
    tmp_path: Any, *, weather: bool = False, results: bool = True, attendance: bool = False,
    images: bool = False, test_mode: bool = False, extra_drivers: bool = False,
    monkeypatch: Any = None,
) -> SeasonLeague:
    """The league of the module docstring, its modules and test mode as asked.

    With *monkeypatch*, the image module's `converter_available` answers `league.rasteriser_on`,
    for the drawing's reader of the rasteriser to read; patched before the change types are
    registered, so the reader they are handed reads it.
    """
    now = datetime.now(timezone.utc).replace(microsecond=0)
    db_path = await make_db(tmp_path, now, extra_drivers=extra_drivers)
    holder: dict[str, SeasonLeague] = {}
    if monkeypatch is not None:
        from leaguebot.image.services.render import image_render_service

        monkeypatch.setattr(
            image_render_service, "converter_available",
            lambda *, use_cache=True: holder["league"].rasteriser_on,
        )
    for name, on in (("weather", weather), ("results", results), ("attendance", attendance),
                     ("images", images)):
        await set_module_flag(db_path, name, on)
    league = SeasonLeague(db_path, now, images=images)
    holder["league"] = league
    await league.build()
    await league.set_test_mode(test_mode)
    return league


# ---------------------------------------------------------------------------
# The review and the press
# ---------------------------------------------------------------------------


@dataclass
class Review:
    """A `/season placements-review` report and its ✅ Approve prompt, standing in channel 610."""

    view: Any
    prompt: Any
    report: list[Any] = field(default_factory=list)
    pressed: list[Any] = field(default_factory=list)


async def post_review(league: SeasonLeague) -> Review:
    """Post a review's report and its ✅ Approve prompt, the builder's view of it, and record the
    prompt as the review's post job records it: its row, with the report's ids and the evidence the
    season's fingerprint gives, posted at the queue's clock."""
    from leaguebot.__main__ import _approve_view_for
    from tests.support.review_workflows import take_season_fingerprint
    from tests.support.review_prompts import store_review_prompt

    view = _approve_view_for(league.bot)({"view": "approve", "reviewer_id": ADMIN_ID})
    report = [await league.review_channel.send("📋 Season 3 placements review")]
    prompt = await league.review_channel.send("Approve these placements?", view=view)
    evidence = (
        await take_season_fingerprint(league.bot, league.db_path, SEASON_ID)
    ).areas
    async with get_connection(league.db_path) as db:
        await store_review_prompt(
            db, season_id=SEASON_ID, channel_id=REVIEW_CHANNEL, message_id=prompt.id,
            reviewer_id=ADMIN_ID, posted_at=league.clock.now.isoformat(),
            report_message_ids=[message.id for message in report], evidence=evidence,
            verb="approved",
        )
        await db.commit()
    return Review(view=view, prompt=prompt, report=report)


async def press_approve(league: SeasonLeague, review: Review | None = None, *,
                        backup: str | None = None, user: Any = None) -> Any:
    """Press ✅ Approve on *review*, or on one posted for the purpose; the queue is not run.

    The press is an interaction of its own in the review's channel, a league admin's (user 77)
    unless *user*; it is returned, its reply read through `reply`. Under test mode the backup
    question is answered *backup* ("save", "skip" or "cancel"; "skip" where None), each answer
    recorded in `league.backup_answers` with how many approvals had been asked by then, and the
    time the question was given to stand in `league.backup_timeouts`. Only approvals are counted,
    since the note that the question is open is asked in the background and may land first.
    """
    from leaguebot.framework.utils.league_server import LeagueView

    review = review or await post_review(league)
    press = member_interaction(league.bot, user=user or tier_member("admin", member_id=ADMIN_ID))
    press.channel_id = REVIEW_CHANNEL
    press.channel = league.review_channel
    press.guild = league.guild
    press.message = review.prompt
    press.command = None

    async def _answer(view: Any) -> bool:
        view.answer = backup or "skip"
        league.backup_answers.append((view.answer, len(await approval_changes(league))))
        league.backup_timeouts.append(view.timeout)
        return False

    # The backup question is the one view the press waits on.
    with patch.object(LeagueView, "wait", _answer):
        try:
            await review.view.approve.callback(press)
        except Exception as error:  # noqa: BLE001 — as the bot's error handler would catch it
            league.errors.append(error)
    review.pressed.append(press)
    return press


def _content(call: Any) -> str:
    return str(call.args[0]) if call.args else str(call.kwargs.get("content", ""))


def reply(press: Any) -> str:
    """Everything the presser was told, in the order of its kinds: the response, the follow-ups,
    then the edits of the acknowledgement, whether the response or, for a deferred press, the
    follow-up that took its place."""
    parts = [_content(c) for c in press.response.send_message.await_args_list]
    parts += [_content(c) for c in press.followup.send.await_args_list]
    parts += [_content(c) for c in press.edit_original_response.await_args_list]
    parts += followup_edits(press)
    return "\n".join(part for part in parts if part)


async def approval_changes(league: SeasonLeague) -> list[dict[str, Any]]:
    """Every season approval asked of the queue, in the order asked."""
    from leaguebot.core.services.seasons.season_approval_change import KIND

    return [row for row in await change_rows(league.db_path) if row["kind"] == KIND]


def fingerprints_taken(monkeypatch: Any, change_module: Any) -> list[dict[str, Any]]:
    """Every fingerprint taken is of one fixed season, so a review's evidence always matches the
    season as its change finds it; each one *change_module*'s check takes is recorded, its
    arguments by name (`season_id`, `drawing` and the rest) and by place (`args`)."""
    from leaguebot.core.services.seasons import season_fingerprint_service as sfs

    taken: list[dict[str, Any]] = []

    async def _fixed(*_args: Any, **_kwargs: Any) -> Any:
        return sfs.SeasonFingerprint({"season": "as reviewed"})

    async def _recorded(*args: Any, **kwargs: Any) -> Any:
        taken.append({"args": args, **kwargs})
        return await _fixed()

    monkeypatch.setattr(sfs, "take_fingerprint", _fixed)
    monkeypatch.setattr(change_module, "take_fingerprint", _recorded)
    return taken


async def set_module_flag(db_path: str, name: str, on: bool) -> None:
    """Turn module *name* on or off as `/module enable|disable` leaves its flag, written here on
    the league's database: each module's switch is its own change in the bot, whose save is what
    writes the flag, and the module service only reads them (#283). Weather's and signup's flags
    are their columns on `server_configs`; results', attendance's and images' are their own
    tables' rows, written where none stands."""
    async with get_connection(db_path) as db:
        if name in ("weather", "signup"):
            await db.execute(
                f"UPDATE server_configs SET {name}_module_enabled = ?", (int(on),)
            )
        else:
            table = {"results": "results_module_config", "attendance": "attendance_config",
                     "images": "image_config"}[name]
            await db.execute(
                f"INSERT INTO {table} (id, module_enabled) VALUES (1, ?) "
                "ON CONFLICT(id) DO UPDATE SET module_enabled = excluded.module_enabled",
                (int(on),),
            )
        await db.commit()


#: The kind of a season's mid-season placements confirmation on the change queue (slice 8).
PLACEMENTS_CONFIRM_KIND = "season.placements.confirm"


async def placing_league(
    tmp_path: Any, *, results: bool = True, attendance: bool = False, images: bool = False,
    extra_drivers: bool = False, monkeypatch: Any = None,
) -> SeasonLeague:
    """The season of the module docstring placing drivers mid-season (#439, slice 8, Part B).

    Season 3 is ongoing, placements: its divisions active and their rounds not run. Liam's
    placement at Echo in Pro is committed; Marco's beside him and Conor's at Golf in Am were
    made by a mid-season window and are not yet committed (with *extra_drivers*, the test driver's
    at Golf too)."""
    league = await season_league(tmp_path, results=results, attendance=attendance,
                                 images=images, extra_drivers=extra_drivers,
                                 monkeypatch=monkeypatch)
    await league.write(
        "UPDATE seasons SET status = 'ACTIVE', stage = 'ONGOING' WHERE id = ?", SEASON_ID
    )
    await league.write("UPDATE seasons SET stage = 'ONGOING_PLACEMENTS' WHERE id = ?", SEASON_ID)
    await league.write("UPDATE divisions SET status = 'ACTIVE' WHERE season_id = ?", SEASON_ID)
    await league.write("UPDATE rounds SET status = 'NOT_RUN'")
    await league.write("UPDATE driver_season_assignments SET committed = 1 "
                       "WHERE driver_profile_id = ?", profile_id(LIAM))
    if hasattr(league.cog, "_pending"):  # no setup held once approved, while the cog holds one
        league.cog._pending = {}
    return league


async def post_mid_season_review(league: SeasonLeague) -> Review:
    """Post a mid-season `/season placements-review` report and its ✅ Confirm placements
    prompt in channel 610, recorded as `post_review` records an approval's."""
    from leaguebot.__main__ import _approve_view_for
    from tests.support.review_workflows import take_season_fingerprint
    from tests.support.review_prompts import store_review_prompt

    view = _approve_view_for(league.bot)({"view": "mid_season", "reviewer_id": ADMIN_ID})
    report = [await league.review_channel.send("📋 Season 3 mid-season placements review")]
    prompt = await league.review_channel.send("Confirm these placements?", view=view)
    evidence = (
        await take_season_fingerprint(league.bot, league.db_path, SEASON_ID)
    ).areas
    async with get_connection(league.db_path) as db:
        await store_review_prompt(
            db, season_id=SEASON_ID, channel_id=REVIEW_CHANNEL, message_id=prompt.id,
            reviewer_id=ADMIN_ID, posted_at=league.clock.now.isoformat(),
            report_message_ids=[message.id for message in report], evidence=evidence,
            verb="confirmed",
        )
        await db.commit()
    return Review(view=view, prompt=prompt, report=report)


#: The kind of a season's configuration confirmation on the change queue (#283, S15d).
CONFIGURATION_CONFIRM_KIND = "season.configuration.confirm"
#: The league's base role, stored by `configuring_league` with *signup*.
BASE_ROLE = 819


async def configuring_league(
    tmp_path: Any, *, signup: bool = False, test_mode: bool = False, monkeypatch: Any = None,
) -> SeasonLeague:
    """`season_league`'s season 3 before its configuration is confirmed: status SETUP, stage
    Configuration, the results module on with its points configuration attached, no other module
    on, test mode as *test_mode*. With *signup*, the signup module on, its signup channel 620
    set and on the server (`signup_channel_set`), and the league's base role (819) and driver
    role (820) stored, both on the server and the driver role one the bot can grant."""
    league = await season_league(tmp_path, test_mode=test_mode, monkeypatch=monkeypatch)
    await league.write("UPDATE seasons SET stage = 'CONFIGURATION' WHERE id = ?", SEASON_ID)
    if signup:
        await signup_channel_set(league)
        await league.write(
            "UPDATE server_configs SET base_role_id = ?, driver_role_id = ?",
            BASE_ROLE, DRIVER_ROLE,
        )
    return league


async def signup_channel_set(league: SeasonLeague) -> None:
    """Turn the signup module on with its signup channel (620) set, standing on the server with
    every permission the bot needs there; `league.remove_channel(SIGNUP_CHANNEL)` deletes it."""
    await league.switch("signup", True)
    await league.write(
        "INSERT OR REPLACE INTO signup_module_config (id, signup_channel_id) VALUES (1, ?)",
        SIGNUP_CHANNEL,
    )
    signup = league._recording(channel(SIGNUP_CHANNEL, league.events))
    signup.guild = league.guild
    league.channels[SIGNUP_CHANNEL] = signup


async def post_config_review(league: SeasonLeague) -> Review:
    """Post a `/season config-review` report and its ✅ Confirm configuration prompt in channel
    610, by the admin (77), recorded as `post_review` records an approval's."""
    from leaguebot.__main__ import _approve_view_for
    from tests.support.review_workflows import take_season_fingerprint
    from tests.support.review_prompts import store_review_prompt

    view = _approve_view_for(league.bot)({"view": "configuration", "reviewer_id": ADMIN_ID})
    report = [await league.review_channel.send("📋 Season 3 configuration review")]
    prompt = await league.review_channel.send("Do you confirm this season's configuration?",
                                              view=view)
    evidence = (
        await take_season_fingerprint(league.bot, league.db_path, SEASON_ID)
    ).areas
    async with get_connection(league.db_path) as db:
        await store_review_prompt(
            db, season_id=SEASON_ID, channel_id=REVIEW_CHANNEL, message_id=prompt.id,
            reviewer_id=ADMIN_ID, posted_at=league.clock.now.isoformat(),
            report_message_ids=[message.id for message in report], evidence=evidence,
            review="/season config-review", verb="confirmed",
        )
        await db.commit()
    return Review(view=view, prompt=prompt, report=report)


# ---------------------------------------------------------------------------
# An ongoing season, and its cancels (slice 4b)
# ---------------------------------------------------------------------------

#: Pro's round 3's check-in call: the call, its last notice and its distribution announcement.
CALL_MESSAGES = (7001, 7002, 7003)
#: The last notice and the reserve announcement of that call where `long_check_in_posts` has made
#: each stand in two messages.
LONG_LAST_NOTICE, LONG_ANNOUNCEMENT = (7002, 7012), (7003, 7013)
#: The message Pro's calendar was last posted as, in channel 601.
CALENDAR_MESSAGE = 6001
#: The channel `open_submission` records a round's results submission in.
SUBMISSION_CHANNEL = 690
#: The kinds of a round's and a division's cancellation on the change queue.
ROUND_CANCEL_KIND = "season.round.cancel"
DIVISION_CANCEL_KIND = "season.division.cancel"


async def ongoing_league(
    tmp_path: Any, *, weather: bool = False, results: bool = True, attendance: bool = False,
    images: bool = False, horizons: tuple[int, int, int] | None = None,
    phases_done: dict[int, tuple[int, ...]] | None = None, test_mode: bool = False,
    signups_open: bool = False, held: bool = False,
) -> SeasonLeague:
    """The ongoing season of the module docstring, its modules as asked.

    *horizons*, where given, are the league's weather horizons (phase 1 days, phase 2 days,
    phase 3 hours); *phases_done* marks, for each round id, the phases already performed.
    *test_mode*, *signups_open* and *held* are `season_end_extras`'."""
    league = await season_league(tmp_path, weather=weather, results=results,
                                 attendance=attendance, images=images, extra_drivers=test_mode)
    now = league.clock.now
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE seasons SET status = 'ACTIVE', stage = 'ONGOING' WHERE id = ?", (SEASON_ID,)
        )
        await db.execute("UPDATE divisions SET status = 'ACTIVE' WHERE season_id = ?",
                         (SEASON_ID,))
        await db.execute("UPDATE driver_season_assignments SET committed = 1")
        await db.execute("UPDATE rounds SET status = 'NOT_RUN'")
        for number, status, when in ((1, "FINAL", now - timedelta(days=30)),
                                     (2, "AWAITING_REPORT_VERDICTS", now - timedelta(days=3))):
            await db.execute(
                "UPDATE rounds SET status = ?, scheduled_at = ? WHERE id = ?",
                (status, when.astimezone(timezone.utc).isoformat(), round_id(PRO, number)),
            )
        call, notice, distribution = CALL_MESSAGES
        await db.execute(
            "INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id, "
            "posted_at, last_notice_msg_ids, distribution_msg_ids) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (round_id(PRO, 3), PRO, str(call), str(DIVISIONS[PRO][3].checkin), now.isoformat(),
             json.dumps([notice]), json.dumps([distribution])),
        )
        for user_id, answer in ((LIAM, "ACCEPTED"), (MARCO, "NO_RSVP")):
            await db.execute(
                "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
                "rsvp_status, seat_kind) VALUES (?, ?, ?, ?, 'FULL_TIME')",
                (round_id(PRO, 3), PRO, profile_id(user_id), answer),
            )
        await db.execute("UPDATE divisions SET calendar_message_ids = ? WHERE id = ?",
                         (json.dumps([CALENDAR_MESSAGE]), PRO))
        if horizons is not None:
            await db.execute(
                "INSERT OR REPLACE INTO weather_pipeline_config "
                "(id, phase_1_days, phase_2_days, phase_3_hours) VALUES (1, ?, ?, ?)",
                horizons,
            )
        for rid, phases in (phases_done or {}).items():
            for phase in phases:
                await db.execute(_PHASE_DONE[phase], (rid,))
        await db.commit()

    from leaguebot.attendance.services.check_in.attendance_config_service import AttendanceService

    league.bot.attendance_service.get_embed_message = AttendanceService(
        league.db_path
    ).get_embed_message
    def _cancel_round(rid: int, **kwargs: Any) -> list[str]:
        league.unarmed.append(rid)
        league.unarmed_with.append((rid, kwargs))
        return removed_jobs(rid)

    def _cancel_rounds(round_ids: Any, **_kwargs: Any) -> dict[int, list[str]]:
        league.unarmed.extend(round_ids)
        return {rid: removed_jobs(rid) for rid in round_ids}

    league.bot.round_jobs.cancel_round = MagicMock(side_effect=_cancel_round)
    league.bot.round_jobs.cancel_rounds = MagicMock(side_effect=_cancel_rounds)
    if hasattr(league.cog, "_pending"):  # no setup held once approved, while the cog holds one
        league.cog._pending = {}
    league.channel(DIVISIONS[PRO][3].calendar).seed(CALENDAR_MESSAGE, "Pro's calendar")
    checkin = league.channel(DIVISIONS[PRO][3].checkin)
    for message_id in CALL_MESSAGES:
        checkin.seed(message_id, "Round 3 check-in")
        _refusing_delete(league, checkin.messages[message_id])
    await season_end_extras(league, tmp_path, test_mode=test_mode, signups_open=signups_open,
                            held=held)
    return league


async def run_attendance_channel_command(league: SeasonLeague, which: str, channel_id: int) -> Any:
    """Run `/attendance channel rsvp` or `/attendance channel attendance` (*which*) for Pro with
    channel *channel_id*, as the league manager Alex, through the command's body on the league's
    builder-built bot; the queue is not run. Gives Alex's interaction."""
    from leaguebot.attendance.cogs.attendance_cog import AttendanceCog

    command = {"rsvp": AttendanceCog.channel_rsvp,
               "attendance": AttendanceCog.channel_attendance}[which]
    cog = AttendanceCog.__new__(AttendanceCog)
    cog.bot = league.bot
    interaction = member_interaction(league.bot)
    interaction.guild = league.guild
    interaction.command = SimpleNamespace(qualified_name=f"attendance channel {which}")
    interaction.user.display_name = "Alex"
    await undecorate(command)(cog, interaction, "Pro", league.channel(channel_id))
    return interaction


async def run_division_channel_command(
    league: SeasonLeague, cog_class: Any, command: Any, name: str, channel_id: int,
) -> Any:
    """Run the division channel command *command*, of *cog_class* and named *name* as Discord
    gives it (`division lineup-channel`, `weather channel`), for Pro with channel *channel_id*,
    as the league manager Alex, through the command's body on the league's builder-built bot;
    the queue is not run. Gives Alex's interaction."""
    cog = cog_class.__new__(cog_class)
    cog.bot = league.bot
    interaction = member_interaction(league.bot)
    interaction.guild = league.guild
    interaction.command = SimpleNamespace(qualified_name=name)
    interaction.user.display_name = "Alex"
    await undecorate(command)(cog, interaction, "Pro", league.channel(channel_id))
    return interaction


def attendance_from_the_database(league: SeasonLeague) -> None:
    """The league's attendance service reading its configuration from the database, in place of
    the league's stub, and held by the check-in's change types: the builder's own service with
    the stub dropped, which its change types already hold."""
    vars(league.bot.attendance_service).pop("get_config_or_defaults", None)


def _keep_the_register(round_jobs: Any, db_path: str) -> None:
    """Give the round jobs' double the register of round kinds the modules signed up with it as
    the bot was built (`RoundJobs.sign_up_kinds`), read through `kinds` and `kept_kinds` as core's
    own round jobs give it: each signing-up is replayed, with its marks, into a real register over
    a bare scheduler, so a cancellation reads the kinds the modules really sign up (#757)."""
    from leaguebot.core.services.rounds.round_jobs import RoundJobs

    register = RoundJobs(MagicMock(), db_path)
    for call in round_jobs.sign_up_kinds.call_args_list:
        register.sign_up_kinds(*call.args, **call.kwargs)
    type(round_jobs).kinds = property(lambda _self: register.kinds)
    type(round_jobs).kept_kinds = property(lambda _self: register.kept_kinds)


async def call_posted(league: SeasonLeague, division: int, number: int) -> None:
    """*division*'s round *number*'s check-in call stands in its check-in channel: a cancellation
    now tells its check-in channel at once, the call being replaced (#757); a round whose call is
    not posted is told at its call's moment instead."""
    rid = round_id(division, number)
    await league.write(
        "INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id, "
        "posted_at) VALUES (?, ?, ?, ?, ?)",
        rid, division, str(8000 + rid), str(DIVISIONS[division][3].checkin),
        league.clock.now.isoformat(),
    )


#: A raced round's check-in call, last notice and distribution announcement, for
#: `whole_call_posted`.
RACED_CALL = (7201, 7202, 7203)


async def whole_call_posted(
    league: SeasonLeague, round_: int, messages: tuple[int, int, int]
) -> None:
    """Pro's round *round_* has its check-in call, its last notice and its distribution
    announcement standing in Pro's check-in channel as *messages*, in that order, and recorded,
    Liam having accepted; Discord refuses to delete one while its id is in
    `league.undeletable`."""
    checkin = league.channel(DIVISIONS[PRO][3].checkin)
    call, notice, distribution = messages
    await league.write(
        "INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id, "
        "posted_at, last_notice_msg_ids, distribution_msg_ids) VALUES (?, ?, ?, ?, ?, ?, ?)",
        round_, PRO, str(call), str(checkin.id), league.clock.now.isoformat(),
        json.dumps([notice]), json.dumps([distribution]),
    )
    await league.write(
        "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
        "rsvp_status, seat_kind) VALUES (?, ?, ?, 'ACCEPTED', 'FULL_TIME')",
        round_, PRO, profile_id(LIAM),
    )
    for message_id in messages:
        checkin.seed(message_id, "check-in")
        _refusing_delete(league, checkin.messages[message_id])


async def long_check_in_posts(league: SeasonLeague) -> tuple[int, ...]:
    """The last notice and the reserve announcement of Pro's round 3 were each too long for one
    message: a second message of each (`LONG_LAST_NOTICE`, `LONG_ANNOUNCEMENT`) stands in Pro's
    check-in channel beside the first, and the call records both. Discord refuses to delete one
    while its id is in `league.undeletable`. Gives the ids of all five messages of the check-in,
    the call's first."""
    checkin = league.channel(DIVISIONS[PRO][3].checkin)
    for post in (LONG_LAST_NOTICE, LONG_ANNOUNCEMENT):
        checkin.seed(post[1], "Round 3 check-in, continued")
        _refusing_delete(league, checkin.messages[post[1]])
    await league.write(
        "UPDATE rsvp_embed_messages SET last_notice_msg_ids = ?, distribution_msg_ids = ? "
        "WHERE round_id = ?",
        json.dumps(LONG_LAST_NOTICE), json.dumps(LONG_ANNOUNCEMENT), round_id(PRO, 3),
    )
    return (CALL_MESSAGES[0], *LONG_LAST_NOTICE, *LONG_ANNOUNCEMENT)


#: The first of the drivers `seat_many` seats: an id as long as Discord's own.
MANY = 900000000000000001


async def seat_many(
    league: SeasonLeague, count: int, *, team: int, round_: int, answer: str,
    accepted_at: str | None = None, attended: bool | None = None, kind: str = "FULL_TIME",
) -> list[int]:
    """*count* test drivers, `Test Driver 1` onwards, seated in Pro's team *team* with their
    placements committed, each with a row of round *round_*: their *answer* to its check-in,
    given at *accepted_at*, the seat *kind* they held and whether they *attended*, None where it
    is not raced yet. Gives their Discord ids, in the order seated."""
    users = [MANY + index for index in range(count)]
    async with get_connection(league.db_path) as db:
        for index, user_id in enumerate(users):
            profile = 1000 + index
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state, "
                "is_test_driver, test_display_name) VALUES (?, ?, 'ASSIGNED', 1, ?)",
                (profile, str(user_id), f"Test Driver {index + 1}"),
            )
            seat = await db.execute(
                "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
                "VALUES (?, ?, ?)", (team, 10 + index, profile),
            )
            await db.execute(
                "INSERT INTO driver_season_assignments (driver_profile_id, season_id, "
                "division_id, team_seat_id, committed) VALUES (?, ?, ?, ?, 1)",
                (profile, SEASON_ID, PRO, seat.lastrowid),
            )
            await db.execute(
                "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
                "rsvp_status, accepted_at, attended, seat_kind) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (round_, PRO, profile, answer, accepted_at, attended, kind),
            )
        await db.commit()
    return users


async def notes_due(league: SeasonLeague) -> None:
    """Pro's round 3's moment, and with it its results submission's, passed an hour ago: a
    cancellation now finds its start already gone by, so results' notes are due at once (#757)."""
    await league.write(
        "UPDATE rounds SET scheduled_at = ? WHERE id = ?",
        (league.clock.now - timedelta(hours=1)).astimezone(timezone.utc).isoformat(),
        round_id(PRO, 3),
    )


#: Each division's round 1 standings and live attendance sheet, as `tables_posted` leaves them.
STANDINGS_POSTED = {PRO: 9101, AM: 9201}
SHEET_POSTED = {PRO: 9102, AM: 9202}


async def tables_posted(league: SeasonLeague, division: int = PRO) -> None:
    """*division*'s round 1 is final, raced and scored, and both its tables stand: its Feature
    Race's results (Pro: Liam first on 25 points, Marco second on 18; Am: Conor first on 25), its
    standings in its standings channel as `STANDINGS_POSTED[division]`, each of its drivers holding
    3 attendance points after it, and its attendance sheet in its attendance channel as
    `SHEET_POSTED[division]`, recorded as its live sheet. A cancellation now posts both again
    (#814)."""
    from leaguebot.results.services.publishing.results_post_service import (
        set_standings_message_id_on,
    )

    rid = round_id(division, 1)
    drivers = [user_id for user_id, (team, _seat) in SEATS.items() if TEAMS[team][0] == division]
    channels = DIVISIONS[division][3]
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE rounds SET status = 'FINAL' WHERE id = ?", (rid,))
        await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status, "
            "config_name, submitted_by, submitted_at) "
            "VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE', ?, ?, ?)",
            (rid, division, CONFIG, ADMIN_ID, league.clock.now.isoformat()),
        )
        for position, user_id in enumerate(drivers, start=1):
            await db.execute(
                "INSERT INTO driver_standings_snapshots (round_id, division_id, "
                "driver_user_id, driver_profile_id, standing_position, total_points) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (rid, division, user_id, profile_id(user_id), position, (25, 18)[position - 1]),
            )
            await db.execute(
                "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
                "rsvp_status, attended, total_points_after, seat_kind) VALUES (?, ?, ?, 'NO_RSVP', 1, 3, 'FULL_TIME')",
                (rid, division, profile_id(user_id)),
            )
        await set_standings_message_id_on(
            db, division, rid, STANDINGS_POSTED[division],
            message_ids=f"[{STANDINGS_POSTED[division]}]", channel_id=channels.standings,
        )
        await db.execute(
            "UPDATE attendance_division_config SET attendance_message_ids = ? "
            "WHERE division_id = ?", (json.dumps([SHEET_POSTED[division]]), division),
        )
        await db.commit()
    league.channel(channels.standings).seed(STANDINGS_POSTED[division], "round 1 standings")
    league.channel(channels.attendance).seed(SHEET_POSTED[division], "attendance sheet")


#: Each division's opening classification, the drivers' picture then the constructors', as
#: `opening_posts_up` leaves it.
OPENING_POSTED = {PRO: (9103, 9104), AM: (9203, 9204)}


async def opening_posts_up(league: SeasonLeague, division: int = PRO) -> None:
    """No round of *division* is raced yet, and the opening posts its approval made still stand:
    its rounds 1 and 2 are yet to run, its opening classification stands in its standings channel
    as the two pictures `OPENING_POSTED[division]`, and its opening attendance sheet in its
    attendance channel as `SHEET_POSTED[division]`, recorded as its live sheet. A cancellation
    posts both again (#930)."""
    from leaguebot.core.models.classification_occasion import ClassificationOccasion
    from leaguebot.results.services.publishing.results_post_service import (
        STANDINGS_CONSTRUCTORS,
        STANDINGS_DRIVERS,
        set_classification_message_id_on,
    )

    channels = DIVISIONS[division][3]
    async with get_connection(league.db_path) as db:
        for number in (1, 2):
            when = league.clock.now + timedelta(days=10 * number)
            await db.execute(
                "UPDATE rounds SET status = 'NOT_RUN', scheduled_at = ? WHERE id = ?",
                (when.astimezone(timezone.utc).isoformat(), round_id(division, number)),
            )
        for championship, message_id in zip(
            (STANDINGS_DRIVERS, STANDINGS_CONSTRUCTORS), OPENING_POSTED[division]
        ):
            await set_classification_message_id_on(
                db, division, ClassificationOccasion.SEASON_OPENING, message_id, championship,
                message_ids=f"[{message_id}]", channel_id=channels.standings,
            )
        await db.execute(
            "UPDATE attendance_division_config SET attendance_message_ids = ? "
            "WHERE division_id = ?", (json.dumps([SHEET_POSTED[division]]), division),
        )
        await db.commit()
    for message_id in OPENING_POSTED[division]:
        league.channel(channels.standings).seed(message_id, "opening classification")
    league.channel(channels.attendance).seed(SHEET_POSTED[division], "opening attendance sheet")


def removed_jobs(rid: int) -> list[str]:
    """The jobs `ongoing_league`'s round jobs' double says it removed of round *rid*: its results
    submission and its two clean-ups, as a cancellation's removal of its timed work gives them."""
    return [f"results_id{rid}", f"cleanup_id{rid}", f"rsvp_cleanup_id{rid}"]


def _refusing_delete(league: SeasonLeague, message: Any) -> None:
    """*message*'s deletion refused while its id is in `league.undeletable`."""
    deleting = message.delete.side_effect

    async def _delete(*args: Any, **kwargs: Any) -> None:
        if message.id in league.undeletable:
            raise http_error(discord.Forbidden, status=403, text="Missing Permissions")
        await deleting(*args, **kwargs)

    message.delete = AsyncMock(side_effect=_delete)


async def open_submission(league: SeasonLeague, round_: int, *,
                          channel_id: int = SUBMISSION_CHANNEL) -> None:
    """A results submission for round *round_* stands open, in *channel_id*
    (`SUBMISSION_CHANNEL` unless said otherwise), which stands on the league's server; Discord
    refuses to delete the channel while its `delete_fails` is set."""
    await league.write(
        "INSERT INTO round_submission_channels (round_id, channel_id, created_at, closed) "
        "VALUES (?, ?, ?, 0)",
        round_, channel_id, league.clock.now.isoformat(),
    )
    if channel_id not in league.channels:
        submission = league._recording(channel(channel_id, league.events))
        submission.guild = league.guild
        league.channels[channel_id] = submission


#: The message id a picker planted by `plant_picker` is recorded under.
PLANTED_PICKER = 8990


async def plant_picker(db_path: str, round_: int, channel_id: int) -> None:
    """A points-configuration picker for round *round_*'s qualifying stands in *channel_id*,
    recorded in `config_choices` as `PLANTED_PICKER`, as the picker's post records it (#750)."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO config_choices (message_id, channel_id, round_id, session_type, "
            "resubmission) VALUES (?, ?, ?, 'FEATURE_QUALIFYING', 0)",
            (PLANTED_PICKER, channel_id, round_),
        )
        await db.commit()


async def picker_rows(db_path: str) -> list[int]:
    """The message id of every `config_choices` row, lowest first."""
    async with get_connection(db_path) as db:
        rows = await (
            await db.execute("SELECT message_id FROM config_choices ORDER BY message_id")
        ).fetchall()
    return [int(row["message_id"]) for row in rows]


def _admin_interaction(league: SeasonLeague, command: str) -> Any:
    """Admin 77's interaction with *command*, in the league's server."""
    interaction = member_interaction(
        league.bot, user=tier_member("admin", member_id=ADMIN_ID, display_name="Admin"),
    )
    interaction.guild = league.guild
    interaction.command = SimpleNamespace(qualified_name=command)
    return interaction


#: Every press `press_the_act` made, so that `offered_a_panel` can tell a press from a command's
#: own interaction refused at once.
_PRESSES: weakref.WeakSet[Any] = weakref.WeakSet()


async def press_the_act(league: SeasonLeague, asking: Any, command: str) -> Any:
    """Press, as admin 77, the act's button on the private panel the command *asking* offered,
    and give the press; give *asking* itself where it offered none (the command refused at once).
    The queue is not run."""
    calls = (asking.response.send_message.call_args_list + asking.followup.send.call_args_list)
    views = [call.kwargs["view"] for call in calls if call.kwargs.get("view") is not None]
    if not views:
        return asking
    press = _admin_interaction(league, command)
    _PRESSES.add(press)
    await views[-1].confirm.callback(press)
    return press


def offered_a_panel(interaction: Any) -> bool:
    """Whether *interaction*, as a cancel or abort helper gave it, is the press on a panel the
    command offered, rather than the command's own interaction, refused at once with no panel."""
    return interaction in _PRESSES


async def cancel_round(league: SeasonLeague, division: str, number: int) -> Any:
    """Run `/round cancel` for round *number* of *division* as admin 77, and press the act's
    button on the panel it offered, as admin 77; the queue is not run. Gives the press, or the
    command's interaction where it refused at once (`press_the_act`)."""
    from leaguebot.core.cogs.round_cog import RoundCog

    interaction = _admin_interaction(league, "round cancel")
    await undecorate(RoundCog.round_cancel)(league.round_cog, interaction, division, number)
    return await press_the_act(league, interaction, "round cancel")


async def cancel_division(league: SeasonLeague, name: str) -> Any:
    """Run `/division cancel` for *name* as admin 77, and press the act's button on the panel it
    offered, as admin 77; the queue is not run. Gives the press, or the command's interaction
    where it refused at once (`press_the_act`)."""
    from leaguebot.core.cogs.division_cog import DivisionCog

    interaction = _admin_interaction(league, "division cancel")
    await undecorate(DivisionCog.division_cancel)(league.division_cog, interaction, name)
    return await press_the_act(league, interaction, "division cancel")


async def cancellation_changes(league: SeasonLeague) -> list[dict[str, Any]]:
    """Every round's and division's cancellation asked of the queue, in the order asked."""
    return [row for row in await change_rows(league.db_path)
            if row["kind"] in (ROUND_CANCEL_KIND, DIVISION_CANCEL_KIND)]


# ---------------------------------------------------------------------------
# `/round amend` on the change queue (slice 4b, amendment A)
# ---------------------------------------------------------------------------

#: The kind of a round's amendment on the change queue.
ROUND_AMEND_KIND = "season.round.amend"
#: Each phase's flag, set by a statement of its own; phase 0, a mystery round's notice, makes the
#: round a mystery round.
_PHASE_DONE = {
    0: "UPDATE rounds SET format = 'MYSTERY' WHERE id = ?",
    1: "UPDATE rounds SET phase1_done = 1 WHERE id = ?",
    2: "UPDATE rounds SET phase2_done = 1 WHERE id = ?",
    3: "UPDATE rounds SET phase3_done = 1 WHERE id = ?",
}


async def amend_round(league: SeasonLeague, division: str, number: int, *, track: str = "",
                      scheduled_at: str = "", format: str = "") -> Any:
    """Run `/round amend` for round *number* of *division* as admin 77, and press the Confirm it
    offered, as admin 77; the queue is not run. Gives the press, or None where nothing was
    offered (the offer refused)."""
    from leaguebot.core.cogs.round_cog import RoundCog

    asking = _admin_interaction(league, "round amend")
    await undecorate(RoundCog.round_amend)(
        league.round_cog, asking, division, number, track, scheduled_at, format
    )
    views = [call.kwargs["view"] for call in asking.followup.send.call_args_list
             if call.kwargs.get("view") is not None]
    if not views:
        return None
    press = _admin_interaction(league, "round amend")
    await views[-1].confirm.callback(press)
    return press


async def amendment_changes(league: SeasonLeague) -> list[dict[str, Any]]:
    """Every round's amendment asked of the queue, in the order asked."""
    return [row for row in await change_rows(league.db_path) if row["kind"] == ROUND_AMEND_KIND]


async def accept_session(league: SeasonLeague, round_: int, *, session: str = "FEATURE_RACE",
                         status: str = "ACTIVE") -> None:
    """The results submission of round *round_* has accepted *session*: its results
    (``ACTIVE``), or the session entered as not held (``CANCELLED``)."""
    await league.write(
        "INSERT INTO session_results (round_id, division_id, session_type, status, config_name, "
        "submitted_by, submitted_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        round_, round_ // 10, session, status, CONFIG, ADMIN_ID, league.clock.now.isoformat(),
    )


async def posted_forecast(league: SeasonLeague, round_: int, phase: int, message_id: int) -> None:
    """Phase *phase*'s forecast for round *round_* was posted as *message_id* in its division's
    forecast channel, and the phase is marked performed; Discord refuses to delete the message
    while its id is in `league.undeletable`. Phase 0 is a mystery round's notice: the round is
    made a mystery round. Kind 4 is the notice that the round's forecasts no longer stand: it marks no
    phase performed and leaves the round as it is.

    The record is a row of `posts`, as weather's posts are recorded (#1206). While weather's old changes
    are still there, which read their own record of it, it is theirs instead (`waiting_for_slice`)."""
    from tests.support.waiting_for_slice import waiting
    from tests.support.weather_posts import (
        FORECAST, MYSTERY_NOTICE, WITHDRAWN_NOTICE, division_queue, round_subject,
    )

    division = round_ // 10
    channel, now = DIVISIONS[division][3].forecast, league.clock.now.isoformat()
    if waiting():
        await league.write(
            "INSERT INTO posts (kind, subject, queue, channel_id, message_ids, facts, first_up_at, "
            "state) VALUES (?, ?, ?, ?, ?, '{}', ?, 'UP')",
            {0: MYSTERY_NOTICE, 4: WITHDRAWN_NOTICE}.get(phase, FORECAST), round_subject(round_),
            division_queue(division), channel, json.dumps([message_id]), now,
        )
    else:
        await league.write(
            "INSERT INTO forecast_messages (round_id, division_id, phase_number, message_id, "
            "channel_id, posted_at) VALUES (?, ?, ?, ?, ?, ?)",
            round_, division, phase, message_id, channel, now,
        )
        if phase == 0:
            await league.write("UPDATE rounds SET mystery_notice_given = 1 WHERE id = ?", round_)
    if phase in _PHASE_DONE:
        await league.write(_PHASE_DONE[phase], round_)
    forecast = league.channel(DIVISIONS[division][3].forecast)
    forecast.seed(message_id, "Weather Forecast Invalidated" if phase == 4
                  else f"Phase {phase} forecast")
    _refusing_delete(league, forecast.messages[message_id])


# ---------------------------------------------------------------------------
# A season's end on the change queue (slice 5)
# ---------------------------------------------------------------------------

#: The kinds of a season's completion, cancellation and abort, and the wind-down, on the queue.
SEASON_COMPLETE_KIND = "season.complete"
SEASON_CANCEL_KIND = "season.cancel"
SEASON_ABORT_KIND = "season.abort"
WIND_DOWN_KIND = "season.wind_down"
SEASON_END_KINDS = (SEASON_COMPLETE_KIND, SEASON_CANCEL_KIND, SEASON_ABORT_KIND)
#: The league's driver role, set where the members hold their roles (*held*).
DRIVER_ROLE = 820
#: The signup channel, where the Sign Up button stands while the window is open.
SIGNUP_CHANNEL = 620
#: The Sign Up button's message, in `SIGNUP_CHANNEL`.
SIGNUP_BUTTON = 6201
#: A driver part-way through signing up (`signing_up`), with no placement.
SIGNING_UP = 105
NAMES[SIGNING_UP] = "Kevin"
#: Each signing-up driver's signup channel is `SIGNUP_CHANNEL_BASE` + their user id.
SIGNUP_CHANNEL_BASE = 6300
#: A driver approved for the season but never placed (`approved_unplaced`): Unassigned.
UNASSIGNED = 106
NAMES[UNASSIGNED] = "Victor"
#: A member of the server holding no driver profile, never signed up.
NEWCOMER = 108
NAMES[NEWCOMER] = "Olivier"


async def season_end_extras(league: SeasonLeague, tmp_path: Any, *, test_mode: bool = False,
                            signups_open: bool = False, held: bool = False) -> None:
    """What a season's end reads beyond the season itself.

    Always: the real signup module and driver services, the window's recording of its close
    raising `league.close_fails` where set; and the scheduler's job store under *tmp_path*, for
    the backup to be found beside it. A driver's signup channel (`signup_channel`) records each
    closing notice it is sent in `league.notices` and each lock in `league.locked`, refusing as
    `league.hold_fails` and `league.lock_fails` say.

    *test_mode*: test mode on, the test driver (104) seated at Golf, and a saved test-mode
    backup of the league and of the job store present (`backup_saved`).
    *signups_open*: the signup module on and its window open in `SIGNUP_CHANNEL`, its Sign Up
    button standing there (`SIGNUP_BUTTON`).
    *held*: the league's driver role (820) set, and every real driver holding their division
    role, their team role and the driver role; the test driver holds none.

    The two services are swapped on the bot after the league's queue has registered the real
    change types, which therefore read them when they run, not when registered: through
    `lambda: bot.signup_module_service` and `lambda: bot.driver_service`. The builder keeps those
    reads late (#283).
    """
    bot = league.bot
    _signup_services(league)
    bot.scheduler_service.jobstore_path = os.path.join(str(tmp_path), "jobs.sqlite")
    if test_mode:
        from leaguebot.core.services.upkeep.backup_service import backup_path

        await league.set_test_mode(True)
        for live in (league.db_path, bot.scheduler_service.jobstore_path):
            backup_path(live).write_bytes(b"saved")
    if signups_open:
        await _open_signups(league)
    if held:
        await league.write("UPDATE server_configs SET driver_role_id = ?", DRIVER_ROLE)
        for user_id, (team_id, _seat) in SEATS.items():
            division_id = TEAMS[team_id][0]
            league.roles_held[user_id] = {DIVISIONS[division_id][2], TEAMS[team_id][3],
                                          DRIVER_ROLE}


def backup_saved(league: SeasonLeague) -> bool:
    """Whether a saved test-mode backup of the league's database is still present."""
    from leaguebot.core.services.upkeep.backup_service import backup_path

    return backup_path(league.db_path).is_file()


def _locks(kwargs: dict[str, Any]) -> bool:
    """Whether a permission edit made with *kwargs* takes the member's typing away."""
    if kwargs.get("send_messages") is False:
        return True
    overwrite = kwargs.get("overwrite")
    return overwrite is not None and getattr(overwrite, "send_messages", None) is False


def signup_channel(league: SeasonLeague, user_id: int) -> Any:
    """Driver *user_id*'s signup channel (`SIGNUP_CHANNEL_BASE` + their user id), standing on the
    server and recording what it is sent and its permission edits.

    Each send is recorded as a ``("notice", user_id, 0)`` event and, refused as
    `league.hold_fails` says for the driver, raises; a send that lands is kept in
    `league.notices`. A permission edit taking the driver's typing away is recorded as a
    ``("lock", user_id, 0)`` event and in `league.locked`, refused as `league.lock_fails` says."""
    cid = SIGNUP_CHANNEL_BASE + user_id
    held = league._recording(channel(cid, league.events))
    held.guild = league.guild
    sending = held.send.side_effect

    async def _send(content: str = "", **kwargs: Any) -> Any:
        league.events.append(("notice", user_id, 0))
        if user_id in league.hold_fails:
            raise league.hold_fails[user_id]
        message = await sending(content, **kwargs)
        league.notices.append((user_id, content or ""))
        return message

    async def _set_permissions(_target: Any, **kwargs: Any) -> None:
        if not _locks(kwargs):
            return
        if user_id in league.lock_fails:
            raise league.lock_fails[user_id]
        league.events.append(("lock", user_id, 0))
        league.locked.append(user_id)

    held.send = AsyncMock(side_effect=_send)
    held.set_permissions = AsyncMock(side_effect=_set_permissions)
    league.channels[cid] = held
    return held


def _refused_while(league: SeasonLeague, closing: Any) -> Any:
    """*closing*, raising `league.close_fails` instead where it is set."""

    async def _closing(*args: Any, **kwargs: Any) -> Any:
        if league.close_fails is not None:
            raise league.close_fails
        return await closing(*args, **kwargs)

    return _closing


def _signup_services(league: SeasonLeague) -> None:
    """The real signup module service and driver service, the window's recording of its close
    raising `league.close_fails` where set.

    The close is recorded through whichever of the service's two forms it carries: the
    committing `set_window_closed`, which the close's own job calls until #439 slice 6b's C72
    deletes it, and `set_window_closed_on`, the form on a handed connection that `post_closed`'s
    record calls from C66 on. Each is wrapped only where it exists, so a league builds on either
    side of those commits, and a close refused this way stops the job that records it."""
    from leaguebot.core.services.drivers.driver_service import DriverService
    from leaguebot.signup.services.signup_module_service import SignupModuleService

    service = SignupModuleService(league.db_path)
    for name in ("set_window_closed", "set_window_closed_on"):
        closing = getattr(service, name, None)
        if closing is not None:
            setattr(service, name, _refused_while(league, closing))
    league.bot.signup_module_service = service
    league.bot.driver_service = DriverService(league.db_path)


async def _open_signups(league: SeasonLeague) -> None:
    await league.switch("signup", True)
    await league.write(
        "INSERT OR REPLACE INTO signup_module_config (id, signup_channel_id, signups_open, "
        "signup_button_message_id) VALUES (1, ?, 1, ?)",
        SIGNUP_CHANNEL, SIGNUP_BUTTON,
    )
    signup = league._recording(channel(SIGNUP_CHANNEL, league.events))
    signup.guild = league.guild
    signup.seed(SIGNUP_BUTTON, "Sign Up")
    league.channels[SIGNUP_CHANNEL] = signup


async def window_open(league: SeasonLeague) -> bool:
    """Whether the signup window still stands open."""
    rows = await league.rows("SELECT signups_open FROM signup_module_config WHERE id = 1")
    return bool(rows and rows[0]["signups_open"])


async def signing_up(league: SeasonLeague, user_id: int = SIGNING_UP, *,
                     state: str = "PENDING_ADMIN_APPROVAL") -> None:
    """Driver *user_id* stands part-way through signing up, at *state*, their wizard holding a
    signup channel (`SIGNUP_CHANNEL_BASE` + their user id) that stands on the server
    (`signup_channel`, where the test has not put one there already); they hold no placement."""
    await league.write(
        "INSERT INTO driver_profiles (id, discord_user_id, current_state, is_test_driver) "
        "VALUES (?, ?, ?, 0)",
        profile_id(user_id), str(user_id), state,
    )
    await league.write(
        "INSERT INTO signup_wizard_records (discord_user_id, wizard_state, signup_channel_id, "
        "created_at, last_activity_at) VALUES (?, ?, ?, ?, ?)",
        str(user_id), state, SIGNUP_CHANNEL_BASE + user_id,
        league.clock.now.isoformat(), league.clock.now.isoformat(),
    )
    if SIGNUP_CHANNEL_BASE + user_id not in league.channels:
        signup_channel(league, user_id)


async def approved_unplaced(league: SeasonLeague, user_id: int = UNASSIGNED) -> None:
    """Driver *user_id* was approved for the season and never placed: Unassigned, signed up for
    season 3 with no seat, and holding the league's driver role on the server."""
    await league.write(
        "INSERT INTO driver_profiles (id, discord_user_id, current_state, is_test_driver) "
        "VALUES (?, ?, 'UNASSIGNED', 0)",
        profile_id(user_id), str(user_id),
    )
    await league.write(
        "INSERT INTO signup_records (created_at, season_id, discord_user_id, server_display_name) "
        "VALUES ('2026-01-01T00:00:00+00:00', ?, ?, ?)",
        SEASON_ID, str(user_id), NAMES[user_id],
    )
    league.roles_held.setdefault(user_id, set()).add(DRIVER_ROLE)


async def division_role_above_the_bot(league: SeasonLeague) -> None:
    """Pro's role moved above the bot's highest in the server's role list, so that the bot can no
    longer grant it; the stored role is untouched, so the season's fingerprint does not see it."""
    role = league._role(PRO_ROLE)
    role.mention = f"<@&{PRO_ROLE}>"
    role.guild.me.top_role.__gt__ = lambda _self, _other: False


async def driver_role_set(league: SeasonLeague) -> None:
    """The league's driver role (820) stored, on the server and one the bot can grant, the signup
    module left as it stands."""
    await league.write("UPDATE server_configs SET driver_role_id = ?", DRIVER_ROLE)


async def wizard_state(league: SeasonLeague, user_id: int) -> str | None:
    """The state of driver *user_id*'s signup wizard, or None where they have none."""
    rows = await league.rows(
        "SELECT wizard_state FROM signup_wizard_records WHERE discord_user_id = ?", str(user_id)
    )
    return rows[0]["wizard_state"] if rows else None


def review_services(bot: Any) -> dict[str, Any]:
    """The services a signup review panel (`AdminReviewView`) is handed when it is built, *bot*'s
    own (#286): the signup service it finds the channel's driver through, the driver service it
    reads their state from, the configuration service whose tiers judge the presser, and the
    output router that writes its lines to the log channel."""
    return {
        "signup": bot.signup_module_service,
        "drivers": bot.driver_service,
        "config": bot.config_service,
        "router": bot.output_router,
    }


def correction_services(bot: Any) -> dict[str, Any]:
    """The services the correction choices (`CorrectionParameterView`) are handed when they are
    built, *bot*'s own (#286): the signup service they find the channel's driver through and the
    configuration service whose tiers judge the presser."""
    return {"signup": bot.signup_module_service, "config": bot.config_service}


async def wizards_recovered(league: SeasonLeague) -> dict[str, list[str]]:
    """The signup wizards recovered as the bot does when it starts: signup's catch-up,
    `recover_wizards` in `closing_steps`, handed the bot and the league's change queue (#286);
    gives the accounts whose 24-hour timer was armed (``armed``), which the catch-up never does,
    and those whose expiry was asked at once (``expired``), neither run.

    An expiry is the `signup.end` it asks of the queue, and an arming would be the scheduler
    service's `signup_inactivity` timer. The catch-up judges each 24 hours with the queue's clock,
    `league.clock`."""
    import asyncio

    from leaguebot.signup.services.closing_steps import recover_wizards

    bot = league.bot
    armed: list[str] = []
    expired: list[str] = []
    asked_before = {row["id"] for row in await change_rows(league.db_path)}
    arms_before = len(bot.scheduler_service.arm_once.call_args_list)
    before = asyncio.all_tasks()
    await recover_wizards(bot, queue=bot.change_queue)
    await asyncio.gather(*(asyncio.all_tasks() - before - {asyncio.current_task()}))
    for row in await change_rows(league.db_path):
        if row["id"] in asked_before or row["kind"] != "signup.end":
            continue
        payload = row["payload"]
        data = json.loads(payload) if isinstance(payload, str) else (payload or {})
        expired.append(str(data.get("user_id")))
    armed += [str(call.args[1])
              for call in bot.scheduler_service.arm_once.call_args_list[arms_before:]
              if len(call.args) > 1 and call.args[0] == "signup_inactivity"]
    return {"armed": armed, "expired": expired}


async def driver_state(league: SeasonLeague, user_id: int) -> str | None:
    """Driver *user_id*'s state, or None where their profile is gone."""
    rows = await league.rows(
        "SELECT current_state FROM driver_profiles WHERE discord_user_id = ?", str(user_id)
    )
    return rows[0]["current_state"] if rows else None


#: Each round with results accepted in `pending_completion_league`, and its standings: the
#: last round with results of Pro is round 2, of Am round 1.
RESULTS_ROUNDS = {round_id(PRO, 1): (LIAM, MARCO), round_id(PRO, 2): (LIAM, MARCO),
                  round_id(AM, 1): (CONOR,)}


async def pending_completion_league(
    tmp_path: Any, *, results: bool = True, attendance: bool = False, images: bool = False,
    weather: bool = False, signups_open: bool = False, test_mode: bool = False,
    stage: str = "PENDING_COMPLETION",
) -> SeasonLeague:
    """`ongoing_league`'s season with every round of Pro and Am final and both divisions
    finished, the season at *stage* and the members holding their roles (*held*).

    Results are accepted, with a standings snapshot for each driver, for Pro's rounds 1 and 2
    and Am's round 1 (`RESULTS_ROUNDS`). Liam is a former driver; Marco and Conor are not, so
    the driver pass deletes them. With *signups_open* the window stands open, with *test_mode*
    test mode is on with the test driver seated and a backup saved (`season_end_extras`).
    """
    league = await ongoing_league(tmp_path, results=results, attendance=attendance,
                                  images=images, weather=weather, test_mode=test_mode,
                                  signups_open=signups_open, held=True)
    now = league.clock.now
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE rounds SET status = 'FINAL'")
        for number in range(1, 5):
            for division_id in DIVISIONS:
                await db.execute(
                    "UPDATE rounds SET scheduled_at = ? WHERE id = ?",
                    ((now - timedelta(days=40 - 7 * number)).astimezone(timezone.utc).isoformat(),
                     round_id(division_id, number)),
                )
        await db.execute("UPDATE divisions SET status = 'FINISHED' WHERE season_id = ?",
                         (SEASON_ID,))
        await db.execute("UPDATE seasons SET stage = ? WHERE id = ?", (stage, SEASON_ID))
        await db.execute("UPDATE driver_profiles SET former_driver = 1 WHERE discord_user_id = ?",
                         (str(LIAM),))
        for rid, standing in RESULTS_ROUNDS.items():
            await db.execute(
                "INSERT INTO session_results (round_id, division_id, session_type, status, "
                "config_name, submitted_by, submitted_at) "
                "VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE', ?, ?, ?)",
                (rid, rid // 10, CONFIG, ADMIN_ID, now.isoformat()),
            )
            for position, user_id in enumerate(standing, start=1):
                await db.execute(
                    "INSERT INTO driver_standings_snapshots (round_id, division_id, "
                    "driver_user_id, driver_profile_id, standing_position, total_points) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (rid, rid // 10, user_id, profile_id(user_id), position,
                     (25, 18)[position - 1]),
                )
        await db.commit()
    return league


async def setup_league(tmp_path: Any, *, stage: str = "PLACEMENTS", test_mode: bool = False,
                       signups_open: bool = False) -> SeasonLeague:
    """`season_league`'s season before its placements are confirmed, at *stage*, for the end of
    the season being set up: `/season abort` in Configuration or Waiting, `/season cancel` in
    Signups or Placements. Status SETUP, its setup held in memory, with `season_end_extras`'
    *test_mode* and *signups_open*."""
    league = await season_league(tmp_path, extra_drivers=test_mode)
    await league.write("UPDATE seasons SET stage = ? WHERE id = ?", stage, SEASON_ID)
    await season_end_extras(league, tmp_path, test_mode=test_mode, signups_open=signups_open)
    return league


async def complete_season(league: SeasonLeague) -> Any:
    """Run `/season complete` as admin 77; the queue is not run. Gives the interaction."""
    from leaguebot.core.cogs.season_cog import SeasonCog

    interaction = _admin_interaction(league, "season complete")
    await _run(league, undecorate(SeasonCog.season_complete)(league.cog, interaction))
    return interaction


async def cancel_season(league: SeasonLeague) -> Any:
    """Run `/season cancel` as admin 77, and press the act's button on the panel it offered, as
    admin 77; the queue is not run. Gives the press, or the command's interaction where it
    refused at once (`press_the_act`)."""
    from leaguebot.core.cogs.season_cog import SeasonCog

    interaction = _admin_interaction(league, "season cancel")
    await _run(league, undecorate(SeasonCog.season_cancel)(league.cog, interaction))
    return await _pressed(league, interaction, "season cancel")


async def abort_season(league: SeasonLeague) -> Any:
    """Run `/season abort` as admin 77, and press the act's button on the panel it offered, as
    admin 77; the queue is not run. Gives the press, or the command's interaction where it
    refused at once (`press_the_act`). It ends a season only in Configuration or Waiting."""
    from leaguebot.core.cogs.season_cog import SeasonCog

    interaction = _admin_interaction(league, "season abort")
    await _run(league, undecorate(SeasonCog.season_abort)(league.cog, interaction))
    return await _pressed(league, interaction, "season abort")


async def _pressed(league: SeasonLeague, asking: Any, command: str) -> Any:
    """`press_the_act`, a fault in the press kept in `league.errors` as `_run` keeps one."""
    try:
        return await press_the_act(league, asking, command)
    except Exception as error:  # noqa: BLE001 — as the bot's error handler would catch it
        league.errors.append(error)
        return asking


async def _run(league: SeasonLeague, command: Any) -> None:
    try:
        await command
    except Exception as error:  # noqa: BLE001 — as the bot's error handler would catch it
        league.errors.append(error)


async def season_end_changes(league: SeasonLeague, kind: str | None = None) -> list[dict[str, Any]]:
    """Every completion, cancellation and abort of a season asked of the queue (or those of
    *kind*), in the order asked."""
    kinds = (kind,) if kind else SEASON_END_KINDS
    return [row for row in await change_rows(league.db_path) if row["kind"] in kinds]


#: The refusal of a request about season 3 while its end of each kind is in hand (#439 slice 5,
#: answer B), its job's number put in for ``{job}``.
SEASON_END_IN_HAND = {
    SEASON_COMPLETE_KIND: (
        "⏳ Season 3 is being completed (job #{job}), so this cannot be done until that is "
        "finished. If it has stopped, press Retry or Discard on its notice in the log channel."
    ),
    SEASON_CANCEL_KIND: (
        "⏳ Season 3 is being cancelled (job #{job}), so this cannot be done until that is "
        "finished. If it has stopped, press Retry or Discard on its notice in the log channel."
    ),
    SEASON_ABORT_KIND: (
        "⏳ The season being set up is being abandoned (job #{job}), so this cannot be done until "
        "that is finished. If it has stopped, press Retry or Discard on its notice in the log "
        "channel."
    ),
}


async def seed_season_end(db_path: str, kind: str, *, season_id: int = SEASON_ID,
                          state: str = "QUEUED", stopped: bool = False,
                          first_done: bool = False) -> int:
    """A season's end of *kind* for season *season_id* on the queue, as its change type would
    ask it, and give the number of its first job.

    The change stands in *state* behind an earlier change of three jobs long done, so that its
    job's number and its change's id differ. Its first job is not done unless *first_done* says
    so, which leaves only the change's own close; where *stopped*, the queue stands stopped at it.
    Written straight to the queue's tables, so it needs no change type registered."""
    payload: dict[str, Any] = {"season_id": season_id}
    if kind != SEASON_ABORT_KIND:
        payload["season_number"] = SEASON_NUMBER
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, what) "
            "VALUES ('hub.refresh', 'hub.refresh', '{}', 'BOT', 'DONE', 'refreshing the hub')"
        )
        for position in range(3):
            await db.execute(
                "INSERT INTO queued_change_steps (change_id, position, name, done_at) "
                "VALUES (?, ?, 'refresh', '2026-10-05T11:00:00+00:00')",
                (cursor.lastrowid, position),
            )
        cursor = await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, what) "
            "VALUES (?, ?, ?, 'MEMBER', ?, 'a season''s end of the test')",
            (kind, f"{kind}:{season_id}", json.dumps(payload), state),
        )
        change_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO queued_change_steps (change_id, position, name, payload, tries, "
            "failing_since, last_failure, done_at) VALUES (?, 0, 'first', '{}', ?, ?, ?, ?)",
            (change_id, 1 if stopped else 0,
             "2026-10-05T12:00:00+00:00" if stopped else None,
             "OperationalError" if stopped else None,
             "2026-10-05T12:00:00+00:00" if first_done else None),
        )
        job = cursor.lastrowid
        await db.commit()
    assert job is not None and job != change_id
    return job


def standings_pictures_are_due(monkeypatch: Any) -> None:
    """The standings pictures asked for and their drawings handed over, for a test that stubs the
    image drawing's `draw_standings` itself.

    The results module asks the gate (`aspect_wanted`, for the standings aspect, the other aspects
    answering as they did) and composes both championships' drawings before it hands them over, so
    the stub is reached only where both answer: the gate yes, and the composed drawings stand-ins,
    as the stubbed draw ignores them."""
    from unittest.mock import MagicMock

    from leaguebot.image.services.render.image_drawing import ImageDrawing
    from leaguebot.results.services.publishing import standings_drawing_composer

    asked = ImageDrawing.aspect_wanted

    async def wanted(self: Any, aspect: str, template_key: str | None = None) -> bool:
        return True if aspect == "standings" else await asked(self, aspect, template_key)

    monkeypatch.setattr(ImageDrawing, "aspect_wanted", wanted)
    monkeypatch.setattr(
        standings_drawing_composer, "build_drawings",
        AsyncMock(return_value=(MagicMock(), MagicMock())),
    )


def draw_standings_pictures(monkeypatch: Any, tmp_path: Any) -> AsyncMock:
    """Have every standings picture draw, both championships, without a rasteriser: the image
    module's drawing of the standings is stood in for, a PNG handed back for each, so that the
    posting reaches Discord with the picture. Returns the drawing, to count its calls."""
    import discord

    from leaguebot.image.services.aspects.image_standings_post import StandingsDrawn
    from leaguebot.image.services.render.image_drawing import ImageDrawing

    made = iter(range(1, 1000))

    async def _draw(*_args: Any, **_kwargs: Any) -> Any:
        files = []
        for _championship in ("drivers", "constructors"):
            png = tmp_path / f"standings_{next(made)}.png"
            png.write_bytes(b"\x89PNG")
            files.append(discord.File(str(png), filename=png.name))
        return StandingsDrawn(applicable=True, drivers=files[0], constructors=files[1])

    draw = AsyncMock(side_effect=_draw)
    standings_pictures_are_due(monkeypatch)
    monkeypatch.setattr(ImageDrawing, "draw_standings", draw)
    return draw


def refuses_pictures(content: Any, kwargs: dict[str, Any]) -> bool:
    """A channel's `fail_when` refusing every send that carries a picture, and no text."""
    return bool(kwargs.get("file") or kwargs.get("files"))


#: The name `rename_module_job` gives a module's job: one no other module, and not core, knows.
RENAMED_JOB = "a_module_job"


def rename_module_job(
    monkeypatch: Any, *, steps: tuple[Any, str], planner: tuple[Any, str], old: str,
) -> None:
    """Have a module's job *old* run under `RENAMED_JOB`, a name nothing else knows, so that a
    test can show the change carrying it writes what the job hands back without naming the job.

    *steps* is the module and the name of its function that defines the job's step: it hands the
    step under its own name, as before, and also under the new one. *planner* is the module and
    the name of its subscriber that plans the job inside a save: what it hands back (a
    `CalledOffSteps`, or a tuple of `PlannedStep`) plans the job under the new name, its payload
    unchanged. Patched before the league is built, since the builder signs both up as it builds."""
    import dataclasses

    from leaguebot.core.models.cancellation import CalledOffSteps

    steps_module, steps_name = steps
    planner_module, planner_name = planner
    defined = getattr(steps_module, steps_name)
    planned = getattr(planner_module, planner_name)

    def renamed(*args: Any, **kwargs: Any) -> dict[str, Any]:
        found = defined(*args, **kwargs)
        return {**found, RENAMED_JOB: dataclasses.replace(found[old], name=RENAMED_JOB)}

    def rename(step: Any) -> Any:
        return dataclasses.replace(step, name=RENAMED_JOB) if step.name == old else step

    async def planning(*args: Any, **kwargs: Any) -> Any:
        handed = await planned(*args, **kwargs)
        if isinstance(handed, CalledOffSteps):
            return CalledOffSteps(
                tuple(rename(step) for step in handed.first),
                {division_id: tuple(rename(step) for step in each)
                 for division_id, each in handed.with_division.items()},
            )
        return tuple(rename(step) for step in handed)

    monkeypatch.setattr(steps_module, steps_name, renamed)
    monkeypatch.setattr(planner_module, planner_name, planning)


def notices_handed(league: SeasonLeague) -> list[tuple[str, dict[str, Any], bool]]:
    """Sign a subscriber of the test's own up to the hook the modules' cancellation notices are
    planned through (`cancellation_notices`), after the modules', planning nothing, whatever else
    the hook hands it by keyword (the moment it judges at). The list it
    gives fills as the hook is called, one entry for each division told: the scope, the division
    as the cancellation hands it, and whether the connection handed is in the middle of a save."""
    from leaguebot.core.models.cancellation import CancellationNotices

    handed: list[tuple[str, dict[str, Any], bool]] = []

    async def record(db: Any, scope: str, target: dict[str, Any], **_handed: Any) -> CancellationNotices:
        handed.append((scope, dict(target), db.in_transaction))
        return CancellationNotices()

    league.bot.cancellation_notices.subscribe(record)
    return handed
