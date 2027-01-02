"""Weather's own switch, on and off, as two settings on the change queue.

`/module enable weather` and `/module disable weather` each ask one change built from a
`Setting` below by `setting_change` (`framework/services/queue/setting_change.py`, which holds what every
settings change does with a value already held and with a fault): `module_on("weather")` and
`module_off("weather")` (`framework/models/change.py`), so core's cog names the change without
importing weather. The switch-off's save writes only `server_configs.weather_module_enabled`,
weather's own column on core's table ([ARC-DAT-010]; `OWN_COLUMNS` in
`tools/lint/tables.py`).

**The switch-on checks the channels weather kept while it was off, before its save**
(`core/services/modules/kept_channels.py`, handed `forecast_channel.kept_channels`): a forecast
channel gone from the server is named, one another setting took meanwhile is named and cleared by
the save through `set_division_forecast_channel`, audited as the forecast channel's own change
(from the channel to none), with a line beneath the Success line for each, and one the bot cannot
use keeps weather off, refused. A check that cannot be made ends the switch-on on a fault, nothing
saved. The switch-on's save writes the flag and may clear a forecast channel in `divisions`.

**The switch-off removes the season's weather jobs after the save, not before**
[ARC-TIM-014]: the flag going down and its audit entry share one save, and only once that has run
does an `After` step call `cancel_all_weather`. Doing the jobs' removal after the flag rather than
before is safe only because the flag is read by each weather change's check, which drops the job
while it is off ([COR-MOD-021], a timed job included; pinned by
`tests/weather/test_weather_module_gate.py`,
`test_phase_runner_produces_nothing_while_weather_is_disabled` among them, and the draws, posts and
clean-up's own guards). A fault removing the jobs follows `setting_change`'s rule for a step after
the save: the switch-off stands, and the reply says the jobs could not be removed and do nothing
while the module is off.

**The switch-off's save says what becomes of the forecasts up.** Comparing, which runs inside the
same save, takes down every post of weather's once the flag is down, so the save only adds what a
league is told: where a forecast, a mystery round's notice or the notice that forecasts no longer
stand is up in a division of the live season, one note said in its forecast channel (`say`), silent
and mentioning nobody, with the deletions waiting until it is up or discarded, and one "Forecasts
withdrawn" line in the log channel [WTH-LOG-017]. A division with no channel set gets no note, and
the line names it with the command that sets one. A round's note alone up brings neither. The reply
gains its line saying the forecasts will be replaced only where something is up.

**Each switch asks the hub's panel to be refreshed, once, only where it changed something**: a
further `After` step, `hub_service.hub_refresh_after`, that does no work of its own and only asks
for the refresh as its follow-on. The panel offers what a module offers while it is on, so the
switch asks for that itself rather than the command doing it after every press, refused or not.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from leaguebot.weather.models.switch import SWITCH_KEY
from leaguebot.core.models.queues import division_queue
from leaguebot.framework.models.change import (
    AuditRecord,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
    module_off,
    module_on,
)
from leaguebot.framework.services.queue.change_types import CheckContext, Step, StepContext
from leaguebot.weather.stores import weather_settings_store
from leaguebot.weather.services.forecast_leads import WEATHER_JOB_KINDS
from leaguebot.weather.services.forecast_channel import forecast_channels_on
from leaguebot.weather.services.forecast_post import FORECAST_POST
from leaguebot.weather.services.mystery_notice_post import MYSTERY_NOTICE_POST
from leaguebot.weather.services.weather_rounds import FORECAST_CHANNEL
from leaguebot.weather.services.withdrawn_notice_post import WITHDRAWN_NOTICE_POST
from leaguebot.core.services.cancellations.cancellation_notice_service import (
    NoticeFailure,
    failure_log_lines,
)
from leaguebot.framework.services.posting.comparer import stands
from leaguebot.framework.services.posting.poster import issued
from leaguebot.framework.services.posting.say import say
from leaguebot.core.services.modules.hub_service import REFRESH_HUB, hub_refresh_after
from leaguebot.core.services.seasons.season_lifecycle_service import (
    FROZEN_FOR_COMPLETION_REFUSAL,
    PLACEMENTS_CONFIRMED_REFUSAL,
    modules_frozen_for_completion,
)
from leaguebot.core.services.seasons.season_service import live_season_on, season_divisions_on
from leaguebot.framework.services.queue.setting_change import After, Saved, Setting
from leaguebot.core.services.modules.kept_channels import (
    division_of,
    found_in,
    kept_channels_check,
    named_reply,
)
from leaguebot.weather.services.forecast_channel import (
    kept_channels,
    set_division_forecast_channel,
)

if TYPE_CHECKING:
    import aiosqlite

    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.core.services.rounds.round_jobs import RoundJobs
    from leaguebot.core.services.seasons.season_service import SeasonService
    from leaguebot.framework.utils.hooks import AwaitedHook
    from leaguebot.image.services.render.image_drawing import ImageDrawing

#: The name of the step, after the switch-off's save, that removes the season's weather jobs.
REMOVE_JOBS = "remove_jobs"

#: The line the switch-off's reply gains where a forecast stands.
_FORECASTS_REPLACED = (
    "The forecasts still posted will be replaced by a note that they are no longer valid."
)

_ENABLE_COMMAND = "/module enable weather"
_DISABLE_COMMAND = "/module disable weather"

#: The outcome the log line of a switch-off that withdraws forecasts wears.
_WITHDRAWN = "Forecasts withdrawn"

_JOBS_NOT_REMOVED = (
    "⚠️ The module is off, but its scheduled jobs could not be removed; they do nothing while "
    "the module is off."
)


def withdrawal_note(division_name: str) -> str:
    """The forecast channel's note that the forecasts of *division_name* are withdrawn, word for
    word."""
    return (
        f"\U0001f4e2 **Weather Forecasts Withdrawn: {division_name}**\n"
        "The weather module has been switched off. The forecasts posted here are no longer "
        "valid, and no further forecasts will be posted this season."
    )


async def _say_withdrawn_on(db: "aiosqlite.Connection") -> tuple[bool, tuple[str, ...]]:
    """Say, on the switch-off's save, the note of each division of the live season that has a
    forecast or notice up. Gives whether anything is up, and the line the log channel gets for it,
    naming each division that has no channel set."""
    season = await live_season_on(db)
    if season is None:
        return False, ()
    up: set[str] = set()
    for kind in (FORECAST_POST, MYSTERY_NOTICE_POST, WITHDRAWN_NOTICE_POST):
        for records in (await issued(db, kind)).values():
            up.update(record.queue for record in records if stands(record))
    divisions = [
        division for division in await season_divisions_on(db, season.id)
        if division_queue(division.id) in up
    ]
    if not divisions:
        return False, ()
    channels = await forecast_channels_on(db, [division.id for division in divisions])
    unset: list[NoticeFailure] = []
    for division in divisions:
        if not channels.get(division.id):
            unset.append(NoticeFailure(
                division.name, "forecast channel",
                f"no channel is set; set one with `{FORECAST_CHANNEL.command}`"))
            continue
        await say(
            db, channel=FORECAST_CHANNEL, queue=division_queue(division.id),
            words=withdrawal_note(division.name),
            called=f"the note that the forecasts of **{division.name}** are withdrawn",
            read_first=True,
        )
    return True, (_WITHDRAWN + failure_log_lines(unset),)


def _still_off(_payload: dict[str, Any]) -> str:
    return "The module is still off. Run `/module enable weather` again once the fault is cleared."


def module_on_weather(
    *,
    modules: "ModuleService",
    seasons: "SeasonService",
    channel_uses_read: "AwaitedHook",
    drawing: "ImageDrawing",
) -> Setting:
    """`module.on:weather`: check the forecast channels weather kept, then raise the flag in one
    save, with its audit entry and, for each channel another setting took, the clear's.

    *channel_uses_read* is core's hook, which the check asks who holds a kept channel through, and
    *drawing* the image module's, which says whether a forecast picture could attach a file.

    **The check reads the season's stage again as the change starts,** not only at the ask
    (`module_cog.py`'s stage refusal): asked while no season's placements are confirmed, and run
    once an approval waiting ahead of it on the lane has confirmed them, the save still finds
    them confirmed and refuses, in the words the ask already gives, rather than switching
    weather on mid-season.
    """

    async def check(_ctx: CheckContext) -> Verdict:
        if await modules.is_enabled(SWITCH_KEY):
            return Verdict.refuse("⚠️ Weather module is already enabled.")
        if await seasons.get_confirmed_season() is not None:
            return Verdict.refuse(PLACEMENTS_CONFIRMED_REFUSAL)
        return Verdict.go()

    async def save(db: "aiosqlite.Connection", payload: dict[str, Any]) -> Saved:
        named, taken, details = found_in(payload)
        await weather_settings_store.set_module_enabled(db, True)
        audits = [
            AuditRecord(change_type="MODULE_ENABLE", old_value={}, new_value={"module": "weather"})
        ]
        for each in taken:
            old_id = await set_division_forecast_channel(db, division_of(each), None)
            if old_id is not None:
                audits.append(
                    AuditRecord(
                        "DIVISION_CHANNEL_SET",
                        {"channel_type": "weather", "channel_id": old_id},
                        {"channel_type": "weather", "channel_id": None},
                        division_of(each),
                    )
                )
        return Saved(
            changed=True,
            audits=tuple(audits),
            details=tuple(details),
            result={"named": named},
            then=(PlannedStep(REFRESH_HUB),),
        )

    def reply(_payload: dict[str, Any], results: Mapping[str, dict[str, Any]]) -> str:
        return named_reply("✅ Weather module enabled.", results["save"]["named"])

    return Setting(
        kind=module_on("weather"),
        command=lambda _payload: _ENABLE_COMMAND,
        doing=lambda _payload: "Turning the weather module on",
        check=check,
        save=save,
        reply=reply,
        writes=("server_configs", "divisions"),
        not_saved=_still_off,
        before=(
            kept_channels_check(
                lambda: kept_channels(drawing), command=_ENABLE_COMMAND,
                channel_uses_read=channel_uses_read,
            ),
        ),
        after={REFRESH_HUB: hub_refresh_after(_ENABLE_COMMAND)},
    )


async def cancel_all_weather(round_jobs: "RoundJobs") -> None:
    """Cancel the weather module's jobs for every round in an active or set-up season.

    Only the four jobs of `WEATHER_JOB_KINDS` are taken, by asking core's round jobs to cancel
    those kinds of the live season's rounds (`RoundJobs.cancel_live_rounds`): weather holds no SQL
    on core's tables. The other five a round carries belong to modules that are still switched
    on and must survive:

    * ``results`` is not only the results module's. The round's start (``results.submission.open``)
      is the round's one clock-driven status transition, and it runs for every round whatever the
      modules: with results off it simply closes the round as FINAL. Cancelled, the round never
      leaves NOT_RUN, its division never finishes and its season can never be completed.
    * ``rsvp_notice``, ``rsvp_last_notice``, ``rsvp_deadline`` and ``rsvp_cleanup`` are
      attendance's, and nothing short of the confirmation of placements recreates them, which
      cannot be run again on an active season, so cancelling them loses the season's check-ins for
      good.

    Do not widen this to a whole-round cancel: switching weather off would then silently stop
    results collection and check-ins for the rest of the season while reporting that only weather
    jobs had been cancelled. Leaving the ``results`` job in place is deliberate: removing it would
    destroy the round-arrival transition of a league whose results module is on, which is the
    defect above by another route.

    The switch-off is the caller: the ``REMOVE_JOBS`` ``After`` step of `module_off_weather`, run
    once the flag's save has gone through. It raises where the league database or the job store
    cannot be read, before it removes anything.
    """
    await round_jobs.cancel_live_rounds(only=WEATHER_JOB_KINDS)


def _remove_jobs(round_jobs: "RoundJobs") -> After:
    """The step that removes the season's weather jobs once the flag is down.

    It may fail without holding up the queue: the switch-off stays saved, and the reply says the
    jobs could not be removed and do nothing while the module is off.
    """

    async def run(_ctx: StepContext) -> StepResult:
        await cancel_all_weather(round_jobs)
        return StepResult()

    def fault_reply(_payload: dict[str, Any], reply: str) -> str:
        # The base reply claims every job was cancelled; a fault here means it was not, so that
        # claim is dropped rather than left standing beside the warning.
        disabled = reply.split(".", 1)[0] + "."
        later = reply.split("\n", 1)[1:]
        return "\n".join([disabled, _JOBS_NOT_REMOVED, *later])

    return After(step=Step(REMOVE_JOBS, StepKind.ACT, run), fault_reply=fault_reply)


def module_off_weather(*, modules: "ModuleService", round_jobs: "RoundJobs") -> Setting:
    """`module.off:weather`: lower the flag, write its audit entry and say what becomes of the
    forecasts up in one save, then remove the season's weather jobs in a step of its own.

    **The check reads Pending completion again as the change starts,** as `results_off_change`'s
    already does: asked before the season reaches it, and run once a change waiting ahead of it
    on the lane has finished the last division, the save still finds the season Pending
    completion and refuses, rather than switching weather off in it.
    """

    async def check(ctx: CheckContext) -> Verdict:
        if not await modules.is_enabled(SWITCH_KEY):
            return Verdict.refuse("⚠️ Weather module is already disabled.")
        if await modules_frozen_for_completion(ctx.db_path):
            return Verdict.refuse(FROZEN_FOR_COMPLETION_REFUSAL)
        return Verdict.go()

    async def save(db: "aiosqlite.Connection", _payload: dict[str, Any]) -> Saved:
        await weather_settings_store.set_module_enabled(db, False)
        standing, also = await _say_withdrawn_on(db)
        return Saved(
            changed=True,
            also=also,
            result={"standing": standing},
            audits=(
                AuditRecord(
                    change_type="MODULE_DISABLE", old_value={"module": "weather"}, new_value={}
                ),
            ),
            then=(PlannedStep(REMOVE_JOBS), PlannedStep(REFRESH_HUB)),
        )

    def reply(_payload: dict[str, Any], results: Mapping[str, dict[str, Any]]) -> str:
        said = "✅ Weather module disabled. All scheduled weather jobs have been cancelled."
        return f"{said}\n{_FORECASTS_REPLACED}" if results["save"]["standing"] else said

    return Setting(
        kind=module_off("weather"),
        command=lambda _payload: _DISABLE_COMMAND,
        doing=lambda _payload: "Turning the weather module off",
        check=check,
        save=save,
        reply=reply,
        writes=("server_configs",),
        after={
            REMOVE_JOBS: _remove_jobs(round_jobs),
            REFRESH_HUB: hub_refresh_after(_DISABLE_COMMAND),
        },
    )


__all__ = ["REMOVE_JOBS", "module_off_weather", "module_on_weather", "withdrawal_note"]
