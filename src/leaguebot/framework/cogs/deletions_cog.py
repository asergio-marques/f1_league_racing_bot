"""DeletionsCog: hears from Discord that a message or a channel of the league's server was deleted,
and asks the change queue to record what that took of its posts.

The raw events are listened to, as the bot holds no message it posted before it started. The bot's
own deletions are heard too, and the queue tells them apart by its record of the posts.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord.ext import commands

from leaguebot.framework.utils.league_server import is_foreign_guild

if TYPE_CHECKING:
    from leaguebot.framework.utils.league_bot import LeagueBot


class DeletionsCog(commands.Cog):
    """Passes each deletion on the league's server to the change queue."""

    def __init__(self, bot: "LeagueBot") -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent) -> None:
        guild_id = payload.guild_id
        if guild_id is None or await is_foreign_guild(self.bot, guild_id):
            return
        await self.bot.change_queue.messages_deleted(payload.channel_id, (payload.message_id,))

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(
        self, payload: discord.RawBulkMessageDeleteEvent
    ) -> None:
        guild_id = payload.guild_id
        if guild_id is None or await is_foreign_guild(self.bot, guild_id):
            return
        await self.bot.change_queue.messages_deleted(payload.channel_id, payload.message_ids)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        if await is_foreign_guild(self.bot, channel.guild.id):
            return
        await self.bot.change_queue.messages_deleted(channel.id, None)
