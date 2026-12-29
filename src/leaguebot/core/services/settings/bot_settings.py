"""The `/bot` settings that point the bot at a channel or give it a role, as core `Setting`s on
the change queue: the four a league repairs itself with, the hub channel, and the league's base and
driver roles.

`/bot log-channel`, `interaction-channel`, `manager-role` and `admin-role` each ask one change
built from a `Setting` below by `setting_change` (`framework/services/queue/setting_change.py`, which holds
what every settings change does with a value already held and with a fault): weather's switch
(`weather/services/module_switch_settings.py`) is the model. Each writes a single column of
`server_configs`, so nothing else in the row — test mode, the module flags, the other three settings
— can be carried over stale from a half-built model. `/bot base-role` and `/bot driver-role` are
`Setting`s too, built by `_league_role_setting` below: unlike the four, they are a league manager's
ordinary commands, and, being no channel, they wait their turn on the league lane like any other
change rather than overtaking a stop. The command judges, once, before ever asking the queue, a
driver role Discord will not let the bot grant, which has nothing to do with a value already held or
the season; the season's configuration being fixed is judged there too, for the member's prompt
reply, and again by the setting's own `check` as the change starts, since a confirmation queued
ahead of it may have fixed the season since it was asked.

**Each of the four repair settings, and the hub channel, overtakes a stop on the league lane,
instead of waiting behind it** (`Setting.repairs_the_bot`, read by `setting_change`, which says
which settings it marks): the four are a league's way back in when one of them is wrong or gone,
and the hub channel is a channel setting, as every one is, so a stop on an unrelated job cannot
hold one up. The lane still runs one change at a time — the queue runs an overtaking change to its
own end before its lane's stopped head is tried again, never beside it — so nothing else writes
`server_configs` while one of these does.

**The two channels refuse a collision at the ask; the four roles judge "already held" in the save
alone.** A channel already doing another job is refused outright, and one already holding this
very setting is refused too, "Nothing was changed" — re-running the command is not a collision
with something else. **A channel the bot cannot use is refused straight after, by the same
check**: the log channel needs View Channel and Send Messages (`LOG_CHANNEL_NEEDS`), the command
channel those and Attach Files where a lineup or calendar picture could attach a file
(`interaction_channel_needs`, asked of the image module's drawing), judged against the league's
server as it stands, at the ask and again as the change starts, standing aside where Discord
cannot say. Nothing runs beside the save to land a second writer between the check and
it, so the check made as the change starts stands. A role given the one it already holds is not a
collision at all, so it is answered "Nothing changed" by `setting_change`'s own rule for a value
already held, once the change has run: no refusal, no write, no audit entry, and the hub's
permissions are not set again, a role re-set to itself changing nothing and so leaving nothing to
follow from it. **A role that may not be this one is refused by the check, whether or not it is
held already**: `@everyone` as the league admin or manager role, and a role that must be kept apart
from it (`_role_held_refusal`).

**A role setting sets the hub's permissions again as its own follow-on**
(`hub_service.hub_refresh_after` does not fit here: it asks the hub's *panel* to be refreshed,
never its permissions). The hub is seen by the manager role, the league admin role and the
base role (`hub_service.apply_hub_permissions`), so changing any of the three sets them again
once the role is saved, from an `After` step the save plans, never from the command.

**`/bot hub-channel` is a `Setting` too, built by `hub_channel_setting`
below. It overtakes a stop on the league lane like the four, being a channel setting.** The
cog judges the channel already doing another job, or already the hub, and the server not yet
configured at the ask, before the change is even asked for; the setting's own `check` judges the
channel's use and what the bot holds in it (`HUB_NEEDS`), straight after the in-use refusal, at
the ask and again as the change starts, since a change queued ahead might have claimed the
channel for something else, or the bot lost a permission there, or the server been left
unconfigured, since it was asked. A permission refusal comes after the in-use one, so a manager
re-running the command for the hub's own value still reads "Nothing was changed" rather than a
permission refusal that happens to be true as well. **The old hub's
permissions cleared and the new hub's permissions set are one `After` step after the save**
(`_restyle_hub`), which `carries_line`: the two permission edits are each Discord's to refuse
without raising, so both faults, where either or both happen, sit beneath the save's own line in
one post. A fault of the bot's own — not a refusal of Discord's — makes the step raise, and
leaves the setting saved with no success line, as any other step after a save does. **The panel's
refresh is asked by a second `After` step straight after** (`_ask_hub_refresh`), which runs
whether or not `_restyle_hub` did, since it only asks for a change and so cannot itself fail.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from functools import partial
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.framework.models.change import (
    AuditRecord,
    FollowOn,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.framework.services.queue.change_types import CheckContext, Step, StepContext
from leaguebot.core.models.channel_needs import SEND, VIEW, Needs, attaching
from leaguebot.core.services.settings.channel_registry_service import (
    ChannelUse,
    find_channel_use,
    refusal,
    unusable_refusal,
)
from leaguebot.core.services.modules.hub_service import (
    HUB_NEEDS,
    HUB_REFRESH,
    apply_hub_permissions,
    reapply_hub_permissions,
)
from leaguebot.core.services.seasons.season_service import division_role_held_on
from leaguebot.core.services.settings.config_service import LEAGUE_ROLE_NAMES
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.services.queue.setting_change import After, RENAMED_OUTCOME, Saved, Setting
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.framework.utils.log_lines import NOT_SET, replaced

if TYPE_CHECKING:
    from leaguebot.framework.utils.hooks import AwaitedHook
    from leaguebot.core.services.modules.image_drawing import ImageDrawing
    from leaguebot.core.services.settings.config_service import ConfigService
    from leaguebot.core.services.drivers.team_role_service import TeamRoleService
    from leaguebot.framework.services.switches.module_service import ModuleService

_UNCONFIGURED = "⛔ This server is not configured yet — run `/bot init` first."

#: column → (its `setting_change` kind name, the command as its line names it, the label its
#: reply and acknowledgement give the setting, the audit's change type, and the channel-registry
#: setting key, None for a role).
_SETTINGS: dict[str, tuple[str, str, str, str, str | None]] = {
    "log_channel_id": (
        "log_channel", "/bot log-channel", "Log channel", "LOG_CHANNEL_SET", "log",
    ),
    "interaction_channel_id": (
        "interaction_channel", "/bot interaction-channel", "Interaction channel",
        "INTERACTION_CHANNEL_SET", "interaction",
    ),
    "manager_role_id": (
        "manager_role", "/bot manager-role", "Manager role",
        "MANAGER_ROLE_SET", None,
    ),
    "league_admin_role_id": (
        "admin_role", "/bot admin-role", "League admin role", "LEAGUE_ADMIN_ROLE_SET", None,
    ),
}

#: What the log channel asks of the bot: to see the channel and write its lines in it. Lines are
#: plain text, so it asks for no more.
LOG_CHANNEL_NEEDS: Needs = (VIEW, SEND)


#: What the command channel asks of the bot as text, View Channel and Send Messages; Attach Files is
#: added where a lineup or a calendar picture could attach a file (`interaction_channel_needs`), and
#: always where one is about to be switched on (`core/services/modules/picture_channels.py`).
INTERACTION_CHANNEL_NEEDS: Needs = (VIEW, SEND)


async def interaction_channel_needs(drawing: "ImageDrawing") -> Needs:
    """What the bot's command channel asks of the bot: View Channel and Send Messages, which its
    replies and the posts a command ends with need, and Attach Files where the image module
    answers that a lineup or a calendar picture could attach a file (`lineup_attaches_files`,
    `calendar_attaches_files`).

    A season's reviews post their report and pictures in this channel
    (`season_review_workflows.confirm_mid_season_placements`, and `draw_and_post` in
    `season_review_changes`), so a picture on makes the channel one the bot must attach files in.
    Asked of the *drawing*, as `approval_checks.core_channel_needs` asks it for the two division
    channels, rather than read from the image module's configuration.
    """
    attaches = await drawing.lineup_attaches_files() or await drawing.calendar_attaches_files()
    return attaching(INTERACTION_CHANNEL_NEEDS, attaches)


async def _log_channel_needs() -> Needs:
    return LOG_CHANNEL_NEEDS


#: The name of the step, after a role setting's save, that sets the hub's permissions again.
REAPPLY_HUB = "reapply_hub"

_HUB_NOT_UPDATED = "⚠️ The setting is saved, but the hub's permissions could not be updated."

_SAVE_STEP = "save"


def _mention(column: str, value: int) -> str:
    """*value* as the mention Discord renders for *column*'s kind: a channel or a role."""
    return f"<#{value}>" if column.endswith("channel_id") else f"<@&{value}>"


