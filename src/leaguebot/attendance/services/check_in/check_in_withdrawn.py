"""The check-in calls an attendance switch-off withdraws: one note per division, then each call
taken down (#801).

Switching attendance off mid-season leaves nothing that would ever take its standing calls down:
the day-after clean-up is dropped once the module is off. So the switch-off, and the results
cascade that turns attendance off with results, ask this change as a follow-on
(`check_in_withdrawn_follow_on`), and it replaces what stands with one note a division, posted
first, then takes down every call of the live season, its last notice and its reserve
announcement beside it, each from the channel it was posted in. The change's jobs are:

- `plan_withdrawal`: reads the live season's divisions and their rounds through core, and
  attendance's own `rsvp_embed_messages` by those round ids alone; for each division with a call
  standing it plans the note and then one `take_down_call` per round.
- `post_withdrawal_note`: the note to the division's check-in channel, sent silent and mentioning
  nobody (`send_notice`). A channel set and gone, or a send Discord refuses, raises
  `StepFailedOnDiscord` and stops the queue; a channel never set is answered "unset", the note
  skipped and the division named in the log, its calls still taken down.
- `take_down_call`: the cancellation's own job (`check_in_clean_up.take_down_steps`), without the
  attendance-on guard. It reads the call's check-in, deletes the three messages and forgets the
  call's record in the save that marks it done. The answers drivers gave are kept.

A deletion Discord refuses stops the queue; a league admin's Discard names the call's messages for
deletion by hand, in the withdrawal's line in the log channel, which also carries the check-in of
each round, read before its call came down (`checkin_record`), as a cancellation's line does.

**The steps run while attendance is off, and that is deliberate** (architecture.md, "Timed work and
restarts"): the change is the switch-off's last act, telling the league that what attendance leaves
standing is void, so none of its steps carries the attendance-on guard the take-down has for a
cancellation (`still_due`, removed here). What guards it instead is its check, which drops it where
attendance is on again or no season is live. Neither can happen in a season: attendance cannot be
switched on once the season's placements are confirmed, and the withdrawal is asked in the save
that switches it off. Pinned by `test_the_withdrawal_s_steps_run_while_attendance_is_off`.

Nothing here touches what attendance keeps: the answers recorded, the attendance sheet standing in
each division, the settings and both channels of a division.
"""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.attendance.models.switch import SWITCH_KEY
from leaguebot.attendance.services.settings.division_channels import rsvp_channel_on
from leaguebot.core.models.division import Division
from leaguebot.core.services.cancellations.cancellation_notice_service import (
    NoticeFailure,
    failure_log_lines,
)
from leaguebot.core.services.seasons.season_service import (
    division_rounds_in_order_on,
    live_season_on,
    season_divisions_on,
)
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    FollowOn,
    GuildUnavailable,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.framework.services.posting.notice_handler import send_notice
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.framework.utils.league_server import league_guild

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from leaguebot.core.services.seasons.season_service import SeasonService
    from leaguebot.framework.services.switches.module_service import ModuleService

#: The kind of the change an attendance switch-off asks for.
CHECK_IN_WITHDRAWN = "attendance.check_in.withdrawn"

PLAN_WITHDRAWAL = "plan_withdrawal"
POST_WITHDRAWAL_NOTE = "post_withdrawal_note"

#: The outcome the log line of a withdrawal wears.
WITHDRAWN = "Check-in calls withdrawn"

#: The command a withdrawal's line wears where attendance's own switch-off asked it.
SWITCH_OFF_COMMAND = "/module disable attendance"

#: The command it wears where the results switch-off asked it, the one route besides attendance's
#: own (attendance specification, head): the admin ran this, not attendance's command.
CASCADE_COMMAND = "/module disable results"

#: The command that sets a division's check-in channel, named where the note found none set.
_CHANNEL_COMMAND = "/attendance channel rsvp"


def withdrawal_note(division_name: str) -> str:
    """The check-in channel's note that the calls of *division_name* are withdrawn, word for
    word."""
    return (
        f"\U0001f4e2 **Check-in Closed: {division_name}**\n"
        "The attendance module has been switched off. The check-in calls posted here are no "
        "longer valid: there is nothing further to answer this season, and no further attendance "
        "points will be charged."
    )


