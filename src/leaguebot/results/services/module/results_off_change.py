"""Turning Results & Standings off, carried out on the change queue (#439, defect 8).

`/module disable results` used to commit the flag, erase the season over many calls to Discord and
only then close the rounds waiting on results; a stop in between stranded rounds nothing could
close, and a season that could never be completed. It is now one change, in steps the queue saves
and resumes after a stop:

1. **`switch_off`**, one save: the season's rows are erased, the flag goes down, attendance goes
   with it where the league confirmed the cascade, and the rounds waiting on results are closed.
   The ids of every message and channel to take down are read first, from the rows being erased,
   and travel in the steps that follow, since nothing could find them once the rows are gone.
   The order is today's: the results go before the rounds close, so the closing finds no results
   to mark former drivers by. It also asks, as changes of the bot's, for the hub's panel to be
   refreshed and for the season to be wound down, as changes of their own, which run after the
   take-downs and the close, in the queue's order (`hub_service.hub_refresh_change`, `season_lifecycle_service.wind_down_change`).
2. **`disarm_sweep`**, first of what follows: the standing sweep that undoes an amendment nobody
   carried through, which turning results on arms (`module_switch_settings.ARM_SWEEP`), is
   removed through `cancel_amendment_sweep`, handed in through results' wiring, as a switch-off
   undoes what the switch-on set up.
3. **`take_down`**, one for each message or channel: `results_purge_service.take_down`. **Each is
   a job like any other**, so a removal that fails stops the queue until it is cleared (decided with
   the owner, 2026-10-02, withdrawing the earlier "tried once"): the bot tries it again on the
   queue's schedule, and a league manager may Retry it. A league admin may Discard it, and the
   change's outcome then names the message with a link, for removal by hand, and does not count it
   as removed (the results specification). A failure's ``left`` is kept on the job, so a discard
   names only the messages still standing. A channel is named by its link, in the stop and, once
   discarded, in the reply and the closing line, for deletion by hand.
4. **`close`**, one save: it counts what went, forgets the banners taken down so that one left
   standing keeps its record, and writes the closing line. A message left standing is one in a
   discarded job's ``left``, or every message of an item whose job was discarded with none (the
   server out of the cache), linked from the ids the item carries.

**The outcome reads the jobs, not the closing job's result**, since that job may itself be
discarded. A discarded switch-off changed nothing, so the reply says only that. Any discard after
it also tells the league that the season can still be completed and that some of its messages may
remain (`SWITCHED_OFF_THEN_FAULTED`), whatever job was discarded.

The module is registered by the builder with the cascade it is handed: `attendance_off_on` is how
attendance switches itself off on a connection, so that this module imports none of attendance's.
It gives back, with whether attendance was on, the follow-on attendance asks of a switch-off (the
withdrawal of its standing check-in calls, #801); the cascade asks it as given, after the
switch-off, naming no kind of attendance's.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Awaitable, Callable

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    AuditRecord,
    FollowOn,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
    module_off,
)
from leaguebot.core.models.module_dependencies import taken_down_with
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.core.services.modules.hub_service import HUB_REFRESH
from leaguebot.core.services.seasons.season_lifecycle_service import (
    FROZEN_FOR_COMPLETION_REFUSAL,
    WIND_DOWN,
    modules_frozen_for_completion,
)
from leaguebot.core.services.seasons.season_service import end_rounds_awaiting_results_on
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.results.services.module.module_switch_settings import results_enabled_on
from leaguebot.results.services.module.results_purge_service import (
    CHANNEL_KINDS,
    MESSAGE_KINDS,
    erase_season_on,
    message_link,
    take_down,
)
from leaguebot.results.services.review.verdict_announcement_service import _forget_banners_on

__all__ = ["results_off_change", "ALREADY_DISABLED"]

ALREADY_DISABLED = "⚠️ Results & Standings module is already disabled."
NOTHING_CHANGED = "Nothing was changed: Results & Standings is still on."
SWITCHED_OFF_THEN_FAULTED = (
    "Results & Standings is off and every round waiting on results is closed, so the season "
    "can still be completed, but some of its results, standings and verdicts may still be "
    "posted — delete them by hand."
)
_CASCADE_REPLY = (
    "✅ Attendance module disabled with it. Its settings and its per-division check-in and "
    "attendance channels are kept."
)
#: The refusal where the dependency table would now take a module with results that the league
#: was not warned of, read again as the change starts.
CASCADE_CHANGED = (
    "⛔ The attendance module was switched on since this was asked. Nothing was changed. Run "
    "`/module disable results` again."
)

_SWITCH_OFF = "switch_off"
_DISARM_SWEEP = "disarm_sweep"
_TAKE_DOWN = "take_down"
_CLOSE = "close"


def results_off_change(
    *,
    attendance_off_on: Callable[[aiosqlite.Connection], Awaitable[tuple[bool, FollowOn | None]]],
    attendance_enabled: Callable[[], Awaitable[bool]],
    rounds_made_final: AwaitedHook,
    disarm_amendment_sweep: Callable[[], None],
    now: Callable[[], datetime],
) -> ChangeType:
    """The change that turns Results & Standings off, with attendance where the payload asks.

    *attendance_off_on* switches attendance off on the connection it is handed, committing
    nothing, and says whether attendance was on, with the follow-on to ask once the switch-off is
    saved (none where it was off already). *attendance_enabled* says whether attendance is
    on now, read the same way the cog reads it at the ask (`ModuleService.is_enabled`, by the
    key `"attendance"`, handed rather than read from attendance's own table directly, so this
    module still imports none of attendance's). *rounds_made_final* is the hook the closing of the rounds waiting on
    results calls with the rounds it made FINAL. *disarm_amendment_sweep* removes the amendment
    sweep from the scheduler (`amendment_writes.cancel_amendment_sweep`, handed the scheduler by
    results' wiring). *now* is the queue's clock, which dates the closing of the rounds (`ChangeQueue.now`). The payload is ``{"cascade_attendance": bool}``.
    """

    async def check(ctx: CheckContext) -> Verdict:
        async with get_connection(ctx.db_path) as db:
            results_on = await results_enabled_on(db)
        if not results_on:
            return Verdict.refuse(ALREADY_DISABLED)
        if await modules_frozen_for_completion(ctx.db_path):
            return Verdict.refuse(FROZEN_FOR_COMPLETION_REFUSAL)
        # Whether attendance now goes with results is decided again here as the change starts
        # (`change_id` set), not at the ask: asked while attendance is off, and run once a
        # switch-on waiting ahead of it on the lane has turned it on, the league was never warned
        # that attendance would go with results, which would otherwise leave it on with results
        # off — the state the dependency table forbids. Refuse rather than carry that out. The
        # other way round costs the league nothing (`attendance_off_on` on a module already off
        # does nothing), so it is left to run, as the switch-off's save already allows for. The
        # ask itself is left to the cog's own reading of the dependency table.
        if ctx.change_id is not None and not ctx.payload.get("cascade_attendance"):
            enabled_now = frozenset({"attendance"}) if await attendance_enabled() else frozenset()
            if "attendance" in taken_down_with("results", enabled_now):
                return Verdict.refuse(CASCADE_CHANGED)
        return Verdict.go()

    async def switch_off(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        if ctx.actor_id is None or ctx.actor_name is None:
            raise RuntimeError("turning results off is the act of a member, and none is recorded")
        erased = await erase_season_on(db)
        # An upsert, not a replacement: the row also holds the league's standings setting, which
        # is kept while results is off.
        await db.execute(
            "INSERT INTO results_module_config (id, module_enabled) VALUES (1, 0) "
            "ON CONFLICT (id) DO UPDATE SET module_enabled = 0"
        )
        cascaded = False
        attendance_follow_on: FollowOn | None = None
        if ctx.payload.get("cascade_attendance"):
            cascaded, attendance_follow_on = await attendance_off_on(db)
        closed = await end_rounds_awaiting_results_on(
            db,
            actor_id=ctx.actor_id,
            actor_name=ctx.actor_name,
            now=now(),
            rounds_made_final=rounds_made_final,
        )

        counts = {
            "rounds": erased.rounds,
            "sessions": erased.sessions,
            "standings": erased.standings,
            "messages": erased.messages,
            "verdicts": erased.verdicts,
            "submission_channels": erased.submission_channels,
            "amend_channels": erased.amend_channels,
            "rounds_closed": len(closed),
        }
        audits = [AuditRecord("MODULE_DISABLE", {"module": "results"}, {})]
        lines = [f"{ctx.named} | /module disable results | Success" + _erased_summary(counts)]
        if cascaded:
            audits.append(AuditRecord("ATTENDANCE_MODULE_CASCADE_DISABLED", {}, {}))
            lines.append(f"{ctx.named} | /module disable attendance | Success")
        if erased.rounds:
            audits.append(AuditRecord("RESULTS_SEASON_PURGED", {}, counts))

        then = [PlannedStep(_DISARM_SWEEP)]
        then += [PlannedStep(_TAKE_DOWN, {"item": item}) for item in erased.items]
        if erased.items:
            then.append(PlannedStep(_CLOSE))
        return StepResult(
            result={**counts, "cascaded": cascaded},
            audits=tuple(audits),
            lines=tuple(lines),
            then=tuple(then),
            follow_ons=(
                *((attendance_follow_on,) if attendance_follow_on is not None else ()),
                FollowOn(
                    HUB_REFRESH,
                    {"command": "`/module disable`"},
                    f"Refreshing the hub panel after {ctx.what}",
                ),
                FollowOn(WIND_DOWN, {}, f"Winding the season down after {ctx.what}"),
            ),
        )

    async def disarm_sweep(_ctx: StepContext) -> StepResult:
        disarm_amendment_sweep()
        return StepResult()

    async def describe_disarm_sweep(_ctx: StepContext) -> str:
        return "removing the amendment sweep"

    async def take_down_step(ctx: StepContext) -> StepResult:
        return StepResult(result=await take_down(
            ctx.bot, ctx.step_payload["item"], now=ctx.now,
            left=(ctx.kept or {}).get("left"),
        ))

    async def describe_switch_off(_ctx: StepContext) -> str:
        return "turning Results & Standings off"

    async def describe_take_down(ctx: StepContext) -> str:
        """The removal as a stop names it: what it removes, with the link of each message, so that
        a manager sees what to put right before pressing Retry."""
        item = ctx.step_payload["item"]
        links = ", ".join(
            message_link(item["server_id"], item["channel_id"], m) for m in item["message_ids"]
        )
        channel = f" <#{item['channel_id']}>" if item["kind"] in CHANNEL_KINDS else ""
        return f"removing the {item['label']}{channel}" + (f" ({links})" if links else "")

    async def describe_close(_ctx: StepContext) -> str:
        return "counting what was removed"

    async def close(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        tally = _tally(ctx)
        await _forget_banners_on(db, tally["banners_down"])
        lines: tuple[str, ...] = ()
        channels_left = tally["channels_left"]
        if tally["had_messages"] or channels_left:
            left = tally["left"]
            line = (
                f"{ctx.named} | /module disable results | Messages removed\n"
                f"  results and standings messages removed: {tally['messages']}\n"
                f"  verdicts removed: {tally['verdicts']}"
            )
            if left:
                line += f"\n  left standing, to delete by hand: {len(left)}\n" + "\n".join(
                    f"  {link}" for link in left
                )
            if channels_left:
                line += "\n  channels left standing, to delete by hand: " + ", ".join(channels_left)
            lines = (line,)
        return StepResult(
            result={"messages": tally["messages"], "verdicts": tally["verdicts"],
                    "left": tally["left"]},
            lines=lines,
        )

    def outcome(ctx: OutcomeContext) -> str:
        done = {view.name: view for view in ctx.steps if view.name != _TAKE_DOWN}
        counts = (done[_SWITCH_OFF].result if _SWITCH_OFF in done else None) or {}
        if "discarded" in counts:
            return NOTHING_CHANGED
        taken = _tally(ctx)
        reply = "✅ Results & Standings module disabled."
        if counts.get("cascaded"):
            reply += "\n" + _CASCADE_REPLY
        if counts.get("rounds"):
            closed = counts.get("rounds_closed", 0)
            tail = f", {closed} round(s) closed with no results." if closed else "."
            reply += (
                f"\n🗑️ This season's results are gone: {counts['sessions']} session "
                f"result(s) and {counts['standings']} standings row(s) deleted, "
                f"{taken['messages']} results and standings message(s) and "
                f"{taken['verdicts']} verdict(s) removed" + tail
                + "\nPoints configurations, division channels and the standings setting are kept."
            )
        if any((view.result or {}).get("discarded") for view in ctx.steps):
            reply += "\n⚠️ " + SWITCHED_OFF_THEN_FAULTED
        left = taken["left"]
        if left:
            reply += (
                f"\n⚠️ {_left_standing(len(left), 'message')} — delete {_them(len(left))} by "
                "hand:\n" + "\n".join(left)
            )
        channels_left = taken["channels_left"]
        if channels_left:
            reply += (
                f"\n⚠️ {_left_standing(len(channels_left), 'channel')} — delete "
                f"{_them(len(channels_left))} by hand:\n" + "\n".join(channels_left)
            )
        return reply

    return ChangeType(
        kind=module_off("results"),
        opening=(PlannedStep(_SWITCH_OFF),),
        steps={
            _SWITCH_OFF: Step(_SWITCH_OFF, StepKind.SAVE, switch_off, describe=describe_switch_off),
            _DISARM_SWEEP: Step(
                _DISARM_SWEEP, StepKind.ACT, disarm_sweep, describe=describe_disarm_sweep
            ),
            _TAKE_DOWN: Step(
                _TAKE_DOWN, StepKind.DELETE, take_down_step, describe=describe_take_down
            ),
            _CLOSE: Step(_CLOSE, StepKind.SAVE, close, describe=describe_close),
        },
        check=check,
        key=lambda payload: (
            f"{module_off('results')}|cascade={bool(payload.get('cascade_attendance'))}"
        ),
        doing=lambda _payload: "Turning Results & Standings off",
        outcome=outcome,
    )


def _erased_summary(counts: dict[str, Any]) -> str:
    """The switch-off line's detail: what was erased, and how many messages are still to remove."""
    if not counts["rounds"]:
        return ""
    return (
        f"\n  season results deleted: {counts['sessions']} session results, "
        f"{counts['standings']} standings rows\n"
        f"  rounds closed with no results: {counts['rounds_closed']}\n"
        f"  messages to remove: {counts['messages']} results and standings, "
        f"{counts['verdicts']} verdicts"
    )


def _left_standing(count: int, noun: str) -> str:
    """*count* of *noun* that could not be removed, with its proper plural."""
    return f"{count} {noun}{'' if count == 1 else 's'} could not be removed"


def _them(count: int) -> str:
    """The pronoun for what is left to delete by hand: it for one, them for several."""
    return "it" if count == 1 else "them"


def _tally(ctx: OutcomeContext) -> dict[str, Any]:
    """What the take-downs did: what was removed, what is left standing, and which banners went.

    A message is left standing where its job was discarded: those in the failure's ``left`` that
    the job kept, or, where it kept none (the server was out of the cache), every message the item
    carries. A message never counts as removed unless its job went through.
    """
    messages = verdicts = 0
    banners_down: list[int] = []
    left: list[str] = []
    channels_left: list[str] = []
    had_messages = False
    for view in ctx.steps:
        if view.name != _TAKE_DOWN:
            continue
        item = view.payload["item"]
        kind = item["kind"]
        had_messages = had_messages or kind in MESSAGE_KINDS
        result = view.result or {}
        if result.get("discarded") is not None and kind in CHANNEL_KINDS:
            channels_left.append(f"<#{item['channel_id']}>")
        elif result.get("discarded") is not None:
            ids = result.get("left")
            if ids is None:
                ids = item["message_ids"]
            left.extend(message_link(item["server_id"], item["channel_id"], m) for m in ids)
        elif result.get("removed") and not result.get("gone"):
            if kind in ("results", "standings", "classification"):
                messages += 1
            elif kind == "verdict":
                verdicts += 1
            elif kind == "banner":
                banners_down.append(int(item["anchor"]))
    return {
        "messages": messages, "verdicts": verdicts, "banners_down": banners_down,
        "left": left, "channels_left": channels_left, "had_messages": had_messages,
    }