#: The two roles that say who governs the bot, and the league's two of standing. A role of one pair
#: may not be of the other; the two of a pair are not kept apart here.
_GOVERNING_ROLES = ("league_admin_role_id", "manager_role_id")
_STANDING_ROLES = ("base_role_id", "driver_role_id")


def _everyone_refusal(column: str) -> str:
    """Why `@everyone` is refused as the league admin or manager role *column*: every member would
    hold it."""
    return (
        f"⛔ `@everyone` is everybody on the server, so it cannot be {LEAGUE_ROLE_NAMES[column]}. "
        "Nothing was changed."
    )


async def init_refusals(
    guild: discord.Guild | None,
    *,
    server_id: int,
    league_admin_role_id: int,
    manager_role_id: int,
    interaction_channel_id: int,
    log_channel_id: int,
    drawing: "ImageDrawing",
) -> str | None:
    """Why `/bot init` cannot take the roles and channels it was given, or None where it can: the
    league admin role's refusal, the manager role's, then each refusal `unusable_refusal` gives,
    the command channel's first, one to a line, so a manager told of them all repairs them all
    before running it again.

    A role is refused where it is `@everyone`, whose id is *server_id*, and for nothing else: the
    league has no base role, driver role or team's role while no server is claimed, a pack having
    cleared each, so there is none for it to be.

    *guild* is the server the channels are on: the interaction's at the ask, the payload's as the
    server is claimed. Each channel is judged as the use `/bot init` will make of it
    (`interaction_channel_needs`, `LOG_CHANNEL_NEEDS`), standing aside where *guild* is None or
    Discord cannot say, as every channel check does.
    """
    chosen = {"league_admin_role_id": league_admin_role_id, "manager_role_id": manager_role_id}
    refusals = [
        _everyone_refusal(column) for column, role_id in chosen.items() if role_id == server_id
    ]
    refusals += [
        line
        for line in (
            await unusable_refusal(
                guild, interaction_channel_id, await interaction_channel_needs(drawing),
                ChannelUse("interaction"),
            ),
            await unusable_refusal(
                guild, log_channel_id, LOG_CHANNEL_NEEDS, ChannelUse("log")
            ),
        )
        if line is not None
    ]
    return "\n".join(refusals) if refusals else None


