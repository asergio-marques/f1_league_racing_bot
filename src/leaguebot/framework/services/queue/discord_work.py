"""The bot's work on Discord that a job does (#1206): a member's roles given and taken, and a
channel made, locked or deleted.

Each raises `StepFailedOnDiscord` from Discord's own error where Discord will not, which is what the
kind of failure is read from (`FaultSorter`). Work with nothing left to do counts as done: a role to
take that is gone, a member who has left the server, a channel already deleted. It holds nothing and
is handed the guild or the channel it acts in.
"""
from __future__ import annotations

from collections.abc import Mapping

import discord

from leaguebot.framework.models.change import StepFailedOnDiscord
from leaguebot.framework.services.posting.owned_channel_handler import delete_owned_channel
from leaguebot.framework.utils.in_a_job import posts_in_a_job


class DiscordWork:
    """See the module docstring."""

    async def give_roles(
        self, guild: discord.Guild, user_id: int, *role_ids: int, reason: str
    ) -> bool:
        """Give *role_ids* to the member *user_id*; False where they have left the server, so that
        nothing was given.

        A role no longer on the server fails the whole of it, checked before any is given, so that
        no member is left with half. Giving is idempotent, so a retry gives again what is held.
        """
        try:
            member = await guild.fetch_member(user_id)
        except discord.NotFound:
            return False
        except discord.HTTPException as exc:
            raise StepFailedOnDiscord(
                f"member {user_id} could not be fetched to be given their roles: {exc}"
            ) from exc
        roles = []
        for role_id in role_ids:
            role = guild.get_role(role_id)
            if role is None:
                raise StepFailedOnDiscord("a role is no longer on the server")
            roles.append(role)
        try:
            await member.add_roles(*roles, reason=reason)
        except discord.HTTPException as exc:
            raise StepFailedOnDiscord(
                f"member {user_id} could not be given their roles: {exc}"
            ) from exc
        return True

    async def take_roles(
        self, guild: discord.Guild, user_id: int, *role_ids: int, reason: str
    ) -> bool:
        """Take *role_ids* from the member *user_id*; False where they have left the server, their
        roles having gone with them.

        A role no longer on the server is passed over, and only the roles the member holds are
        asked of Discord. Taking is idempotent, so a retry takes again what is still held.
        """
        try:
            member = await guild.fetch_member(user_id)
        except discord.NotFound:
            return False
        except discord.HTTPException as exc:
            raise StepFailedOnDiscord(
                f"member {user_id} could not be fetched to have their roles taken back: {exc}"
            ) from exc
        held = list(member.roles)
        roles = [
            role
            for role in (guild.get_role(role_id) for role_id in role_ids)
            if role is not None and role in held
        ]
        if roles:
            try:
                await member.remove_roles(*roles, reason=reason)
            except discord.HTTPException as exc:
                raise StepFailedOnDiscord(
                    f"member {user_id} could not have their roles taken back: {exc}"
                ) from exc
        return True

    @posts_in_a_job
    async def make_channel(
        self,
        guild: discord.Guild,
        name: str,
        *,
        overwrites: Mapping[discord.Role | discord.Member | discord.Object, discord.PermissionOverwrite],
        reason: str,
        category: discord.CategoryChannel | None = None,
    ) -> discord.TextChannel:
        """Make the text channel *name*, and give it."""
        try:
            return await guild.create_text_channel(
                name, overwrites=overwrites, category=category, reason=reason
            )
        except discord.HTTPException as exc:
            raise StepFailedOnDiscord(f"the channel {name} could not be made: {exc}") from exc

    async def lock_channel(
        self, channel: discord.TextChannel, member: discord.Member, *, reason: str
    ) -> None:
        """Close *channel* to what *member* types, leaving it theirs to read."""
        try:
            await channel.set_permissions(
                member, view_channel=True, send_messages=False, reason=reason
            )
        except discord.HTTPException as exc:
            raise StepFailedOnDiscord(f"channel {channel.id} could not be locked: {exc}") from exc

    @posts_in_a_job
    async def delete_channel(self, channel: discord.TextChannel, *, reason: str) -> None:
        """Delete the bot-owned *channel* whole (`delete_owned_channel`)."""
        try:
            await delete_owned_channel(channel, reason=reason)
        except discord.NotFound:
            return
        except discord.HTTPException as exc:
            raise StepFailedOnDiscord(f"channel {channel.id} could not be deleted: {exc}") from exc
