"""`core.driver_nationality`: `/driver nationality`, the setting or clearing of a driver's nationality,
on the change queue.

A change type of its own on the league lane, registered by the builder, **carrying the driver the
league manager named** (`driver_profile_id`, `discord_user_id`, the name the reply and the line give
it as `driver_name`) and **the nationality asked for** (`nationality`, the canonical adjective the
command read, or None to clear it). The nationality is written to the driver's profile through
`set_nationality_on`, the writer the approval of a signup uses too (a merge writes the column in
its own save).

**The refusals are the check's**, judged at the ask and again as the change starts, in the league's
log channel either time, in the order they come: the signup module on (the nationality is then the
approved signup's), the image module's nationality switch off (naming it), a driver with no
profile (`NO_PROFILE_REFUSAL`), and a driver who has left the server (`left_refusal`). `_judge_on`
reads the first three on the connection it is handed, never opening a second one: the save judges
them on its own connection, so that a refusal that has come up since ends the change in the same
words, changing nothing and not stopping the lane. The last asks Discord, so the check alone judges
it, once that connection is closed, and the save never does. `_judge_on` reads the
switch through `ImageDrawing.nationality_accepted_on` and signup's through
`ModuleService.is_enabled_on`, which the builder hands in; the check never imports a module.

**One SAVE** sets the nationality and writes the `DRIVER_NATIONALITY_SET` audit entry and the log
line, stamped by the queue's clock. A value already held is not saved: no audit entry is written
and the line says "Nothing changed", stating the value alone, as the core specification's record
of what changed asks. Nothing is redrawn or reposted, the change holding its save alone.

**A fault in the save stops the lane**, as a failed job does: a league admin exists to discard the
job and clear the stop, and nothing is saved. The reply once it is discarded says nothing was
changed, and what the nationality still is, which the ask read into the payload (`was`), the save
never having finished to say.
"""

from __future__ import annotations

import json
from typing import Any

import aiosqlite

from leaguebot.core.services.drivers.driver_changes import NO_PROFILE_REFUSAL, left_refusal
from leaguebot.core.services.drivers.driver_service import set_nationality_on
from leaguebot.core.services.modules.image_drawing import ImageDrawing
from leaguebot.framework.services.switches.module_service import ModuleService
from leaguebot.core.services.rounds.round_add_changes import saved_result
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    AuditRecord,
    LEAGUE_LANE,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.framework.utils.log_lines import NOT_SET, refusal_line, replaced, reply_reason
from leaguebot.framework.utils.member_names import member_named
from leaguebot.utils.messages import as_written

DRIVER_NATIONALITY = "core.driver_nationality"

#: The name of the step that sets the nationality and writes its audit entry and its line.
SAVE = "save"

#: `/driver nationality` as the line names it.
COMMAND = "/driver nationality"

#: The audit entry's change type.
AUDIT_TYPE = "DRIVER_NATIONALITY_SET"

#: The refusal while the signup module is on: the nationality is then the approved signup's.
SIGNUP_ON_REFUSAL = (
    "⛔ The signup module is on, so a driver's nationality is the one their approved signup "
    f"gives. `{COMMAND}` sets one only while the signup module is off."
)

#: The refusal while the image module's nationality switch is off, naming the switch.
SWITCH_OFF_REFUSAL = (
    "⛔ `/images config nationality-toggle` is off, so this league accepts no nationality and "
    "none can be set."
)

#: The reply once a league admin has discarded the stopped save: the nationality was not changed.
NOT_CHANGED = (
    "Nothing was changed: **{name}**'s nationality is still **{was}**. "
    f"Run `{COMMAND}` again."
)


async def _judge_on(
    db: aiosqlite.Connection,
    payload: dict[str, Any],
    modules: ModuleService,
    drawing: ImageDrawing,
) -> str | aiosqlite.Row:
    """The refusal of the command, in its words, or the profile (`id`, `nationality`) the
    nationality is set on: all read on *db*, the connection the caller holds."""
    if await modules.is_enabled_on(db, "signup"):
        return SIGNUP_ON_REFUSAL
    if not await drawing.nationality_accepted_on(db):
        return SWITCH_OFF_REFUSAL
    profile = None
    if payload["driver_profile_id"] is not None:
        cursor = await db.execute(
            "SELECT id, nationality FROM driver_profiles WHERE id = ?",
            (int(payload["driver_profile_id"]),),
        )
        profile = await cursor.fetchone()
    if profile is None:
        return NO_PROFILE_REFUSAL.format(driver_name=as_written(payload["driver_name"]))
    return profile


