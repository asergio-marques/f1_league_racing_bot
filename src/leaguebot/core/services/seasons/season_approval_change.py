"""Approving a season's placements, carried out on the change queue.

✅ Approve on `/season placements-review` runs its gates and, under test mode, the backup question
at the press (`season_review_workflows.approve_season`), then asks the queue for this change. The
sessions, the points snapshot, the arming, the commitment of the placements and the move to Ongoing
are one save, then every role grant and every posting a job each, so that a stop after the season
is Ongoing leaves nothing undone for good. This module holds the change; the workflow holds the
press.

**The check, at the press and again when the change runs** (`check`), refuses in this order, the
first that fails being the refusal: another approval of the season in hand, queued, running or
stopped, **naming no job** and asking no backup question (`approval_in_hand`); the season no longer
in Placements; the season changed since the review (the review's own fingerprint, which covers
everything the press's gates read of the season); a date gone by (the clock); a division's role the
bot cannot give its drivers, or a channel no longer on the server (Discord); the first refusal any
module gives the approval, as the press asks it (`confirmation_refused`, handed the server); the
rasteriser gone from the host, where images is on. The press keeps every gate in its own words and
order, so a refusal there answers the member at once; the check is what stands between a season
changed while the approval waited on the queue and its commitment. It imports nothing from a module
and no cog, and reaches a module's service only through what the builder hands it
(`season_approval_change`'s parameters); `ctx.bot` is used for Discord alone, the league's server.

**Everything the approval writes is one job** (`apply`) [ARC-CHG-008]: every round's sessions, the
points snapshot, the commitment of the placements and the move to Ongoing are one save, reading
nothing but the connection it is handed, so a fault leaves the season in Placements with nothing
written and the queue stops at it to retry. A retry judges the approval again before it saves
(`apply`, `judge`), the setup being open meanwhile. **Everything else follows the save as a job of
its own**, each of which stops the queue where it fails: arming the timed work (after the save, so
that a stop before it leaves no job armed against a season still in Placements; it cannot be
discarded, since without it no round would ever run, and only Retry moves the queue on), each
driver's roles, the notice that the season's posts are being made, each division's lineup,
calendar, opening standings and opening sheet, and the notice's deletion. The closing job writes
the one line that records the approval and what a league admin discarded. A job tried again posts
as text [ARC-PST-013, ARC-PST-014].
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    AuditRecord,
    ChangeOrigin,
    DrawnNotices,
    FollowOn,
    GuildUnavailable,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    Verdict,
    VerdictKind,
)
from leaguebot.core.models.round import RoundFormat
from leaguebot.core.services.rounds.round_moments import (
    read_round_leads,
    results_left_to_advance,
)
from leaguebot.framework.utils.hooks import AwaitedHook, Hook
from leaguebot.core.services.seasons import approval_checks
from leaguebot.core.services.seasons.confirmation_refusals import Confirmation, read_refusals
from leaguebot.core.services.drivers import lineup_posting
from leaguebot.framework.services.posting import standing_posts
from leaguebot.core.services.rounds.calendar_post_service import POST_CALENDAR, calendar_steps
from leaguebot.framework.services.queue.queue_records import (
    unfinished,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    DiscardedContext,
    RefusedContext,
    Step,
    StepContext,
    StepView,
    drawn_notices_in,
)
from leaguebot.framework.utils.channels import as_text_channel
from leaguebot.core.services.seasons.season_fingerprint_service import SeasonFingerprint, take_fingerprint
from leaguebot.core.services.seasons.season_service import (
    SeasonService,
    commit_placements_on,
    create_sessions_for_round_on,
    transition_to_active_on,
)
from leaguebot.framework.services.posting.notice_handler import delete_notice, send_notice
from leaguebot.core.services.seasons.season_lifecycle_service import kept_line, steps_of_the_modules
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.framework.utils.log_lines import drawn_notices_section, refusal_line, reply_reason

if TYPE_CHECKING:
    from leaguebot.core.services.settings.config_service import ConfigService
    from leaguebot.core.services.modules.image_drawing import ImageDrawing
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.core.services.drivers.lineup_posting import LineupPoster
    from leaguebot.core.services.rounds.round_jobs import RoundJobs
    from leaguebot.core.services.drivers.team_role_service import TeamRoleService

log = logging.getLogger(__name__)

__all__ = [
    "GRANT_ROLES",
    "KIND",
    "STAGE_REFUSAL",
    "TELL_KIND",
    "approval_in_hand",
    "driver_roles_step",
    "season_approval_change",
    "season_approval_tell_change",
    "tell_channel",
    "ungranted_line",
    "unposted_lineup_line",
]

KIND = "season.approve"
TELL_KIND = "season.approve.tell"

ALREADY_BEING_APPROVED = (
    "⏳ This season is already being approved, so this press approves nothing. If that approval "
    "has stopped, a league manager or admin can press Retry, or a league admin Discard, on its "
    "notice in the log channel."
)
STAGE_REFUSAL = "⛔ The season is no longer in placements. **Nothing has been approved.**"

#: The job names, as the stop notice, the tests and `StepView` know them.
APPLY = "apply"
JUDGE = "judge"
ARM = "arm"
GRANT_ROLES = "grant_roles"
POST_BATCH_NOTICE = "post_batch_notice"
REFRESH_LINEUP = "refresh_lineup"
DELETE_BATCH_NOTICE = "delete_batch_notice"
TELL_REVIEW_CHANNEL = "tell_review_channel"
CLOSE = "close"

NOTICE_TEXT = "🎨 Posting lineups, calendars and opening classifications — one moment."
NOT_SAVED = (
    "Nothing has been approved: the season is still in placements. Run `/season "
    "placements-review` again."
)
NOTICE_NOT_POSTED = "The notice that the season's posts were being made could not be posted."
_NOTICE_NOT_DELETED = "The notice that the season's posts were being made could not be deleted"
_BUTTON = "the ✅ Approve button of `/season placements-review`"


def channel_approved(actor_id: int | None, season_number: Any) -> str:
    """What the review's channel is told of an approval its member could not be told of."""
    return (
        f"✅ <@{actor_id}> — Season #{season_number} is approved and ongoing. Your confirmation "
        f"could not be sent to you privately; the log channel has what it said."
    )


