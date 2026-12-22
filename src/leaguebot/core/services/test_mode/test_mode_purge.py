"""What the test-mode purge spares and takes: the messages the bot holds a record of.

A purge deletes only the bot's own messages and leaves every one the bot still relies on, in any
season. Each part's message columns are its own (architecture.md, "Each table is read and written
by its owner alone"), so the purge asks every part, through the hook `held_messages_read`, for the
ids of the messages it holds a record of: core's here (`core_held_messages`), each module's in
its own service. Each answers whatever its module's switch, as the factory reset's channels do.

**Which messages go** (`purgeable`): the bot's own, in a channel read back to its beginning, less
every one a part holds, every one still carrying a button and every one posted at or after the time
the purge was confirmed. **Which channels** (`purge_channels`): every channel the bot posts to or
reads from, in any season, as the factory reset's clean-up visits them, but the log channel, which
a purge leaves alone, and the channels the bot created, which only naming one reaches. `preview` is
the one call the command makes, counting what the purge would take channel by channel.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import discord

from leaguebot.core.services.settings import channel_registry_service
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.services.queue.queue_records import notice_message_ids_on
from leaguebot.framework.utils.hooks import AwaitedHook

#: What the bot needs of a channel to clear its own messages from it, as `permissions_for` names
#: each and as Discord's own interface does.
_NEEDED = (
    ("view_channel", "View Channel"),
    ("read_message_history", "Read Message History"),
    ("manage_messages", "Manage Messages"),
)


def _ids(raw: object) -> set[int]:
    """The ids in a column holding one, or none, where it is empty."""
    return set() if raw in (None, "") else {int(str(raw))}


async def core_held_messages(db_path: str) -> frozenset[int]:
    """The ids of the messages core holds a record of, in any season: the hub panel, each
    division's lineup and calendar, a review prompt and the reports posted beneath it, and the
    stop notices still standing (`notice_message_ids_on`)."""
    held: set[int] = set()
    async with get_connection(db_path) as db:
        for sql in (
            "SELECT hub_message_id FROM server_configs",
            "SELECT lineup_message_id FROM divisions",
            "SELECT calendar_message_id FROM divisions",
            "SELECT message_id FROM season_review_prompts",
        ):
            cursor = await db.execute(sql)
            for row in await cursor.fetchall():
                held |= _ids(row[0])
        cursor = await db.execute("SELECT report_message_ids FROM season_review_prompts")
        for row in await cursor.fetchall():
            held |= {int(item) for item in json.loads(row[0] or "[]")}
        held |= await notice_message_ids_on(db)
    return frozenset(held)


async def purge_channels(db_path: str, *, setting_channels_read: AwaitedHook) -> tuple[int, ...]:
    """Every channel a purge naming none covers, sorted: the channels the bot posts to or reads
    from, in any season, core's (`channel_registry_service.core_channels_on`) and each module's,
    asked through *setting_channels_read* for the id of every division of every season, less the
    log channel and the channels the bot created (a wizard's, a round's submission and amendment
    channels), which only naming one reaches."""
    async with get_connection(db_path) as db:
        channels = await channel_registry_service.core_channels_on(db)
        log = await channel_registry_service.log_channel_on(db)
        cursor = await db.execute("SELECT id FROM divisions")
        division_ids = [int(row[0]) for row in await cursor.fetchall()]
    created: set[int] = set()
    for held in await setting_channels_read.call(division_ids=division_ids):
        created |= set(held.created)
        channels |= set(held.channels)
    channels -= created
    if log is not None:
        channels.discard(log)
    return tuple(sorted(channels))


async def purgeable(
    channel: discord.TextChannel, me: Any, held: frozenset[int], before: datetime
) -> list[discord.Message]:
    """The messages a purge takes from *channel*, newest first: *me*'s own, read back to the
    channel's beginning, less three kinds.

    - **Held:** every message in *held*, the ids the parts hold a record of, which the bot posts
      again, edits or deletes later by that id.
    - **Still carrying a button:** the buttons on a signup wizard's questions are found by
      reading the channel back, and their ids are kept nowhere (architecture.md, "Posts are
      remembered"), so this is the only thing that protects them. It is a rule, and holds for any
      message carrying a component, held or not.
    - **Posted at or after *before*,** the time the purge was confirmed, so that the purge's own
      acknowledgement, and whatever the bot posts while it waits, are left.
    """
    taken: list[discord.Message] = []
    async for message in channel.history(limit=None, before=before):
        if message.author.id != me.id or message.id in held or message.components:
            continue
        taken.append(message)
    return taken


def clearable(guild: discord.Guild | None, channel_id: int) -> discord.TextChannel | str:
    """The text channel *channel_id* of the *guild* where the bot may clear its messages, or why
    it may not, naming the channel: it is gone from the server or is no text channel, or the bot
    lacks a permission it needs there. The one judgement a refusal and a pass-over both rest on,
    at the command and again at the change's turn."""
    mention = f"<#{channel_id}>"
    channel = None if guild is None else guild.get_channel(channel_id)
    if guild is None or not isinstance(channel, discord.TextChannel):
        return f"{mention} is no longer on the server"
    permissions = channel.permissions_for(guild.me)
    missing = [name for attribute, name in _NEEDED if not getattr(permissions, attribute, False)]
    if missing:
        return f"the bot is missing {', '.join(missing)} in {mention}"
    return channel


def refusal_text(reason: str) -> str:
    """*reason*, as `clearable` gives it, as the sentence a purge naming that channel is refused
    in, at the command and again at the change's turn."""
    return f"❌ {reason[0].upper()}{reason[1:]}. Nothing was deleted."


@dataclass(frozen=True)
class PurgePreview:
    """What a purge would take, as the member who asked is shown it before confirming.

    *refusal* is why it cannot go ahead, and with it nothing is counted. *counts* is each channel
    read back and how many messages it holds to delete, by channel id; *passed_over* the channels
    of a purge naming none that could not be read, by id with why, named for the member. The counts are advisory:
    the messages are chosen again when the purge's turn comes.
    """

    refusal: str | None = None
    counts: dict[int, int] = field(default_factory=dict)
    passed_over: dict[int, str] = field(default_factory=dict)


async def preview(
    db_path: str,
    guild: discord.Guild,
    me: Any,
    *,
    channel_id: int | None,
    setting_channels_read: AwaitedHook,
    held_messages_read: AwaitedHook,
    before: datetime,
) -> PurgePreview:
    """How many messages a purge of *channel_id*, or of every channel it covers where that is
    None, would take from each channel, as of *before*: the one call the command makes.

    A channel named outright is refused where it is the log channel, which a purge leaves alone
    and is never read back, or where the bot cannot clear it (`clearable`); in a purge naming
    none, a channel the bot cannot clear is passed over and named instead. The held messages are
    asked of every part (*held_messages_read*) once, for every channel.
    """
    async with get_connection(db_path) as db:
        log = await channel_registry_service.log_channel_on(db)
    if channel_id is not None and channel_id == log:
        return PurgePreview(
            refusal=f"❌ <#{channel_id}> is the log channel, which a purge leaves alone. "
            "Nothing was deleted."
        )
    wanted = (
        [channel_id] if channel_id is not None
        else list(await purge_channels(db_path, setting_channels_read=setting_channels_read))
    )
    reachable: dict[int, discord.TextChannel] = {}
    passed_over: dict[int, str] = {}
    for each in wanted:
        found = clearable(guild, each)
        if not isinstance(found, str):
            reachable[each] = found
        elif channel_id is not None:
            return PurgePreview(refusal=refusal_text(found))
        else:
            passed_over[each] = found
    held = frozenset().union(*await held_messages_read.call())
    counts = {
        each: len(await purgeable(channel, me, held, before))
        for each, channel in reachable.items()
    }
    return PurgePreview(counts=counts, passed_over=passed_over)
