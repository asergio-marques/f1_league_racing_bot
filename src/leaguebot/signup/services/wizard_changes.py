"""A driver's signup channel on the change queue (#439, slice 6b).

Sign Up asks `signup.start`, a change of the league lane: a press outside every conversation is a
command's, and the driver has no channel of their own to hold a lane yet. Its check is every
refusal the button has always made (test mode, a past account, a signup in progress or approved,
the module off or the window shut, the module not configured), then two the queue adds: a close
of the window waiting on the queue, since a driver let in behind it would be returned the moment
it ran, and a bot that may not create the channel, or a category with no room left, each refused
naming the cause so that nothing is left to stop the queue. Its jobs are:

- `delete_old_channel` takes down the channel an earlier signup of the driver left standing, a
  channel already gone being nothing to do;
- `create_channel` creates the driver's channel, **its record saving the wizard row** in the save
  that marks the job done, so the row names a channel only once it is certain to stand. A job
  that created a channel and failed to save its row keeps the channel's id; the next try deletes
  it before it creates another, so no channel is ever left unnamed;
- `start` (a save) moves the driver to Pending Signup Completion, `disarm_timers` takes away the
  timers an earlier signup left (a job after the save, never inside it: a save that fails leaves
  them), and `arm_inactivity` arms the 24 hours they have to answer, from the moment the job runs;
- `post_welcome` takes the typing away where the first question is answered by a button, and posts
  the welcome and that question in the new channel, with the "Signup | Started" line.

Cancel Signup asks `signup.end`, a change of the league lane too: its check refuses a signup that
has already ended, and its one job `end` (a save) returns the driver to Not Signed Up, ends the
wizard, takes away the timers, writes the "Withdrawn" line (a manager's cancellation, #502, the
"Cancelled" line and an audit entry) and asks back `signup.closing` (signup's
closing jobs, `closing_steps`) on the driver's own lane, so that a closing notice Discord refuses
stops that lane alone and the league's change is done. `end` cannot be discarded (#439, slice 8),
whatever ended the signup: dropped, a driver correcting their signup would stay in Pending Driver
Correction, an unsettled signup that refuses the season's placements, so a Discard on it is refused
and only a Retry moves it.

A held channel's deletion asks `signup.channel.delete` (`channel_delete_change`): the hold's
24-hour timer's own, on the driver's lane. The one job `delete_channel` deletes the channel, a
channel already gone being nothing to do, and its record deletes the wizard's row; Discord's
refusal stops the lane that asked.

The reason a manager types after Reject asks `signup.end` the same way, through the manager's
stored press: the message is not deleted at once, but by the first job of the `signup.closing` it
asks back, ahead of the notice that gives it.

A job that fails stops the queue (core specification [COR-QUE-030]).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.signup.models.switch import SWITCH_KEY
from leaguebot.signup.stores import signup_wizard_store
from leaguebot.signup.services.driver_naming import mention_or_name
from leaguebot.framework.models.change import (
    AuditRecord,
    ChangeOrigin,
    FollowOn,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.core.models.driver_profile import DriverState, InvalidDriverTransition
from leaguebot.core.services.drivers.driver_names import read_nationality_collected
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.services.queue.queue_records import (
    unfinished,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.framework.db.database import get_connection
from leaguebot.core.services.rounds import track_service
from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.framework.utils.log_lines import abandoned_line, name_of_member
from leaguebot.framework.utils.member_names import member_named
from leaguebot.signup.models.signup_module import WizardState
from leaguebot.utils.messages import as_written
from leaguebot.signup.services.closing_steps import (
    ARM_DELETION,
    CHANNEL_GONE,
    CLOSE_SIGNUP,
    DELETE_KIND,
    DISARM_TIMERS,
    END,
    EXPIRED,
    EXPIRED_NOTICE,
    INACTIVITY_TIMER,
    KIND as CLOSING,
    SIGNUP_NOTICE,
    closing_steps,
    disarm_timers_step,
    disarming,
    take_reason_down,
)
from leaguebot.signup.services.signup_module_service import signup_enabled_on
from leaguebot.signup.services.signup_settings import NOT_ENABLED
from leaguebot.signup.services.signup_posting import delete_channel, post
from leaguebot.signup.services.signup_views import (
    _BUTTON_OF, _NOTHING_DONE, IN_PROGRESS_STATES, SUPERSEDED, panel_superseded,
)
from leaguebot.signup.services.wizard_answers import (
    ANSWER,
    INACTIVITY,
    Accepted,
    Refused,
    judge_answer,
)
from leaguebot.signup.services.wizard_service import (
    QUESTION_ORDER, WizardService, build_step_view, is_asked,
)

if TYPE_CHECKING:
    from leaguebot.framework.services.queue.change_queue import ChangeQueue
    from leaguebot.core.services.settings.config_service import ConfigService
    from leaguebot.core.services.drivers.driver_service import DriverService
    from leaguebot.core.services.modules.image_drawing import ImageDrawing
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.core.services.drivers.team_service import TeamService
    from leaguebot.signup.services.signup_module_service import SignupModuleService

log = logging.getLogger(__name__)

START = "signup.start"
#: The change a member leaving the server asks, and its jobs.
MEMBER_LEFT = "signup.member_left"
LEAVE_JOB = "leave"
DELETE_OLD_CHANNEL = "delete_old_channel"
CREATE_CHANNEL = "create_channel"
START_JOB = "start"
ARM_INACTIVITY = "arm_inactivity"
POST_WELCOME = "post_welcome"
#: The job that deletes a held signup channel.
DELETE_CHANNEL = "delete_channel"
#: The job that ends a driver's signup (the kind, `END`, is in `closing_steps`).
END_JOB = "end"
#: The job, before `end`, that names the driver for the lines `end` writes: the lookup uses a
#: connection of its own, which a save must not wait on.
NAME_JOB = "name_driver"
#: Why a signup ends: the driver pressed Cancel Signup.
WITHDRAWN = "withdrawn"
#: Why a signup ends: a manager pressed Reject and typed the reason.
REJECTED = "rejected"
#: Why a signup ends: a league manager cancelled it with `/signup cancel` (#502).
CANCELLED = "cancelled"
#: What a manager is told whose reason arrives after the signup moved on.
REJECT_MOVED_ON = (
    f"⛔ This signup has moved on since you pressed {_BUTTON_OF['reject']}. "
    f"{_NOTHING_DONE['reject']}."
)
#: What a driver who presses Cancel Signup on a signup that has already ended is told.
SIGNUP_ENDED = "This signup has already ended. Nothing was changed."
#: What the driver's channel is told when they withdraw.
WITHDRAWN_NOTICE = (
    "❌ You have withdrawn your signup. This channel will be automatically deleted in 24 hours."
)
#: What the driver's channel is told when a manager cancels their signup, before the reason (where
#: one was given) and the hold on the channel.
CANCELLED_BY_MANAGER = "{who} ❌ Your signup has been cancelled by **{manager}**."
#: What a manager is told who cancels the signup of a driver with none under way.
NO_SIGNUP_IN_PROGRESS = "{name} has no signup in progress. Nothing was changed."
#: What a manager is told who cancels the signup of a driver approved and not yet placed.
ALREADY_APPROVED = (
    "{name}'s signup has already been approved. To turn them down, use `/driver reject`. "
    "Nothing was changed."
)
#: What a manager is told who cancels the signup of a driver placed in a seat.
ALREADY_PLACED = (
    "{name}'s signup has already been approved and they hold a seat. Nothing was changed."
)
#: What a manager is told who cancels the signup of a driver while a manager awaits a reason.
REASON_PENDING = (
    "A manager has pressed {button} on {name}'s signup and the reason is awaited. Nothing was "
    "changed: run `/signup cancel` again once the reason is given or has lapsed."
)


def cancellation_refusal(
    state: DriverState | None, name: str, pending_button: str | None = None
) -> str | None:
    """Why `/signup cancel` of the driver *name*, in *state* (None: no driver profile), is refused,
    or None where it may go ahead. Reads no store, so that the command and the queued change, which
    know the state from different places, judge it by one rule.

    A driver with no signup in progress is refused, an approved and unplaced one (Unassigned) with
    a pointer to `/driver reject`, which turns such a driver down, and a placed one without. A
    signup awaiting a reason that a manager pressed *pending_button* ("Reject" or "Request
    Changes") for is refused too: the queued change never passes it, for the reason lives in
    memory and a check reads only the database and the queue, so only the command and its form
    do.
    """
    if state in IN_PROGRESS_STATES:
        if pending_button is not None:
            return REASON_PENDING.format(button=pending_button, name=name)
        return None
    if state is DriverState.UNASSIGNED:
        return ALREADY_APPROVED.format(name=name)
    if state is DriverState.ASSIGNED:
        return ALREADY_PLACED.format(name=name)
    return NO_SIGNUP_IN_PROGRESS.format(name=name)

#: The most channels Discord lets a category hold.
CATEGORY_LIMIT = 50
#: Where a gone signup channel was found (`found` in a `CHANNEL_GONE` ending's payload): where the
#: review panel was due (the default), by the bot seeing the channel deleted, or at a restart.
PANEL = "panel"
DELETED = "deleted"
RESTART = "restart"
#: What each finding says in the log channel, after "Their signup channel".
_GONE_SENTENCE = {
    PANEL: "was gone when their review panel was due",
    DELETED: "was deleted",
    RESTART: "was found deleted when the bot restarted",
}

__all__ = [
    "ANSWER", "Accepted", "Refused", "judge_answer",
    "ALREADY_APPROVED", "ALREADY_PLACED", "CANCELLED", "CANCELLED_BY_MANAGER",
    "NO_SIGNUP_IN_PROGRESS", "REASON_PENDING", "cancellation_refusal",
    "ARM_INACTIVITY", "CHANNEL_GONE", "CREATE_CHANNEL", "DELETE_CHANNEL", "DELETE_KIND", "DELETE_OLD_CHANNEL", "DELETED", "END",
    "END_JOB", "EXPIRED", "INACTIVITY", "NAME_JOB", "delete_signup_channel",
    "PANEL", "POST_WELCOME", "REJECTED", "REJECT_MOVED_ON", "RESTART", "SIGNUP_ENDED", "START", "START_JOB", "WITHDRAWN",
    "WITHDRAWN_NOTICE",
    "LEAVE_JOB", "MEMBER_LEFT",
    "ask_channel_gone", "ask_member_left", "channel_delete_change", "end_change", "member_left_change", "start_change",
]


def start_change(
    *,
    modules: "ModuleService",
    config: "ConfigService",
    signup: Callable[[], "SignupModuleService"],
    drivers: Callable[[], "DriverService"],
    teams: Callable[[], "TeamService"],
    queue_of: Callable[[], "ChangeQueue"],
    closing_kinds: tuple[str, ...],
    cancel_timers: Callable[[str], None],
    now: Callable[[], datetime],
    arm_once: Callable[[str, str, datetime], None],
    drawing: "ImageDrawing",
) -> ChangeType:
    """The `signup.start` change type, for the builder to register.

    The payload is ``user_id`` (the driver's account, as text). *closing_kinds* are the kinds of
    the changes that close the window, one of which waiting on the queue refuses a Sign Up.
    *cancel_timers* takes away a driver's timers and *queue_of* is the change queue the welcome's buttons
    are handed. *drawing* is the image module's, which answers whether a nationality is accepted
    (`read_nationality_collected`): the wizard's first question and its frozen copy follow it.

    The driver's status moves only where the channel was made: `start`, like the 24 hours and the
    welcome, is not due where a Discard dropped `create_channel`, so that the driver is left able
    to press Sign Up again, as the outcome tells them. Nor are the 24 hours and the welcome due
    where a Discard dropped `start`: a signup never started is neither armed to lapse nor put its
    first question.
    """

    async def check(ctx: CheckContext) -> Verdict:
        user_id = str(ctx.payload["user_id"])
        server_cfg = await config.get_server_config()
        fake = await drivers().fake_driver_name(user_id)
        # A real driver never joins a server that is under test: test mode and a real league may
        # not share one, and a fake driver kept when test mode ends stays hidden until it is on
        # again. A fake driver's signup is started for it, with no member behind it, so it is the
        # one thing test mode admits.
        if server_cfg is not None and server_cfg.test_mode_active and fake is None:
            return Verdict.refuse(
                "⛔ Signups are closed while this server is in test mode. "
                "Ask an admin to turn it off."
            )
        # A past account of a driver signs nobody up (issue #243).
        current = await drivers().current_account(user_id)
        if current != user_id:
            return Verdict.refuse(
                f"⛔ This account is a past account of a driver in this league. Sign up from "
                f"<@{current}>, or ask a league manager to make this account the current one."
            )
        profile = await drivers().get_profile(user_id)
        if profile is not None and profile.current_state != DriverState.NOT_SIGNED_UP:
            if profile.current_state in IN_PROGRESS_STATES:
                if fake is not None:
                    return Verdict.refuse(f"⛔ **{fake}** already has a signup in progress.")
                return Verdict.refuse(
                    "⛔ You already have a signup in progress — check your private wizard channel."
                )
            # Every remaining state is an approved one (`APPROVED_STATES` and
            # `IN_PROGRESS_STATES` cover the six): a new state gets a wrong message rather than a
            # wrong signup.
            if fake is not None:
                return Verdict.refuse(f"⛔ **{fake}**'s signup has already been approved.")
            return Verdict.refuse(
                "⛔ Your signup has already been approved. You cannot sign up again."
            )
        # A Sign Up button the close could not delete stays pressable after the window shut.
        cfg = await signup().get_config()
        if not await modules.is_enabled(SWITCH_KEY) or (cfg is not None and not cfg.signups_open):
            return Verdict.refuse("⛔ Signups are closed.")
        if cfg is None:
            return Verdict.refuse("❌ Signup module is not configured. Contact an admin.")
        if await unfinished(ctx.db_path, closing_kinds):
            return Verdict.refuse(
                "⛔ Signups are being closed, so a new signup cannot start."
            )
        guild = await league_guild(ctx.bot)
        if fake is None and guild is not None and guild.get_member(int(user_id)) is None:
            # Leaving the server cancels a signup [SGN-END-026]: there is no one to
            # sign up.
            return Verdict.not_due("the member left the server before their signup channel was made")
        beside = None if guild is None or cfg.signup_channel_id is None else guild.get_channel(
            int(cfg.signup_channel_id)
        )
        category = getattr(beside, "category", None)
        if guild is not None:
            allowed = (
                category.permissions_for(guild.me) if category is not None
                else guild.me.guild_permissions
            )
            where = f"in **{category.name}**" if category is not None else "on the server"
            if not allowed.manage_channels:
                return Verdict.refuse(
                    f"⛔ The bot cannot create your signup channel: it lacks the **Manage "
                    f"Channels** permission {where}. Ask an admin."
                )
            if category is not None and len(category.channels) >= CATEGORY_LIMIT:
                return Verdict.refuse(
                    f"⛔ The bot cannot create your signup channel: the category "
                    f"**{category.name}** is full. Ask an admin."
                )
        return Verdict.go()

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        shared = {"user_id": str(payload["user_id"])}
        return (
            PlannedStep(DELETE_OLD_CHANNEL, dict(shared)),
            PlannedStep(CREATE_CHANNEL, dict(shared)),
            PlannedStep(START_JOB, dict(shared)),
            *disarming([shared["user_id"]]),
            PlannedStep(ARM_INACTIVITY, dict(shared)),
            PlannedStep(POST_WELCOME, dict(shared)),
        )

    async def _guild(ctx: StepContext) -> discord.Guild:
        guild = await league_guild(ctx.bot)
        if guild is None:
            raise StepFailedOnDiscord("the league's server could not be found")
        return guild

    def _created(ctx: StepContext) -> int | None:
        for view in ctx.steps:
            if view.name == CREATE_CHANNEL and view.done:
                channel_id = (view.result or {}).get("channel_id")
                return None if channel_id is None else int(channel_id)
        return None

    async def delete_old(ctx: StepContext) -> StepResult:
        existing = await signup().get_wizard(str(ctx.step_payload["user_id"]))
        guild = await _guild(ctx)
        if existing is None or existing.signup_channel_id is None:
            return StepResult(result={})
        old = guild.get_channel(existing.signup_channel_id)
        if old is None:
            return StepResult(result={"gone": True})
        await delete_channel(old, reason="Driver re-started signup wizard")
        return StepResult(result={})

    @posts_in_a_job
    async def create_channel(ctx: StepContext) -> StepResult:
        guild = await _guild(ctx)
        kept = (ctx.kept or {}).get("channel_id")
        if kept is not None:
            # A try that created the channel and failed to save its row left it standing.
            earlier = guild.get_channel(int(kept))
            if earlier is not None:
                try:
                    await delete_channel(earlier, reason="Replaced by a later try")
                except discord.NotFound:
                    pass
                except discord.HTTPException as error:
                    raise StepFailedOnDiscord(
                        "the channel an earlier try made could not be deleted",
                        result=dict(ctx.kept or {}),
                    ) from error
        user_id = str(ctx.step_payload["user_id"])
        fake = await drivers().fake_driver_name(user_id)
        member = None if fake is not None else guild.get_member(int(user_id))
        if fake is None and member is None:
            raise StepFailedOnDiscord("the member signing up could not be found on the server")
        # A fake driver has no member: it is named by its test name and the staff roles alone see
        # its channel.
        named = fake
        cfg = await signup().get_config()
        server_cfg = await config.get_server_config()
        try:
            made = await WizardService._create_wizard_channel(
                guild, member, cfg.signup_channel_id if cfg else None,
                server_cfg.manager_role_id if server_cfg else None,
                server_cfg.league_admin_role_id if server_cfg else None,
                name=named,
            )
        except discord.HTTPException as error:
            raise StepFailedOnDiscord(
                "the signup channel could not be created",
                notice="the bot needs the Manage Channels permission and room in its category",
            ) from error
        # The configuration is frozen as it stands as the channel is made. A driver is offered,
        # and answers with, the name every post shows; the shorthand is the league's own, for
        # typing, and is not put to a driver (#381). Whether a nationality is asked is the image
        # module's switch, which the frozen copy carries for every later step to read (a
        # correction among them), and which the first question follows.
        nationality_asked = await read_nationality_collected(ctx.db_path, drawing)
        snapshot = await signup().capture_config_snapshot(nationality_asked)
        default_teams = await teams().get_default_teams()
        snapshot.team_names = [t.full_name for t in default_teams if not t.is_reserve]
        snapshot.team_shorthands = {t.name: t.full_name for t in default_teams if not t.is_reserve}
        first_state = next(state for state in QUESTION_ORDER if is_asked(state, snapshot, {}))
        return StepResult(result={
            "channel_id": made.id,
            "state": first_state.value,
            "snapshot": json.dumps(signup()._snapshot_to_dict(snapshot)),
            "draft": {
                "discord_username": named if member is None else member.name,
                "server_display_name": named if member is None else member.display_name,
            },
            "at": now().isoformat(),
        })

    async def save_wizard(db: aiosqlite.Connection, ctx: StepContext, result: StepResult) -> None:
        made = result.result or {}
        # The start of a signup: any closing notice a past close still owes the driver goes.
        await signup_wizard_store.save_wizard(
            db, discord_user_id=str(ctx.step_payload["user_id"]), wizard_state=made["state"],
            signup_channel_id=int(made["channel_id"]), snapshot_json=made["snapshot"],
            draft_answers=made["draft"], current_lap_track_index=0,
            last_activity_at=made["at"],
        )

    async def start(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        user_id = str(ctx.step_payload["user_id"])
        prior = await drivers().state_of_account_on(db, user_id) or DriverState.NOT_SIGNED_UP
        await drivers().transition_on(db, user_id, DriverState.PENDING_SIGNUP_COMPLETION)
        # The move out of Not Signed Up is audited, as the later ones are, whoever started the
        # signup: the member pressing Sign Up (who has no profile until now), or a league admin
        # for a fake driver.
        return StepResult(
            result={},
            audits=(AuditRecord(
                "SIGNUP_START",
                {"state": prior.value, "discord_user_id": user_id},
                {"new_state": DriverState.PENDING_SIGNUP_COMPLETION.value},
            ),),
        )

    async def arm_inactivity(ctx: StepContext) -> StepResult:
        arm_once(INACTIVITY_TIMER, str(ctx.step_payload["user_id"]), now() + INACTIVITY)
        return StepResult(result={})

    async def has_channel(ctx: StepContext) -> bool:
        return _created(ctx) is not None

    async def has_started(ctx: StepContext) -> bool:
        """Whether the signup was started: its channel made and `start` not discarded."""
        return _created(ctx) is not None and not any(
            view.name == START_JOB and "discarded" in (view.result or {}) for view in ctx.steps
        )

    @posts_in_a_job
    async def post_welcome(ctx: StepContext) -> StepResult:
        user_id = str(ctx.step_payload["user_id"])
        guild = await _guild(ctx)
        found = guild.get_channel(_created(ctx) or 0)
        if not isinstance(found, discord.TextChannel):
            raise StepFailedOnDiscord("the signup channel could not be found to post in")
        record = await signup().get_wizard(user_id)
        if record is None or record.config_snapshot is None:
            raise StepFailedOnDiscord("the signup's record could not be found")
        fake = await drivers().fake_driver_name(user_id)
        member = None if fake is not None else guild.get_member(int(user_id))
        if record.wizard_state in WizardService._BUTTON_ONLY_STATES and member is not None:
            try:
                await WizardService._revoke_driver_write(found, member)
            except discord.HTTPException as error:
                raise StepFailedOnDiscord(
                    f"typing in the signup channel {found.id} could not be taken away"
                ) from error
        async with get_connection(ctx.db_path) as db:
            track_map = await track_service.get_track_name_map(db)
        greeted = f"**{fake}**" if fake is not None else f"<@{user_id}>"
        await standing_posts.remove_kept(ctx.bot, ctx.kept)
        message_ids = await post(
            found,
            f"Welcome to the signup wizard, {greeted}!\n"
            + WizardService._prompt_for_state(
                record.wizard_state, record.config_snapshot, track_name_map=track_map,
                fake=fake is not None,
            ),
            view=build_step_view(
                queue_of(), record.wizard_state, user_id, record.config_snapshot.team_names,
                signup=signup(), config=config, drivers=drivers(), fake=fake is not None,
                slots=record.config_snapshot.slots,
            ),
            mentions=discord.AllowedMentions(
                everyone=False, roles=False,
                users=[] if fake is not None else [discord.Object(id=int(user_id))],
            ),
            refused=f"the welcome could not be posted in channel {found.id}",
        )
        started = f"{ctx.named} | Signup | Started"
        if fake is not None:
            started += f"\n  driver: {fake}"
        return StepResult(result={"new": message_ids, "channel_id": found.id}, lines=(started,))

    async def describe_delete(_ctx: StepContext) -> str:
        return "deleting the channel of the driver's earlier signup"

    async def describe_create(_ctx: StepContext) -> str:
        return "creating the driver's signup channel"

    async def describe_start(_ctx: StepContext) -> str:
        return "starting the driver's signup"

    async def describe_arm(_ctx: StepContext) -> str:
        return "arming the signup's 24 hours"

    async def describe_welcome(_ctx: StepContext) -> str:
        return "welcoming the driver in their signup channel"

    def outcome(ctx: OutcomeContext) -> str:
        views = {view.name: view for view in ctx.steps}
        created = views.get(CREATE_CHANNEL)
        # A fake driver's signup is started by a league admin, who is told of the fake driver
        # and not of "your" signup.
        fake_name = ctx.payload.get("fake_name")
        if created is None or "discarded" in (created.result or {}):
            if fake_name is not None:
                return (
                    f"⚠️ **{fake_name}**'s signup channel could not be created and was "
                    "discarded. Run `/signup start` again."
                )
            return (
                "⚠️ Your signup channel could not be created and was discarded. "
                "Press Sign Up again."
            )
        channel = f"<#{(created.result or {})['channel_id']}>"
        text = (
            f"✅ **{fake_name}**'s signup channel has been created: {channel}"
            if fake_name is not None else f"✅ Your signup channel has been created: {channel}"
        )
        # Each job an admin discarded is named, so that the reply says what was not done.
        notes = {
            DELETE_OLD_CHANNEL: (
                f"The channel of {'its' if fake_name else 'your'} earlier signup could not be "
                "deleted and was left standing: ask a league manager to delete it."
            ),
            START_JOB: (
                f"{'Its' if fake_name else 'Your'} signup was not started and was discarded: "
                + ("run `/signup start` again to start over."
                   if fake_name else "press Sign Up again to start over.")
            ),
            ARM_INACTIVITY: (
                f"{'Its' if fake_name else 'Your'} signup's 24 hours were not armed and were "
                "discarded, so it will not lapse by itself until the bot starts again."
            ),
            POST_WELCOME: "The welcome could not be posted and was discarded.",
        }
        for name, note in notes.items():
            view = views.get(name)
            if view is not None and "discarded" in (view.result or {}):
                text += f"\n{note}"
        return text

    steps: dict[str, Step] = {
        DELETE_OLD_CHANNEL: Step(
            DELETE_OLD_CHANNEL, StepKind.DELETE, delete_old, describe=describe_delete
        ),
        CREATE_CHANNEL: Step(
            CREATE_CHANNEL, StepKind.ACT, create_channel, describe=describe_create,
            record=save_wizard,
        ),
        START_JOB: Step(
            START_JOB, StepKind.SAVE, start, still_due=has_channel, describe=describe_start
        ),
        DISARM_TIMERS: disarm_timers_step(cancel_timers=cancel_timers, still_due=has_started),
        ARM_INACTIVITY: Step(
            ARM_INACTIVITY, StepKind.ACT, arm_inactivity, still_due=has_started,
            describe=describe_arm,
        ),
        POST_WELCOME: Step(
            POST_WELCOME, StepKind.ACT, post_welcome, still_due=has_started,
            describe=describe_welcome,
        ),
    }
    return ChangeType(
        kind=START,
        opening=(),
        plan=plan,
        steps=steps,
        check=check,
        key=lambda payload: f"{START}:{payload['user_id']}",
        doing=lambda payload: "Signing up",
        outcome=outcome,
    )


def end_key(payload: dict[str, Any]) -> str:
    """The key of an ending, which the queue refuses to ask twice in a row on a lane.

    Each kind of ending (withdrawal, rejection, expiry, cancellation, channel gone) has its own
    key per driver: an ending asked behind a different ending of the same driver (a withdrawal
    behind an expiry that proves not due, a Reject reason behind a withdrawal) is then queued and
    judged by its own check when its turn comes, never refused as a repeat of an ask nobody made,
    and never lost where the ending ahead of it is dropped. Two endings of the same kind in a row
    are still one ask, and are refused as a repeat.
    """
    return f"{END}:{payload.get('reason')}:{payload['user_id']}"


def end_change(
    *,
    signup: Callable[[], "SignupModuleService"],
    drivers: Callable[[], "DriverService"],
    cancel_timers: Callable[[str], None],
    cancel_unclosed_timers: Callable[[str], None],
    now: Callable[[], datetime],
    arm_once: Callable[[str, str, datetime], None],
) -> ChangeType:
    """The `signup.end` change type, for the builder to register.

    The payload is ``user_id`` (the driver's account, as text) and ``reason``: `WITHDRAWN` (the
    driver pressed Cancel Signup), `REJECTED` (a manager pressed Reject and typed the reason: the
    payload then carries ``actor_id`` and ``actor_name`` (the manager), ``text`` (the reason) and
    ``reason_message_id`` (the message it was typed in) and ``panel_message_id`` with
    ``panel_channel_id`` (the review panel message pressed and its channel, None where unknown),
    by which the check refuses a rejection whose panel a fresh one has since replaced
    (`panel_superseded`)), `CANCELLED` (a league manager ran
    `/signup cancel` and gave the form's optional reason: the payload carries ``actor_id`` and
    ``actor_name`` (the manager) and ``text`` (the reason, None where none was given)), `EXPIRED` (their 24 hours ran out,
    asked by the timer or at a restart, with the signup channel's id as ``channel_id``), or
    `CHANNEL_GONE` (their signup channel was gone: where their review panel was due, or deleted
    while the signup was under way, seen by the bot or found at a restart. The payload carries
    ``channel_id``, None where the wizard names none, ``named``, the driver's name, found by the
    asker, and ``found``, `PANEL` (the default), `DELETED` or `RESTART`). Its job
    `end` is a save, after `name_driver` (which `CHANNEL_GONE` does without, having its name), which finds the driver's name for the line (the lookup
    uses a connection of its own, which a save must not wait on): the driver is moved to Not
    Signed Up and the wizard ended in the same save, and the line written
    ("Withdrawn", "Rejected" with the manager and the reason, or the lapse), and, for the three
    endings a person decides (`WITHDRAWN`, `REJECTED`, `CANCELLED`), the audit entry (`SIGNUP_WITHDRAW`,
    `SIGNUP_REJECT`, `SIGNUP_CANCEL`) naming the driver and the state they left; the bot's own
    endings (the lapse, a gone channel) write none; `disarm_timers`
    takes the timers away after it, as a job of its own, so that a save that fails keeps them. Where a
    closing follows on the driver's own lane (every reason but a gone channel), the job leaves the
    channel's deletion timer, which that closing arms, to *cancel_unclosed_timers*' own to keep:
    the two lanes run alongside each other, and the job may run after the closing.

    A withdrawal is refused by the check unless the driver's signup is still under way (answering,
    awaiting approval, or awaiting or making a correction): a driver not signed up, approved
    (Unassigned) or placed (Assigned) is told the signup has already ended and nothing changes, their
    state, seat and roles as they were; it asks back `signup.closing` for the driver's channel, which holds the
    notice, the lock and the deletion's arming on the channel's own lane. A cancellation is refused unless signup is on
    and the driver's signup is still under way (`cancellation_refusal`, which reads the state alone):
    the refusal that a manager is typing a reason is made by the command and its form, never here,
    since a check reads only the database and the queue. It ends the signup at once, whatever state
    it was in (a correction awaited or being made included), writes the "Cancelled" line and the
    `SIGNUP_CANCEL` audit entry in the one save that moves the driver, and asks back the same
    `signup.closing` a withdrawal does, its notice naming the manager and giving the reason where
    there is one. A rejection is refused
    where the driver no longer awaits review (another manager approved them, they withdrew, a
    correction was asked for), telling the manager so and changing nothing, and otherwise asks back
    the same change, whose first job deletes the manager's reason message and whose notice gives
    the reason. An expiry is the league's
    whole (a timer is a command's, decision 31): the change carries those three jobs itself, after
    `end`. It is not due, and is dropped, where the driver's wizard is parked or they are not
    mid-signup any longer, where signup is off (the module's work does not run while it is off), and
    where an answer typed before the 24 hours ran out is still waiting
    on the driver's lane (the time typed counts, Q22). A gone channel's ending is due only while
    the driver is signing up (answering, awaiting approval, or awaiting or making a correction)
    and their wizard still names that channel: it posts, locks and deletes nothing, the channel
    being gone, and writes the one line, which says how the channel was found gone. *cancel_timers* takes away a driver's
    timers, and *now* and
    *arm_once* are the queue's clock and the scheduler service's one-off timer, for the deletion.
    """
    #: The states from which a wizard still collecting answers can expire.
    expirable = (DriverState.PENDING_SIGNUP_COMPLETION, DriverState.PENDING_DRIVER_CORRECTION)

    def last_activity(record: Any) -> datetime | None:
        """When the driver last answered (or the signup began), or None where none is recorded."""
        if not record.last_activity_at:
            return None
        last = datetime.fromisoformat(record.last_activity_at)
        return last if last.tzinfo is not None else last.replace(tzinfo=timezone.utc)

    async def answered_in_time(ctx: CheckContext, record: Any) -> bool:
        """Whether an answer typed within the 24 hours waits on the driver's lane. An answer
        carrying no time (a button pressed) was pressed on a question still standing."""
        last = last_activity(record)
        if last is None:
            return False
        deadline = last + INACTIVITY
        for waiting in await unfinished(ctx.db_path, [ANSWER]):
            if record.signup_channel_id is None or (
                int(waiting.get("channel_id", 0)) != int(record.signup_channel_id)
            ):
                continue
            typed = waiting.get("typed_at")
            if typed is None or datetime.fromisoformat(typed) <= deadline:
                return True
        return False

    async def check(ctx: CheckContext) -> Verdict:
        user_id = str(ctx.payload["user_id"])
        profile = await drivers().get_profile(user_id)
        if ctx.payload.get("reason") == EXPIRED:
            async with get_connection(ctx.db_path) as db:
                switched_on = await signup_enabled_on(db)
            if not switched_on:
                return Verdict.not_due("signup is off")
            record = await signup().get_wizard(user_id)
            if record is None or record.wizard_state == WizardState.UNENGAGED:
                return Verdict.not_due("the signup is no longer collecting answers")
            if profile is None or profile.current_state not in expirable:
                return Verdict.not_due("the driver is no longer part-way through signing up")
            if await answered_in_time(ctx, record):
                return Verdict.not_due("an answer typed in time waits its turn")
            # A timer that fires early (an earlier answer's, a correction's) never ends a live
            # signup: the 24 hours are counted from the driver's last answer.
            last = last_activity(record)
            if last is not None and last + INACTIVITY > now():
                return Verdict.not_due("the driver has answered within the last 24 hours")
            return Verdict.go()
        if ctx.payload.get("reason") == CHANNEL_GONE:
            async with get_connection(ctx.db_path) as db:
                named_channel = await (await db.execute(
                    "SELECT signup_channel_id FROM signup_wizard_records "
                    "WHERE discord_user_id = ?", (user_id,),
                )).fetchone()
            asked = ctx.payload.get("channel_id")
            held = None if named_channel is None else named_channel["signup_channel_id"]
            if (
                profile is None
                or profile.current_state not in IN_PROGRESS_STATES
                # A payload naming no channel is for a wizard that names none either.
                or (held is None) != (asked is None)
                or (held is not None and asked is not None and int(held) != int(asked))
            ):
                return Verdict.not_due("the signup has ended or moved to another channel")
            return Verdict.go()
        if ctx.payload.get("reason") == CANCELLED:
            async with get_connection(ctx.db_path) as db:
                switched_on = await signup_enabled_on(db)
            if not switched_on:
                return Verdict.refuse(NOT_ENABLED)
            # Judged on the database alone: a reason a manager is typing lives in memory, and
            # is refused at the ask (#502).
            refusal = cancellation_refusal(
                None if profile is None else profile.current_state,
                await mention_or_name(ctx.db_path, user_id),
            )
            if refusal is not None:
                return Verdict.refuse(f"⛔ {refusal}", refusal)
            return Verdict.go()
        if ctx.payload.get("reason") == REJECTED:
            # A signup that has moved on since the press: approved by another manager, withdrawn,
            # or already sent back for a correction (#492). The reason is too late to act on.
            if profile is None or profile.current_state != DriverState.PENDING_ADMIN_APPROVAL:
                return Verdict.refuse(REJECT_MOVED_ON)
            # A fresh review panel has replaced the one pressed, since the press.
            if panel_superseded(
                ctx.payload.get("panel_message_id"), ctx.payload.get("panel_channel_id"),
                await signup().get_review_panel(user_id),
            ):
                return Verdict.refuse(f"⛔ {SUPERSEDED}", SUPERSEDED)
            return Verdict.go()
        # A withdrawal is for a signup still under way. A driver already approved (Unassigned) or
        # placed (Assigned) may be moved to Not Signed Up by the driver state machine, but not by
        # a leftover Cancel Signup button: their state, seat and roles stand (#444).
        if profile is None or profile.current_state not in IN_PROGRESS_STATES:
            if ctx.origin is ChangeOrigin.MEMBER:
                return Verdict.refuse(f"⛔ {SIGNUP_ENDED}", SIGNUP_ENDED)
            return Verdict.not_due("the signup has already ended")
        return Verdict.go()

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        user_id = str(payload["user_id"])
        shared_end = {"user_id": user_id, "reason": payload["reason"]}
        if payload["reason"] == CHANNEL_GONE:
            # The panel's job found the name; the channel is gone, so nothing follows `end`.
            shared_end.update({key: payload[key] for key in ("channel_id", "named")})
            shared_end["found"] = payload.get("found", PANEL)
            return (PlannedStep(END_JOB, shared_end), *disarming([user_id]))
        if payload["reason"] == REJECTED:
            shared_end.update({
                key: payload[key]
                for key in ("actor_id", "actor_name", "text", "reason_message_id")
            })
        if payload["reason"] == CANCELLED:
            shared_end.update({key: payload[key] for key in ("actor_id", "actor_name")})
            shared_end["text"] = payload.get("text")
        planned = [
            PlannedStep(NAME_JOB, {"user_id": user_id}), PlannedStep(END_JOB, shared_end),
            *disarming([user_id], keep_deletion=True),
        ]
        channel_id = payload.get("channel_id")
        if payload["reason"] == EXPIRED and channel_id is not None:
            shared = {"user_id": user_id, "channel_id": int(channel_id)}
            planned += [
                PlannedStep(SIGNUP_NOTICE, {**shared, "notice": EXPIRED_NOTICE}),
                PlannedStep(CLOSE_SIGNUP, shared),
                PlannedStep(ARM_DELETION, shared),
            ]
        return tuple(planned)

    async def end(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        user_id = str(ctx.step_payload["user_id"])
        cursor = await db.execute(
            "SELECT signup_channel_id FROM signup_wizard_records WHERE discord_user_id = ?",
            (user_id,),
        )
        wizard_row = await cursor.fetchone()
        prior_state = await drivers().state_of_account_on(db, user_id)
        prior = None if prior_state is None else prior_state.value
        await drivers().transition_on(db, user_id, DriverState.NOT_SIGNED_UP)
        await signup_wizard_store.end_wizard(db, user_id)
        named = member_named(None, int(user_id))
        fake = False
        for view in ctx.steps:
            if view.name == NAME_JOB and view.done:
                named = str((view.result or {}).get("named") or named)
                fake = bool((view.result or {}).get("fake"))
        # A fake driver is no member to mention: the notice names it by its test name.
        who = f"**{named}**" if fake else f"<@{user_id}>"
        if ctx.step_payload["reason"] == CHANNEL_GONE:
            payload = ctx.step_payload
            where = (
                "" if payload["channel_id"] is None else f"  channel: <#{payload['channel_id']}>\n"
            )
            return StepResult(result={}, lines=(
                f"{payload['named']} | Signup | Ended\n{where}"
                f"  Their signup channel {_GONE_SENTENCE[payload.get('found', PANEL)]}, so their "
                "signup ended. They may press Sign Up again while signups are open.",
            ))
        if ctx.step_payload["reason"] == EXPIRED:
            # The lapse is the whole of the expiry's line: its notice, lock and deletion are the
            # change's own jobs after this one.
            return StepResult(result={}, lines=(abandoned_line(
                named, "the signup wizard", lapsed=True,
                detail=(
                    "The signup was cancelled after 24 hours without an answer. "
                    "They may press Sign Up again while signups are open."
                ),
            ),))
        follow_ons: tuple[FollowOn, ...] = ()
        if ctx.step_payload["reason"] == REJECTED:
            payload = ctx.step_payload
            manager = member_named(payload["actor_name"], int(payload["actor_id"]))
            if wizard_row is not None and wizard_row["signup_channel_id"] is not None:
                follow_ons = (FollowOn(
                    CLOSING,
                    {
                        "user_id": user_id, "channel_id": int(wizard_row["signup_channel_id"]),
                        "fake_name": named if fake else None,
                        "notice": (
                            f"{who} ❌ Your signup has been rejected by "
                            f"**{as_written(payload['actor_name'])}**.\n**Reason:** {payload['text']}\n"
                            "This channel will be automatically deleted in 24 hours."
                        ),
                        "reason_message_id": int(payload["reason_message_id"]),
                    },
                    "Closing a rejected signup",
                ),)
            return StepResult(
                result={},
                audits=(AuditRecord(
                    "SIGNUP_REJECT",
                    {"state": prior, "discord_user_id": user_id},
                    {"new_state": DriverState.NOT_SIGNED_UP.value, "reason": payload["text"]},
                ),),
                lines=(
                    f"{manager} | Signup | Rejected\n  driver: {named}\n  reason: {payload['text']}",
                ),
                follow_ons=follow_ons,
            )
        if ctx.step_payload["reason"] == CANCELLED:
            payload = ctx.step_payload
            manager = member_named(payload["actor_name"], int(payload["actor_id"]))
            text = payload.get("text")
            if wizard_row is not None and wizard_row["signup_channel_id"] is not None:
                notice = CANCELLED_BY_MANAGER.format(
                    who=who, manager=as_written(payload["actor_name"])
                )
                if text:
                    notice += f"\n**Reason:** {text}"
                follow_ons = (FollowOn(
                    CLOSING,
                    {
                        "user_id": user_id, "channel_id": int(wizard_row["signup_channel_id"]),
                        "fake_name": named if fake else None,
                        "notice": f"{notice}\nThis channel will be automatically deleted in 24 hours.",
                    },
                    "Closing a cancelled signup",
                ),)
            because = f"\n  reason: {text}" if text else ""
            return StepResult(
                result={},
                audits=(AuditRecord(
                    "SIGNUP_CANCEL",
                    {"state": prior, "discord_user_id": user_id},
                    {"new_state": DriverState.NOT_SIGNED_UP.value, "reason": text},
                ),),
                lines=(f"{manager} | Signup | Cancelled\n  driver: {named}{because}",),
                follow_ons=follow_ons,
            )
        if wizard_row is not None and wizard_row["signup_channel_id"] is not None:
            follow_ons = (FollowOn(
                CLOSING,
                {
                    "user_id": user_id, "channel_id": int(wizard_row["signup_channel_id"]),
                    "fake_name": named if fake else None,
                    "notice": WITHDRAWN_NOTICE,
                },
                "Closing a withdrawn signup",
            ),)
        return StepResult(
            result={},
            audits=(AuditRecord(
                "SIGNUP_WITHDRAW",
                {"state": prior, "discord_user_id": user_id},
                {"new_state": DriverState.NOT_SIGNED_UP.value},
            ),),
            lines=(
                f"{ctx.named} | Signup | Withdrawn\n  driver: {named}" if fake
                else f"{named} | Signup | Withdrawn",
            ),
            follow_ons=follow_ons,
        )

    async def name_driver(ctx: StepContext) -> StepResult:
        user_id = ctx.step_payload["user_id"]
        fake_name = await drivers().fake_driver_name(str(user_id))
        named = fake_name or await name_of_member(ctx.bot, int(user_id))
        return StepResult(result={"named": named, "fake": fake_name is not None})

    async def describe_name(ctx: StepContext) -> str:
        who = await mention_or_name(ctx.db_path, ctx.step_payload["user_id"])
        return f"finding the name of {who} for the record"

    async def describe_end(ctx: StepContext) -> str:
        who = await mention_or_name(ctx.db_path, ctx.step_payload["user_id"])
        return f"ending the signup of {who}"

    async def would_never_end(ctx: StepContext) -> str:
        who = await mention_or_name(ctx.db_path, ctx.step_payload["user_id"])
        if ctx.step_payload["reason"] == CHANNEL_GONE:
            if ctx.step_payload.get("found", PANEL) != PANEL:
                return (
                    f"{who}'s signup would stay under way with no "
                    "signup channel, so they could neither finish it nor sign up again, and "
                    "while they await review or a correction the season's placements could not "
                    "be confirmed"
                )
            return (
                f"{who} would be left awaiting approval with no "
                "signup channel and no review panel, and the season's placements could not be "
                "confirmed"
            )
        # Keyed on the reason, not the state: only a rejection is certain to be of a signup
        # awaiting review. A withdrawal or a cancellation may end any signup under way, so
        # the plain text below, which is true of them all, serves them.
        if ctx.step_payload["reason"] == REJECTED:
            return (
                f"{who} would stay awaiting review, and the "
                "season's placements could not be confirmed"
            )
        return (
            f"{who}'s signup would never end, and the season's "
            "placements could not be confirmed"
        )

    def outcome(ctx: OutcomeContext) -> str:
        views = {view.name: view for view in ctx.steps}
        expired = ctx.payload.get("reason") == EXPIRED
        rejected = ctx.payload.get("reason") == REJECTED
        if rejected:
            return "✅ Signup rejected."
        if ctx.payload.get("reason") == CANCELLED:
            return "✅ Signup cancelled."
        if ctx.payload.get("reason") == CHANNEL_GONE:
            return "✅ The signup has ended: its signup channel was gone."
        if expired:
            left = [name for name in (SIGNUP_NOTICE, CLOSE_SIGNUP, ARM_DELETION)
                    if name in views and "discarded" in (views[name].result or {})]
            return "✅ The signup has expired." + (
                f"\nDiscarded, and not done: {', '.join(left)}." if left else ""
            )
        return "✅ Your signup has been withdrawn."

    return ChangeType(
        kind=END,
        opening=(),
        plan=plan,
        steps={
            NAME_JOB: Step(NAME_JOB, StepKind.ACT, name_driver, describe=describe_name),
            END_JOB: Step(
                END_JOB, StepKind.SAVE, end, describe=describe_end,
                undiscardable=would_never_end,
            ),
            DISARM_TIMERS: disarm_timers_step(
                cancel_timers=cancel_timers, cancel_unclosed_timers=cancel_unclosed_timers,
            ),
            **closing_steps(now=now, arm_once=arm_once),
        },
        check=check,
        key=end_key,
        doing=lambda payload: (
            "Ending a signup" if payload.get("reason") in (EXPIRED, CHANNEL_GONE)
            else "Rejecting a signup" if payload.get("reason") == REJECTED
            else "Cancelling a signup" if payload.get("reason") == CANCELLED
            else "Withdrawing a signup"
        ),
        outcome=outcome,
        on_refused=take_reason_down,
        on_discarded=take_reason_down,
    )


@posts_in_a_job
async def delete_signup_channel(ctx: StepContext, reason: str) -> StepResult:
    """Delete the signup channel the step's payload names, for *reason*: a channel already gone is
    nothing to do (``gone``), and one Discord refuses fails the job, which stops the queue."""
    guild = await league_guild(ctx.bot)
    if guild is None:
        raise StepFailedOnDiscord("the league's server could not be found")
    found = guild.get_channel(int(ctx.step_payload["channel_id"]))
    if found is None:
        return StepResult(result={"gone": True})
    try:
        await delete_channel(found, reason=reason)
    except discord.NotFound:
        return StepResult(result={"gone": True})
    except discord.HTTPException as error:
        raise StepFailedOnDiscord(f"the signup channel {found.id} could not be deleted") from error
    return StepResult(result={})


def channel_delete_change(
    *, signup: Callable[[], "SignupModuleService"], now: Callable[[], datetime]
) -> ChangeType:
    """The `signup.channel.delete` change type, for the builder to register.

    The payload is ``user_id`` (the account whose wizard holds the channel), ``channel_id`` (the
    channel held). A hold's 24-hour timer asks it on the driver's own lane (``channel:<id>``),
    where Discord's refusal stops that lane alone. It is not due, and is dropped, where the
    driver's wizard no longer names the channel, a new signup or a move to another account having
    taken it over, or where the hold's end (the row's ``held_until``) is still ahead of *now*, the
    queue's clock: a timer that fires early deletes nothing, and one lost to a restart is made up
    by the start-up step, which asks for each hold past its end. Signup being off does not stop
    it: a held channel is still deleted on time, the one piece of signup's work that runs while
    the module is off. Its one job `delete_channel` deletes the channel, one already gone being
    nothing to do, and its record
    deletes the wizard's row in the save that marks the job done, so the row names a channel only
    while the channel may stand. *signup* is a getter, so that the service is the one the bot
    holds when the job runs.
    """

    async def check(ctx: CheckContext) -> Verdict:
        row = await signup().get_wizard(str(ctx.payload["user_id"]))
        if row is None or row.signup_channel_id != int(ctx.payload["channel_id"]):
            return Verdict.not_due("the driver no longer holds that signup channel")
        if row.held_until is not None and datetime.fromisoformat(row.held_until) > now():
            return Verdict.not_due("the hold on the signup channel has not yet run out")
        return Verdict.go()

    async def held(ctx: StepContext) -> bool:
        row = await signup().get_wizard(str(ctx.step_payload["user_id"]))
        return row is not None and row.signup_channel_id == int(ctx.step_payload["channel_id"])

    async def delete(ctx: StepContext) -> StepResult:
        return await delete_signup_channel(ctx, "Signup wizard channel hold expired")

    async def forget(db: aiosqlite.Connection, ctx: StepContext, _result: StepResult) -> None:
        await signup_wizard_store.delete_wizard(db, str(ctx.step_payload["user_id"]))

    async def describe(ctx: StepContext) -> str:
        return f"deleting the signup channel <#{ctx.step_payload['channel_id']}>"

    def outcome(ctx: OutcomeContext) -> str:
        deleted = {view.name: view for view in ctx.steps}.get(DELETE_CHANNEL)
        if deleted is not None and "discarded" in (deleted.result or {}):
            return "⚠️ The signup channel was not deleted: the job was discarded."
        return "✅ The signup channel has been deleted."

    return ChangeType(
        kind=DELETE_KIND,
        opening=(),
        plan=lambda payload: (PlannedStep(DELETE_CHANNEL, {
            "user_id": str(payload["user_id"]), "channel_id": int(payload["channel_id"]),
        }),),
        steps={
            DELETE_CHANNEL: Step(
                DELETE_CHANNEL, StepKind.DELETE, delete, still_due=held, describe=describe,
                record=forget,
            ),
        },
        check=check,
        key=lambda payload: f"{DELETE_KIND}:{payload['user_id']}",
        doing=lambda payload: "Deleting a signup channel",
        outcome=outcome,
        lane=lambda payload: f"channel:{int(payload['channel_id'])}",
        writes=("signup_wizard_records",),
    )


async def ask_member_left(
    queue: "ChangeQueue", db_path: str, user_id: str, name: str | None = None
) -> int | None:
    """Ask the queue, as the bot, to clean up after *user_id* leaving the league's server
    (`signup.member_left`): asked for every member who leaves, whoever they are, since the
    change's own check decides what there is to clean up. *name* is the member's name on the
    server, which the line names a placed driver by where they have no signup record. Gives the
    change's id, or None where there is nothing to do (that check judges it, and drops the
    change)."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT signup_channel_id FROM signup_wizard_records WHERE discord_user_id = ?",
            (user_id,),
        )
        row = await cursor.fetchone()
    return await queue.ask(
        MEMBER_LEFT,
        {
            "user_id": user_id, "name": name,
            "channel_id": None if row is None else row["signup_channel_id"],
        },
        what=f"cleaning up after <@{user_id}> leaving the server",
        origin=ChangeOrigin.BOT,
    )


