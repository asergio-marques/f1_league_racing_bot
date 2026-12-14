"""What each channel of a server is already being used for.

A channel does one job. The bot posts to twelve configurable places — eight per division,
three for the bot itself (its commands, its log and the hub) and one for signups — and
pointing two of them at one channel
interleaves two kinds of posting in it: a calendar among results, a check-in call among
forecasts. Worse, several posting paths *edit or delete* the message they posted last, and
they find it by an id stored against the channel, so two purposes sharing a channel is how
a lineup ends up deleting a standings message.

The rule is therefore **server-wide**: a channel serving one purpose anywhere on the server cannot
be given a second, not even in another division. Two divisions posting their results to one channel
would produce two sets of tables nobody can tell apart.

A module that keeps its channels when switched off (weather, results, attendance) answers for them
**only while it is on**: a channel it kept may be given to another setting meanwhile. Its switch-on
clears the channel again (`core/services/modules/kept_channels.py`), and of two switched-off modules
holding one channel, the first switched back on keeps it.

Read at the moment a channel is set, never cached: a manager can clear a channel by other
routes, and a stale answer would refuse a channel that is genuinely free.

**Core reads its own channels and asks each module for the rest.** The lineup and calendar
channels, and the interaction, log and hub channels, are core's columns, read here. A module's
channels are the module's own columns (architecture.md, "Each table is read and written by its
owner alone"), so the registry asks each module for the uses of a channel through the bot's
`channel_uses_read` hook (:func:`find_channel_use`), and the factory reset asks each for every
channel it holds, in any season, through `setting_channels_read`, each answering with the
:class:`DiscordTargets` it holds (:func:`channel_ids_in` parses the ids a module's own statement
selects, for that).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import aiosqlite
import discord

from leaguebot.core.models.channel_needs import Needs, other_ways_out
from leaguebot.core.services.seasons import approval_checks
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.utils.hooks import AwaitedHook

log = logging.getLogger(__name__)

__all__ = [
    "ChannelUse",
    "DiscordTargets",
    "channel_ids_in",
    "channel_refusal",
    "core_channels_on",
    "find_channel_use",
    "live_divisions_on",
    "log_channel_on",
    "SETTING_LABELS",
    "DIVISION_SOURCES",
    "SERVER_SOURCES",
    "missing_channel_fault",
    "unpostable_channel_fault",
    "unusable_refusal",
]


#: Every configurable channel, by the label a league reads. The key is what the calling
#: command passes; the value is what the refusal names.
SETTING_LABELS: dict[str, str] = {
    "calendar": "calendar",
    "lineup": "lineup",
    "results": "results",
    "standings": "standings",
    "verdicts": "verdicts",
    "rsvp": "check-in call",
    "attendance": "attendance",
    "weather": "weather forecast",
    "interaction": "bot command",
    "log": "bot log",
    "hub": "hub",
    "signup": "signup",
}


@dataclass(frozen=True)
class ChannelUse:
    """What a channel is already doing.

    *setting* is a key of :data:`SETTING_LABELS`; *division_name* is None for the four
    settings that belong to the server rather than to a division.
    """

    setting: str
    division_name: str | None = None

    @property
    def label(self) -> str:
        return SETTING_LABELS.get(self.setting, self.setting)

    def describe(self) -> str:
        """The phrase a refusal puts after "already the"."""
        if self.division_name is None:
            return f"{self.label} channel"
        return f"{self.label} channel for **{self.division_name}**"


@dataclass(frozen=True)
class DiscordTargets:
    """The channels the factory reset's clean-up visits, as one module or core holds them.

    *created* are the channels the bot made for itself — a signup wizard's, a round's results
    submission and amendment channels — and are deleted outright. *channels* are every other
    channel the bot posts to or reads from, in any season, from which only the bot's own
    messages are deleted. Each is sorted, so the clean-up visits them in a stable order and a
    report of where it stopped means the same thing on a second run. Each module hands the reset
    its own through `setting_channels_read`; the reset gathers them with core's.
    """

    created: tuple[int, ...]
    channels: tuple[int, ...]


#: Core's own per-division settings, as (setting key, table, column), both on the divisions row.
#: The modules' division settings are each module's to name (:func:`find_channel_use`).
DIVISION_SOURCES: tuple[tuple[str, str, str], ...] = (
    ("lineup", "divisions", "lineup_channel_id"),
    ("calendar", "divisions", "calendar_channel_id"),
)

#: Core's own league-wide settings, as (setting key, table, column). The table holds one row.
#: Both lists are read by the factory reset too, to find the channels core's settings hold.
SERVER_SOURCES: tuple[tuple[str, str, str], ...] = (
    ("interaction", "server_configs", "interaction_channel_id"),
    ("log", "server_configs", "log_channel_id"),
    ("hub", "server_configs", "hub_channel_id"),
)


async def channel_ids_in(db: aiosqlite.Connection, sql: str, source: str) -> set[int]:
    """Every channel id the single column *sql* selects holds, as integers: what a
    `setting_channels_read` subscriber reads its own channel columns with. The statement is the
    caller's, as `tuple_rows_in` takes it, so that each table is read in the module that owns it;
    *source* names the column, for the log.

    A column holding something that is not an id (a TEXT column holds whatever it was given) is
    logged and left out, so that one bad value never stops the clean-up reaching the rest.
    """
    found: set[int] = set()
    cursor = await db.execute(sql)
    for row in await cursor.fetchall():
        try:
            found.add(int(row[0]))
        except (TypeError, ValueError):
            log.warning("%s holds %r, which is not a channel id", source, row[0])
    return found


async def core_channels_on(db: aiosqlite.Connection) -> set[int]:
    """Every channel core posts to or reads from, in any season, but the log channel: the
    interaction and hub channels, every division's lineup and calendar channels, and where a
    review prompt was posted. What the test-mode purge covers of core's (the log channel is the
    one place it never visits, `log_channel_on`). Literal statements, one column each, as
    `SERVER_SOURCES` and `DIVISION_SOURCES` hold them for the readers that must splice."""
    found: set[int] = set()
    for sql, source in (
        ("SELECT interaction_channel_id FROM server_configs WHERE interaction_channel_id IS NOT NULL",
         "server_configs.interaction_channel_id"),
        ("SELECT hub_channel_id FROM server_configs WHERE hub_channel_id IS NOT NULL",
         "server_configs.hub_channel_id"),
        ("SELECT lineup_channel_id FROM divisions WHERE lineup_channel_id IS NOT NULL",
         "divisions.lineup_channel_id"),
        ("SELECT calendar_channel_id FROM divisions WHERE calendar_channel_id IS NOT NULL",
         "divisions.calendar_channel_id"),
        ("SELECT channel_id FROM season_review_prompts WHERE channel_id IS NOT NULL",
         "season_review_prompts.channel_id"),
    ):
        found |= await channel_ids_in(db, sql, source)
    return found


async def log_channel_on(db: aiosqlite.Connection) -> int | None:
    """The log channel's id, or None where none is set."""
    found = await channel_ids_in(
        db,
        "SELECT log_channel_id FROM server_configs WHERE log_channel_id IS NOT NULL",
        "server_configs.log_channel_id",
    )
    return next(iter(found), None)