async def _role_held_refusal(
    db_path: str, config: "ConfigService", roles: "TeamRoleService", column: str, role_id: int
) -> str | None:
    """Why *role_id* cannot be the league's role *column* for what holds it already, or None: a
    role of the other pair (`_GOVERNING_ROLES`, `_STANDING_ROLES`), a team, the Reserve team
    included, or a division of the live season. Read from the database as the check runs, at the
    ask and again as the change starts.
    """
    apart = _STANDING_ROLES if column in _GOVERNING_ROLES else _GOVERNING_ROLES
    held = await config.league_role_held(role_id, apart)
    if held is None:
        team = await roles.team_holding_role(role_id)
        held = None if team is None else f'the role of "{team}"'
    if held is None:
        async with get_connection(db_path) as db:
            division = await division_role_held_on(db, role_id)
        held = None if division is None else f"the role of division **{division}**"
    if held is None:
        return None
    return (
        f"⛔ <@&{role_id}> is already {held}, so it cannot be {LEAGUE_ROLE_NAMES[column]}. "
        "Nothing was changed."
    )


def _bot_setting(
    column: str,
    config: "ConfigService",
    channel_uses_read: "AwaitedHook | None" = None,
    needs: Callable[[], Awaitable[Needs]] | None = None,
    roles: "TeamRoleService | None" = None,
) -> Setting:
    """One of the four `/bot` repair settings on *column*, *config* reading and writing it.

    A channel setting is handed *channel_uses_read*, the hook the builder makes, which its check
    asks which module holds the channel already, and *needs*, which says what the channel's use
    asks of the bot, judged straight after the in-use refusal. A role setting is handed neither,
    but *roles*, which says whether a team has the role: its check refuses `@everyone`, whose id is
    the server's own, and a role that is the base role, the driver role, a team's or a division's
    of the live season."""
    kind_name, command, label, change_type, channel_setting = _SETTINGS[column]
    is_role = channel_setting is None

    async def check(ctx: CheckContext) -> Verdict:
        value = int(ctx.payload["value"])
        if channel_setting is not None:
            assert channel_uses_read is not None  # a channel setting is built with the hook
            assert needs is not None  # and with what its channel's use asks of the bot
            use = await find_channel_use(
                ctx.db_path, value, channel_uses_read=channel_uses_read
            )
            if use is not None:
                return Verdict.refuse(
                    refusal(
                        _mention(column, value), use,
                        same_setting=(use == ChannelUse(channel_setting)),
                    )
                )
            unusable = await unusable_refusal(
                await league_guild(ctx.bot), value, await needs(), ChannelUse(channel_setting)
            )
            if unusable is not None:
                return Verdict.refuse(unusable)
        config_now = await config.get_server_config()
        if config_now is None:
            return Verdict.refuse(_UNCONFIGURED)
        if is_role:
            assert roles is not None  # a role setting is built with the team roles
            if value == config_now.server_id:
                return Verdict.refuse(_everyone_refusal(column))
            held = await _role_held_refusal(ctx.db_path, config, roles, column, value)
            if held is not None:
                return Verdict.refuse(held)
        return Verdict.go()

    async def save(db: aiosqlite.Connection, payload: dict[str, Any]) -> Saved:
        value = int(payload["value"])
        cursor = await db.execute(
            f"SELECT {column} FROM server_configs WHERE server_id IS NOT NULL"
        )
        row = await cursor.fetchone()
        old_value = None if row is None else row[column]
        key = "role_id" if is_role else "channel_id"
        line = f"{label.lower()}: {_mention(column, value)}"
        if is_role and old_value == value:
            return Saved(changed=False, details=(line,))
        if not await config.set_core_setting_on(db, column, value):
            return Saved(changed=False)
        then = (PlannedStep(REAPPLY_HUB),) if is_role else ()
        was = NOT_SET if old_value is None else _mention(column, int(old_value))
        return Saved(
            changed=True,
            audits=(AuditRecord(change_type, {key: old_value}, {key: value}),),
            details=(replaced(line, was),),
            then=then,
        )

    def doing(payload: dict[str, Any]) -> str:
        return f"Setting **{label}** to {_mention(column, int(payload['value']))}"

    def reply(payload: dict[str, Any], results: Mapping[str, dict[str, Any]]) -> str:
        value = int(payload["value"])
        mention = _mention(column, value)
        if not results[_SAVE_STEP]["changed"]:
            return f"ℹ️ Nothing changed: **{label}** is already {mention}."
        return f"✅ **{label}** set to {mention}."

    after = {REAPPLY_HUB: _reapply_hub(command, config)} if is_role else {}

    return Setting(
        kind=f"core.setting.{kind_name}",
        command=lambda _payload: command,
        doing=doing,
        check=check,
        save=save,
        reply=reply,
        writes=("server_configs",),
        after=after,
        repairs_the_bot=True,
    )