async def ask_channel_gone(
    queue: "ChangeQueue", *, user_id: str, channel_id: int, named: str, found: str,
    fake: str | None = None,
) -> int | None:
    """Ask the queue, as the bot, to end the signup of *user_id* whose signup channel *channel_id*
    is gone (`signup.end`, reason `CHANNEL_GONE`): *found* is `DELETED` where the bot saw the
    channel deleted and `RESTART` where a restart found it gone, and *named* is the driver's name
    for the log, found by the asker. *fake* is the driver's test name where they are a fake
    driver, found by the asker too: the change's own words then name them by it and never by
    their ID, as the queue repeats them in a stopped lane's line.
    The change's own check drops the ask where the driver is no longer signing up or their wizard
    names another channel. Gives the change's id, or None where it was dropped."""
    return await queue.ask(
        END,
        {
            "user_id": user_id, "reason": CHANNEL_GONE, "channel_id": int(channel_id),
            "named": named, "found": found,
        },
        what=f"ending the signup of {fake or f'<@{user_id}>'}, their signup channel deleted",
        origin=ChangeOrigin.BOT,
    )


def member_left_change(
    *,
    signup: Callable[[], "SignupModuleService"],
    drivers: Callable[[], "DriverService"],
    cancel_timers: Callable[[str], None],
) -> ChangeType:
    """The `signup.member_left` change type, for the builder to register, on the league lane (a
    member leaving counts as a command, and the driver's status is the league's).

    The payload is ``user_id`` (the account that left), ``name`` (their name on the server) and
    ``channel_id`` (the signup channel their wizard held when the change was asked, or None). It
    is not due, and is dropped, where there is nothing to clean up: the driver has no wizard
    collecting answers and is not awaiting review or a correction choice, or they have signed up
    again into another channel meanwhile. A driver approved or placed (Unassigned or Assigned) has
    nothing to clean up either but the line that they left: `leave` is that line alone for them,
    with no transition, no timer taken away and no channel deleted. Its jobs
    are `name_driver`, which finds the name and state for the line (a save waits on no second
    connection), a placed driver being named from their signup for the live season; `leave` (a save), which moves them to Not Signed
    Up, keeps the wizard's row while a channel stands to be deleted, and writes the line;
    `disarm_timers`, which takes the driver's timers away once `leave` is saved; and
    `delete_channel`, which deletes the channel at once, with no hold, and whose record deletes the
    wizard's row. The check lets every departure be asked and judges it as the change comes up to
    run. A member who leaves while the queue is stopped keeps their channel and state
    until it clears. A channel Discord refuses to delete stops the queue.
    """
    #: The states of a driver whose wizard is unengaged but who still has a channel to clean up.
    awaiting = (DriverState.PENDING_ADMIN_APPROVAL, DriverState.AWAITING_CORRECTION_PARAMETER)
    #: The states of a driver approved or placed, whose leaving is a line and nothing else.
    placed = (DriverState.UNASSIGNED, DriverState.ASSIGNED)

    async def state_label(user_id: str) -> tuple[str, bool] | None:
        """The state the driver leaves in, from whichever of the wizard and the driver is active,
        and whether they are placed (approved), or None where there is nothing to clean up."""
        wizard = await signup().get_wizard(user_id)
        if wizard is not None and wizard.wizard_state != WizardState.UNENGAGED:
            return wizard.wizard_state.value, False
        profile = await drivers().get_profile(user_id)
        if profile is None or profile.current_state not in (*awaiting, *placed):
            return None
        return profile.current_state.value, profile.current_state in placed

    async def check(ctx: CheckContext) -> Verdict:
        if ctx.change_id is None:
            # Asked for every departure: what there is to clean up is judged as the change comes
            # up to run, by which time the driver may have moved on or signed up again.
            return Verdict.go()
        user_id = str(ctx.payload["user_id"])
        label = await state_label(user_id)
        if label is None:
            return Verdict.not_due("the member has no signup to clean up")
        if label[1]:
            return Verdict.go()
        asked = ctx.payload.get("channel_id")
        wizard = await signup().get_wizard(user_id)
        if asked is not None and (wizard is None or wizard.signup_channel_id != int(asked)):
            return Verdict.not_due("the member has signed up again since they left")
        return Verdict.go()

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        user_id = str(payload["user_id"])
        planned = [
            PlannedStep(NAME_JOB, {"user_id": user_id, "name": payload.get("name")}),
            PlannedStep(LEAVE_JOB, {"user_id": user_id, "channel_id": payload.get("channel_id")}),
            *disarming([user_id]),
        ]
        if payload.get("channel_id") is not None:
            planned.append(PlannedStep(DELETE_CHANNEL, {
                "user_id": user_id, "channel_id": int(payload["channel_id"]),
            }))
        return tuple(planned)

    async def name_driver(ctx: StepContext) -> StepResult:
        # A read that fails stops the lane like any job's (architecture, "Errors and failures"),
        # rather than write the line under the member's id.
        user_id = str(ctx.step_payload["user_id"])
        label = await state_label(user_id)
        placed_driver = label is not None and label[1]
        # A placed driver without a signup record is named as the server names them.
        name = (ctx.step_payload.get("name") if placed_driver else None) or user_id
        if placed_driver:
            # From the signup that stands for them in the live season, which another season's
            # signup, saved later, is not.
            profile = await drivers().get_profile(user_id)
            row = None if profile is None else await signup().live_season_signup(profile.id)
            if row is not None:
                name = row["server_display_name"] or row["discord_username"] or user_id
        else:
            # A driver still signing up, from the signup under review.
            record = await signup().get_record(user_id)
            if record is not None:
                name = record.server_display_name or record.discord_username or user_id
        return StepResult(result={
            "name": name, "state": None if label is None else label[0], "placed": placed_driver,
        })

    async def leave(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        user_id = str(ctx.step_payload["user_id"])
        named = next(
            ((view.result or {}) for view in ctx.steps if view.name == NAME_JOB and view.done), {}
        )
        if not named.get("placed"):
            # A driver who has already moved on is cleaned up all the same; any other error is
            # not swallowed (#457).
            try:
                await drivers().transition_on(db, user_id, DriverState.NOT_SIGNED_UP)
            except InvalidDriverTransition:
                pass
            if ctx.step_payload.get("channel_id") is None:
                await signup_wizard_store.delete_wizard(db, user_id)
        return StepResult(result={}, lines=(
            f"Driver left server: **{as_written(str(named.get('name') or user_id))}** (<@{user_id}>) | "
            f"state: {named.get('state') or 'unknown'}",
        ))

    async def left(ctx: StepContext) -> bool:
        """Whether `leave` ended the driver's signup, for the jobs after it: not where an admin
        discarded it, which leaves the driver where they were, nor for a placed driver, whose
        leaving was a line alone."""
        return not any(
            view.name == LEAVE_JOB and "discarded" in (view.result or {}) for view in ctx.steps
        ) and not any(
            view.name == NAME_JOB and view.done and (view.result or {}).get("placed")
            for view in ctx.steps
        )

    async def held(ctx: StepContext) -> bool:
        row = await signup().get_wizard(str(ctx.step_payload["user_id"]))
        return await left(ctx) and (
            row is not None and row.signup_channel_id == int(ctx.step_payload["channel_id"])
        )

    async def delete(ctx: StepContext) -> StepResult:
        return await delete_signup_channel(ctx, "Driver left the server")

    async def forget(db: aiosqlite.Connection, ctx: StepContext, _result: StepResult) -> None:
        await signup_wizard_store.delete_wizard(db, str(ctx.step_payload["user_id"]))

    async def describe_name(ctx: StepContext) -> str:
        return f"finding the name of <@{ctx.step_payload['user_id']}> for the record"

    async def describe_leave(ctx: StepContext) -> str:
        return f"ending the signup of <@{ctx.step_payload['user_id']}>, who left the server"

    async def describe_delete(ctx: StepContext) -> str:
        return f"deleting the signup channel <#{ctx.step_payload['channel_id']}>"

    return ChangeType(
        kind=MEMBER_LEFT,
        opening=(),
        plan=plan,
        steps={
            NAME_JOB: Step(NAME_JOB, StepKind.ACT, name_driver, describe=describe_name),
            LEAVE_JOB: Step(LEAVE_JOB, StepKind.SAVE, leave, describe=describe_leave),
            DISARM_TIMERS: disarm_timers_step(cancel_timers=cancel_timers, still_due=left),
            DELETE_CHANNEL: Step(
                DELETE_CHANNEL, StepKind.DELETE, delete, still_due=held,
                describe=describe_delete, record=forget,
            ),
        },
        check=check,
        key=lambda payload: f"{MEMBER_LEFT}:{payload['user_id']}",
        doing=lambda payload: "Cleaning up after a member who left",
        outcome=lambda _ctx: "",
    )