async def live_divisions_on(
    db: aiosqlite.Connection, *, cancelled: bool = True
) -> dict[int, str]:
    """The live season's divisions, by id, naming each: those of a season in SETUP or ACTIVE.

    What :func:`find_channel_use` hands each module through `channel_uses_read`, and so the
    divisions whose channels the registry guards, a cancelled division's among them: its channels
    stay held until the season ends. A reader that must look at the same divisions the registry
    does reads them here rather than restating the query. With *cancelled* False a division
    cancelled in the running season is passed over, which is what a picture about to be switched
    on judges: the bot posts to no cancelled division's channel.
    """
    sql = (
        "SELECT d.id, d.name FROM divisions d JOIN seasons s ON s.id = d.season_id "
        "WHERE s.status IN ('SETUP', 'ACTIVE')"
    )
    if not cancelled:
        sql += " AND d.status != 'CANCELLED'"
    cursor = await db.execute(sql)
    return {int(row[0]): str(row[1]) for row in await cursor.fetchall()}


async def find_channel_use(
    db_path: str,
    channel_id: int,
    *,
    channel_uses_read: AwaitedHook,
    ignore: ChannelUse | None = None,
) -> ChannelUse | None:
    """What *channel_id* is already used for, or None where it is free.

    Core's own settings are read here, then each module is asked through *channel_uses_read*,
    the bot's hook, which hands each subscriber the channel and the live season's divisions (by
    id, naming each) and gathers a list of the :class:`ChannelUse` each finds it holding, in the
    order the modules signed up (weather, results, attendance, then signup: a channel two modules
    hold is named for the first of them). The first use not ignored is the answer.

    *ignore* names a use to disregard — the setting being written. Without it, changing a
    division's results channel to a different channel would be refused by its own current
    value the moment the caller re-checks, and a command could never be re-run.

    Only the **live** season is searched. A completed or cancelled season keeps its channel
    columns, and a league reusing a channel for its next season is doing the ordinary
    thing, not colliding with its own history.
    """
    async with get_connection(db_path) as db:
        for setting, table, column in SERVER_SOURCES:
            if ignore is not None and ignore.setting == setting:
                continue
            cursor = await db.execute(
                f"SELECT 1 FROM {table} WHERE {column} = ? LIMIT 1", (channel_id,)
            )
            if await cursor.fetchone() is not None:
                return ChannelUse(setting)

        for setting, table, column in DIVISION_SOURCES:
            sql = (
                f"SELECT d.name FROM {table} d "
                f"JOIN seasons s ON s.id = d.season_id "
                f"WHERE s.status IN ('SETUP', 'ACTIVE') "
                f"  AND d.{column} = ? LIMIT 1"
            )
            cursor = await db.execute(sql, (channel_id,))
            row = await cursor.fetchone()
            if row is None:
                continue
            use = ChannelUse(setting, row[0])
            if ignore is not None and ignore == use:
                continue
            return use

        divisions = await live_divisions_on(db)

    for found in await channel_uses_read.call(channel_id=channel_id, divisions=divisions):
        for use in found:
            if ignore is None or ignore != use:
                return use

    return None