def _reapply_hub(command: str, config: "ConfigService") -> After:
    """The `After` step a role setting's save plans: set the hub's permissions again.

    A refusal Discord returns is reported beside the success reply and logged as its own line,
    never failing the step (`reapply_hub_permissions` returns it rather than raising); any other
    fault is the queue's own `Step.on_fault` to catch, which leaves the role saved. The line
    names *command* as the log channel reads a command naming what failed elsewhere
    (`interaction_errors.describe`), backtick-wrapped: the save's own success line, by contrast,
    names it as `setting_change`'s line always does, unwrapped.
    """

    async def run(ctx: StepContext) -> StepResult:
        fault = await reapply_hub_permissions(ctx.bot, config)
        if fault is None:
            return StepResult()
        return StepResult(
            lines=(f"{ctx.named} | `{command}` | Hub permissions not updated: {fault}",)
        )

    def fault_reply(_payload: dict[str, Any], reply: str) -> str:
        return f"{reply}\n{_HUB_NOT_UPDATED}"

    return After(step=Step(REAPPLY_HUB, StepKind.ACT, run), fault_reply=fault_reply)


def log_channel_setting(*, config: "ConfigService", channel_uses_read: "AwaitedHook") -> Setting:
    """`/bot log-channel`: the log channel the bot writes its calculation log to."""
    return _bot_setting("log_channel_id", config, channel_uses_read, _log_channel_needs)


def interaction_channel_setting(
    *, config: "ConfigService", channel_uses_read: "AwaitedHook", drawing: "ImageDrawing"
) -> Setting:
    """`/bot interaction-channel`: the channel the bot accepts commands in. The *drawing* says
    whether a lineup or calendar picture could attach a file (`interaction_channel_needs`)."""
    return _bot_setting(
        "interaction_channel_id", config, channel_uses_read,
        partial(interaction_channel_needs, drawing),
    )


def manager_role_setting(*, config: "ConfigService", roles: "TeamRoleService") -> Setting:
    """`/bot manager-role`: the role a league manager holds."""
    return _bot_setting("manager_role_id", config, roles=roles)


def admin_role_setting(*, config: "ConfigService", roles: "TeamRoleService") -> Setting:
    """`/bot admin-role`: the role that governs the bot and may undo a league entire."""
    return _bot_setting("league_admin_role_id", config, roles=roles)


# ----------------------------------------------------------------------------
# The league's two roles — not repair settings
# ----------------------------------------------------------------------------

#: The command as its line names it, and the label its reply gives the role, by column.
_LEAGUE_ROLE_WORDS: dict[str, tuple[str, str, str]] = {
    "base_role_id": ("/bot base-role", "Base role", "BASE_ROLE_SET"),
    "driver_role_id": ("/bot driver-role", "Driver role", "DRIVER_ROLE_SET"),
}

#: The name of the step, after the base role's save, that calls the "base role changed" hook.
#: The step names the moment, never the module that happens to subscribe to it (signup's own
#: operation, `move_base_role_overwrite`, stays signup's).
BASE_ROLE_CHANGED = "base_role_changed"

#: The name of the step, after a role replaced because it is gone from the server, that grants
#: the new role to every driver.
GRANT_TO_DRIVERS = "grant_to_drivers"

_GIVEN_TO_EVERYONE = "  given to: everybody, as @everyone"

#: What a replaced base role adds: the bot knows its drivers and nobody else.
_OTHER_MEMBERS = (
    " The league's other members need it too: give it to them by hand, the bot knowing only "
    "its drivers."
)

_GRANT_FAULT_REPLY = (
    "\n⚠️ The role is saved, but it could not be given to the drivers: give it to them by hand."
)


def _role_mention(payload: dict[str, Any]) -> str:
    """What the manager reads as the role: Discord's own mention, carried in the payload since a
    role Discord renders as `@everyone` (its default role) cannot be reconstructed from an id
    alone."""
    return str(payload["role_mention"])


def _guild_and_role(ctx: StepContext) -> tuple[discord.Guild, discord.Role]:
    """The guild and the role a league role setting's follow-on reads from *ctx*, raised by name
    rather than narrowed away: the change was asked for on a guild holding this very role, so a
    restart apart, Discord still has both while the follow-on runs."""
    guild = ctx.bot.get_guild(int(ctx.payload["guild_id"]))
    if guild is None:
        raise RuntimeError(f"guild {ctx.payload['guild_id']} is gone")
    role = guild.get_role(int(ctx.payload["value"]))
    if role is None:
        raise RuntimeError(f"role {ctx.payload['value']} is gone from guild {guild.id}")
    return guild, role


