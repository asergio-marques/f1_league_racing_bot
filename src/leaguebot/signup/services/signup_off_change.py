"""Turning the signup module off, carried out on the change queue (#439, slice 6b).

`/module disable signup` asks `module.off:signup`, which is signup's own as `module.off:results`
is results': where the window is open, the jobs of a close come first, in the order a close runs
them (`window_changes`, `closing_steps`) -- each driver still filling in the wizard returned and
told, the Sign Up button taken down, "Signups are now closed" posted -- and the last job,
`switch_off`, is one save: it clears the window's state, keeps the signup channel, brings the
module's flag down and audits the switch-off; once it is saved the job `disarm_timers` takes away
the close timer and the timers of each wizard still engaged (never inside the save, so that one
that fails keeps them). The deletion a held signup channel waits on is none of an engaged wizard's:
its driver has left the wizard, and the channel is still deleted on time with the module off (the
specification's disable rule). The season is not moved: the switch-off is refused at every stage
but Configuration (`configuration_fixed_refusal`), where a window's closing moves no stage, so a
window left open by a discarded close leaves the season where it stands. A job Discord refuses stops
the queue instead of being named and stepped over, and a Discard names what was not done in the
reply and the line. Where the window was open the line is written by a job of its own after the
switch-off, so that a switch-off discarded after the close's jobs ran still leaves a line saying
what they did.

With the window closed the change has the one job, `switch_off`. Which of the two the change has is
decided when it is asked, from the window standing then (`fill`), and judged again as it comes up
to run: a window opened or closed since, or reopened on another button, refuses the switch-off and
nothing is changed, since the jobs the change planned would no longer be the ones that fit. The
season's stage is read again too: the signup module is fixed from a season's configuration being
confirmed to its end, so a switch-off asked before that and run after it is refused, in the words
the ask already gives (`configuration_fixed_refusal`).

The signup channel's overwrites are narrowed by a job of this change, `narrow_overwrites`,
planned by the switch-off once it has turned the module off (issue #800): the interaction role and
the league admin role are no longer given Send Messages there (`signup_channel_narrowed`), and
what the league set by hand beside it stands. @everyone's deny, the bot's own view and the base
role's overwrite are **left as they stand**, so the channel stays hidden and the bot keeps its view
of it, which the switch-on needs to put the rest back (`module_switch_settings`). They go only with
the module: a switch-off that is refused when it runs, waits behind a stopped queue or is discarded
leaves the channel as the module needs it, which the signup specification requires while the
module is on. A permission Discord refuses to change is stepped over and told, in the reply and a
line of the log, with the channel and to remove Send Messages by hand: a channel with a stale
overwrite is put right by hand, a module left half-off is not.
The configuration row, the signup channel with it, is kept, as are the time slots and the three
question settings; the league's base role and driver role are core's and stand.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Collection
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.signup.models.switch import SWITCH_KEY
from leaguebot.framework.models.change import (
    AuditRecord,
    FollowOn,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
    module_off,
)
from leaguebot.core.models.driver_profile import DriverState
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.core.services.modules.hub_service import HUB_REFRESH
from leaguebot.core.services.seasons.season_lifecycle_service import (
    configuration_fixed,
    configuration_fixed_refusal,
)
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.signup.services.closing_steps import (
    DISARM_TIMERS,
    POST_CLOSED,
    closing_steps,
    disarm_timers_step,
    disarming,
    window_close_steps,
)
from leaguebot.signup.services.signup_module_service import signup_channel_narrowed
from leaguebot.signup.services.window_changes import (
    RETURN_DRIVERS,
    discarded,
    drivers_returned,
    failed_jobs,
    return_drivers_step,
    window_was_closed,
)

if TYPE_CHECKING:
    from leaguebot.core.models.server_config import ServerConfig
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.signup.services.signup_module_service import SignupModuleService

log = logging.getLogger(__name__)

KIND = module_off("signup")
SWITCH_OFF = "switch_off"
NARROW_OVERWRITES = "narrow_overwrites"
OFF_LINE = "off_line"
#: How the close this change runs is audited: a close a member's switch-off forced.
AUDIT_FORCE_CLOSE = "SIGNUP_FORCE_CLOSE"
ALREADY_DISABLED = "⚠️ Signup module is already disabled."
WINDOW_CHANGED = (
    "⛔ The signup window changed since this was asked. Nothing was changed. "
    "Run `/module disable signup` again."
)
NOTHING_CHANGED = "Nothing was changed: the signup module is still on."
SWITCHED_OFF = (
    "✅ Signup module disabled. Its channel, time slots and question settings are kept, and so "
    "are the league's base role and driver role. The channel stays hidden as it was; the "
    "interaction role and the league admin role are no longer given Send Messages there, which "
    "switching the module on again gives back."
)
#: What a permission Discord would not change on the signup channel leaves, for the reply, with
#: the channel named.
PERMISSIONS_LEFT = (
    "The interaction role and the league admin role could not be taken off Send Messages on the "
    "signup channel <#{channel_id}>: remove it by hand."
)
#: The same, for the log line `narrow_overwrites` writes. A notice beside the switch-off's outcome
#: line, never a second outcome: the module is off and that line says Success, so this one takes
#: the notice's place in the job line (as `drawn_notices_line` does) rather than an outcome's. It
#: comes before the outcome line when the window was open, since `narrow_overwrites` runs ahead of
#: `off_line`, and after it otherwise, the outcome then being `switch_off`'s own.
PERMISSIONS_LEFT_LINE = (
    "Send Messages left on the signup channel <#{channel_id}>: remove it by hand."
)

#: What a close that went wrong in the signup channel leaves, one sentence each, for the reply and
#: the line.
CLOSED_NOT_POSTED = "The closed notice could not be posted in the signup channel."
BUTTON_LEFT = (
    "The Sign Up button was left standing in the signup channel and no closed notice was posted: "
    "delete the button by hand."
)
NOT_TURNED_OFF = (
    "The signup module could not be turned off. Run `/module disable signup` again."
)

__all__ = [
    "ALREADY_DISABLED", "NARROW_OVERWRITES", "KIND", "OFF_LINE", "SWITCH_OFF", "signup_off_change",
]


def _not_done(steps: Any) -> list[str]:
    """What a close's discarded jobs left undone, in the order they ran, and the two things
    `failed_jobs` does not say for a switch-off: the closed notice not posted, and the Sign Up
    button left standing where the drivers' return was discarded and nothing after it was planned."""
    failed = failed_jobs(steps)
    if any(discarded(view) for view in steps if view.name == RETURN_DRIVERS):
        failed.append(BUTTON_LEFT)
    elif any(discarded(view) for view in steps if view.name == POST_CLOSED):
        failed.append(CLOSED_NOT_POSTED)
    return failed