def refusal(channel_mention: str, use: ChannelUse, *, same_setting: bool) -> str:
    """The message a command replies with, refusing *channel_mention*.

    *same_setting* distinguishes the two refusals a manager can meet. Re-running a command
    with the value it already holds is not a collision with something else, and telling
    them it clashes would send them looking for a conflict that does not exist.
    """
    if same_setting:
        return (
            f"ℹ️ {channel_mention} is already the {use.describe()}. "
            f"Nothing was changed."
        )
    return (
        f"❌ {channel_mention} is already the {use.describe()}. "
        f"A channel does one job — pick one that is not in use, or clear the other "
        f"setting first."
    )


async def channel_refusal(
    db_path: str,
    channel: discord.TextChannel,
    setting: str,
    *,
    channel_uses_read: AwaitedHook,
    division_name: str | None = None,
) -> str | None:
    """Why *channel* may not become *setting*, or None where nothing already holds it.

    What every channel command checks before it writes, so that a refusal leaves the
    configuration exactly as it stood. *setting* is a key of :data:`SETTING_LABELS`, and
    *division_name* the division the command sets it for, None for a server setting. The
    channel already holding that same setting is refused in :func:`refusal`'s own words for
    it, not as a clash.

    **Returned rather than sent.** Some channel commands defer and some do not, and a fresh
    response after a defer is a 404, so each command sends the refusal in whichever state
    its own interaction is in. A module's command reaches this rule here, in core's service,
    rather than through core's cog.
    """
    use = await find_channel_use(db_path, channel.id, channel_uses_read=channel_uses_read)
    if use is None:
        return None
    return refusal(
        channel.mention, use, same_setting=(use == ChannelUse(setting, division_name))
    )


async def unusable_refusal(
    guild: discord.Guild | None, channel_id: int, needs: Needs, use: ChannelUse
) -> str | None:
    """Why the bot cannot use *channel_id* as *use*, or None where it can, or where that cannot
    be told.

    What a channel command checks, after the registry's in-use refusal (:func:`refusal`) and before
    it writes, and again as the change starts, so that a channel the bot lacks a permission in is
    never saved. *needs* is what the channel's use asks of the bot, which its owner states
    (`core_channel_needs`, a module's `channel_needs`); *guild* is the league's server, handed by
    the caller. The channel is judged by `approval_checks.judged_presence`, so a channel is refused
    only on what Discord proves: one gone is "no longer on the server", one lacking a permission
    names each, in Discord's own words and in the order *needs* asks for them. With no *guild*, or
    no answer from Discord, the check **stands aside** and the channel is saved, logged on the
    host: the same exception a confirmation makes (architecture.md, "A reader or a check that
    stands aside"). Returned rather than sent, as :func:`channel_refusal` is.
    """
    mention = f"<#{channel_id}>"
    if guild is None:
        log.warning("channel check: no server to judge channel %s on", channel_id)
        return None
    presence = await approval_checks.judged_presence(guild, channel_id, needs)
    if presence.state is approval_checks.PresenceState.GONE:
        return f"❌ {mention} is no longer on the server. Nothing was changed."
    if presence.state is approval_checks.PresenceState.UNUSABLE:
        return (
            f"❌ The bot is missing permissions it needs in {mention} as the {use.describe()}: "
            f"{', '.join(presence.missing)}. Give the bot them there"
            f"{other_ways_out(presence.missing, presence.ways_out)}, or pick another channel. "
            "Nothing was changed."
        )
    return None


def missing_channel_fault(division_name: str, setting: str, channel_id: int) -> str:
    """The line naming a channel a division has configured and the server no longer holds.

    Phrased here rather than at each call site so that every command reporting it says the
    same thing of the same fault, and names the channel by the word the command that set it
    uses. The id is given rather than a ``<#id>`` link because a channel that has been
    deleted renders as ``#deleted-channel``, which tells a manager nothing about which one
    it was.
    """
    label = SETTING_LABELS.get(setting, setting)
    return (
        f"**{division_name}** — the {label} channel (id {channel_id}) is not in the server."
    )


def unpostable_channel_fault(
    division_name: str, setting: str, channel_id: int, missing: list[str]
) -> str:
    """The line naming a channel that is there but which the bot cannot post to.

    *missing* names the permissions it lacks, in the words Discord's own interface uses, so
    a manager can find them in the channel's settings without translating.

    A ``<#id>`` link is used here and not in :func:`missing_channel_fault` because this
    channel does exist: the link takes the manager to the thing they have to repair.
    ``OutputRouter.post_log`` leaves channel links alone, so it survives to the log channel.
    """
    label = SETTING_LABELS.get(setting, setting)
    return (
        f"**{division_name}** — the bot cannot post in the {label} channel "
        f"<#{channel_id}>: it is missing {', '.join(missing)}."
    )
