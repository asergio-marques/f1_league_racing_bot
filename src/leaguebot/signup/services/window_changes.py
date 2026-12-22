"""The signup window's opening and closing on the change queue (#439, slice 6b).

`/signup open` asks `signup.open`, whose check holds every refusal the command has always made
(the module, the configuration, the season's stage, the league's roles, the slots) and
the bot's permissions on the signup channel, so that a refusal names what is wrong before anything
is posted. Its jobs are three:

- `post_info` posts the information message, a plain message in as many parts as its length needs
  and the last with the Sign Up button, pinging the base role. **The window is recorded open in
  the save that marks this job done** (its record: the window, the ids of every part, the
  button's among them, the tracks, the season's move to its signup stage, the close time and the
  `SIGNUP_OPEN` audit row), so signups are open only once the message is up. A post Discord
  refuses stops the queue with signups still closed, and a Discard leaves them closed.
- `arm_close` arms the close timer, where a close time was given.
- `delete_closed` takes down the "signups closed" notice the last close left, once the information
  message stands, so that the channel always shows one or the other. The notice is the one held
  when `post_info` ran, which that job returns: a `/signup channel` run in between (a repair after
  a refused post) may have carried it to a new message and channel, and the one the command read
  when it was asked is gone. The planned notice stands in only where `post_info` returned none.

The command reads the close time and the tracks it was given, which are its own input, and the
notice standing in the signup channel when it was asked, which the plan of the jobs reads from the
payload. The signup channel itself is read by `post_info` as it runs, never taken from the
payload: a `/signup channel` run ahead of it on the queue, or run to repair a post Discord refused
before a Retry, is where the information is posted, the window recorded and the reply points.

`signup.close` closes it again, for `/signup close` (and its confirmation), the close timer and
the restart past the close time. Its jobs, in order, are:

- `return_drivers` (a save) returns each driver still filling in the wizard to Not Signed Up, ends
  their wizard and plans every job that follows, so that a driver returned is never left without
  their notice (the first job it plans, `disarm_timers`, takes their timers away);
- `delete_button` takes every part of the information message down, and `post_closed` posts "Signups are now closed"
  and, in the save that marks it done, records the window closed, moves the season on and audits
  the close: no window is ever recorded closed with its season left behind, and a post Discord
  refuses stops the queue with signups still open;
- per returned driver, `signup_notice`, `close_signup` and `arm_deletion` (signup's closing jobs);
- `close` (a save) writes the one line, and names what a Discard left undone.

A job that fails stops the queue (core specification, "How a change is carried out"). A close a
member asked for is judged again as it comes up to run: a window closed since, reopened on
another button, or given a close time still to come is refused, and nothing is closed. A close
the bot asked for finds a window no longer the one it was asked about no longer due.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from collections.abc import Collection, Sequence
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.signup.models.switch import SWITCH_KEY
from leaguebot.framework.db.database import get_connection
from leaguebot.core.services.rounds import track_service
from leaguebot.core.models.driver_profile import DriverState, InvalidDriverTransition
from leaguebot.core.models.channel_needs import other_ways_out, ways_out_of
from leaguebot.framework.models.change import (
    AuditRecord,
    PlannedStep,
    StepKind,
    StepFailedOnDiscord,
    StepResult,
    Verdict,
)
from leaguebot.framework.services.posting import standing_posts
from leaguebot.core.services.drivers.driver_service import (
    driver_test_names_on, drivers_in_states, write_transition,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
    StepView,
)
from leaguebot.core.services.seasons.season_end_changes import season_ending, season_ending_jobs
from leaguebot.core.services.seasons.season_lifecycle_service import (
    ABORT_CAUSE,
    WIND_DOWN_CAUSE,
    WINDOW_OPENS_FROM,
    advance_on_window_open_on,
    live_season_stage,
)
from leaguebot.core.utils.channel_guard import league_role_faults
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.signup.services.channel_uses import POSTING_NEEDS, base_role_of, ping_needs
from leaguebot.signup.services.closing_steps import (
    ARM_DELETION,
    BUTTON_KEPT,
    CLOSE_SIGNUP,
    CLOSE_WINDOW,
    DELETE_BUTTON,
    DISARM_TIMERS,
    POST_CLOSED,
    SIGNUP_NOTICE,
    WINDOW_CLOSED_NOTICE,
    WINDOW_NOT_CLOSED,
    closing_steps,
    disarm_timers_step,
    disarming,
    season_end_driver_steps,
    window_close_jobs,
    window_close_steps,
)
from leaguebot.signup.services.close_time_settings import logged_close_time
from leaguebot.signup.services.information_post import post_information
from leaguebot.signup.services.information_post import stamp as _stamp
from leaguebot.signup.services.signup_module_service import button_message_ids_of
from leaguebot.signup.services.window_close import (
    CLOSE_TIMER, CLOSE_TIMER_KEY, close_time_ahead, close_time_of,
)

if TYPE_CHECKING:
    from leaguebot.framework.services.queue.change_queue import ChangeQueue
    from leaguebot.core.services.modules.image_drawing import ImageDrawing
    from leaguebot.core.services.settings.config_service import ConfigService
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.signup.services.signup_module_service import SignupModuleService

OPEN = "signup.open"
POST_INFO = "post_info"
ARM_CLOSE = "arm_close"
DELETE_CLOSED = "delete_closed"
#: What a league is told when the module is off.
MODULE_OFF = "⛔ Signup module is not enabled. Use `/module enable signup` first."
#: What the bot needs on the signup channel to post the Sign Up button, named as a refusal names it.
NEEDED = (
    ", ".join(f"**{name}**" for _, name in POSTING_NEEDS[:-1])
    + f" and **{POSTING_NEEDS[-1][1]}**"
)

CLOSE = "signup.close"
RETURN_DRIVERS = "return_drivers"
CLOSE_LINE = "close"
#: How a close is audited, by who asked for it.
AUDIT_CLOSE = "SIGNUP_CLOSE"
AUDIT_FORCE_CLOSE = "SIGNUP_FORCE_CLOSE"
AUDIT_AUTO_CLOSE = "SIGNUP_AUTO_CLOSE"
#: What a close the bot ran is headed with, by its cause.
AUTO_CLOSE_HEAD = "🔒 Signups closed automatically at their set time"
#: What a close that failed a step leaves, one sentence each, for the reply and the line.
BUTTON_NOT_REMOVED = "The Sign Up button could not be removed from the signup channel."
NOT_RETURNED = "The drivers still signing up could not be returned to Not Signed Up."

__all__ = [
    "ARM_CLOSE", "AUDIT_AUTO_CLOSE", "AUDIT_CLOSE", "AUDIT_FORCE_CLOSE", "CLOSE", "CLOSE_LINE",
    "DELETE_CLOSED", "OPEN", "POST_INFO", "RETURN_DRIVERS", "armed_close_refusal",
    "season_end_close_refusal",
    "discarded", "drivers_returned", "failed_jobs", "return_drivers_step", "window_close_change",
    "window_open_change", "window_was_closed",
]


def armed_close_refusal(close_at: str | None, now: datetime) -> str | None:
    """Why signups may not be closed by hand while a close time is still to come, without its
    mark, or None where there is none: a close time already passed as of *now* (the queue's
    clock) counts as none (`close_time_ahead`).

    It states the armed time and names the command that clears it, as the signup
    specification requires of ``/signup close``. ``/signup close`` and the confirmation it
    asks with both refuse with it, so the two cannot word it differently.
    """
    ahead = close_time_ahead(close_at, now)
    if ahead is None:
        return None
    armed = datetime.fromisoformat(ahead)
    if armed.tzinfo is None:
        armed = armed.replace(tzinfo=timezone.utc)
    return (
        f"Signups will auto-close at {discord.utils.format_dt(armed, 'F')} "
        f"({discord.utils.format_dt(armed, 'R')}). "
        "Clear the timer with `/signup close-time cancel` if you need to close manually, or "
        "move it with `/signup close-time modify`."
    )


def window_open_change(
    *,
    modules: "ModuleService",
    signup: "SignupModuleService",
    config: "ConfigService",
    arm_once: Callable[[str, str, datetime], None],
    queue: Callable[[], "ChangeQueue"],
    drawing: "ImageDrawing",
) -> ChangeType:
    """The `signup.open` change type, for the builder to register.

    The payload is ``track_ids`` (the tracks chosen, ids as text), ``close_at`` (the normalised
    close time or None), and ``channel_id``, ``closed_message_id`` and ``closed_channel_id`` (the
    signup channel when the change was asked, the "signups closed" notice and the channel that
    notice was posted in, each or None; the notice is taken down from there, the signup channel
    since replaced or not, unless ``post_info`` finds another held as it runs, which it returns
    as ``held`` and which is the one taken down). ``channel_id`` only stands in for a notice that
    kept no channel and names the channel in a reply whose post kept none: ``post_info`` posts in
    the signup channel as it stands when the job runs.
    *arm_once* arms the close timer (`window_close.CLOSE_TIMER`) at the close time, and *queue* is
    the change queue the Sign Up button is handed.
    """

    async def check(ctx: CheckContext) -> Verdict:
        if not await modules.is_enabled(SWITCH_KEY):
            return Verdict.refuse(MODULE_OFF)
        server_cfg = await config.get_server_config()
        cfg = await signup.get_config()
        if cfg is None:
            return Verdict.refuse("❌ Signup module is not configured.")
        if cfg.signups_open:
            return Verdict.refuse("❌ Signups are already open.")
        live = await live_season_stage(ctx.db_path)
        if live is None or live[1] not in WINDOW_OPENS_FROM:
            return Verdict.refuse(
                "❌ Signups can only be opened while the season is waiting for its signup "
                "window, once its configuration is confirmed, or while it is ongoing with "
                "no placements left to confirm."
            )
        guild = await league_guild(ctx.bot)
        base_role_id = server_cfg.base_role_id if server_cfg is not None else None
        driver_role_id = server_cfg.driver_role_id if server_cfg is not None else None
        missing = []
        if cfg.signup_channel_id is None:
            missing.append("`signup channel` (use `/signup channel`)")
        if base_role_id is None:
            missing.append("`base role` (use `/bot base-role`)")
        if driver_role_id is None:
            missing.append("`driver role` (use `/bot driver-role`)")
        missing += league_role_faults(guild, base_role_id, driver_role_id)
        if missing:
            return Verdict.refuse(
                "❌ Signups cannot be opened until the signup module's configuration is "
                "put right:\n" + "\n".join(f"  - {m}" for m in missing),
                reason="the signup module's configuration is not put right: " + "; ".join(missing),
            )
        if not await signup.get_slots():
            return Verdict.refuse(
                "❌ At least one availability time slot must be configured before opening signups."
            )
        found = None if guild is None else guild.get_channel(int(cfg.signup_channel_id or 0))
        if not isinstance(found, discord.TextChannel):
            return Verdict.refuse("❌ Configured signup channel not found.")
        have = found.permissions_for(found.guild.me)
        if not all(getattr(have, attribute) for attribute, _ in POSTING_NEEDS):
            return Verdict.refuse(
                f"❌ The bot needs {NEEDED} on {found.mention} to post the Sign Up button. "
                "Signups were not opened."
            )
        # The post's ping notifies only where the base role allows anyone to mention it or the bot
        # may mention every role; the way out beside the permission is the need's own.
        unpingable = ping_needs(base_role_of(guild, base_role_id))
        lacking = [name for attribute, name in unpingable if not getattr(have, attribute)]
        if lacking:
            return Verdict.refuse(
                f"❌ The bot cannot ping the base role in {found.mention}, so nobody would be told "
                f"signups are open: give the bot **{', '.join(lacking)}** there"
                f"{other_ways_out(lacking, ways_out_of(unpingable, lacking), only=True)}. "
                "Signups were not opened."
            )
        return Verdict.go()

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        planned = [PlannedStep(POST_INFO, {
            "track_ids": list(payload["track_ids"]), "close_at": payload["close_at"],
        })]
        if payload["close_at"]:
            planned.append(PlannedStep(ARM_CLOSE, {"close_at": payload["close_at"]}))
        if payload["closed_message_id"] is not None and payload["channel_id"] is not None:
            planned.append(PlannedStep(DELETE_CLOSED, {
                "channel_id": standing_posts.posted_in(
                    payload.get("closed_channel_id"), int(payload["channel_id"])),
                "message_id": payload["closed_message_id"],
                "what": "signups closed notice", "division_name": "signups",
            }))
        return tuple(planned)

    async def post_info(ctx: StepContext) -> StepResult:
        payload = ctx.step_payload
        close_at = payload["close_at"]
        track_ids = [str(each) for each in payload["track_ids"]]
        cfg = await signup.get_config()
        if cfg is None or cfg.signup_channel_id is None:
            # Before the earlier try's parts come down, so that the ids the job keeps are still
            # the parts standing.
            raise StepFailedOnDiscord("the signup channel could not be found to post in")
        await standing_posts.remove_kept(ctx.bot, ctx.kept)
        channel_id = int(cfg.signup_channel_id)
        try:
            message_ids = await post_information(
                ctx.bot, signup=signup, config=config, queue=queue(),
                channel_id=channel_id, track_ids=track_ids, close_at=close_at, drawing=drawing,
            )
        except StepFailedOnDiscord as refused:
            if refused.result is not None:
                raise
            # Nothing was posted this try, and the earlier try's parts are down: the job keeps
            # none, so a Discard does not name them as standing.
            raise StepFailedOnDiscord(
                refused.reason, result={"new": [], "channel_id": channel_id},
                notice=refused.notice,
            ) from refused.__cause__
        audited: dict[str, Any] = {"track_ids": track_ids}
        if close_at:
            audited["close_at"] = close_at
        line = f"{ctx.named} | /signup open | Success"
        if track_ids:
            async with get_connection(ctx.bot.db_path) as db:
                names = await track_service.get_track_name_map(db)
            line += f"\n  tracks: {', '.join(names[each] for each in track_ids)}"
        if close_at:
            line += f"\n  close time: {logged_close_time(close_at)}"
        result: dict[str, Any] = {"new": message_ids, "channel_id": channel_id}
        if cfg.signup_closed_message_id is not None:
            result["held"] = {
                "message_id": int(cfg.signup_closed_message_id),
                "channel_id": standing_posts.posted_in(
                    cfg.signup_closed_message_channel_id, channel_id),
            }
        return StepResult(
            result=result, lines=(line,), audits=(AuditRecord("SIGNUP_OPEN", "", audited),),
        )

    async def record(db: aiosqlite.Connection, ctx: StepContext, result: StepResult) -> None:
        payload = ctx.step_payload
        posted = result.result or {}
        message_ids = [int(each) for each in posted["new"]]
        await signup.set_window_open_on(
            db, message_ids[-1], [str(each) for each in payload["track_ids"]],
            now=queue().now(), channel_id=int(posted["channel_id"]), message_ids=message_ids,
        )
        await advance_on_window_open_on(db)
        if payload["close_at"]:
            await signup.set_close_at_on(db, str(payload["close_at"]))

    async def not_open(_ctx: StepContext) -> bool:
        return not await signup.get_window_state()

    async def opened_here(ctx: StepContext) -> bool:
        """Whether the window was opened on this change's own post. A discarded post (or one
        found not due) opened nothing, and the jobs that follow it belong to the window it
        opens: the closed notice stays, and no close timer is armed for a window that is not
        open or was opened by another change."""
        posted = next((view for view in ctx.steps if view.name == POST_INFO), None)
        return (
            posted is not None and "new" in (posted.result or {})
            and "discarded" not in (posted.result or {})
        )

    async def describe_post(_ctx: StepContext) -> str:
        return "posting the signup information and opening the window"

    async def arm_close(ctx: StepContext) -> StepResult:
        arm_once(CLOSE_TIMER, CLOSE_TIMER_KEY, close_time_of(str(ctx.step_payload["close_at"])))
        return StepResult(result={})

    async def describe_arm(_ctx: StepContext) -> str:
        return "arming the signup window's close"

    def held_notice(steps: Sequence[StepView]) -> dict[str, Any] | None:
        """The closed notice standing when `post_info` ran, which a `/signup channel` since the
        open was asked may have carried to a new id and channel; None where it kept none."""
        posted = next((view for view in steps if view.name == POST_INFO), None)
        held = (posted.result or {}).get("held") if posted is not None else None
        return held if isinstance(held, dict) else None

    def deleting(ctx: StepContext) -> StepContext:
        held = held_notice(ctx.steps)
        if held is None:
            return ctx
        return dataclasses.replace(ctx, step_payload={
            **ctx.step_payload, "channel_id": held["channel_id"], "message_id": held["message_id"],
        })

    async def delete_closed(ctx: StepContext) -> StepResult:
        return await standing_posts.delete_replaced_step(DELETE_CLOSED).run(deleting(ctx))

    async def describe_delete(ctx: StepContext) -> str:
        where = deleting(ctx).step_payload["channel_id"]
        return f"taking down the earlier signups closed notice in <#{where}>"

    def outcome(ctx: OutcomeContext) -> str:
        views = {view.name: view for view in ctx.steps}
        kept = views[POST_INFO].result or {}
        if "discarded" in kept:
            text = (
                "⚠️ Signups were not opened: the information message could not be posted and "
                "was discarded. Run `/signup open` again."
            )
            if kept.get("new"):
                text += (
                    f"\nThe parts of it already posted in <#{kept['channel_id']}> are still "
                    f"standing (message ids {', '.join(str(each) for each in kept['new'])}): "
                    "delete them by hand."
                )
            return text
        posted_in = (views[POST_INFO].result or {}).get("channel_id", ctx.payload["channel_id"])
        text = f"✅ Signups opened. Button posted in <#{posted_in}>."
        close_at = ctx.payload["close_at"]
        if close_at:
            moment = datetime.fromisoformat(close_at)
            armed = views.get(ARM_CLOSE)
            if armed is not None and "discarded" in (armed.result or {}):
                text += (
                    " The auto-close was not scheduled: arm it again with `/signup close-time "
                    "cancel` and then `/signup close-time add`; the bot also arms it when it "
                    "next starts."
                )
            else:
                text += f" Auto-close scheduled for {_stamp(moment)} ({_stamp(moment, 'R')})."
        closed = views.get(DELETE_CLOSED)
        if closed is not None and "discarded" in (closed.result or {}):
            held = held_notice(ctx.steps)
            where = held["channel_id"] if held is not None else standing_posts.posted_in(
                ctx.payload.get("closed_channel_id"), ctx.payload["channel_id"],
            )
            link = (closed.result or {}).get("link") or f"in <#{where}>"
            text += (
                f"\nThe earlier signups closed notice could not be deleted ({link}): "
                "delete it by hand."
            )
        return text

    steps: dict[str, Step] = {
        POST_INFO: Step(
            POST_INFO, StepKind.ACT, post_info, still_due=not_open, describe=describe_post,
            record=record,
        ),
        ARM_CLOSE: Step(
            ARM_CLOSE, StepKind.ACT, arm_close, still_due=opened_here, describe=describe_arm
        ),
        DELETE_CLOSED: dataclasses.replace(
            standing_posts.delete_replaced_step(DELETE_CLOSED), run=delete_closed,
            still_due=opened_here, describe=describe_delete,
        ),
    }
    return ChangeType(
        kind=OPEN,
        opening=(),
        plan=plan,
        steps=steps,
        check=check,
        key=lambda payload: OPEN,
        doing=lambda payload: "Opening signups",
        outcome=outcome,
    )


def discarded(view: StepView | None) -> bool:
    return view is not None and "discarded" in (view.result or {})


def failed_jobs(steps: tuple[StepView, ...]) -> list[str]:
    """One plain sentence for each job of a close a league admin discarded, in the order they ran.
    A fake driver is named by its test name, which the return of the drivers kept in its result
    (`return_drivers_step`): the jobs that follow it are planned from that return alone."""
    names: dict[str, str] = {}
    for view in steps:
        if view.name == RETURN_DRIVERS:
            names.update((view.result or {}).get("fake_names") or {})
    failed: list[str] = []
    for view in steps:
        if not discarded(view):
            continue
        user_id = str(view.payload.get("user_id"))
        who = names.get(user_id) or f"<@{user_id}>"
        if view.name == RETURN_DRIVERS:
            failed.append(NOT_RETURNED)
        elif view.name == DELETE_BUTTON:
            failed.append(BUTTON_NOT_REMOVED)
        elif view.name == SIGNUP_NOTICE:
            failed.append(f"{who} was not told signups had closed.")
        elif view.name == CLOSE_SIGNUP:
            failed.append(
                f"{who}'s signup channel could not be locked: they can still type in it until it "
                "deletes itself a day on, or delete it by hand sooner."
            )
        elif view.name == ARM_DELETION:
            failed.append(f"{who}'s signup channel will not delete itself: delete it by hand.")
    return failed


def drivers_returned(steps: tuple[StepView, ...]) -> int:
    """How many drivers the close returned to Not Signed Up."""
    for view in steps:
        if view.name == RETURN_DRIVERS and not discarded(view):
            return len((view.result or {}).get("returned", ()))
    return 0


def window_was_closed(steps: tuple[StepView, ...]) -> bool:
    """Whether the window was recorded closed: its post stood, was not discarded and ran."""
    return any(
        view.name == POST_CLOSED and view.done and not discarded(view) for view in steps
    ) and not any(view.name == RETURN_DRIVERS and discarded(view) for view in steps)


#: What a close plans once it has returned its drivers: given the job, the signup channel, the ids
#: of every part of the information message and the channel they were posted in where the configuration holds them, and
#: each driver returned with the signup channel their wizard held, it gives the jobs that follow.
PlanAfter = Callable[
    [StepContext, int | None, Sequence[int], int | None, Sequence[tuple[str, int | None]]],
    tuple[PlannedStep, ...],
]


def planned_by_a_member_s_close(
    ctx: StepContext, channel_id: int | None, button_ids: Sequence[int],
    button_channel_id: int | None, returned: Sequence[tuple[str, int | None]],
) -> tuple[PlannedStep, ...]:
    """The jobs after the return of a close the queue was asked for: the deletion of every part
    of the information message (*button_ids*), in one job, from the channel they were posted in
    (*button_channel_id*, the signup channel where none is recorded), and the "Signups are now closed" post, which names no channel and posts in
    the signup channel as it stands when it runs (whose record closes the window and moves the
    season on), then for each driver whose wizard held a channel their notice, lock and deletion's
    arming. The payload's ``audit_action`` is what the close is audited under."""
    planned: list[PlannedStep] = []
    if button_ids and channel_id is not None:
        planned.append(PlannedStep(DELETE_BUTTON, {
            "channel_id": standing_posts.posted_in(button_channel_id, int(channel_id)),
            "message_ids": [int(each) for each in button_ids],
        }))
    planned.append(PlannedStep(POST_CLOSED, {
        "audit_action": str(ctx.step_payload["audit_action"]), "advance_season": True,
    }))
    told: list[PlannedStep] = []
    for account, wizard_channel in returned:
        if wizard_channel is not None:
            shared = {"user_id": account, "channel_id": int(wizard_channel)}
            told += [
                PlannedStep(SIGNUP_NOTICE, {**shared, "notice": WINDOW_CLOSED_NOTICE}),
                PlannedStep(CLOSE_SIGNUP, shared),
                PlannedStep(ARM_DELETION, shared),
            ]
    return (*planned, *told)


