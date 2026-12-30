"""What the fake Discord holds: one server, its members, roles and channels, and the bot's application.

Each class gives its own payload, in the form Discord sends it.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

#: The first millisecond of 2015, from which Discord counts the time an ID holds.
DISCORD_EPOCH_MS = 1420070400000

TEXT_CHANNEL = 0

#: What @everyone may do: see, write, react, speak and use commands, and manage nothing, as on a new server.
EVERYONE_PERMISSIONS = 2222085186637376

#: What `00-base` step 1 gives the bot on the server itself, and what its invitation gives it to see and
#: write in the channels: View Channel, Send Messages, Embed Links, Attach Files, Read Message History,
#: Manage Messages, Manage Channels and Manage Roles.
BOT_PERMISSIONS = 1 << 10 | 1 << 11 | 1 << 14 | 1 << 15 | 1 << 16 | 1 << 13 | 1 << 4 | 1 << 28


class Snowflakes:
    """Gives out Discord's IDs, each holding the real time it was made and higher than the last.

    The bot reads a message's age from its ID (Discord deletes in bulk no message older than 14 days), so a
    made-up number will not do.
    """

    def __init__(self) -> None:
        self._last = 0

    def next(self) -> str:
        made = (time.time_ns() // 1_000_000 - DISCORD_EPOCH_MS) << 22
        self._last = max(made, self._last + 1)
        return str(self._last)


@dataclass
class User:
    id: str
    username: str
    display_name: str | None = None
    #: An account has none any more, and says "0". A bot still has one, which the bot's own log shows.
    discriminator: str = "0"
    bot: bool = False

    def payload(self) -> dict[str, Any]:
        return {
            "id": self.id, "username": self.username, "global_name": self.display_name,
            "discriminator": self.discriminator, "avatar": None, "bot": self.bot, "public_flags": 0,
        }


@dataclass
class Member:
    user: User
    joined_at: str
    roles: list[str] = field(default_factory=list)

    def payload(self) -> dict[str, Any]:
        return {
            "user": self.user.payload(), "nick": None, "avatar": None, "roles": list(self.roles),
            "joined_at": self.joined_at, "premium_since": None, "deaf": False, "mute": False,
            "flags": 0, "pending": False, "communication_disabled_until": None,
        }


@dataclass
class Role:
    id: str
    name: str
    position: int
    permissions: int = 0
    mentionable: bool = False
    #: Whether Discord made it for a bot, so that nobody can grant it.
    managed: bool = False

    def payload(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name, "position": self.position,
            "permissions": str(self.permissions), "mentionable": self.mentionable, "managed": self.managed,
            "color": 0, "colors": {"primary_color": 0, "secondary_color": None, "tertiary_color": None},
            "hoist": False, "icon": None, "unicode_emoji": None, "flags": 0,
        }


@dataclass
class Channel:
    id: str
    name: str
    position: int
    type: int = TEXT_CHANNEL

    def payload(self) -> dict[str, Any]:
        return {
            "id": self.id, "type": self.type, "name": self.name, "position": self.position,
            "permission_overwrites": [], "parent_id": None, "topic": None, "nsfw": False,
            "last_message_id": None, "rate_limit_per_user": 0, "flags": 0,
        }


@dataclass
class Server:
    """The league's Discord server. Its `@everyone` role has the server's own ID, as on Discord."""

    id: str
    name: str
    owner_id: str
    members: dict[str, Member] = field(default_factory=dict)
    roles: dict[str, Role] = field(default_factory=dict)
    channels: dict[str, Channel] = field(default_factory=dict)

    def payload(self, *, seen_by: str, large_threshold: int) -> dict[str, Any]:
        """The server as Discord first tells a bot of it, *seen_by* being the bot's user ID.

        The one member it holds is the bot itself: Discord sends the rest only to a bot that receives
        presences, which this one does not, so the bot has to ask for them.
        """
        me = self.members[seen_by]
        return {
            "id": self.id, "name": self.name, "owner_id": self.owner_id, "unavailable": False,
            "joined_at": me.joined_at, "member_count": len(self.members),
            "large": len(self.members) >= large_threshold, "members": [me.payload()],
            "roles": [role.payload() for role in self.roles.values()],
            "channels": [channel.payload() for channel in self.channels.values()],
            "threads": [], "presences": [], "voice_states": [], "stage_instances": [],
            "guild_scheduled_events": [], "soundboard_sounds": [], "emojis": [], "stickers": [],
            "features": [], "icon": None, "splash": None, "discovery_splash": None, "banner": None,
            "description": None, "vanity_url_code": None, "application_id": None,
            "afk_channel_id": None, "afk_timeout": 300, "system_channel_id": None,
            "system_channel_flags": 0, "rules_channel_id": None, "public_updates_channel_id": None,
            "safety_alerts_channel_id": None, "verification_level": 0, "default_message_notifications": 1,
            "explicit_content_filter": 0, "mfa_level": 0, "nsfw_level": 0, "premium_tier": 0,
            "premium_subscription_count": 0, "premium_progress_bar_enabled": False,
            "preferred_locale": "en-US", "max_members": 500000, "max_video_channel_users": 25,
        }


@dataclass
class State:
    """Everything the fake Discord holds. The tester owns the server and the bot's application."""

    ids: Snowflakes
    tester: User
    bot: User
    server: Server
    #: The bot's commands as last synced, by where they show: None everywhere, or a server's ID.
    commands: dict[str | None, list[dict[str, Any]]] = field(default_factory=dict)

    @property
    def application_id(self) -> str:
        """The bot's application, which has the bot user's ID, as every new one has."""
        return self.bot.id

    def sync_commands(self, commands: list[dict[str, Any]], *, server_id: str | None) -> list[dict[str, Any]]:
        """Make *commands* the whole of what shows everywhere, or on the server *server_id* alone, and give
        them as Discord then holds them. One that was there already, by its name, keeps its ID."""
        held = {command["name"]: command["id"] for command in self.commands.get(server_id, [])}
        synced = [
            {
                "options": [], **command, "id": held.get(command["name"]) or self.ids.next(),
                "application_id": self.application_id, "version": self.ids.next(),
                **({"guild_id": server_id} if server_id else {}),
            }
            for command in commands
        ]
        self.commands[server_id] = synced
        return synced


def new_state() -> State:
    """A server as it stands when a bot has just been invited: its owner, the bot with a role of its own,
    and one channel. A spec's script makes the rest."""
    ids = Snowflakes()
    now = datetime.now(UTC).isoformat()
    tester = User(ids.next(), "tester", "Tester")
    bot = User(ids.next(), "League Bot", discriminator="0001", bot=True)
    server = Server(ids.next(), "End-to-end", owner_id=tester.id)
    everyone = Role(server.id, "@everyone", 0, EVERYONE_PERMISSIONS)
    own = Role(ids.next(), "League Bot", 1, BOT_PERMISSIONS, managed=True)
    general = Channel(ids.next(), "general", 0)
    server.roles = {role.id: role for role in (everyone, own)}
    server.channels = {general.id: general}
    server.members = {tester.id: Member(tester, now), bot.id: Member(bot, now, [own.id])}
    return State(ids, tester, bot, server)