def _replaced_role_id(ctx: StepContext) -> int | None:
    """The role a league role's save actually replaced, read as the save read it (`current` in
    *its* `Saved.result`, kept there for this), never the role the ask saw: a second
    change queued behind the first may have moved the value on by the time this one's save runs."""
    return next(
        (view.result or {}).get("replaced")
        for view in ctx.steps
        if view.name == _SAVE_STEP
    )


def _confirmed_only(ctx: StepContext) -> bool:
    """Whether a league role's grant goes to confirmed drivers only, as the save judged it
    (`confirmed_only` in *its* `Saved.result`): the driver role with the signup module off."""
    return next(
        bool((view.result or {}).get("confirmed_only"))
        for view in ctx.steps
        if view.name == _SAVE_STEP
    )


def _replaced_reply(season_number: int) -> str:
    return (
        f"\nThe role it replaces is no longer on the server, so it could be replaced although "
        f"Season {season_number}'s configuration is fixed."
    )


def season_fixed_refusal(command: str, season_number: int) -> str:
    """Why *command* is refused while Season *season_number*'s configuration is fixed, word for
    word as `_set_league_role` (`bot_cog.py`) refuses it at the ask, and as the setting's own
    `check` refuses it again as the change starts."""
    return (
        f"❌ The league's roles are fixed for Season {season_number} now that its "
        f"configuration has been confirmed. `{command}` is available again once the "
        "season has ended, or while a new season is in configuration — or at once, "
        "should the role be deleted from the server."
    )


async def _season_fixed_on(db: aiosqlite.Connection) -> int | None:
    """`configuration_fixed`'s own judgement (`season_lifecycle_service`), read on the save's own
    connection rather than by opening a second one on its path: the save has no Discord access to
    re-check a role's being gone for itself, so it instead leans on `check`'s having already
    proved it, moments before on the same lane, whenever the season is fixed now."""
    from leaguebot.core.models.season import SeasonStage

    cursor = await db.execute(
        "SELECT season_number, stage FROM seasons "
        "WHERE status IN ('SETUP', 'ACTIVE') ORDER BY id DESC LIMIT 1",
    )
    row = await cursor.fetchone()
    if row is None or row["stage"] == SeasonStage.CONFIGURATION.value:
        return None
    return int(row["season_number"])


