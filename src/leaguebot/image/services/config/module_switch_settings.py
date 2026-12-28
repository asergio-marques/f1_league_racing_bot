"""Images' own switch, on and off, as two settings on the change queue.

`/module enable images` and `/module disable images` each ask one change built from a
`Setting` below by `setting_change` (`framework/services/queue/setting_change.py`, which holds what every
settings change does with a value already held and with a fault): `module_on("images")` and
`module_off("images")` (`framework/models/change.py`), so core's cog names the change without
importing image. The switch is a change of the module's own [ARC-MOD-022]: weather's switch
(`weather/services/module_switch_settings.py`) is the model.

**The switch-on judges the channels the outputs already on post to, before its save**
(`picture_channels_check`, a step in `Setting.before`): the configuration is kept while the module
is off, an output left on in it is a picture the moment the module is on, and its channels are
judged then as a picture (`core/services/modules/picture_channels.py` says how). One lacking a
permission its use needs, or gone, leaves the module off with each named and the outputs that post
there. An output left as text has no channel judged, nor have the channels of a module that is off,
of a cancelled division or of a finished season; where the bot cannot tell, nothing changes and
the reply says to run it again.

**The switch-on is one save.** The configuration row and every aspect toggle are created where
missing (`create_defaults_on`, `INSERT OR IGNORE`s run on the save's own connection and left
uncommitted so the module stays off until everything below has been written too); the flag is raised and the audit
entry written, so a fault anywhere in the save leaves none of it: no
configuration, no flag, no audit row — never the module on with nothing configured, and never a
part-made configuration a later enable would build on. The module enables even without the host's
rasteriser [IMG-MOD-038], so the reply adds the notice where one is missing, read here rather
than at the check: refusing would leave a league unable to finish setting the module up while
waiting for Inkscape to be installed, which is exactly the case the notice exists to help with.

**The reply tells the first switch-on from a later one:** the save records whether any output row
(`image_aspect_toggles`) existed before `create_defaults_on`, the only code that creates those rows.
It does not read the configuration row, which can come first: a save of the nationality switch
creates it (`image_config_store.create_config`) while the module has never been on. The first switch-on says
every aspect starts off, which holds only then; a later one says the configuration is kept as
left, since an aspect left on is still on and still posts.

**The switch-off is one save: the flag and the audit entry.** It deletes nothing and resets no
toggle, as [COR-MOD-012] asks of every module: a disabled module keeps its configuration
[IMG-MOD-041]. No image config value names a Discord channel, role or message, so nothing the module
keeps is checked against the server; the channels its outputs post to are core's and other
modules', judged by the switch-on as above. The daily portrait job that `pfp_daily` arms is
removed in a step after that save, which may fail without holding up the queue, and the job reads
the module's switch as it fires, so one left armed does nothing.

**The switch-on arms it again.** Where the kept configuration has portraits on with daily updates
set, a step after the save arms the daily job at the stored time and carries the success line,
so a job that cannot be armed leaves the module on, tells the league when it will be scheduled
and records a failure and no success, as the portrait toggles do.

**Each switch asks the hub's panel to be refreshed, once, as an `After` step**
(`hub_service.hub_refresh_after`), rather than the command doing it after every press.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from leaguebot.image.models.switch import SWITCH_KEY
from leaguebot.framework.models.change import AuditRecord, PlannedStep, Verdict, module_off, module_on
from leaguebot.framework.services.queue.change_types import CheckContext
from leaguebot.core.services.modules.hub_service import REFRESH_HUB, hub_refresh_after
from leaguebot.core.services.modules.picture_channels import (
    PictureChannel,
    fault_line,
    picture_channels_check,
)
from leaguebot.core.services.seasons.approval_checks import Presence
from leaguebot.core.services.seasons.season_lifecycle_service import (
    FROZEN_FOR_COMPLETION_REFUSAL,
    PLACEMENTS_CONFIRMED_REFUSAL,
    modules_frozen_for_completion,
)
from leaguebot.framework.services.queue.setting_change import Saved, Setting
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.image.models.image_constants import ASPECT_LABELS, ASPECTS
from leaguebot.image.services.config.image_config_service import (
    create_defaults_on,
    enabled_aspects_on,
    read_config_on,
)
from leaguebot.image.stores import image_config_store
from leaguebot.image.services.config.image_settings import (
    ARM_DAILY,
    DAILY_JOB_NOT_REMOVED_MODULE_OFF,
    DISARM_DAILY,
    arm_daily,
    disarm_daily,
)

if TYPE_CHECKING:
    import aiosqlite

    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.framework.services.jobs.scheduler import SchedulerService
    from leaguebot.core.services.seasons.season_service import SeasonService

_ENABLE_COMMAND = "/module enable images"
_DISABLE_COMMAND = "/module disable images"


async def images_enabled_on(db: "aiosqlite.Connection") -> bool:
    """Whether the image module is on, read on *db*: the module's switch reader, signed up with
    `ModuleService` by the builder, where the module's own work asks it. A league that has never
    switched it on has no row, and reads as off."""
    row = await (await db.execute("SELECT module_enabled FROM image_config")).fetchone()
    return row is not None and bool(row["module_enabled"])


_ENABLED = "✅ Image module enabled. All output aspects start disabled — use `/images config toggle`."
_ENABLED_AGAIN = (
    "✅ Image module enabled. Your configuration is kept as it stood, each output aspect on or off "
    "as you left it — `/images config view` shows which are on."
)


def _still_off(_payload: dict[str, Any]) -> str:
    return "The module is still off. Run `/module enable images` again once the fault is cleared."


#: The order a refusal names the outputs in: core's two first, as core's answer lays them, then the
#: rest as the module reports them.
_NAMED_ORDER = ("lineup", "calendar", *(each for each in ASPECTS if each not in ("lineup", "calendar")))


def _enable_refusal(
    collected: list[tuple[PictureChannel, Presence]], _payload: dict[str, Any]
) -> dict[str, str]:
    """The reply and the reason of the switch-on refused because a channel an output already on
    posts to cannot take a picture: one bullet to a channel, naming every output that posts there
    (a command channel failing for the lineup and the calendar is one bullet naming both)."""
    bullets = [
        "**" + ", ".join(
            ASPECT_LABELS[each] for each in sorted(channel.aspects, key=_NAMED_ORDER.index)
        ) + f"** — {fault_line(channel, presence)}"
        for channel, presence in collected
    ]
    reply = (
        "⛔ The image module is still off: outputs switched on post to channels that cannot take "
        "them:\n"
        + "".join(f"- {bullet}\n" for bullet in bullets)
        + "Give the bot those permissions, set those channels again, or switch those outputs back "
        f"to text with `/images config toggle`, then run `{_ENABLE_COMMAND}` again."
    )
    return {
        "reply": reply,
        "reason": "outputs switched on post to channels that cannot take them: " + "; ".join(bullets),
    }


def module_on_images(
    *,
    modules: "ModuleService",
    seasons: "SeasonService",
    scheduler: "SchedulerService",
    picture_channels_read: AwaitedHook,
) -> Setting:
    """`module.on:images`: the configuration created where missing, the flag and the audit, in
    one save, and the daily portrait job armed after it where the configuration asks for one.

    **The check reads the season's stage again as the change starts,** not only at the ask
    (`module_cog.py`'s stage refusal): asked while no season's placements are confirmed, and run
    once an approval waiting ahead of it on the lane has confirmed them, the save still finds
    them confirmed and refuses, in the words the ask already gives, rather than switching
    images on mid-season.
    """

    async def check(_ctx: CheckContext) -> Verdict:
        if await modules.is_enabled(SWITCH_KEY):
            return Verdict.refuse("⚠️ Image module is already enabled.")
        if await seasons.get_confirmed_season() is not None:
            return Verdict.refuse(PLACEMENTS_CONFIRMED_REFUSAL)
        return Verdict.go()

    async def save(db: "aiosqlite.Connection", _payload: dict[str, Any]) -> Saved:
        # The output rows are made by this switch-on alone: the config row can predate it, made
        # by a save of the nationality switch while the module was off.
        had_config = await (
            await db.execute("SELECT 1 FROM image_aspect_toggles LIMIT 1")
        ).fetchone() is not None
        await create_defaults_on(db)
        await image_config_store.set_module_enabled(db, True)
        kept = await read_config_on(db)
        daily = kept is not None and kept.use_pfp and kept.pfp_daily
        return Saved(
            changed=True,
            audits=(
                AuditRecord(change_type="IMAGE_MODULE_ENABLED", old_value={}, new_value={}),
            ),
            result={
                "had_config": had_config,
                **({"daily_time": kept.pfp_daily_time} if kept is not None and daily else {}),
            },
            then=(PlannedStep(ARM_DAILY),) * daily + (PlannedStep(REFRESH_HUB),),
        )

    def reply(_payload: dict[str, Any], results: Mapping[str, dict[str, Any]]) -> str:
        from leaguebot.image.services.render.image_render_service import (
            converter_absent_message,
            converter_available,
        )

        enabled = _ENABLED_AGAIN if results["save"]["had_config"] else _ENABLED
        if converter_available(use_cache=False):
            return enabled
        return f"{enabled}\n\n{converter_absent_message()}"

    return Setting(
        kind=module_on("images"),
        command=lambda _payload: _ENABLE_COMMAND,
        doing=lambda _payload: "Turning the image module on",
        check=check,
        save=save,
        reply=reply,
        writes=("image_config", "image_aspect_toggles"),
        not_saved=_still_off,
        before=(
            picture_channels_check(
                lambda db, _payload: enabled_aspects_on(db),
                picture_channels_read=picture_channels_read,
                refusal=_enable_refusal,
            ),
        ),
        after={
            ARM_DAILY: arm_daily(scheduler, lambda _payload: _ENABLE_COMMAND),
            REFRESH_HUB: hub_refresh_after(_ENABLE_COMMAND),
        },
    )


def module_off_images(*, modules: "ModuleService", scheduler: "SchedulerService") -> Setting:
    """`module.off:images`: the flag lowered and the audit entry written, in one save, and the
    daily portrait job removed after it where the configuration has one. Nothing is deleted
    ([COR-MOD-012]: a disabled module keeps its configuration).

    **The check reads Pending completion again as the change starts,** as `results_off_change`'s
    already does: asked before the season reaches it, and run once a change waiting ahead of it
    on the lane has finished the last division, the save still finds the season Pending
    completion and refuses, rather than switching images off in it.
    """

    async def check(ctx: CheckContext) -> Verdict:
        if not await modules.is_enabled(SWITCH_KEY):
            return Verdict.refuse("⚠️ Image module is already disabled.")
        if await modules_frozen_for_completion(ctx.db_path):
            return Verdict.refuse(FROZEN_FOR_COMPLETION_REFUSAL)
        return Verdict.go()

    async def save(db: "aiosqlite.Connection", _payload: dict[str, Any]) -> Saved:
        await image_config_store.set_module_enabled(db, False)
        kept = await read_config_on(db)
        daily = kept is not None and kept.use_pfp and kept.pfp_daily
        return Saved(
            changed=True,
            audits=(
                AuditRecord(change_type="IMAGE_MODULE_DISABLED", old_value={}, new_value={}),
            ),
            then=(PlannedStep(DISARM_DAILY),) * daily + (PlannedStep(REFRESH_HUB),),
        )

    def reply(_payload: dict[str, Any], _results: Mapping[str, dict[str, Any]]) -> str:
        return (
            "✅ Image module disabled. Every aspect reverts to text output.\n"
            "Your configuration is kept — re-enabling restores it exactly."
        )

    return Setting(
        kind=module_off("images"),
        command=lambda _payload: _DISABLE_COMMAND,
        doing=lambda _payload: "Turning the image module off",
        check=check,
        save=save,
        reply=reply,
        writes=("image_config",),
        after={
            DISARM_DAILY: disarm_daily(scheduler, not_removed=DAILY_JOB_NOT_REMOVED_MODULE_OFF),
            REFRESH_HUB: hub_refresh_after(_DISABLE_COMMAND),
        },
    )


__all__ = ["module_off_images", "module_on_images"]