def channel_not_approved(actor_id: int | None, season_number: Any) -> str:
    """What the review's channel is told of an approval that did not go through, its member
    having no reply left to be told in."""
    return (
        f"⛔ <@{actor_id}> — Season #{season_number} was not approved. Your reply could not be "
        f"updated; the log channel has why. Run `/season placements-review` again."
    )


def channel_refused(actor_id: int | None, season_number: Any, reply: str) -> str:
    """What the review's channel is told of an approval refused as it came up to run, its member
    having no reply left to be told in: the refusal's own reply beneath a line naming them."""
    return (
        f"⛔ <@{actor_id}> — Season #{season_number} was not approved when its turn came on the "
        f"queue, and your reply could no longer be updated:\n{reply}"
    )


async def tell_channel(
    bot: Any, channel_id: int, text: str, actor_id: int | None, kept: dict[str, Any] | None
) -> list[int]:
    """Post *text* in the review's channel, read from the league's server as the job runs, and
    give the ids of the messages posted, for the calling job to keep in `new`.

    The line names the member *actor_id*, and may notify them alone: no role, no other member
    (a refusal reason can quote one), and not @everyone.

    *kept* is the calling job's kept result: what its last try left standing is removed before the
    line is posted again.

    Raises `StepFailedOnDiscord` where the channel is no longer there, and whatever Discord
    raises where the post is refused: the job that calls it stops the queue.
    """
    await standing_posts.remove_kept(bot, kept)
    guild = await _guild(bot)
    channel = as_text_channel(guild.get_channel(channel_id))
    if channel is None:
        raise StepFailedOnDiscord(
            f"the channel <#{channel_id}> no longer exists or cannot be posted in"
        )
    mentioned = (
        discord.AllowedMentions(users=[discord.Object(id=actor_id)], roles=False, everyone=False)
        if actor_id is not None
        else discord.AllowedMentions.none()
    )
    return [each.id for each in await send_notice(channel, text, mentions=mentioned)]


def ungranted_line(user_ids: list[str], *, driver_role: bool = False) -> str:
    """The drivers whose roles a league admin discarded the granting of.

    The confirmation is saved by then and no command grants them again, so the manager grants
    them by hand: their division's and team's roles, and with *driver_role* the driver role too,
    which a league running without the signup module is given at confirmation.
    """
    who = ", ".join(f"<@{user_id}>" for user_id in user_ids)
    give = "the driver role and their division's and team's" if driver_role else (
        "their division's and team's"
    )
    return f"{who} — their roles could not be granted. Give them {give} roles by hand."


async def driver_role_due_on(db: aiosqlite.Connection, modules: "ModuleService") -> bool:
    """Whether a confirmation gives each driver the league's driver role: the signup module is
    off, which approves no signup and so grants no driver role before, and the league has set one.
    Read on *db*, the save's connection, and carried on each driver's job as `driver_role`."""
    if await modules.is_enabled_on(db, "signup"):
        return False
    cursor = await db.execute("SELECT driver_role_id FROM server_configs")
    row = await cursor.fetchone()
    return row is not None and bool(row["driver_role_id"])


def unposted_lineup_line(division_name: str) -> str:
    """A division whose lineup a placements confirmation could not post.

    No command posts a lineup again, so the line says when it will be: every change to the
    division's drivers — assign, unassign, release, move, sack — posts it anew.
    """
    return (
        f"**{division_name}** — its lineup could not be posted. No command posts it again; "
        f"it is posted with the next change to its drivers."
    )