def planned_by_a_season_s_end(
    ctx: StepContext, channel_id: int | None, button_ids: Sequence[int],
    button_channel_id: int | None, returned: Sequence[tuple[str, int | None]],
) -> tuple[PlannedStep, ...]:
    """The jobs after the return of a close at a season's end: the information message's deletion and
    the "Signups are now closed" post (whose record closes the window, with its audit and the line
    for the cause the job was given), then for each driver returned their notice and the closing
    of their channel, which the season's end tells and locks itself."""
    planned = list(window_close_jobs(
        str(ctx.step_payload["cause"]), len(returned),
        channel_id=channel_id, button_message_ids=button_ids, button_channel_id=button_channel_id,
    ))
    for account, _wizard_channel in returned:
        planned.append(PlannedStep(SIGNUP_NOTICE, {"user_id": account, "notice": WINDOW_CLOSED_NOTICE}))
        planned.append(PlannedStep(CLOSE_SIGNUP, {"user_id": account, "hold": True}))
    return tuple(planned)


def return_drivers_step(
    *,
    signup_module_service: Callable[[], "SignupModuleService"],
    returned_by_close: Collection[DriverState],
    name: str = RETURN_DRIVERS,
    plan_after: PlanAfter = planned_by_a_member_s_close,
    disarm_close_timer: bool = False,
) -> Step:
    """The job of a change that closes the window: one save that returns each driver still filling
    in the wizard to Not Signed Up, ends their wizard and plans every job
    that follows (*plan_after*), so that a driver returned is never left without their notice.
    It returns every driver or none: a save that fails returns nobody. By default (a close the
    queue was asked for, and `module.off:signup`) it plans the Sign Up button's deletion and the
    "Signups are now closed" post, then each driver's notice, lock and deletion's arming; its
    payload is the ``audit_action`` the close is audited under. Its other arguments are those of
    `window_close_change`; a season's end plans its own (`season_end_close_step`).

    The timers are taken away by the first job it plans (`disarm_timers`, which the change
    registers), never inside the save: a save that fails returns nobody and keeps every timer.
    *disarm_close_timer* has that job take away the window's close timer too, whether or not any
    driver was returned."""

    async def return_drivers(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        states = [state.value for state in returned_by_close]
        rows = await drivers_in_states(db, states)
        cursor = await db.execute(
            "SELECT signup_channel_id, signup_button_message_id, signup_button_message_ids, "
            "signup_button_message_channel_id FROM signup_module_config WHERE id = 1"
        )
        config = await cursor.fetchone()
        channel_id = None if config is None else config["signup_channel_id"]
        button_ids = (
            [] if config is None else button_message_ids_of(
                config["signup_button_message_ids"], config["signup_button_message_id"]
            )
        )
        button_channel_id = None if config is None else config["signup_button_message_channel_id"]
        returned: list[tuple[str, int | None]] = []
        fake_names: dict[str, str] = {}
        for row in rows:
            account = str(row["discord_user_id"])
            current = DriverState(row["current_state"])
            profile_id = int(row["id"])
            try:
                await write_transition(db, profile_id, current, DriverState.NOT_SIGNED_UP)
            except InvalidDriverTransition:
                continue  # the state machine's refusal: the driver moved on since they were read
            await signup_module_service().end_wizard_on(db, account)
            cursor = await db.execute(
                "SELECT signup_channel_id FROM signup_wizard_records WHERE discord_user_id = ?",
                (account,),
            )
            wizard = await cursor.fetchone()
            returned.append((account, None if wizard is None else wizard["signup_channel_id"]))
            # Read on the save's own connection: no second connection opens while it is open.
            fake = (await driver_test_names_on(db, [int(account)])).get(int(account))
            if fake is not None:
                fake_names[account] = fake
        planned = (
            *disarming(
                [account for account, _ in returned],
                close_timer=disarm_close_timer,
            ),
            *plan_after(ctx, channel_id, button_ids, button_channel_id, returned),
        )
        result: dict[str, Any] = {"returned": [account for account, _ in returned]}
        if fake_names:
            result["fake_names"] = fake_names
        return StepResult(result=result, then=planned)

    async def describe_return(_ctx: StepContext) -> str:
        return "returning the drivers still signing up to Not Signed Up"

    return Step(name, StepKind.SAVE, return_drivers, describe=describe_return)


def season_end_close_step(
    *,
    modules: Callable[[], "ModuleService"],
    signup_module_service: Callable[[], "SignupModuleService"],
    returned_by_close: Collection[DriverState],
    line_prefix: str | None = None,
) -> Step:
    """The `close_window` job of a season's end (a completion, a cancellation, the abort or cancellation of the
    season being set up and the wind-down's close as every division is done): where signup is on
    and its window open, the window's close done in one save that returns every driver still
    filling in the wizard or none (`return_drivers_step`), planning the Sign Up button's deletion, the "Signups are now closed" post that closes the window, and each
    returned driver's notice and channel's closing. Its payload is the ``cause`` (a key of
    `CLOSE_CAUSES`) and the season's number where it has one.

    A Discard of the close leaves the window open and every driver as they were: nothing is
    returned, and it is named as the window not closed (`WINDOW_NOT_CLOSED`) in the outcome of the
    season's end, except for the close of a wind-down a completion began (cause ``divisions
    done``, no *line_prefix*), whose window the completion's own close closes. The change that has
    no closing line of its own (*line_prefix*, the wind-down) names it in a line of its own."""

    returning = return_drivers_step(
        signup_module_service=signup_module_service, returned_by_close=returned_by_close,
        name=CLOSE_WINDOW, plan_after=planned_by_a_season_s_end,
        disarm_close_timer=True,
    )

    async def close_window(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        return await returning.run(db, ctx)

    async def window_stands(_ctx: StepContext) -> bool:
        if not await modules().is_enabled(SWITCH_KEY):
            return False
        config = await signup_module_service().get_config()
        return config is not None and config.signups_open

    async def describe_window(ctx: StepContext) -> str:
        cause = ctx.step_payload.get("cause")
        number = ctx.step_payload.get("season_number")
        if cause == WIND_DOWN_CAUSE:
            return "winding the season down"
        if cause == ABORT_CAUSE:
            return "closing the signup window as the season being set up is abandoned"
        if number:
            return f"closing the signup window as season {number} ends"
        return "closing the signup window as the season ends"

    def not_done(view: StepView) -> str | None:
        if line_prefix is None and view.payload.get("cause") == WIND_DOWN_CAUSE:
            return None
        return WINDOW_NOT_CLOSED

    return Step(
        CLOSE_WINDOW, StepKind.SAVE, close_window, still_due=window_stands,
        describe=describe_window, not_done=not_done,
    )


def season_end_steps(
    *,
    arm_once: Callable[[str, str, datetime], None],
    modules: Callable[[], "ModuleService"],
    signup_module_service: Callable[[], "SignupModuleService"],
    returned_by_close: Collection[DriverState],
    cancel_timers: Callable[[str], None],
    cancel_close_timer: Callable[[], None],
    now: Callable[[], datetime],
    line_prefix: str | None = None,
) -> dict[str, Step]:
    """Signup's jobs at a season's end, by name: the close of its window (`close_window`), the Sign
    Up button's deletion and the closed post it plans, and each driver's notice and channel's
    closing. Where the change has no closing line of its own (*line_prefix*, the wind-down), only
    the window's staying open is named when a job is discarded. Subscribed to core's
    `season_end_steps`; the services are getters, so that each is the one the bot holds when the
    job runs."""
    steps = {
        **season_end_driver_steps(
            now=now, arm_once=arm_once, cancel_timers=cancel_timers, line_prefix=line_prefix
        ),
        **window_close_steps(signup_module_service=signup_module_service, now=now),
        CLOSE_WINDOW: season_end_close_step(
            modules=modules, signup_module_service=signup_module_service,
            returned_by_close=returned_by_close, line_prefix=line_prefix,
        ),
        DISARM_TIMERS: disarm_timers_step(
            cancel_timers=cancel_timers, cancel_close_timer=cancel_close_timer
        ),
    }
    steps[POST_CLOSED] = dataclasses.replace(
        steps[POST_CLOSED], not_done=lambda _view: WINDOW_NOT_CLOSED
    )
    if line_prefix is None:
        steps[DELETE_BUTTON] = dataclasses.replace(
            steps[DELETE_BUTTON], not_done=lambda _view: BUTTON_KEPT
        )
    return steps


async def season_end_close_refusal(db_path: str) -> str | None:
    """The refusal of a member's close of the window while the season's completion, cancellation,
    abort or wind-down is in hand on the queue, naming the job nearest its turn, or None where none
    is (a wind-down counted only where it would run now, `season_ending_jobs`): that end closes
    signups itself (core's "Ending a season", one rule for every request about
    a season whose end is in hand). Asked by `/signup close` before its confirmation, and by the
    close's check, when asked (the command, and its confirmation) and as it runs."""
    jobs = await season_ending_jobs(db_path)
    if not jobs:
        return None
    # An end with only its own close left has no job to name; the lowest one that has is named.
    numbered = [job for job in jobs if job is not None]
    named = f" (job #{min(numbered)})" if numbered else ""
    return (
        f"⛔ The season's end is in hand on the queue{named} and closes signups itself, so "
        "nothing was closed. If it has stopped, press Retry or Discard on its notice in the log "
        "channel."
    )


def window_close_change(
    *,
    signup_module_service: Callable[[], "SignupModuleService"],
    returned_by_close: Collection[DriverState],
    cancel_timers: Callable[[str], None],
    now: Callable[[], datetime],
    arm_once: Callable[[str, str, datetime], None],
) -> ChangeType:
    """The `signup.close` change type, for the builder to register.

    The payload is ``cause`` (``"command"`` for a member's, ``"timer"`` or ``"restart"`` for the
    bot's), ``window`` (the Sign Up button message of the window asked about), ``confirmed``
    (whether a manager was shown the drivers it returns and pressed Close signups),
    ``audit_action`` and, for the bot's, ``close_at`` (the time it was set to close). The window
    is judged again as the change comes up to run. A member's close is refused, first, while the
    season's end or wind-down is in hand (`season_end_close_refusal`). The bot's close leaves a
    season whose end or wind-down is in hand on the queue to it (`season_ending`, which counts a
    wind-down only where it would run): no longer due at its check, it is
    dropped; started already, as a close cut off by a stop is, it returns no driver it has not
    returned, and none of its jobs moves the season on (the signup specification's close of the
    window). *signup_module_service* is a getter, so that the
    service is the one the bot holds when the job runs. *returned_by_close* are the states it turns
    away, *cancel_timers* removes one driver's inactivity and deletion timers, and *now* and
    *arm_once* are the queue's clock and the scheduler service's one-off timer.
    """

    async def check(ctx: CheckContext) -> Verdict:
        payload = ctx.payload
        command = payload["cause"] == "command"
        if command:
            ending = await season_end_close_refusal(ctx.db_path)
            if ending is not None:
                return Verdict.refuse(ending)
        cfg = await signup_module_service().get_config()
        if cfg is None or not cfg.signups_open:
            if command:
                return Verdict.refuse("⛔ Signups are no longer open. Nothing was closed.")
            return Verdict.not_due("the signup window is not open")
        if cfg.signup_button_message_id != payload["window"]:
            if command:
                return Verdict.refuse(
                    "⛔ Signups were reopened since this was asked. Nothing was closed. "
                    "Run `/signup close` again."
                )
            return Verdict.not_due("the signup window is not the one this close was asked about")
        if command and (armed := armed_close_refusal(cfg.close_at, now())) is not None:
            return Verdict.refuse(f"⛔ {armed}")
        if not command and await season_ending(ctx.db_path):
            return Verdict.not_due(
                "a season's end or wind-down is in hand on the queue, and closes the window itself"
            )
        return Verdict.go()

    async def not_left_to_the_season(ctx: StepContext) -> bool:
        """Whether the bot's close still returns its drivers: not where a season's end or
        wind-down has come to be in hand since the close started, as a close cut off by a stop
        finds at the next start. The drivers are then left to that end, which returns them
        itself, and the close plans nothing more."""
        return ctx.payload["cause"] == "command" or not await season_ending(ctx.db_path)

    async def drivers_were_returned(ctx: StepContext) -> bool:
        """Whether the close's line is still to be written: not where the bot's close left its
        drivers to a season's end, and so did nothing, which, like a bot change found no longer
        due, writes no line."""
        return not any(
            view.name == RETURN_DRIVERS and (view.result or {}).get("dropped")
            for view in ctx.steps
        )

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        return (
            PlannedStep(RETURN_DRIVERS, {"audit_action": payload["audit_action"]}),
            PlannedStep(CLOSE_LINE),
        )

    def _head(ctx: StepContext) -> str:
        """What the line is headed with: the member who ran the close, marked "(force)" where they
        confirmed returning the drivers still signing up, or the cause of the bot's."""
        payload = ctx.payload
        if payload["cause"] == "command":
            return f"{ctx.named} | /signup close" + (" (force)" if payload["confirmed"] else "")
        head = AUTO_CLOSE_HEAD
        if payload.get("close_at"):
            armed = datetime.fromisoformat(str(payload["close_at"]))
            if armed.tzinfo is None:
                armed = armed.replace(tzinfo=timezone.utc)
            head += f" ({discord.utils.format_dt(armed, 'F')})"
        if payload["cause"] == "restart":
            head += ", at start-up"
        return head

    async def close_line(_db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Write the one line that records the close: what it did, and beneath it each job a
        league admin discarded."""
        closed = window_was_closed(ctx.steps)
        head = _head(ctx)
        command = ctx.payload["cause"] == "command"
        if command:
            head += " | Success" if closed else " | Incomplete"
        elif not closed:
            head = f"System | Signups auto-close | Incomplete ({head})"
        failed = failed_jobs(ctx.steps)
        if not closed and not any(step == NOT_RETURNED for step in failed):
            failed.append(WINDOW_NOT_CLOSED)
        line = (
            f"{head}\n  drivers returned to Not Signed Up: {drivers_returned(ctx.steps)}"
            + "".join(f"\n  not done: {step}" for step in failed)
        )
        return StepResult(result={}, lines=(line,))

    def outcome(ctx: OutcomeContext) -> str:
        failed = failed_jobs(ctx.steps)
        if not window_was_closed(ctx.steps):
            text = (
                "⚠️ Signups were not closed: a job of the close could not be done and was "
                "discarded. Run `/signup close` again."
            )
            return text + "".join(f"\n- {step}" for step in failed)
        text = "✅ Signups closed."
        if ctx.payload["confirmed"]:
            text += (
                f" {drivers_returned(ctx.steps)} driver(s) still signing up were returned to "
                "Not Signed Up."
            )
        if failed:
            text += (
                "\n⚠️ The window is closed, but not every step succeeded:\n"
                + "\n".join(f"- {step}" for step in failed)
            )
        return text

    async def describe_line(_ctx: StepContext) -> str:
        return "recording the close of the signup window"

    steps: dict[str, Step] = {
        **closing_steps(now=now, arm_once=arm_once),
        **window_close_steps(signup_module_service=signup_module_service, now=now),
        DISARM_TIMERS: disarm_timers_step(cancel_timers=cancel_timers),
        RETURN_DRIVERS: dataclasses.replace(
            return_drivers_step(
                signup_module_service=signup_module_service, returned_by_close=returned_by_close,
            ),
            still_due=not_left_to_the_season,
        ),
        CLOSE_LINE: Step(
            CLOSE_LINE, StepKind.SAVE, close_line, still_due=drivers_were_returned,
            describe=describe_line,
        ),
    }
    return ChangeType(
        kind=CLOSE,
        opening=(),
        plan=plan,
        steps=steps,
        check=check,
        key=lambda payload: CLOSE,
        doing=lambda payload: "Closing signups",
        outcome=outcome,
    )