def _league_role_setting(
    column: str, *, config: "ConfigService", roles: "TeamRoleService",
    base_role_changed: "AwaitedHook | None" = None, modules: "ModuleService | None" = None,
) -> Setting:
    """`/bot base-role` or `/bot driver-role` on *column*: a league manager's own command,
    neither one of the four that let a league back into the bot nor a channel setting, so it
    waits its turn on the league lane.

    The payload carries the role asked for (*value*, *role_name*, *role_mention*) and *guild_id*,
    and no judgement of the ask's: `check` and `save` judge the season and the role they replace
    afresh, against the server's and the database's state as the change starts. A
    driver role Discord will not let the bot grant is judged only at the ask, since it has
    nothing to do with a value already held and never reaches this `Setting`.

    **The season's configuration being fixed is judged again as the change starts** (`check`),
    against the server's state then rather than as it was asked: a confirmation queued ahead of
    this change may have fixed the season since, as `season_fixed_refusal` already refuses it at
    the ask. It also re-judges whether the role **stored now** is still gone from the server —
    the stored column, never the role the ask saw, since a change waiting ahead on
    the lane may already have replaced it: a second gone-role replacement queued behind the
    first must be judged against the role the first one actually left stored, or it would let a
    role still on the server, and held by every driver, be swept aside while the season stays
    fixed.

    **A role that governs the bot, a team's, or a division's of the live season, is refused in the
    same `check`** (`_role_held_refusal`), after the season's lock: the bot grants the driver role,
    and a replaced base role, to drivers, who would be given the league admin or manager role with
    it, or a team's or a division's role that is not theirs.

    **The save reads the role it replaces itself** (`current`, kept in its result as *replaced*),
    never the role the ask saw, for the same reason. `check`'s having passed is `save`'s own proof
    that *current* is gone whenever the season is fixed, since no queued change lands between them
    on the lane, so `save` judges the grant to every driver from the season's fixedness alone,
    queried fresh on its own connection. The configuration's confirmation, which sets the
    season's stage, is a change on the same lane, so it cannot land between the two.

    **The base role's save plans two follow-ons the driver role never needs:** calling the "base
    role changed" hook (`BASE_ROLE_CHANGED`, the hook the builder hands the base role's setting
    as *base_role_changed*, and the driver role's none), which moves the signup channel's overwrite without
    core naming signup, and setting the hub's permissions again (`REAPPLY_HUB`, shared with the
    four repair settings' role columns above) — the hub is seen by the base role too. **Either
    role, replaced because the old one is gone from the server, plans a third:** granting the new
    role to every driver (`GRANT_TO_DRIVERS`), which `carries_line` (`setting_change`) so that its
    given/not-given detail sits beneath the save's own line, one post, and a fault there leaves
    the role saved with only the failure line.

    **The driver role's grant narrows with the signup module off.** The switch is read through
    *modules* (the driver role's setting is built with it, the base role's with none) on the
    save's own connection and kept in its result (`confirmed_only`), for the grant to read: with
    signup off the driver role belongs to a driver only once a placement of theirs is confirmed,
    so its replacement goes to those drivers alone. The base role's grant is unchanged.
    """
    command, label, change_type = _LEAGUE_ROLE_WORDS[column]
    is_base_role = column == "base_role_id"
    if not is_base_role and modules is None:
        raise TypeError(
            "the driver role's setting reads the signup switch for its grant, so it is built "
            "with modules"
        )

    async def check(ctx: CheckContext) -> Verdict:
        from leaguebot.core.services.seasons.season_lifecycle_service import configuration_fixed

        config_now = await config.get_server_config()
        if config_now is None:
            return Verdict.refuse(_UNCONFIGURED)
        season_number = await configuration_fixed(ctx.db_path)
        if season_number is not None:
            stored_role_id = getattr(config_now, column)
            guild = ctx.bot.get_guild(int(ctx.payload["guild_id"]))
            replacing_gone = (
                stored_role_id is not None
                and (guild is None or guild.get_role(stored_role_id) is None)
            )
            if not replacing_gone:
                return Verdict.refuse(season_fixed_refusal(command, season_number))
        held = await _role_held_refusal(
            ctx.db_path, config, roles, column, int(ctx.payload["value"])
        )
        return Verdict.go() if held is None else Verdict.refuse(held)

    async def save(db: aiosqlite.Connection, payload: dict[str, Any]) -> Saved:
        value = int(payload["value"])
        cursor = await db.execute(
            f"SELECT {column} FROM server_configs WHERE server_id IS NOT NULL"
        )
        row = await cursor.fetchone()
        current = None if row is None else row[column]
        role_detail = f"role: {payload['role_name']} (<@&{value}>)"
        if current == value:
            return Saved(changed=False, details=(role_detail,))
        if not await config.set_core_setting_on(db, column, value):
            return Saved(changed=False)
        was = NOT_SET if current is None else f"<@&{current}>"
        details = [replaced(role_detail, was)]
        then: list[PlannedStep] = []
        if is_base_role:
            then.append(PlannedStep(BASE_ROLE_CHANGED))
            then.append(PlannedStep(REAPPLY_HUB))
        result: dict[str, Any] = {"replaced": current}
        season_number = await _season_fixed_on(db)
        if season_number is not None:
            details.append("replaced: a role no longer on the server")
            result["season_number"] = season_number
            if modules is not None:
                result["confirmed_only"] = not await modules.is_enabled_on(db, "signup")
            then.append(PlannedStep(GRANT_TO_DRIVERS))
        return Saved(
            changed=True,
            audits=(AuditRecord(change_type, {"role_id": current}, {"role_id": value}),),
            details=tuple(details),
            result=result,
            then=tuple(then),
        )

    def doing(payload: dict[str, Any]) -> str:
        return f"Setting **{label}** to {_role_mention(payload)}"

    def reply(payload: dict[str, Any], results: Mapping[str, dict[str, Any]]) -> str:
        mention = _role_mention(payload)
        if not results[_SAVE_STEP]["changed"]:
            return f"ℹ️ Nothing changed: **{label}** is already {mention}."
        text = f"✅ **{label}** set to {mention}."
        granted = results.get(GRANT_TO_DRIVERS)
        if granted is not None:
            text += _replaced_reply(results[_SAVE_STEP]["season_number"])
            if not granted.get("failed"):
                text += _given_reply(granted, is_base_role=is_base_role)
        return text

    after: dict[str, After] = {}
    if is_base_role:
        if base_role_changed is None:
            raise TypeError(
                "the base role's setting plans the base role changed step, so it is built with "
                "the base_role_changed hook"
            )
        after[BASE_ROLE_CHANGED] = _move_signup_overwrite(base_role_changed)
        after[REAPPLY_HUB] = _reapply_hub(command, config)
    after[GRANT_TO_DRIVERS] = _grant_to_drivers(roles, is_base_role=is_base_role)

    return Setting(
        kind=f"core.setting.{column}",
        command=lambda _payload: command,
        doing=doing,
        check=check,
        save=save,
        reply=reply,
        writes=("server_configs",),
        after=after,
    )


def _move_signup_overwrite(base_role_changed: "AwaitedHook") -> After:
    """The `After` step the base role's save plans: call *base_role_changed*, the hook the
    builder makes and hands the setting, with the server, the role the save actually replaced (`_replaced_role_id`,
    never the role the ask saw) and the role now set, handing no connection
    (signup's subscriber opens its own). Core never reaches `bot.signup_module_service`
    itself. The hook's subscribers never raise, each logging its own faults; the step itself
    can fail only finding the server or the role gone, and then the role stays saved and the
    log takes the failure line, as for any step after a setting's save.
    """

    async def run(ctx: StepContext) -> StepResult:
        guild, role = _guild_and_role(ctx)
        await base_role_changed.call(guild, _replaced_role_id(ctx), role)
        return StepResult()

    return After(step=Step(BASE_ROLE_CHANGED, StepKind.ACT, run), fault_reply=lambda _p, r: r)


