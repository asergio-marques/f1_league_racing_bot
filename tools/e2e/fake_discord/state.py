"""What the fake Discord holds: one server, its members, roles, channels and messages, and the bot's application.

Each class gives its own payload, in the form Discord sends it.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from . import messages
from .messages import Attachment, Message

if TYPE_CHECKING:
    from .interactions import Interaction

#: The first millisecond of 2015, from which Discord counts the time an ID holds.
DISCORD_EPOCH_MS = 1420070400000

TEXT_CHANNEL, DIRECT, CATEGORY = 0, 1, 4

#: What @everyone may do: see, write, react, speak and use commands, and manage nothing, as on a new server.
EVERYONE_PERMISSIONS = 2222085186637376

#: What `00-base` step 1 gives the bot on the server itself, and what its invitation gives it to see and
#: write in the channels: View Channel, Send Messages, Embed Links, Attach Files, Read Message History,
#: Manage Messages, Manage Channels, Manage Roles and Mention @everyone, @here, and All Roles.
BOT_PERMISSIONS = 1 << 10 | 1 << 11 | 1 << 14 | 1 << 15 | 1 << 16 | 1 << 13 | 1 << 4 | 1 << 28 | 1 << 17


def made_at(id_: str) -> datetime:
    """When the ID *id_* was given out, as Discord reads it from the ID itself."""
    return datetime.fromtimestamp(((int(id_) >> 22) + DISCORD_EPOCH_MS) / 1000, UTC)


class Snowflakes:
    """Gives out Discord's IDs, each holding the real time it was made and higher than the last.

    The bot reads a message's age from its ID (Discord deletes in bulk no message older than 14 days), so a
    made-up number will not do.
    """

    def __init__(self, last: int = 0) -> None:
        self.last = last

    def next(self) -> str:
        made = (time.time_ns() // 1_000_000 - DISCORD_EPOCH_MS) << 22
        self.last = max(made, self.last + 1)
        return str(self.last)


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
class Overwrite:
    """What a channel allows or denies one role, or one member, whatever the server says."""

    id: str
    #: `permissions.ROLE` or `permissions.MEMBER`.
    type: int
    allow: int = 0
    deny: int = 0

    def payload(self) -> dict[str, Any]:
        return {"id": self.id, "type": self.type, "allow": str(self.allow), "deny": str(self.deny)}


@dataclass
class Channel:
    id: str
    name: str
    position: int
    type: int = TEXT_CHANNEL
    overwrites: list[Overwrite] = field(default_factory=list)
    #: The category it is in.
    parent_id: str | None = None

    def payload(self) -> dict[str, Any]:
        return {
            "id": self.id, "type": self.type, "name": self.name, "position": self.position,
            "permission_overwrites": [each.payload() for each in self.overwrites], "parent_id": self.parent_id,
            "topic": None, "nsfw": False, "last_message_id": None, "rate_limit_per_user": 0, "flags": 0,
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


#: What can become of a message. One the tester types is `TYPED`, and never `POSTED`, which is what the bot does.
POSTED, EDITED, DELETED, TYPED = "posted", "edited", "deleted", "typed"
#: And what the bot can do to it by a reaction.
MARKED, UNMARKED = "marked", "unmarked"
#: What the bot can do with a channel.
MADE, PERMITTED, REMOVED = "made", "permitted", "removed"


@dataclass(frozen=True)
class Happening:
    """One thing that became of a message, and what the message said once it had, or the emoji it was marked with. Or
    one that became of a channel, and the channel's name."""

    kind: str
    #: The message or the channel.
    subject: Message | Channel
    content: str

    @property
    def of_a_channel(self) -> bool:
        return isinstance(self.subject, Channel)


