"""The pictures already standing, drawn again when what they draw a date or a time in changes (#829).

A picture draws its dates and times in the zone and the formats the image module holds, so a change
of the time zone, the clock format or the date format, and a switch of the calendar picture output,
leave every picture already posted in the old style until something posts it again. The image
module posts nothing and reaches no module (`docs/design/architecture.md`, "How modules and core fit
together"), so **it asks core's hook `picture_dates_restyled`** and core's parts and each module's
answer with the jobs that redraw what they own (`calendar_restyled` is core's: the calendars of the
divisions still racing).

**The redraw is a change of its own, asked after the setting is saved** (`redraw_after`), not a step
of the setting: a setting never holds up the queue, and a calendar the server refuses must stop the
league's lane for a Retry or a Discard as every calendar post does (Constitution XIV.8). The setting
saves and replies as it always has, the reply saying the pictures are being posted again, and the
change this module defines (`dated_pictures_change`) carries the jobs, on the league's lane, as the
bot's. **A fault in finding the jobs leaves the setting saved:** the step ends the setting's part,
the reply says the pictures were not posted again and what puts it right, and no change is asked.

**Repeatable, never turned away as a repeat:** each ask carries the jobs found as it was made, so
two restyles in a row post twice, the second reading what the first left.

**A job discarded leaves the old picture standing, and the log says so**, naming the division and
the command that posts it again (`finished_lines`): nothing else would tell the league its calendar
is still in the old style.
"""
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping
from typing import TYPE_CHECKING, Any

from leaguebot.core.services.rounds.calendar_post_service import POST_CALENDAR, calendar_steps
from leaguebot.framework.models.change import (
    FollowOn,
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
from leaguebot.framework.services.queue.setting_change import After

if TYPE_CHECKING:
    from leaguebot.core.services.modules.image_drawing import ImageDrawing
    from leaguebot.core.services.seasons.season_service import SeasonService
    from leaguebot.framework.utils.hooks import AwaitedHook, Hook

#: The kind of the change that posts the standing pictures again, asked as the bot's.
PICTURE_DATES_RESTYLED = "core.pictures.dates_restyled"

#: The causes the hook is called with: the time zone or a format changed, or the calendar output
#: was switched on or off.
RESTYLED = "restyled"
CALENDAR_SWITCHED = "calendar_switched"

#: The name of the setting's step that finds the jobs and asks the change.
PLAN_REDRAWS = "plan_redraws"

#: What a setting's reply adds, beneath its own words, where pictures are being posted again.
POSTED_AGAIN = "The calendars already up are being posted again."
#: What it adds where the jobs could not be found: the setting stands, and the sync posts them.
NOT_POSTED_AGAIN = (
    "⚠️ The setting is saved, but the calendars already up were not posted again: run "
    "`/division calendar-sync` for each division still racing."
)

#: What the change is called in the log and in the lines that say it stopped the queue.
_WHAT = "Posting the standing calendars again"


def redraw_after(
    picture_dates_restyled: "AwaitedHook",
    cause: str,
    *,
    applies: Callable[[StepContext], Awaitable[bool]] | None = None,
) -> After:
    """The `After` step of a setting that restyles the pictures: it asks *picture_dates_restyled*
    for the jobs that post the pictures standing again, for *cause*, and asks the change that
    carries them as a follow-on, where there are any. Where *applies* is given and answers no,
    the step does nothing (a switch of an output that is not the calendar's).

    Its result says whether pictures are being posted again (`posting`), for the setting's reply to
    read through `redrawing`. A fault in the hook ends the step and leaves the setting saved, the
    reply saying what was not done."""

    async def run(ctx: StepContext) -> StepResult:
        if applies is not None and not await applies(ctx):
            return StepResult(result={"posting": False})
        planned = [
            job
            for jobs in await picture_dates_restyled.call(ctx.db_path, cause)
            for job in jobs
        ]
        if not planned:
            return StepResult(result={"posting": False})
        asked = {"steps": [{"name": job.name, "payload": job.payload} for job in planned]}
        return StepResult(
            result={"posting": True},
            follow_ons=(FollowOn(PICTURE_DATES_RESTYLED, asked, _WHAT),),
        )

    def fault_reply(_payload: dict[str, Any], reply: str) -> str:
        return f"{reply}\n{NOT_POSTED_AGAIN}"

    return After(step=Step(PLAN_REDRAWS, StepKind.ACT, run), fault_reply=fault_reply)


def redrawing(results: Mapping[str, dict[str, Any]]) -> str | None:
    """The line a setting's reply adds where *results* show pictures are being posted again, or
    None where none are (the step planned nothing, or never ran)."""
    return POSTED_AGAIN if results.get(PLAN_REDRAWS, {}).get("posting") else None


def dated_pictures_change(
    seasons: "SeasonService", drawing: "ImageDrawing", picture_dates_restyled_steps: "Hook"
) -> ChangeType:
    """The bot's change that posts the standing pictures again: the jobs it is asked with, in the
    order they were found, on the league's lane.

    The calendars' job is `calendar_steps`' own, handed *seasons* and *drawing*; every other
    part's job is defined by the part and gathered from *picture_dates_restyled_steps* as the
    change type is built. A job discarded by a league admin is named in the log.
    """

    async def check(_ctx: CheckContext) -> Verdict:
        return Verdict.go()

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        return tuple(
            PlannedStep(str(each["name"]), dict(each["payload"])) for each in payload["steps"]
        )

    def finished_lines(ctx: OutcomeContext) -> tuple[str, ...]:
        return tuple(
            f"{ctx.named} | {_WHAT} | Not posted\n"
            f"  division: {view.payload['division_name']}\n"
            f"  a league admin discarded it, so the old calendar still stands; "
            f"run `/division calendar-sync` to post it again"
            for view in ctx.steps
            if view.name == POST_CALENDAR and "discarded" in (view.result or {})
        )

    steps: dict[str, Step] = {
        **calendar_steps(seasons, drawing),
        **{
            name: step
            for defined in picture_dates_restyled_steps.call()
            for name, step in defined.items()
        },
    }
    return ChangeType(
        kind=PICTURE_DATES_RESTYLED,
        opening=(),
        plan=plan,
        steps=steps,
        check=check,
        key=lambda payload: f"{PICTURE_DATES_RESTYLED}|{json.dumps(payload, sort_keys=True)}",
        doing=lambda _payload: _WHAT,
        outcome=lambda _ctx: "",
        repeatable=True,
        finished_lines=finished_lines,
    )


__all__ = [
    "CALENDAR_SWITCHED", "NOT_POSTED_AGAIN", "PICTURE_DATES_RESTYLED", "PLAN_REDRAWS",
    "POSTED_AGAIN", "RESTYLED", "dated_pictures_change", "redraw_after", "redrawing",
]