def _grant_to_drivers(roles: "TeamRoleService", *, is_base_role: bool) -> After:
    """The `After` step a role replaced because it is gone from the server plans: grant the new
    role to every driver who lost the old one with it.

    `carries_line=True`: the given/not-given detail is written beneath the save's own line only
    once this step has run, so a fault here leaves the role saved and the log channel only the
    queue's failure line (`setting_change`'s module docstring, "Recorded twice, in one save, but
    for a step that carries the line").
    """

    async def run(ctx: StepContext) -> StepResult:
        guild, role = _guild_and_role(ctx)
        if role.is_default():
            return StepResult(result={"given": "everyone"}, lines=(_GIVEN_TO_EVERYONE,))
        outcome = await roles.grant_to_every_driver(
            guild, role.id, confirmed_only=_confirmed_only(ctx)
        )
        return StepResult(
            result={"granted": outcome.granted, "not_granted": outcome.not_granted},
            lines=(
                f"  given to: {outcome.granted} driver(s)"
                + "".join(f"\n  not given to: <@{uid}>" for uid in outcome.not_granted),
            ),
        )

    def fault_reply(_payload: dict[str, Any], reply: str) -> str:
        text = reply + _GRANT_FAULT_REPLY
        if is_base_role:
            text += _OTHER_MEMBERS
        return text

    return After(
        step=Step(GRANT_TO_DRIVERS, StepKind.ACT, run),
        fault_reply=fault_reply,
        carries_line=True,
    )


def _given_reply(result: Mapping[str, Any], *, is_base_role: bool) -> str:
    """What the grant to every driver tells the manager, once it has run.

    Everybody already holds `@everyone`, the base role included, so the other-members reminder
    that follows every other base role's grant does not: it would send a league to hand out a
    role every member already holds.
    """
    if result.get("given") == "everyone":
        return "\nEverybody holds it already."
    told = f"It has been given to {result['granted']} driver(s)."
    if result["not_granted"]:
        told += (
            " It could not be given to "
            + ", ".join(f"<@{uid}>" for uid in result["not_granted"])
            + " — give it to them by hand."
        )
    if is_base_role:
        told += _OTHER_MEMBERS
    return f"\n{told}"


def base_role_setting(
    *, config: "ConfigService", roles: "TeamRoleService", base_role_changed: "AwaitedHook"
) -> Setting:
    """`/bot base-role`: the role every member of the league holds."""
    return _league_role_setting(
        "base_role_id", config=config, roles=roles, base_role_changed=base_role_changed
    )


def driver_role_setting(
    *, config: "ConfigService", roles: "TeamRoleService", modules: "ModuleService"
) -> Setting:
    """`/bot driver-role`: the role granted when a signup is approved, or, with the signup
    module off, when a driver's placement is confirmed."""
    return _league_role_setting("driver_role_id", config=config, roles=roles, modules=modules)


# ----------------------------------------------------------------------------
# The hub channel
# ----------------------------------------------------------------------------

#: The name of the step, after the hub channel's save, that stands the old hub down and sets
#: the new one's permissions.
RESTYLE_HUB = "restyle_hub"


def _restyle_hub(config: "ConfigService") -> After:
    """The `After` step the hub channel's save plans: stand the old hub down and set the new
    hub's permissions.

    Both permission edits report a Discord refusal rather than raising
    (`apply_hub_permissions`, and the clearing below), so both faults, where either or both
    happen, sit beneath the save's own line in one post (`carries_line=True`). A fault of the
    bot's own makes this step raise instead, caught by `setting_change`'s `on_fault`, which
    leaves the setting saved with no success line; the refresh is still asked, from the step
    straight after (`_ask_hub_refresh`), which cannot itself fail since it only asks for a
    change.
    """

    async def run(ctx: StepContext) -> StepResult:
        guild = ctx.bot.get_guild(int(ctx.payload["guild_id"]))
        if guild is None:
            raise RuntimeError(f"guild {ctx.payload['guild_id']} is gone")
        channel = guild.get_channel(int(ctx.payload["value"]))
        if not isinstance(channel, discord.TextChannel):
            raise RuntimeError(f"channel {ctx.payload['value']} is gone from guild {guild.id}")

        faults: list[str] = []
        old_channel_id = next(
            (view.result or {}).get("old_channel_id") for view in ctx.steps
            if view.name == _SAVE_STEP
        )
        if old_channel_id is not None:
            old = guild.get_channel(old_channel_id)
            if isinstance(old, discord.TextChannel):
                try:
                    await old.edit(overwrites={})
                except discord.HTTPException as exc:
                    faults.append(
                        f"The permissions on the old hub <#{old_channel_id}> could not be "
                        f"cleared: {exc}"
                    )
        fault = await apply_hub_permissions(config, guild, channel)
        if fault is not None:
            faults.append(fault)
        result: dict[str, Any] = {"faults": faults}
        if faults:
            result[RENAMED_OUTCOME] = "Success, with faults"
        return StepResult(
            result=result,
            lines=("\n".join(f"  {fault}" for fault in faults),) if faults else (),
        )

    def fault_reply(_payload: dict[str, Any], reply: str) -> str:
        return f"{reply}\n{_HUB_NOT_UPDATED}"

    return After(
        step=Step(RESTYLE_HUB, StepKind.ACT, run), fault_reply=fault_reply, carries_line=True
    )