@dataclass
class State:
    """Everything the fake Discord holds. The tester owns the server and the bot's application."""

    ids: Snowflakes
    tester: User
    bot: User
    server: Server
    #: The bot's commands as last synced, by where they show: None everywhere, or a server's ID.
    commands: dict[str | None, list[dict[str, Any]]] = field(default_factory=dict)
    #: Every message that stands, by its ID, those only the tester sees among them.
    messages: dict[str, Message] = field(default_factory=dict)
    #: Where the bot writes to the tester alone, once it has: a channel of no server's.
    direct: Channel | None = None
    #: The files the tester gave a command while this server ran, by ID.
    given: dict[str, Attachment] = field(default_factory=dict)
    #: The host and port this server answers on, once it has started.
    address: str = ""
    #: Everything that became of any message, or that the bot did with a channel, while this server ran, in order.
    happenings: list[Happening] = field(default_factory=list)
    #: The channels deleted while this server ran, by ID, and the messages that stood in them and went with them.
    removed: dict[str, Channel] = field(default_factory=dict)
    went_along: dict[str, Message] = field(default_factory=dict)
    #: What the tester did with the bot while this server ran, by each one's token.
    interactions: dict[str, Interaction] = field(default_factory=dict)

    @property
    def application_id(self) -> str:
        """The bot's application, which has the bot user's ID, as every new one has."""
        return self.bot.id

    def channel(self, id_: str) -> Channel | None:
        """The channel *id_* that stands, one of the server's or the direct one."""
        return self.direct if self.direct is not None and self.direct.id == id_ else self.server.channels.get(id_)

    def file(self, id_: str) -> Attachment | None:
        """The file *id_*, of a command or of a message that stands."""
        return self.given.get(id_) or next(
            (each for message in self.messages.values() for each in message.attachments if each.id == id_), None,
        )

    def user(self, id_: str) -> User:
        return self.server.members[id_].user

    def happened(self, kind: str, message: Message, emoji: str | None = None) -> None:
        self.happenings.append(Happening(kind, message, message.content if emoji is None else emoji))

    def happened_to_channel(self, kind: str, channel: Channel) -> None:
        self.happenings.append(Happening(kind, channel, channel.name))

    def deleted(self, message: Message) -> bool:
        """Whether *message* has been deleted by itself, and not with its channel."""
        return message.id not in self.messages and message.id not in self.went_along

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


def add_role(state: State, name: str, *, mentionable: bool = False) -> Role:
    """Make a role, as its owner would: beneath the bot's own, which rises above it."""
    own = next(role for role in state.server.roles.values() if role.managed)
    role = Role(state.ids.next(), name, own.position, mentionable=mentionable)
    own.position += 1
    state.server.roles[role.id] = role
    return role


def add_channel(state: State, name: str, *, type_: int = TEXT_CHANNEL) -> Channel:
    channel = Channel(state.ids.next(), name, len(state.server.channels), type_)
    state.server.channels[channel.id] = channel
    return channel


def direct_channel(id_: str) -> Channel:
    """The channel in which the bot and the tester write to each other alone."""
    return Channel(id_, "direct messages", 0, DIRECT)


def remove_channel(state: State, channel: Channel) -> None:
    """Delete *channel*, and with it every message that stands in it."""
    del state.server.channels[channel.id]
    state.removed[channel.id] = channel
    for message in [each for each in state.messages.values() if each.channel_id == channel.id]:
        state.went_along[message.id] = state.messages.pop(message.id)
    for interaction in state.interactions.values():
        interaction.gone = interaction.gone or interaction.channel_id == channel.id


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


def saved(state: State) -> dict[str, Any]:
    """What a saved server keeps of *state*: everything that would still be there the next day, with its IDs. The
    replies only the tester sees are left out, as Discord forgets them when it is reloaded."""
    return {
        "last_id": state.ids.last, "tester": state.tester.id, "bot": state.bot.id, "server": asdict(state.server),
        "commands": [[place, commands] for place, commands in state.commands.items()],
        "direct": None if state.direct is None else state.direct.id,
        "messages": [messages.saved(each) for each in state.messages.values() if not each.private],
    }


def opened(held: dict[str, Any]) -> State:
    """The state `saved` made *held* of."""
    server = Server(**held["server"])
    server.members = {
        id_: Member(**{**each, "user": User(**each["user"])}) for id_, each in held["server"]["members"].items()
    }
    server.roles = {id_: Role(**each) for id_, each in held["server"]["roles"].items()}
    server.channels = {
        id_: Channel(**{**each, "overwrites": [Overwrite(**overwrite) for overwrite in each["overwrites"]]})
        for id_, each in held["server"]["channels"].items()
    }
    return State(
        Snowflakes(held["last_id"]), server.members[held["tester"]].user, server.members[held["bot"]].user, server,
        commands=dict(held["commands"]),
        messages={each["id"]: messages.opened(each) for each in held["messages"]},
        direct=None if held["direct"] is None else direct_channel(held["direct"]),
    )