def _shown(nationality: str | None) -> str:
    """A nationality as the replies and the line give it."""
    return NOT_SET if nationality is None else nationality


def driver_nationality_change(*, modules: ModuleService, drawing: ImageDrawing) -> ChangeType:
    """The `core.driver_nationality` change type, for the builder to register: *modules* answers
    whether signup is on and *drawing* whether the image module's nationality switch is."""

    async def fill(ctx: CheckContext) -> None:
        """Read the nationality as it stands at the ask into the payload, for the reply of a
        save a league admin discarded."""
        async with get_connection(ctx.db_path) as db:
            found = await _judge_on(db, ctx.payload, modules, drawing)
        if not isinstance(found, str):
            ctx.payload["was"] = found["nationality"]

    async def check(ctx: CheckContext) -> Verdict:
        """The refusals, in the order they come, each read from the database."""
        async with get_connection(ctx.db_path) as db:
            found = await _judge_on(db, ctx.payload, modules, drawing)
        if isinstance(found, str):
            return Verdict.refuse(found)
        return await left_refusal(ctx) or Verdict.go()

    async def save(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Set the nationality, and write the audit entry and the line."""
        name = str(ctx.payload["driver_name"])
        account = str(ctx.payload["discord_user_id"])
        new = ctx.payload["nationality"]
        profile = await _judge_on(db, ctx.payload, modules, drawing)
        if isinstance(profile, str):
            return StepResult(
                result={"refused": profile},
                lines=(refusal_line(ctx.named, ctx.what, reply_reason(profile)),),
            )
        old = profile["nationality"]
        head = f"  driver: {member_named(name, account)}\n  nationality: "
        if old == new:
            return StepResult(
                result={"saved": True, "changed": False, "old": old, "new": new},
                lines=(f"{ctx.named} | {COMMAND} | Nothing changed\n{head}{_shown(new)}",),
            )
        await set_nationality_on(db, account, new)
        return StepResult(
            result={"saved": True, "changed": True, "old": old, "new": new},
            audits=(
                AuditRecord(
                    AUDIT_TYPE,
                    {"driver": name, "user_id": account, "nationality": old},
                    {"driver": name, "user_id": account, "nationality": new},
                ),
            ),
            lines=(
                f"{ctx.named} | {COMMAND} | Success\n{head}"
                f"{replaced(_shown(new), _shown(old))}",
            ),
        )

    def doing(payload: dict[str, Any]) -> str:
        if payload["nationality"] is None:
            return f"Clearing **{as_written(payload['driver_name'])}**'s nationality"
        return (
            f"Setting **{as_written(payload['driver_name'])}**'s nationality to "
            f"**{payload['nationality']}**"
        )

    def outcome(ctx: OutcomeContext) -> str:
        saved = saved_result(ctx)
        name = as_written(ctx.payload["driver_name"])
        if saved.get("refused"):
            return str(saved["refused"])
        if not saved.get("saved"):
            return NOT_CHANGED.format(name=name, was=_shown(ctx.payload.get("was")))
        if not saved["changed"]:
            return f"Nothing changed: **{name}**'s nationality is already **{_shown(saved['new'])}**."
        return (
            f"✅ **{name}**'s nationality is now **{_shown(saved['new'])}** "
            f"(was **{_shown(saved['old'])}**)."
        )

    return ChangeType(
        kind=DRIVER_NATIONALITY,
        opening=(PlannedStep(SAVE),),
        steps={SAVE: Step(SAVE, StepKind.SAVE, save)},
        check=check,
        key=lambda payload: (
            f"{DRIVER_NATIONALITY}|"
            f"{json.dumps([payload['discord_user_id'], payload['nationality']])}"
        ),
        doing=doing,
        outcome=outcome,
        fill=fill,
        lane=lambda _payload: LEAGUE_LANE,
    )


__all__ = [
    "DRIVER_NATIONALITY",
    "NOT_CHANGED",
    "SIGNUP_ON_REFUSAL",
    "SWITCH_OFF_REFUSAL",
    "driver_nationality_change",
]