def check_in_withdrawn_follow_on(command: str = CASCADE_COMMAND) -> FollowOn:
    """The follow-on an attendance switch-off asks: the withdrawal. It carries *command*, the one
    the admin ran, for the line it writes: attendance's own switch-off names its command
    (`SWITCH_OFF_COMMAND`), while the switch-off the results cascade hands back names the cascade's
    (`CASCADE_COMMAND`, the default)."""
    return FollowOn(
        CHECK_IN_WITHDRAWN,
        {"command": command},
        "Withdrawing the check-in calls after attendance was switched off",
    )


async def standing_calls_on(
    db: aiosqlite.Connection,
) -> list[tuple[Division, list[tuple[int, int]]]]:
    """Each division of the live season that has a check-in call standing, with the id and number
    of each round whose call it is, in round order, read on *db*: none where no season is live.
    The season, its divisions and their rounds come through core; attendance's own
    `rsvp_embed_messages` is then filtered by those round ids alone."""
    season = await live_season_on(db)
    if season is None:
        return []
    standing: list[tuple[Division, list[tuple[int, int]]]] = []
    for division in await season_divisions_on(db, season.id):
        rounds = await division_rounds_in_order_on(db, division.id)
        if not rounds:
            continue
        marks = ",".join("?" * len(rounds))
        cursor = await db.execute(
            "SELECT DISTINCT round_id FROM rsvp_embed_messages "  # noqa: S608
            f"WHERE division_id = ? AND round_id IN ({marks})",
            [division.id, *(each.id for each in rounds)],
        )
        called = {int(row["round_id"]) for row in await cursor.fetchall()}
        calls = [(each.id, each.round_number) for each in rounds if each.id in called]
        if calls:
            standing.append((division, calls))
    return standing