async def approval_in_hand(
    db_path: str, season_id: int, *, excluding: int | None = None
) -> bool:
    """Whether an approval of *season_id* is queued, running or stopped on the queue.

    No job number is wanted: a second approval is refused without naming the job (the owner's
    answer, "Refuse but don't name the job"). *excluding* leaves out the change with that id, so
    that the approval's own check does not find itself. Read through core's `unfinished`.
    """
    return any(
        payload.get("season_id") == season_id
        for payload in await unfinished(db_path, [KIND], excluding=excluding)
    )


def driver_roles_step(roles: "TeamRoleService", name: str = GRANT_ROLES) -> Step:
    """The one job that gives a driver the roles of their division and their team.

    The season's approval and the mid-season confirmation both plan it, one per driver, with the
    payload ``{user_id, division_id, division_name, team_name, team_full_name}`` and, where the
    confirmation gives the driver role too (`driver_role_due_on`), ``driver_role: True``.
    *team_name* is the shorthand, which finds the team's role; *team_full_name* is what the log
    names the team by, a job planned before it was carried falling back to the shorthand. It
    raises where Discord will not (:meth:`TeamRoleService.grant_roles`), so the queue stops, and
    passes over a member Discord reports absent. A driver seated with no team, or whose team has
    no role set, is given their division's role alone, and one with no role to give is given
    nothing: Discord is not reached for it. The driver role is read as the job runs, so one the
    league has put right since is the one given.
    """

    async def grant_roles(ctx: StepContext) -> StepResult:
        guild = await _guild(ctx.bot)
        each = ctx.step_payload
        async with get_connection(ctx.db_path) as db:
            cursor = await db.execute(
                "SELECT mention_role_id FROM divisions WHERE id = ?", (each["division_id"],)
            )
            division = await cursor.fetchone()
        role_ids = (
            [int(division["mention_role_id"])]
            if division is not None and division["mention_role_id"]
            else []
        )
        if each.get("team_name") is not None:
            team = await roles.get_team_role_config(str(each["team_name"]))
            if team is not None:
                role_ids.append(team.role_id)
        if each.get("driver_role"):
            async with get_connection(ctx.db_path) as db:
                cursor = await db.execute("SELECT driver_role_id FROM server_configs")
                config = await cursor.fetchone()
            if config is not None and config["driver_role_id"]:
                role_ids.append(int(config["driver_role_id"]))
        if not role_ids:
            return StepResult(result={"granted": False})
        granted = await roles.grant_roles(guild, int(each["user_id"]), *role_ids)
        return StepResult(result={"granted": granted})

    async def describe_grant(ctx: StepContext) -> str:
        each = ctx.step_payload
        full_name = each.get("team_full_name") or each.get("team_name")
        team = f" and {full_name}" if full_name is not None else ""
        return f"granting <@{each['user_id']}> the roles of **{each['division_name']}**{team}"

    return Step(name, StepKind.ACT, grant_roles, describe=describe_grant)


