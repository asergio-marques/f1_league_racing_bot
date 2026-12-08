"""Weather's own switch, on and off, as two settings on the change queue.

`/module enable weather` and `/module disable weather` each ask one change built from a
`Setting` below by `setting_change` (`framework/services/queue/setting_change.py`, which holds what every
settings change does with a value already held and with a fault): `module_on("weather")` and
`module_off("weather")` (`framework/models/change.py`), so core's cog names the change without
importing weather. The switch-off's save writes only `server_configs.weather_module_enabled`,
weather's own column on core's table (architecture.md, "The database"; `OWN_COLUMNS` in
`tests/repository/test_architecture_rules.py`).

**The switch-on checks the channels weather kept while it was off, before its save**
(`core/services/modules/kept_channels.py`, handed `forecast_channel.kept_channels`): a forecast
channel gone from the server is named, one another setting took meanwhile is named and cleared by
the save through `set_division_forecast_channel`, audited as the forecast channel's own change
(from the channel to none), with a line beneath the Success line for each, and one the bot cannot
use keeps weather off, refused. A check that cannot be made ends the switch-on on a fault, nothing
saved. The switch-on's save writes the flag and may clear a forecast channel in `divisions`.

**The switch-off removes the season's weather jobs after the save, not before**
(`docs/design/architecture.md`, "How modules and core fit together"): the flag going down and its
audit entry share one save, and only once that has run does an `After` step call
`cancel_all_weather`. Doing the jobs' removal after the flag rather than before is
safe only because the flag is read by each weather change's check, which drops the job while it
is off (core specification, "A disabled module shall produce nothing … a scheduled job"; pinned by
`tests/weather/test_weather_module_gate.py`,
`test_phase_runner_produces_nothing_while_weather_is_disabled` among them, and the draws, posts and
clean-up's own guards). A fault removing the jobs follows `setting_change`'s rule for a step after
the save: the switch-off stands, and the reply says the jobs could not be removed and do nothing
while the module is off.

**The switch-off asks the withdrawal of the standing forecasts after the jobs are removed**: a
further `After` step, `WITHDRAW_FORECASTS`, that does no work of its own and only asks
`forecasts_withdrawn.FORECASTS_WITHDRAWN` as its follow-on. It is a change of its own, not a step of
this setting, because a setting's steps never hold up the queue and a deletion Discord refuses must
(`forecasts_withdrawn` holds why its steps run with weather off). The save reads whether any
forecast of the live season stands, through that module's `standing_forecasts_on`, and only then
does the reply gain its line saying they will be replaced.

**Each switch asks the hub's panel to be refreshed, once, only where it changed something**: a
further `After` step, `hub_service.hub_refresh_after`, that does no work of its own and only asks
for the refresh as its follow-on. The panel offers what a module offers while it is on, so the
switch asks for that itself rather than the command doing it after every press, refused or not.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from leaguebot.weather.models.switch import SWITCH_KEY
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
from leaguebot.weather.services.forecast_leads import WEATHER_JOB_KINDS
from leaguebot.weather.services.forecasts_withdrawn import (
    forecasts_withdrawn_follow_on,
    standing_forecasts_on,
)
from leaguebot.core.services.modules.hub_service import REFRESH_HUB, hub_refresh_after
from leaguebot.core.services.seasons.season_lifecycle_service import (
    FROZEN_FOR_COMPLETION_REFUSAL,
    PLACEMENTS_CONFIRMED_REFUSAL,
    modules_frozen_for_completion,
)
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

#: The name of the step, after the switch-off's save, that asks the withdrawal of the standing
#: forecasts.
WITHDRAW_FORECASTS = "withdraw_forecasts"

#: The line the switch-off's reply gains where a forecast stands.
_FORECASTS_REPLACED = (
    "The forecasts still posted will be replaced by a note that they are no longer valid."
)

_ENABLE_COMMAND = "/module enable weather"
_DISABLE_COMMAND = "/module disable weather"

_JOBS_NOT_REMOVED = (
    "⚠️ The module is off, but its scheduled jobs could not be removed; they do nothing while "
    "the module is off."
)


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
        await db.execute("UPDATE server_configs SET weather_module_enabled = 1")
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


def _withdraw_forecasts() -> After:
    """The step that asks the withdrawal of the standing forecasts once the flag is down.

    It does no work of its own and only asks `FORECASTS_WITHDRAWN` as its follow-on, as the hub's
    refresh does, so that the withdrawal is a change of its own: a deletion Discord refuses stops
    the queue there, which a setting's own steps never do. This step cannot fail, so its
    *fault_reply* is never read.
    """

    async def run(ctx: StepContext) -> StepResult:
        return StepResult(follow_ons=(forecasts_withdrawn_follow_on(_DISABLE_COMMAND, ctx.what),))

    def fault_reply(_payload: dict[str, Any], reply: str) -> str:
        return reply

    return After(step=Step(WITHDRAW_FORECASTS, StepKind.ACT, run), fault_reply=fault_reply)


def module_off_weather(*, modules: "ModuleService", round_jobs: "RoundJobs") -> Setting:
    """`module.off:weather`: lower the flag and write its audit entry in one save, then remove
    the season's weather jobs in a step of its own.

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
        await db.execute("UPDATE server_configs SET weather_module_enabled = 0")
        standing = bool(await standing_forecasts_on(db))
        return Saved(
            changed=True,
            result={"standing": standing},
            audits=(
                AuditRecord(
                    change_type="MODULE_DISABLE", old_value={"module": "weather"}, new_value={}
                ),
            ),
            then=(PlannedStep(REMOVE_JOBS), PlannedStep(WITHDRAW_FORECASTS), PlannedStep(REFRESH_HUB)),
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
            WITHDRAW_FORECASTS: _withdraw_forecasts(),
            REFRESH_HUB: hub_refresh_after(_DISABLE_COMMAND),
        },
    )


__all__ = ["REMOVE_JOBS", "WITHDRAW_FORECASTS", "module_off_weather", "module_on_weather"]