def check_in_withdrawn_change(
    *,
    seasons: "SeasonService",
    modules: "ModuleService",
    deletes: "Callable[[int, int], Awaitable[bool]]",
) -> ChangeType:
    """`attendance.check_in.withdrawn`: the bot's change that withdraws the live season's standing
    check-in calls once attendance is switched off. *seasons* and *modules* are what the take-down
    is built with (`take_down_steps`) and *deletes* what takes a call's messages down
    (`check_in_deletes`).

    **Its steps run while attendance is off** (see the module docstring): its check drops it where
    attendance is on again or no season is live. Not repeatable: a second ask before the first
    starts is dropped, the first finding every call standing then.

    The take-down's modules are imported here, not at the head of the file: attendance's switch
    and its config service import this file for the follow-on and for what stands, and those
    modules import them back.
    """
    from leaguebot.attendance.services.check_in.check_in_changes import TAKE_DOWN_CALL
    from leaguebot.attendance.services.check_in.check_in_clean_up import take_down_steps

    take_down = dataclasses.replace(
        take_down_steps(seasons=seasons, modules=modules, deletes=deletes)[TAKE_DOWN_CALL],
        still_due=None,
    )

    async def check(ctx: CheckContext) -> Verdict:
        attendance_on = await modules.is_enabled(SWITCH_KEY)
        async with get_connection(ctx.db_path) as db:
            season = await live_season_on(db)
        if attendance_on:
            return Verdict.not_due("attendance is on again")
        if season is None:
            return Verdict.not_due("no season is live")
        return Verdict.go()

    async def plan(ctx: StepContext) -> StepResult:
        planned: list[PlannedStep] = []
        divisions: list[str] = []
        async with get_connection(ctx.db_path) as db:
            season = await live_season_on(db)
            for division, calls in await standing_calls_on(db):
                divisions.append(division.name)
                planned.append(PlannedStep(POST_WITHDRAWAL_NOTE, {
                    "division_id": division.id, "division_name": division.name,
                }))
                for round_id, round_number in calls:
                    planned.append(PlannedStep(TAKE_DOWN_CALL, {
                        "division_id": division.id,
                        "division_name": division.name,
                        "season_id": season.id if season is not None else 0,
                        "round_id": round_id,
                        "round_number": round_number,
                        "call_target": "check-in call",
                    }))
        return StepResult(result={"divisions": divisions}, then=tuple(planned))

    async def post_note(ctx: StepContext) -> StepResult:
        """Tell the division's check-in channel its calls are withdrawn, silently and mentioning
        nobody. A channel never set is answered "unset"; one set and gone, or a send Discord
        refuses, stops the queue."""
        division_id = int(ctx.step_payload["division_id"])
        async with get_connection(ctx.db_path) as db:
            channel_id = await rsvp_channel_on(db, division_id)
        if not channel_id:
            return StepResult(result={"unset": True})
        guild = await league_guild(ctx.bot)
        if guild is None:
            raise GuildUnavailable("the league's server is not in the cache")
        channel = guild.get_channel(int(channel_id))
        if channel is None:
            raise StepFailedOnDiscord(f"the channel <#{channel_id}> is no longer on the server")
        try:
            await send_notice(
                channel, withdrawal_note(str(ctx.step_payload["division_name"])),
                mentions=discord.AllowedMentions.none(), silent=True,
            )
        except discord.HTTPException as exc:
            raise StepFailedOnDiscord(
                f"the message could not be posted to <#{channel_id}>: {exc}"
            ) from exc
        return StepResult(result={"sent": True})

    async def describe_plan(_ctx: StepContext) -> str:
        return "finding the check-in calls to withdraw"

    async def describe_note(ctx: StepContext) -> str:
        return (
            f"posting the note that the check-in calls of **{ctx.step_payload['division_name']}** "
            "are withdrawn"
        )

    steps = {
        TAKE_DOWN_CALL: take_down,
        PLAN_WITHDRAWAL: Step(PLAN_WITHDRAWAL, StepKind.ACT, plan, describe=describe_plan),
        POST_WITHDRAWAL_NOTE: Step(
            POST_WITHDRAWAL_NOTE, StepKind.ACT, post_note, describe=describe_note,
        ),
    }

    def outcome(_ctx: OutcomeContext) -> str:
        return ""

    def finished_lines(ctx: OutcomeContext) -> tuple[str, ...]:
        """The withdrawal's line in the log channel, under the command that asked for it: written
        only where a call stood, followed by the check-in of each round withdrawn (read before its
        call came down, and kept on the job whether it went through or was discarded), then each
        division whose note found no channel set and each call a league admin discarded, named for
        deletion by hand."""
        planned = next((view for view in ctx.steps if view.name == PLAN_WITHDRAWAL), None)
        if planned is None or not (planned.result or {}).get("divisions"):
            return ()
        records = "".join(
            str(view.result["audit"])
            for view in ctx.steps
            if view.name == TAKE_DOWN_CALL and view.result is not None and "audit" in view.result
        )
        unset = [
            NoticeFailure(
                str(view.payload.get("division_name", "")), "check-in channel",
                f"no channel is set; set one with `{_CHANNEL_COMMAND}`",
            )
            for view in ctx.steps
            if view.name == POST_WITHDRAWAL_NOTE and (view.result or {}).get("unset")
        ]
        kept = []
        for view in ctx.steps:
            if view.name == TAKE_DOWN_CALL and "discarded" in (view.result or {}):
                result = view.result or {}
                links = [str(each) for each in result.get("links", [])]
                ids = links or [str(each) for each in result.get("undeleted", [])]
                several = len(ids) > 1
                kept.append(
                    f"the check-in call of **{view.payload.get('division_name', '')}**, round "
                    f"{view.payload.get('round_number', '')}: {len(ids)} "
                    f"message{'s' if several else ''} could not be deleted, delete "
                    f"{'them' if several else 'it'} by hand "
                    f"({'' if links else 'ids '}{', '.join(ids)})"
                )
        return (
            f"{ctx.named} | {ctx.payload.get('command', SWITCH_OFF_COMMAND)} | {WITHDRAWN}"
            + records
            + failure_log_lines(unset)
            + "".join(f"\n  not done: {line}" for line in kept),
        )

    return ChangeType(
        kind=CHECK_IN_WITHDRAWN,
        opening=(PlannedStep(PLAN_WITHDRAWAL),),
        steps=steps,
        check=check,
        key=lambda _payload: CHECK_IN_WITHDRAWN,
        doing=lambda _payload: "withdrawing the standing check-in calls",
        outcome=outcome,
        finished_lines=finished_lines,
    )