def signup_off_change(
    *,
    modules: "ModuleService",
    signup_module_service: Callable[[], "SignupModuleService"],
    returned_by_close: Collection[DriverState],
    cancel_timers: Callable[[str], None],
    cancel_close_timer: Callable[[], None],
    server_config: Callable[[], Awaitable["ServerConfig | None"]],
    now: Callable[[], datetime],
    arm_once: Callable[[str, str, datetime], None],
) -> ChangeType:
    """The `module.off:signup` change type, for the builder to register.

    The payload starts empty: ``window``, the Sign Up button message of the window open when the
    command was asked, or None where it was closed, is filled by *fill* (`ChangeType.fill`,
    `change_queue`'s docstring) as the change is asked, so core's cog imports nothing of signup's
    to read it. *signup_module_service* is a getter, so that the service is the one the bot holds
    when the job runs. *returned_by_close* are the driver states the close turns away,
    *cancel_timers* removes one driver's inactivity and deletion timers, *cancel_close_timer* the
    window's close timer, *server_config* reads the league's roles for the overwrites to narrow,
    and *now* and *arm_once* are the queue's clock and the scheduler service's one-off timer.
    """

    async def fill(ctx: CheckContext) -> None:
        cfg = await signup_module_service().get_config()
        ctx.payload["window"] = (
            cfg.signup_button_message_id if cfg is not None and cfg.signups_open else None
        )

    async def check(ctx: CheckContext) -> Verdict:
        if not await modules.is_enabled(SWITCH_KEY):
            return Verdict.refuse(ALREADY_DISABLED)
        season_number = await configuration_fixed(ctx.db_path)
        if season_number is not None:
            return Verdict.refuse(configuration_fixed_refusal(season_number, "disable"))
        cfg = await signup_module_service().get_config()
        window = cfg.signup_button_message_id if cfg is not None and cfg.signups_open else None
        if window != ctx.payload["window"]:
            return Verdict.refuse(WINDOW_CHANGED)
        return Verdict.go()

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        if payload["window"] is None:
            return (PlannedStep(SWITCH_OFF),)
        return (
            PlannedStep(RETURN_DRIVERS, {"audit_action": AUDIT_FORCE_CLOSE}),
            PlannedStep(SWITCH_OFF),
            PlannedStep(OFF_LINE),
        )

    async def switch_off(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        cursor = await db.execute(
            "SELECT discord_user_id FROM signup_wizard_records WHERE wizard_state != 'UNENGAGED'"
        )
        wizards = [str(row["discord_user_id"]) for row in await cursor.fetchall()]
        cursor = await db.execute("SELECT signup_channel_id FROM signup_module_config WHERE id = 1")
        config = await cursor.fetchone()
        channel_id = None if config is None else config["signup_channel_id"]
        window_open = ctx.payload["window"] is not None
        await signup_module_service().switch_off_on(db, now=now())
        return StepResult(
            result={},
            audits=(AuditRecord("MODULE_DISABLE", {"module": "signup"}, {}),),
            lines=() if window_open else (f"{ctx.named} | /module disable signup | Success",),
            then=(
                # A close timer is armed only for a configuration's window: none is left to take
                # away where there is no configuration.
                *disarming(wizards, close_timer=config is not None),
                *(
                    () if channel_id is None
                    else (PlannedStep(NARROW_OVERWRITES, {"channel_id": int(channel_id)}),)
                ),
            ),
            follow_ons=(
                FollowOn(
                    HUB_REFRESH,
                    {"command": "`/module disable`"},
                    f"Refreshing the hub panel after {ctx.what}",
                ),
            ),
        )

    async def narrow_overwrites(ctx: StepContext) -> StepResult:
        """Narrow what `/signup channel` applied to the signup channel (`signup_channel_narrowed`):
        the interaction role and the league admin role are each allowed View Channel and Use
        Application Commands and have Send Messages unset, on top of the overwrite each holds now,
        so what the league set by hand stands. @everyone's, the bot's and the base role's
        overwrites are not touched. Each is tried on its own and a refusal logged and told, never
        raised: the line names the channel as a notice beside the switch-off's Success line
        (`PERMISSIONS_LEFT_LINE`), before it when the window was open and after it otherwise,
        never a second outcome."""
        guild = await league_guild(ctx.bot)
        channel = None if guild is None else guild.get_channel(int(ctx.step_payload["channel_id"]))
        if guild is None or not isinstance(channel, discord.TextChannel):
            return StepResult()
        narrowed = signup_channel_narrowed(guild, await server_config())
        left = False
        for target, wanted in narrowed.items():
            try:
                held = channel.overwrites_for(target)
                merged = discord.PermissionOverwrite.from_pair(*held.pair())
                merged.update(**{name: value for name, value in wanted if value is not None})
                merged.update(send_messages=None)
                await channel.set_permissions(target, overwrite=merged)
            except Exception:
                log.exception("disable_signup: could not narrow overwrite for %s", target)
                left = True
        if not left:
            return StepResult()
        said = PERMISSIONS_LEFT_LINE.format(channel_id=int(ctx.step_payload["channel_id"]))
        return StepResult(
            result={"left": True}, lines=(f"{ctx.named} | /module disable signup | {said}",),
        )

    async def off_line(_db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """The one line of a switch-off that closed the window: what the close's jobs did, and
        beneath it each job a league admin discarded, the switch-off itself among them."""
        refused = any(discarded(view) for view in ctx.steps if view.name == SWITCH_OFF)
        failed = _not_done(ctx.steps)
        if refused:
            failed.append(NOT_TURNED_OFF)
        line = (
            f"{ctx.named} | /module disable signup | {'Incomplete' if refused else 'Success'}"
            f"\n  drivers_returned_to_not_signed_up: {drivers_returned(ctx.steps)}"
            + "".join(f"\n  failed_step: {step}" for step in failed)
        )
        return StepResult(result={}, lines=(line,))

    async def describe_switch_off(_ctx: StepContext) -> str:
        return "turning the signup module off"

    async def describe_narrow(_ctx: StepContext) -> str:
        return "narrowing the signup channel's permissions"

    async def describe_line(_ctx: StepContext) -> str:
        return "recording the switch-off of the signup module"

    def outcome(ctx: OutcomeContext) -> str:
        failed = _not_done(ctx.steps)
        bullets = "".join(f"\n• {step}" for step in failed)
        if any(discarded(view) for view in ctx.steps if view.name == SWITCH_OFF):
            if ctx.payload["window"] is None:
                return NOTHING_CHANGED
            closed = window_was_closed(ctx.steps)
            text = (
                "⚠️ The signup module is still on: turning it off was discarded. "
                + (
                    f"Signups were closed first, returning {drivers_returned(ctx.steps)} "
                    "driver(s) to Not Signed Up."
                    if closed else "Signups were not closed."
                )
            )
            return text + bullets
        text = SWITCHED_OFF
        text += "".join(
            "\n⚠️ " + PERMISSIONS_LEFT.format(channel_id=view.payload["channel_id"])
            for view in ctx.steps
            if view.name == NARROW_OVERWRITES and (view.result or {}).get("left")
        )
        if failed:
            lead = "The window is closed" if window_was_closed(ctx.steps) else "The module is off"
            text += f"\n⚠️ {lead}, but not every step succeeded:" + bullets
        return text

    steps: dict[str, Step] = {
        **closing_steps(now=now, arm_once=arm_once),
        **window_close_steps(signup_module_service=signup_module_service, now=now),
        RETURN_DRIVERS: return_drivers_step(
            signup_module_service=signup_module_service, returned_by_close=returned_by_close,
        ),
        SWITCH_OFF: Step(SWITCH_OFF, StepKind.SAVE, switch_off, describe=describe_switch_off),
        DISARM_TIMERS: disarm_timers_step(
            cancel_timers=cancel_timers, cancel_close_timer=cancel_close_timer
        ),
        NARROW_OVERWRITES: Step(
            NARROW_OVERWRITES, StepKind.ACT, narrow_overwrites, describe=describe_narrow
        ),
        OFF_LINE: Step(OFF_LINE, StepKind.SAVE, off_line, describe=describe_line),
    }
    return ChangeType(
        kind=KIND,
        opening=(),
        plan=plan,
        steps=steps,
        check=check,
        fill=fill,
        key=lambda payload: KIND,
        doing=lambda payload: "Turning the signup module off",
        outcome=outcome,
    )