def season_approval_change(
    *,
    modules: "ModuleService",
    config: "ConfigService",
    seasons: SeasonService,
    round_jobs: "RoundJobs",
    lineups: "LineupPoster",
    roles: "TeamRoleService",
    drawing: "ImageDrawing",
    round_leads_read: AwaitedHook,
    placements_confirmed: AwaitedHook,
    placements_confirmed_steps: Hook,
    division_channel_faults_read: AwaitedHook,
    fingerprint_areas_read: AwaitedHook,
    confirmation_refused: AwaitedHook,
    rasteriser_fault: Callable[[], str | None],
    season_approved: AwaitedHook,
    now: Callable[[], datetime],
) -> ChangeType:
    """The change that approves a season's placements; see the module.

    The builder hands in *modules* and *config* (which modules are on, and test mode), the
    *seasons* service (the divisions and rounds the check, the arming and the calendar read), the
    *round_jobs* (which arms each round's jobs), the *lineups* poster (which posts the lineups) and the team-role service
    *roles* (which gives the drivers their roles), the image module's own drawing (*drawing*),
    *round_leads_read* (the hook the modules' timers for a round are read through, which the
    approval's date check and its arming both read),
    *placements_confirmed* (the hook each module's opening post is planned through, called
    inside the save for each division in turn, on the save's connection) and
    *placements_confirmed_steps* (each module's step definitions for its own opening post, by
    name), *division_channel_faults_read* (the hook each module names its own channels' faults
    through), *fingerprint_areas_read* (the hook each module's own areas of the fingerprint are
    asked through), *confirmation_refused* (the hook each module's refusals of the approval are
    read through, handed the season and the server, as the press reads them), *rasteriser_fault*
    (what is wrong with the host's drawing program, None where nothing is), *season_approved*
    (the hook each module's keeping for the season is called through, inside the save, handed its
    connection and the season's id) and *now* (the queue's clock).
    """

    async def check(ctx: CheckContext) -> Verdict:
        season_id = int(ctx.payload["season_id"])
        if await approval_in_hand(ctx.db_path, season_id, excluding=ctx.change_id):
            return Verdict.refuse(ALREADY_BEING_APPROVED)

        async with get_connection(ctx.db_path) as db:
            cursor = await db.execute("SELECT stage FROM seasons WHERE id = ?", (season_id,))
            season = await cursor.fetchone()
        if season is None or season["stage"] != "PLACEMENTS":
            return Verdict.refuse(STAGE_REFUSAL)

        # The report read is the report approved: the press compares the review's fingerprint,
        # and so does the run, since the season may have changed while it waited.
        current = await take_fingerprint(
            ctx.db_path,
            season_id,
            drawing=drawing,
            module_service=modules,
            fingerprint_areas_read=fingerprint_areas_read,
        )
        changed = SeasonFingerprint(areas=dict(ctx.payload["fingerprint"])).differs_from(current)
        if changed:
            bullets = "\n".join(f"- {area}" for area in changed)
            return Verdict.refuse(
                f"⛔ Your season has changed since this review, so the report above no longer "
                f"describes it:\n{bullets}\n"
                f"Run `/season placements-review` again and approve from the fresh report. "
                f"**Nothing has been approved.**",
                f"the season has changed since this review:\n{bullets}",
            )

        # What the fingerprint does not cover: the clock, the server and the host.
        divisions = await seasons.get_divisions(season_id)
        rounds = {each.id: await seasons.get_division_rounds(each.id) for each in divisions}
        dates = approval_checks.date_refusal(
            divisions, rounds, now=now(), leads=await read_round_leads(round_leads_read)
        )
        if dates is not None:
            return Verdict.refuse(dates.reply, dates.reason)

        guild = await league_guild(ctx.bot)
        faults = [
            *await approval_checks.division_role_faults(ctx.db_path, season_id, guild),
            *await approval_checks.division_channel_faults(
                ctx.db_path, season_id, guild,
                division_channel_faults_read=division_channel_faults_read,
            ),
        ]
        if faults:
            bullets = "\n".join(f"- {line}" for line in faults)
            return Verdict.refuse(
                f"⛔ Season cannot be approved:\n{bullets}",
                "the season cannot be approved:\n" + "\n".join(faults),
            )

        # What the modules refuse the approval on, as the press asks it: the first refusal ends
        # it, with the module's own words. A module's channel deleted after the press, or its
        # settings changed while the approval waited, is caught here.
        refusals = await read_refusals(
            confirmation_refused, season_id, Confirmation.APPROVAL, guild=guild
        )
        if refusals:
            return Verdict.refuse(refusals[0].message, refusals[0].reason or "")

        if await modules.is_enabled("images"):
            fault = rasteriser_fault()
            if fault:
                return Verdict.refuse(
                    f"❌ Season cannot be approved — the image module is not correctly "
                    f"configured:\n- {fault}",
                    f"the image module is not correctly configured:\n{fault}",
                )
        return Verdict.go()

    # ── The jobs ────────────────────────────────────────────────────────────────

    async def judge(ctx: StepContext) -> StepResult:
        """Judge the approval again, as `check` does, and say whether it still stands."""
        verdict = await check(
            CheckContext(ctx.payload, ctx.bot, ctx.db_path, ChangeOrigin.MEMBER, ctx.change_id)
        )
        if verdict.kind is VerdictKind.GO:
            return StepResult(result={"judged": True})
        return StepResult(result={"judged": False, "refused": verdict.reply})

    async def apply(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """The one save; see the module.

        The queue judges the approval (`check`) only before it starts, and the save reads nothing
        but its own connection, so a save stopped and tried again would otherwise commit the
        season as it then stands, a round moved or a window passed while it was stopped included.
        A try after a failure therefore saves nothing: it plans `judge`, then this save once more,
        and the new save reads the judgement, refusing where it found the approval no longer
        stands, and saving nothing where a league admin discarded the judgement. Each retry of the save is judged afresh, since each is a first try of a new job.
        """
        if ctx.tries > 0:
            return StepResult(
                result={"rejudge": True}, then=(PlannedStep(JUDGE), PlannedStep(APPLY))
            )
        judged = next(
            (view for view in reversed(ctx.steps) if view.name == JUDGE and view.done), None
        )
        judgement = (judged.result or {}) if judged is not None else {}
        if judgement.get("refused"):
            return StepResult(result={"refused": str(judgement["refused"])})
        if judged is not None and not judgement.get("judged"):
            # The judgement was discarded, so nothing found the approval standing: it is saved
            # as nothing, the season staying in Placements, and not approved unchecked.
            return StepResult(result={"unjudged": True})
        season_id = int(ctx.payload["season_id"])
        season_number = int(ctx.payload["season_number"])
        cursor = await db.execute("SELECT stage FROM seasons WHERE id = ?", (season_id,))
        season = await cursor.fetchone()
        if season is None or season["stage"] != "PLACEMENTS":
            # A backstop: the check passed, and something wrote the database after it.
            return StepResult(result={"refused": STAGE_REFUSAL})

        cursor = await db.execute(
            "SELECT r.id, r.format FROM rounds r JOIN divisions d ON d.id = r.division_id "
            "WHERE d.season_id = ? ORDER BY d.tier, r.round_number",
            (season_id,),
        )
        for each in await cursor.fetchall():
            await create_sessions_for_round_on(db, int(each["id"]), RoundFormat(each["format"]))
        await season_approved.call(db, season_id)
        committed = await commit_placements_on(db, season_id)
        if not await transition_to_active_on(db, season_id):
            raise RuntimeError(f"season {season_id} could not be moved to Ongoing")

        steps: list[PlannedStep] = [PlannedStep(ARM)]
        cursor = await db.execute(
            "SELECT id, name, lineup_channel_id, calendar_channel_id FROM divisions "
            "WHERE season_id = ? ORDER BY tier, id",
            (season_id,),
        )
        divisions = list(await cursor.fetchall())
        driver_role = {"driver_role": True} if await driver_role_due_on(db, modules) else {}
        for division in divisions:
            cursor = await db.execute(
                "SELECT dp.discord_user_id, ti.name AS team_name, "
                "ti.full_name AS team_full_name "
                "FROM driver_season_assignments dsa "
                "JOIN driver_profiles dp ON dp.id = dsa.driver_profile_id "
                "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
                "JOIN team_instances ti ON ti.id = ts.team_instance_id "
                "WHERE dsa.division_id = ? AND dsa.committed = 1 "
                "AND dp.current_state = 'ASSIGNED' AND dp.is_test_driver = 0 "
                "ORDER BY CAST(dp.discord_user_id AS INTEGER)",
                (division["id"],),
            )
            steps.extend(
                PlannedStep(
                    GRANT_ROLES,
                    {
                        "user_id": int(driver["discord_user_id"]),
                        "division_id": int(division["id"]),
                        "division_name": str(division["name"]),
                        "team_name": str(driver["team_name"]),
                        "team_full_name": str(driver["team_full_name"]),
                        **driver_role,
                    },
                )
                for driver in await cursor.fetchall()
            )
        channel_id = ctx.payload.get("channel_id")
        if divisions and channel_id:
            steps.append(PlannedStep(POST_BATCH_NOTICE, {"channel_id": int(channel_id)}))
        for division in divisions:
            target = {"division_id": int(division["id"]), "division_name": str(division["name"])}
            if division["lineup_channel_id"]:
                steps.append(PlannedStep(REFRESH_LINEUP, target))
            if division["calendar_channel_id"]:
                steps.append(PlannedStep(POST_CALENDAR, target))
            # Each module hands back the jobs it plans for this division; whether each is due is
            # decided as it runs, by its own module's switch.
            steps.extend(
                job
                for jobs in await placements_confirmed.call(
                    db, int(division["id"]), str(division["name"])
                )
                for job in jobs
            )
        if divisions and channel_id:
            steps.append(PlannedStep(DELETE_BATCH_NOTICE, {"channel_id": int(channel_id)}))

        audit = AuditRecord(
            "SEASON_APPROVED",
            {"season_id": season_id, "stage": "PLACEMENTS"},
            {
                "season_id": season_id,
                "season_number": season_number,
                "stage": "ONGOING",
                "placements_committed": committed,
            },
        )
        return StepResult(
            result={
                "season_id": season_id,
                "season_number": season_number,
                "placements_committed": committed,
            },
            audits=(audit,),
            then=tuple(steps),
        )

    async def arm(ctx: StepContext) -> StepResult:
        """Arm every round of the season, read as the job runs, with the leads the modules answer.

        Each module answers the leads it wants set (`round_leads_read`) and core arms them for
        every round, whatever the modules: results always answers its submission, so every round
        leaves Not run. Save where results is on under test mode with weather off, whose
        `/test-mode advance` opens each round's wizard by hand, and where the submission, a lead
        left to the advance, is dropped (`results_left_to_advance`). Weather on arms each round's
        phases; the check-in jobs follow with attendance on. Every job is armed against its round
        and replaces its own (`replace_existing`), so a retry arms nothing twice.
        """
        season_id = int(ctx.payload["season_id"])
        season_number = int(ctx.payload["season_number"])
        divisions = await seasons.get_divisions(season_id)
        meta = {each.id: (season_number, each.tier) for each in divisions}
        rounds = [
            each
            for division in divisions
            for each in await seasons.get_division_rounds(division.id)
        ]
        server = await config.get_server_config()
        leads = await read_round_leads(round_leads_read)
        if results_left_to_advance(
            test_mode=server is not None and server.test_mode_active,
            results_on=await modules.is_enabled("results"),
            weather_on=await modules.is_enabled("weather"),
        ):
            leads = tuple(lead for lead in leads if not lead.left_to_advance)
        for each in rounds:
            number, tier = meta[each.division_id]
            round_jobs.arm_leads(each, leads, number, tier, now())
        return StepResult(result={"rounds": len(rounds)})

    async def post_batch_notice(ctx: StepContext) -> StepResult:
        guild = await _guild(ctx.bot)
        channel_id = int(ctx.step_payload["channel_id"])
        channel = as_text_channel(guild.get_channel(channel_id))
        if channel is None:
            raise StepFailedOnDiscord(
                f"the channel <#{channel_id}> no longer exists or cannot be posted in"
            )
        message = (await send_notice(
            channel, NOTICE_TEXT, mentions=discord.AllowedMentions.none()
        ))[-1]
        return StepResult(
            result={"message_id": message.id, "channel_id": channel_id, "link": message.jump_url}
        )

    def posted_notice(ctx: StepContext) -> dict[str, Any] | None:
        for view in ctx.steps:
            if view.name == POST_BATCH_NOTICE and (view.result or {}).get("message_id") is not None:
                return view.result
        return None

    async def notice_posted(ctx: StepContext) -> bool:
        """The notice is deleted only where it was posted: a discarded post leaves none."""
        return posted_notice(ctx) is not None

    async def delete_batch_notice(ctx: StepContext) -> StepResult:
        posted = posted_notice(ctx)
        if posted is None:
            return StepResult(result={"dropped": True})
        guild = await _guild(ctx.bot)
        channel = as_text_channel(guild.get_channel(int(posted["channel_id"])))
        if channel is None:
            return StepResult(result={"gone": True})
        try:
            await delete_notice(channel.get_partial_message(int(posted["message_id"])))
        except discord.NotFound:
            raise
        except discord.HTTPException as error:
            raise StepFailedOnDiscord(
                "the notice could not be deleted", result={"link": posted.get("link")}
            ) from error
        return StepResult(result={"deleted": True})

    async def tell_review_channel(ctx: StepContext) -> StepResult:
        """Tell the channel the review was read in how the approval ended, where the member's
        reply can no longer be updated: fourteen minutes on, or after a restart."""
        number = ctx.payload["season_number"]
        refused = ((_view(ctx, APPLY) or _EMPTY).result or {}).get("refused")
        if _applied(ctx):
            text = channel_approved(ctx.actor_id, number)
        elif refused:
            # Refused as the save was tried again, after the reply had gone: the reason is
            # given, as for a refusal as the approval first came up to run.
            text = channel_refused(ctx.actor_id, number, str(refused))
        else:
            text = channel_not_approved(ctx.actor_id, number)
        channel_id = int(ctx.payload["channel_id"])
        message_ids = await tell_channel(ctx.bot, channel_id, text, ctx.actor_id, ctx.kept)
        return StepResult(result={"told": True, "new": message_ids, "channel_id": channel_id})

    async def reply_lost(ctx: StepContext) -> bool:
        return not ctx.reply_updatable

    async def close(_db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        saved = _applied(ctx)
        if not saved:
            refused = (_view(ctx, APPLY) or _EMPTY).result
            if refused and refused.get("refused"):
                reply = str(refused["refused"])
                return StepResult(
                    result={"closed": True},
                    lines=(refusal_line(ctx.named, _BUTTON, reply_reason(reply)),),
                )
            return StepResult(result={"closed": True})
        applied = (_view(ctx, APPLY) or _EMPTY).result or {}
        line = (
            f"{ctx.named} | /season placements-review | Placements confirmed\n"
            f"  season: {applied.get('season_number', ctx.payload['season_number'])}"
            + "".join(f"\n  not done: {line}" for line in _left(ctx, steps))
        )
        return StepResult(result={"closed": True}, lines=(line,))

    # ── How each job is named, in the lines that say it stopped the queue ──────

    async def describe_apply(ctx: StepContext) -> str:
        return f"approving season {ctx.payload['season_number']}'s placements"

    async def describe_judge(ctx: StepContext) -> str:
        return f"judging again whether season {ctx.payload['season_number']} can still be approved"

    async def never_runs(ctx: StepContext) -> str:
        return f"no round of season {ctx.payload['season_number']} would ever run"

    async def describe_arm(ctx: StepContext) -> str:
        return f"arming the timed work of season {ctx.payload['season_number']}"

    async def describe_notice_post(ctx: StepContext) -> str:
        return (
            "posting the notice that the season's posts are being made in "
            f"<#{ctx.step_payload['channel_id']}>"
        )

    async def describe_notice_delete(ctx: StepContext) -> str:
        return (
            "deleting the notice that the season's posts are being made in "
            f"<#{ctx.step_payload['channel_id']}>"
        )

    async def describe_tell(ctx: StepContext) -> str:
        return (
            f"telling <#{ctx.payload['channel_id']}> how the approval of season "
            f"{ctx.payload['season_number']} ended"
        )

    async def describe_close(_ctx: StepContext) -> str:
        return "recording the season's approval"

    def tell_of_refusal(context: RefusedContext) -> tuple[FollowOn, ...]:
        """Where the member can no longer be told of a refusal at run, ask the change that tells
        the review's channel (`season_approval_tell_change`), saved with the refusal."""
        if context.reply_updatable:
            return ()
        number = context.payload["season_number"]
        channel_id = context.payload["channel_id"]
        return (
            FollowOn(
                TELL_KIND,
                {
                    "season_number": number,
                    "channel_id": channel_id,
                    "actor_id": context.actor_id,
                    "text": channel_refused(context.actor_id, number, context.reply),
                },
                f"Telling <#{channel_id}> that season {number} was not approved",
            ),
        )

    def tell_of_discard(context: DiscardedContext) -> tuple[FollowOn, ...]:
        """Where a league admin discards the approval stopped at its check, before anything of it
        began, and the member can no longer be told, ask the change that tells the review's
        channel the season was not approved (`season_approval_tell_change`)."""
        if context.reply_updatable:
            return ()
        number = context.payload["season_number"]
        channel_id = context.payload["channel_id"]
        return (
            FollowOn(
                TELL_KIND,
                {
                    "season_number": number,
                    "channel_id": channel_id,
                    "actor_id": context.actor_id,
                    "text": channel_not_approved(context.actor_id, number),
                },
                f"Telling <#{channel_id}> that season {number} was not approved",
            ),
        )

    def outcome(ctx: OutcomeContext) -> str:
        refusal = (_view(ctx, APPLY) or _EMPTY).result
        if refusal and refusal.get("refused"):
            return str(refusal["refused"])
        if not _applied(ctx):
            return NOT_SAVED
        applied = (_view(ctx, APPLY) or _EMPTY).result or {}
        text = (
            f"✅ **Season approved and activated!**\n"
            f"Season #{applied.get('season_number', ctx.payload['season_number'])} "
            f"(ID: {applied.get('season_id', ctx.payload['season_id'])})"
        )
        text += approval_checks.not_done_section(_left(ctx, steps, told=False))
        section = drawn_notices_section(_drawn_notices(ctx))
        if section:
            text += "\n\n" + section
        return text

    def doing(payload: dict[str, Any]) -> str:
        return f"Approving season {payload['season_number']}"

    steps: dict[str, Step] = {
        APPLY: Step(APPLY, StepKind.SAVE, apply, describe=describe_apply),
        JUDGE: Step(JUDGE, StepKind.ACT, judge, describe=describe_judge),
        ARM: Step(
            ARM, StepKind.ACT, arm, describe=describe_arm, undiscardable=never_runs
        ),
        GRANT_ROLES: driver_roles_step(roles),
        POST_BATCH_NOTICE: Step(
            POST_BATCH_NOTICE, StepKind.ACT, post_batch_notice, describe=describe_notice_post
        ),
        REFRESH_LINEUP: lineup_posting.lineup_step(lineups, name=REFRESH_LINEUP, now=now),
        **calendar_steps(seasons, drawing),
        **steps_of_the_modules(placements_confirmed_steps),
        DELETE_BATCH_NOTICE: Step(
            DELETE_BATCH_NOTICE, StepKind.DELETE, delete_batch_notice, still_due=notice_posted,
            describe=describe_notice_delete,
        ),
        TELL_REVIEW_CHANNEL: Step(
            TELL_REVIEW_CHANNEL, StepKind.ACT, tell_review_channel, still_due=reply_lost,
            describe=describe_tell,
        ),
        CLOSE: Step(CLOSE, StepKind.SAVE, close, describe=describe_close),
    }
    return ChangeType(
        kind=KIND,
        opening=(PlannedStep(APPLY), PlannedStep(TELL_REVIEW_CHANNEL), PlannedStep(CLOSE)),
        steps=steps,
        check=check,
        key=lambda payload: f"{KIND}:{payload['season_id']}",
        doing=doing,
        outcome=outcome,
        on_refused=tell_of_refusal,
        on_discarded=tell_of_discard,
    )


def season_approval_tell_change() -> ChangeType:
    """The change that tells the review's channel an approval was refused as it came up to run.

    The approval's `on_refused` asks for it, in the refusal's own save, where the member's reply
    can no longer be updated (a restart, or fourteen minutes on). Its one job posts the text the
    approval wrote into its payload, as the review's channel's notice, and stops the queue where
    Discord refuses it. It has no member to answer, so its outcome is empty.
    """

    async def check(_ctx: CheckContext) -> Verdict:
        return Verdict.go()

    async def tell(ctx: StepContext) -> StepResult:
        channel_id = int(ctx.payload["channel_id"])
        message_ids = await tell_channel(
            ctx.bot, channel_id, str(ctx.payload["text"]), ctx.actor_id, ctx.kept,
        )
        return StepResult(result={"told": True, "new": message_ids, "channel_id": channel_id})

    async def describe(ctx: StepContext) -> str:
        return (
            f"telling <#{ctx.payload['channel_id']}> that season "
            f"{ctx.payload['season_number']} was not approved"
        )

    return ChangeType(
        kind=TELL_KIND,
        opening=(PlannedStep(TELL_REVIEW_CHANNEL),),
        steps={
            TELL_REVIEW_CHANNEL: Step(TELL_REVIEW_CHANNEL, StepKind.ACT, tell, describe=describe)
        },
        check=check,
        key=lambda payload: f"{TELL_KIND}:{payload['season_number']}",
        doing=lambda payload: (
            f"Telling the review's channel that season {payload['season_number']} was not approved"
        ),
        outcome=lambda _ctx: "",
    )


# ── What the jobs left, read by the outcome and the closing line ────────────────────

_EMPTY = StepView(name="", payload={}, result=None, done=False)


async def _guild(bot: Any) -> discord.Guild:
    """The league's server, or `GuildUnavailable` where it is not in the cache."""
    guild = await league_guild(bot)
    if guild is None:
        raise GuildUnavailable("the league's server is not in the cache")
    return guild


def _view(ctx: OutcomeContext, name: str) -> StepView | None:
    """The last job named *name*: the save, tried again, is planned afresh, and the last stands."""
    return next((view for view in reversed(ctx.steps) if view.name == name), None)


def _discarded(view: StepView) -> bool:
    return "discarded" in (view.result or {})


def _applied(ctx: OutcomeContext) -> bool:
    """Whether the save went through: it is done, and neither refused nor discarded."""
    view = _view(ctx, APPLY)
    if view is None or not view.done:
        return False
    result = view.result or {}
    return not (_discarded(view) or result.get("refused") or result.get("unjudged"))


def _left(ctx: OutcomeContext, steps: Mapping[str, Step], *, told: bool = True) -> list[str]:
    """What was not done, one line for each job a league admin discarded, in the order of the
    jobs, the drivers whose roles were not granted gathered into one line. *told* adds the review's
    channel not told, which the member's reply cannot carry. A module's own opening post is named
    in its own step's words (`kept_line`), split on a newline where it hands back more than one
    (a table left standing in part, named on a line of its own); the jobs core still defines keep
    their own branches."""
    lines: list[str] = []
    ungranted: list[str] = []
    ungranted_at: int | None = None
    driver_role = False
    for view in ctx.steps:
        if not _discarded(view):
            continue
        each = view.payload
        words = kept_line(steps, view)
        if words is not None:
            lines.extend(words.split("\n"))
        elif view.name == GRANT_ROLES:
            if ungranted_at is None:
                ungranted_at = len(lines)
                lines.append("")
            ungranted.append(str(each["user_id"]))
            driver_role = driver_role or bool(each.get("driver_role"))
        elif view.name == POST_BATCH_NOTICE:
            lines.append(NOTICE_NOT_POSTED)
        elif view.name == REFRESH_LINEUP:
            lines.append(unposted_lineup_line(each["division_name"]))
        elif view.name == POST_CALENDAR:
            lines.append(
                f"**{each['division_name']}** — its calendar could not be posted. Run "
                f"`/division calendar-sync`."
            )
        elif view.name == standing_posts.DELETE_REPLACED:
            lines.append(standing_posts.not_deleted(view) or "")
        elif view.name == DELETE_BATCH_NOTICE:
            link = (view.result or {}).get("link")
            lines.append(
                f"{_NOTICE_NOT_DELETED}{f' ({link})' if link else ''}: delete it by hand."
            )
        elif told and view.name == TELL_REVIEW_CHANNEL:
            lines.append(f"<#{ctx.payload['channel_id']}> was not told how the approval ended")
    if ungranted_at is not None:
        lines[ungranted_at] = ungranted_line(ungranted, driver_role=driver_role)
    return lines


def _drawn_notices(ctx: OutcomeContext) -> tuple[DrawnNotices, ...]:
    """The notices of the pictures the approval drew, for the reply's one "Image notices" section:
    every calendar, lineup, opening standings and opening attendance sheet any job of it drew
    (`drawn_notices_in`), labelled and linked as the posting job's own log line is. A picture
    fallen back to text is not reported here — that is the posting's own log line — and the
    notices themselves are a line of the posting's job, in the log channel, so this reply carries
    them without the approval logging them again
    [IMG-PST-021, IMG-PST-025, IMG-PST-026]."""
    return drawn_notices_in(ctx.steps)
