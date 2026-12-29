"""`core.driver_assign_bulk`: `/driver assign-bulk` on the change queue, many drivers seated from one
pasted list.

A change type of its own on the league lane, registered by the builder. The payload names the
season (`season_id`) and every line of the paste, in its order (`lines`): the line's number as the
manager saw it, the driver (`driver_profile_id`, None for a member holding no profile,
`discord_user_id`, `driver_name`), the division (`division_id`, with its name, `division`) and the
team (`team_name`, the shorthand, and `team_full_name`).

**All or nothing.** Every line is judged as a single `/driver assign` is, in the order of the list,
and one refused line refuses the paste, naming every refused line by its number
(`format_placement_errors`). A line is judged against what the lines before it would take, which
the database does not yet hold: `PlacementService.judge_assign_paste_on` keeps the running tally of
seats and of divisions entered, and `guard_assign_paste` counts the drivers placed before a line
into the templates' capacity. A real driver in test mode is refused first
(`guard_assign_paste_test_mode`), as a single placement refuses it, and takes no seat from the
lines after it. The whole paste is refused once, not line by line, where the season is in no stage
a driver is placed in (`PLACEMENT_STAGES` and `ONGOING_STAGES`) or a division has left it.

**A driver who has left the server is given no seat.** The check refuses their line, naming every
such line, in the same pass as the seats and the states, and drops it before those are judged, as
it drops one refused for test mode, so that it takes no seat from a later line. Discord is asked
this in the check alone, never in `_judged`, which the save shares: no connection is to be open
while it is asked. A driver who leaves after that check is seated all the same, and the reply names
them: the save keeps each driver's current account, none for a fake driver, and the closing job asks
Discord which have left.

**Seated or not, line by line.** A driver holding no confirmed seat is placed unconfirmed while
drivers are being placed (`PLACEMENT_STAGES`); a line for one in any other ongoing stage is refused
by its number (`_judged`, the third pass), as it is placed in none. A driver holding a confirmed
seat is given a further seat while the season is ongoing, confirmed at once (`confirmed` on the
line, as `/driver assign` does it).

**The check judges at the ask and again as the change starts**, in the league's log channel either
time. The guards that read templates and the test-mode flag run in the check alone, as they cannot
run inside a save; the save judges every line once more on its own connection, before the first
write, so that a seat taken or a stage left between the check and the write cannot slip past. A
refusal found there ends the change in its words, changing nothing and not stopping the lane.

**One save** then seats the drivers in list order (`PlacementService.assign_on`, with
`profile_for_placement_on` giving a member holding no profile one while the signup module is off,
the same member in two divisions holding the one), writes one `DRIVER_ASSIGN` audit entry per driver,
stamped with the queue's clock, hands the seats its confirmed lines commit to the
`seats_committed` hook once (`seat_commits`), writes the entries the modules hand back after its
own and states their lines beneath the change's line, and plans what follows it for the seats confirmed at once: one job
giving each such driver's roles (the grants of their lines gathered, a fake driver's being empty
and so planning none), then the lineup of each division such a line touched, once, each with the
deletion of the one it replaces (`steps_after_save`, as a move plans them). An unconfirmed placement
stands outside the championship and plans nothing. The reply and the log line say what Discord
left undone, as a move's do. A fault in the save stops the lane as a failed job does, and nothing
of the paste is kept.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from typing import Any

import aiosqlite

from leaguebot.core.models.placement import CommittedSeat
from leaguebot.core.models.season import ONGOING_STAGES
from leaguebot.core.services.drivers.driver_changes import (
    ASSIGN_STAGE_REFUSAL,
    HAS_LEFT,
    division_refusal,
    driver_has_left,
    not_done,
    placing_refusal,
    real_account_on,
    steps_after_save,
)
from leaguebot.core.services.drivers.driver_service import (
    existing_profile_for_placement_on,
    profile_for_placement_on,
)
from leaguebot.core.services.drivers.lineup_posting import POST_LINEUP, LineupPoster
from leaguebot.core.services.drivers.placement_service import (
    PlacementService,
    holds_confirmed_seat_on,
)
from leaguebot.core.services.drivers.role_moves import MOVE_ROLES, PLACEMENT_REASON
from leaguebot.core.services.drivers.seat_commits import seats_committed_on
from leaguebot.core.services.drivers.server_membership import has_left_server
from leaguebot.core.services.drivers.team_role_service import TeamRoleService
from leaguebot.core.services.seasons.season_lifecycle_service import season_stage_on
from leaguebot.core.utils.placement_paste import format_placement_errors
from leaguebot.core.utils.season_gate import PLACEMENT_STAGES
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    AuditRecord,
    LEAGUE_LANE,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.framework.models.refusal import Refused
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
    with_image_notices,
)
from leaguebot.framework.services.switches.module_service import ModuleService
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.framework.utils.log_lines import name_mentions, refusal_line, reply_reason
from leaguebot.framework.utils.member_names import member_named
from leaguebot.utils.messages import as_written

DRIVER_ASSIGN_BULK = "core.driver_assign_bulk"

#: The names of the jobs, as the stop notice, the outcome and the tests know them.
SAVE = "save"
CLOSE = "close"

#: `/driver assign-bulk` as the line names it.
ASSIGN_BULK_COMMAND = "/driver assign-bulk"

#: The same, as the log channel names what was refused.
ASSIGN_BULK_WHAT = "`/driver assign-bulk`"

#: The reply once a league admin has discarded the stopped save: nobody was placed.
NOTHING_ASSIGNED_BULK = (
    "Nothing was assigned: no driver of the pasted list is placed. Run `/driver assign-bulk` again."
)


def _line_number(fault: str) -> int:
    """The number of the line a fault ("Line N: …") names."""
    return int(fault.split(":", 1)[0].removeprefix("Line "))


async def _judged(
    db: aiosqlite.Connection,
    placement: PlacementService,
    modules: ModuleService,
    payload: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[str], bool]:
    """Judge the lines of *payload* on *db*: the lines that have what they need to be judged
    further (each with the profile it would be placed under), the faults found so far, as "Line N:
    …" in the order of the list, and whether the signup module is off.

    A line holding no profile is refused with the signup module on; with it off it is judged as a
    member asking for a seat, under the profile a placement ahead of this one on the queue has made
    since the ask, if any. A line is marked ``confirmed`` where its driver holds a confirmed seat
    and the season is ongoing, so that the seat it gives is confirmed at once; a line for a driver
    holding none is refused where the season is ongoing but not in placements.
    """
    signup_off = not await modules.is_enabled_on(db, "signup")
    stage = await season_stage_on(db, int(payload["season_id"]))
    lines: list[dict[str, Any]] = []
    faults: dict[int, str] = {}
    for line in payload["lines"]:
        profile_id = line["driver_profile_id"]
        if profile_id is not None:
            cursor = await db.execute("SELECT 1 FROM driver_profiles WHERE id = ?", (profile_id,))
            if await cursor.fetchone() is None:
                profile_id = None
        elif signup_off:
            profile_id = await existing_profile_for_placement_on(
                db, str(line["discord_user_id"])
            )
        if profile_id is None and not signup_off:
            faults[line["line"]] = (
                f"Line {line['line']}: No driver profile found for "
                f"**{as_written(line['driver_name'])}**."
            )
            continue
        seated = profile_id is not None and await holds_confirmed_seat_on(
            db, driver_profile_id=profile_id, season_id=int(payload["season_id"])
        )
        if stage not in PLACEMENT_STAGES and stage not in ONGOING_STAGES:
            faults[line["line"]] = (
                f"Line {line['line']}: "
                + ASSIGN_STAGE_REFUSAL.format(command=ASSIGN_BULK_COMMAND).removeprefix("⛔ ")
            )
            continue
        if not seated and stage not in PLACEMENT_STAGES:
            faults[line["line"]] = (
                f"Line {line['line']}: **{as_written(line['driver_name'])}** holds no confirmed "
                "seat, and is placed only while the season is in placements, or mid-season while the drivers "
                "of a closed signup window are being placed."
            )
            continue
        lines.append(
            {
                **line, "driver_profile_id": profile_id,
                "confirmed": bool(seated and stage in ONGOING_STAGES),
            }
        )
    for fault in await placement.judge_assign_paste_on(
        db, lines, season_id=int(payload["season_id"]), signup_off=signup_off
    ):
        faults[_line_number(fault)] = fault
    sound = [line for line in lines if line["line"] not in faults]
    return sound, [faults[number] for number in sorted(faults)], signup_off


def driver_assign_bulk_change(
    *, placement: PlacementService, modules: ModuleService, roles: TeamRoleService,
    lineups: LineupPoster, seats_committed: AwaitedHook, now: Callable[[], datetime],
) -> ChangeType:
    """The `core.driver_assign_bulk` change type, for the builder to register: *placement* is what
    the check judges the paste through and the save places the drivers through, *modules* is
    read for the signup module's switch, on the connection the check or the save holds, the jobs
    after the save give the roles through *roles* and post the lineups through *lineups*,
    *seats_committed* is the hook the save hands the seats its confirmed lines commit, once, with
    the audit entries and lines the modules hand back (`seat_commits`), and *now* is the queue's
    clock, which stamps a lineup's audit."""

    async def check(ctx: CheckContext) -> Verdict:
        """The refusals, in the order they come, each read from the database: of the whole paste,
        then every line's."""
        payload = ctx.payload
        season_id = int(payload["season_id"])
        divisions = sorted({(int(line["division_id"]), line["division"]) for line in payload["lines"]})
        refused = await placing_refusal(
            ctx.db_path, season_id, ASSIGN_BULK_COMMAND,
            stages=PLACEMENT_STAGES | ONGOING_STAGES, refusal=ASSIGN_STAGE_REFUSAL,
        ) or await division_refusal(ctx.db_path, season_id, divisions)
        if refused is not None:
            return refused
        # Test mode first, as a single placement asks it, so that a real driver refused for it
        # takes no seat from the lines after.
        in_test_mode = await placement.guard_assign_paste_test_mode(payload["lines"])
        barred = {_line_number(fault) for fault in in_test_mode}
        # A driver who has left the server next, for the same reason. Discord is asked here, with
        # no connection open, and never by the save.
        guild = await league_guild(ctx.bot)
        departed: list[str] = []
        for line in payload["lines"]:
            if line["line"] in barred or not await driver_has_left(ctx.db_path, guild, line):
                continue
            name = as_written(line["driver_name"])
            departed.append(f"Line {line['line']}: {HAS_LEFT.format(driver_name=name)}")
        barred |= {_line_number(fault) for fault in departed}
        asked = {**payload, "lines": [each for each in payload["lines"] if each["line"] not in barred]}
        async with get_connection(ctx.db_path) as db:
            sound, faults, _signup_off = await _judged(db, placement, modules, asked)
        faults = sorted(
            [
                *in_test_mode, *departed, *faults,
                *await placement.guard_assign_paste(season_id, sound),
            ],
            key=_line_number,
        )
        if faults:
            return Verdict.refuse(format_placement_errors(faults), "\n".join(faults))
        return Verdict.go()

    async def save(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """The one save; see the module."""
        payload = ctx.payload
        season_id = int(payload["season_id"])
        sound, faults, signup_off = await _judged(db, placement, modules, payload)
        if faults:
            reply = format_placement_errors(faults)
            return StepResult(
                result={"refused": reply},
                lines=(
                    refusal_line(
                        ctx.named, ctx.what, reply_reason(reply), detail="\n".join(faults)
                    ),
                ),
            )
        placed: list[dict[str, Any]] = []
        audits: list[AuditRecord] = []
        grants: dict[int, list[int]] = {}
        divisions: dict[int, str] = {}
        committed: list[CommittedSeat] = []
        for line in sound:
            profile_id = line["driver_profile_id"]
            if profile_id is None:
                profile_id = await profile_for_placement_on(db, str(line["discord_user_id"]))
            confirmed = bool(line["confirmed"])
            assigned = await placement.assign_on(
                db, driver_profile_id=profile_id, division_id=int(line["division_id"]),
                team_name=str(line["team_name"]), season_id=season_id,
                uncommitted_only=not confirmed, confirmed=confirmed, signup_off=signup_off,
            )
            audit = assigned["audit"]
            audits.append(
                AuditRecord(
                    "DRIVER_ASSIGN", audit["old_value"], audit["new_value"], audit["division_id"]
                )
            )
            if confirmed:
                committed.append(CommittedSeat(int(profile_id), int(line["division_id"])))
                owned = grants.setdefault(int(assigned["user_id"]), [])
                owned.extend(role for role in assigned["grant"] if role not in owned)
                for division_id in assigned["lineups"]:
                    divisions.setdefault(int(division_id), assigned["division_name"])
            placed.append(
                {
                    "line": line["line"], "driver_name": line["driver_name"],
                    "discord_user_id": line["discord_user_id"],
                    "account": await real_account_on(db, int(profile_id)),
                    "team_full_name": line["team_full_name"],
                    "division_name": assigned["division_name"], "confirmed": confirmed,
                }
            )
        more_audits, details = await seats_committed_on(
            seats_committed, db, season_id, committed, now=ctx.now
        )
        steps = [
            PlannedStep(MOVE_ROLES, {"user_id": user_id, "revoke": [], "grant": grant})
            for user_id, grant in grants.items() if grant
        ]
        steps.extend(
            PlannedStep(POST_LINEUP, {"division_id": division_id, "division_name": name})
            for division_id, name in divisions.items()
        )
        return StepResult(
            result={"saved": True, "placed": placed, "details": list(details)},
            audits=(*audits, *more_audits),
            then=tuple(steps),
        )

    async def close(ctx: StepContext) -> StepResult:
        """Write the line that records the change: the count, and each placement in list order;
        and ask which of the drivers placed have left the server, for the reply.

        An ACT step, holding no connection, because it names the modules' lines as the log channel
        names a member (`name_mentions`) and asks after the drivers, both of the guild."""
        saved = _saved(ctx)
        if saved is None:
            return StepResult(result={"closed": True})
        placed = saved["placed"]
        line = (
            f"{ctx.named} | {ASSIGN_BULK_COMMAND} | Success\n  placed: {len(placed)}"
            + "".join(
                f"\n  {member_named(each['driver_name'], each['discord_user_id'])} → "
                f"{each['team_full_name']} in {each['division_name']}"
                + (" (confirmed at once)" if each["confirmed"] else "")
                for each in placed
            )
            + "".join(
                [f"\n  {await name_mentions(ctx.bot, each)}" for each in saved.get("details", ())]
            )
            + "".join(f"\n  not done: {each}" for each in not_done(ctx))
        )
        guild = await league_guild(ctx.bot)
        # By account, so that a driver on two lines is asked after and named once.
        drivers = {each["account"]: each["driver_name"] for each in placed if each["account"]}
        left = [
            name for account, name in drivers.items()
            if await has_left_server(guild, int(account))
        ]
        return StepResult(result={"closed": True, "left": left}, lines=(line,))

    async def describe_close(ctx: StepContext) -> str:
        return f"recording `{ASSIGN_BULK_COMMAND}` of {len(ctx.payload['lines'])} driver(s)"

    def doing(payload: dict[str, Any]) -> str:
        return f"Assigning **{len(payload['lines'])}** driver(s) from a pasted list"

    def outcome(ctx: OutcomeContext) -> str:
        view = _view(ctx)
        refused = (view.result or {}).get("refused") if view is not None else None
        if refused:
            return str(refused)
        saved = _saved(ctx)
        if saved is None:
            return NOTHING_ASSIGNED_BULK
        placed = saved["placed"]
        at_once = sum(1 for each in placed if each["confirmed"])
        reply = f"✅ Assigned **{len(placed)}** driver(s)."
        if at_once:
            reply = f"✅ Assigned **{len(placed)}** driver(s), **{at_once}** confirmed at once."
        close = next((view for view in ctx.steps if view.name == CLOSE), None)
        left = (close.result or {}).get("left", ()) if close is not None else ()
        reply += "".join(f"\n{HAS_LEFT.format(driver_name=as_written(name))}" for name in left)
        problems = not_done(ctx)
        if problems:
            reply += "\n⚠️ Done, but on Discord:\n" + "\n".join(f"- {each}" for each in problems)
        return with_image_notices(ctx, reply)

    return ChangeType(
        kind=DRIVER_ASSIGN_BULK,
        opening=(PlannedStep(SAVE), PlannedStep(CLOSE)),
        steps={
            SAVE: Step(SAVE, StepKind.SAVE, save),
            CLOSE: Step(CLOSE, StepKind.ACT, close, describe=describe_close),
            **steps_after_save(roles, lineups, now, PLACEMENT_REASON),
        },
        check=check,
        key=lambda payload: f"{DRIVER_ASSIGN_BULK}|{json.dumps(payload, sort_keys=True)}",
        doing=doing,
        outcome=outcome,
        lane=lambda _payload: LEAGUE_LANE,
    )


def _view(ctx: OutcomeContext) -> Any:
    """The last save job."""
    return next((view for view in reversed(ctx.steps) if view.name == SAVE), None)


def _saved(ctx: OutcomeContext) -> dict[str, Any] | None:
    """What the save returned, or None where it did not go through: a league admin discarded it,
    or it found the paste refused."""
    view = _view(ctx)
    if view is None or not view.done or not view.result or not view.result.get("saved"):
        return None
    return view.result


__all__ = [
    "ASSIGN_BULK_COMMAND", "ASSIGN_BULK_WHAT", "DRIVER_ASSIGN_BULK", "NOTHING_ASSIGNED_BULK",
    "driver_assign_bulk_change",
]