#: The name of the step, after `RESTYLE_HUB`, that asks the queue for the panel's refresh.
REFRESH_HUB_PANEL = "refresh_hub_panel"


def _ask_hub_refresh(command: str) -> After:
    """The `After` step straight after `RESTYLE_HUB` that asks `HUB_REFRESH`, naming *command*
    and the panel the hub leaves where it has moved, so the refresh deletes it once the new
    one is up (`hub_refresh_change`'s `DELETE_OLD`). It does no work of its own, so it cannot
    fail, and runs whether or not `RESTYLE_HUB` did (`hub_service.hub_refresh_after` is the
    same shape for a module switch).
    """

    async def run(ctx: StepContext) -> StepResult:
        saved = next(view.result or {} for view in ctx.steps if view.name == _SAVE_STEP)
        old_channel_id, old_message_id = saved.get("old_channel_id"), saved.get("old_message_id")
        payload = {"command": command} | (
            {"old_channel_id": old_channel_id, "old_message_id": old_message_id}
            if old_channel_id is not None and old_message_id is not None else {}
        )
        return StepResult(follow_ons=(
            FollowOn(HUB_REFRESH, payload, "posting the hub panel"),
        ))

    def fault_reply(_payload: dict[str, Any], reply: str) -> str:
        return reply

    return After(step=Step(REFRESH_HUB_PANEL, StepKind.ACT, run), fault_reply=fault_reply)


def hub_channel_setting(*, config: "ConfigService", channel_uses_read: "AwaitedHook") -> Setting:
    """`/bot hub-channel`: the channel every member of the league uses the bot from."""
    command = "/bot hub-channel"

    async def check(ctx: CheckContext) -> Verdict:
        value = int(ctx.payload["value"])
        use = await find_channel_use(
            ctx.db_path, value, channel_uses_read=channel_uses_read
        )
        if use is not None:
            return Verdict.refuse(
                refusal(f"<#{value}>", use, same_setting=(use == ChannelUse("hub")))
            )
        unusable = await unusable_refusal(
            await league_guild(ctx.bot), value, HUB_NEEDS, ChannelUse("hub")
        )
        if unusable is not None:
            return Verdict.refuse(unusable)
        if await config.get_server_config() is None:
            return Verdict.refuse(_UNCONFIGURED)
        return Verdict.go()

    async def save(db: aiosqlite.Connection, payload: dict[str, Any]) -> Saved:
        value = int(payload["value"])
        cursor = await db.execute(
            "SELECT hub_channel_id, hub_message_id FROM server_configs "
            "WHERE server_id IS NOT NULL"
        )
        row = await cursor.fetchone()
        old_channel_id = None if row is None else row["hub_channel_id"]
        old_message_id = None if row is None else row["hub_message_id"]
        if not await config.set_core_setting_on(db, "hub_channel_id", value):
            return Saved(changed=False)
        await config.set_core_setting_on(db, "hub_message_id", None)
        return Saved(
            changed=True,
            audits=(AuditRecord("HUB_CHANNEL_SET", {"channel_id": old_channel_id}, {"channel_id": value}),),
            details=(
                replaced(
                    f"channel: <#{value}>",
                    NOT_SET if old_channel_id is None else f"<#{old_channel_id}>",
                ),
            ),
            result={"old_channel_id": old_channel_id, "old_message_id": old_message_id},
            then=(PlannedStep(RESTYLE_HUB), PlannedStep(REFRESH_HUB_PANEL)),
        )

    def doing(payload: dict[str, Any]) -> str:
        return f"Setting **Hub channel** to <#{int(payload['value'])}>"

    def reply(payload: dict[str, Any], results: Mapping[str, dict[str, Any]]) -> str:
        value = int(payload["value"])
        if not results[_SAVE_STEP]["changed"]:
            # `check`'s own refusal catches a value already held before the save ever runs
            # (it is judged at the ask, never here); what reaches this branch is the server
            # having come unclaimed since `check` last ran.
            return "ℹ️ Nothing was changed: the server is not configured."
        text = f"✅ **Hub channel** set to <#{value}>. Its panel follows on the change queue."
        restyled = results.get(RESTYLE_HUB)
        if restyled is not None:
            for fault in restyled.get("faults", ()):
                text += f"\n⚠️ {fault}"
        return text

    return Setting(
        kind="core.setting.hub_channel_id",
        command=lambda _payload: command,
        doing=doing,
        check=check,
        save=save,
        reply=reply,
        writes=("server_configs",),
        after={
            RESTYLE_HUB: _restyle_hub(config),
            REFRESH_HUB_PANEL: _ask_hub_refresh(command),
        },
        repairs_the_bot=True,
    )


__all__ = [
    "GRANT_TO_DRIVERS",
    "BASE_ROLE_CHANGED",
    "LOG_CHANNEL_NEEDS",
    "REAPPLY_HUB",
    "admin_role_setting",
    "base_role_setting",
    "driver_role_setting",
    "hub_channel_setting",
    "init_refusals",
    "interaction_channel_needs",
    "interaction_channel_setting",
    "manager_role_setting",
    "log_channel_setting",
    "season_fixed_refusal",
]
