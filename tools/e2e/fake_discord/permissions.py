"""What a member may do in a channel, worked out as Discord documents it: the roles' permissions, then the
channel's overwrites, @everyone's first, then the roles' together, then the member's own."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .state import Channel, Server

ADMINISTRATOR = 1 << 3
MANAGE_CHANNELS = 1 << 4
ADD_REACTIONS = 1 << 6
VIEW_CHANNEL = 1 << 10
SEND_MESSAGES = 1 << 11
SEND_TTS_MESSAGES = 1 << 12
MANAGE_MESSAGES = 1 << 13
EMBED_LINKS = 1 << 14
ATTACH_FILES = 1 << 15
READ_MESSAGE_HISTORY = 1 << 16
MENTION_EVERYONE = 1 << 17
MANAGE_ROLES = 1 << 28
USE_APPLICATION_COMMANDS = 1 << 31

EVERYTHING = (1 << 53) - 1

#: What a bot may do where it writes to one member alone.
IN_DIRECT = VIEW_CHANNEL | SEND_MESSAGES | EMBED_LINKS | ATTACH_FILES | READ_MESSAGE_HISTORY | ADD_REACTIONS

ROLE, MEMBER = 0, 1


def on_server(server: Server, member_id: str) -> int:
    """What the member may do on the server itself, before any channel has its say."""
    if member_id == server.owner_id:
        return EVERYTHING
    held = server.roles[server.id].permissions
    for role_id in server.members[member_id].roles:
        held |= server.roles[role_id].permissions
    return EVERYTHING if held & ADMINISTRATOR else held


def in_channel(server: Server, member_id: str, channel: Channel) -> int:
    """What the member may do in *channel*. Who cannot see it can do nothing there, and who cannot write
    there cannot mention everyone, attach files or embed links. No role counts where two write to each other alone."""
    if channel.id not in server.channels:
        return IN_DIRECT
    held = on_server(server, member_id)
    if held == EVERYTHING:
        return held
    roles = set(server.members[member_id].roles)
    layers = (
        [each for each in channel.overwrites if each.type == ROLE and each.id == server.id],
        [each for each in channel.overwrites if each.type == ROLE and each.id in roles],
        [each for each in channel.overwrites if each.type == MEMBER and each.id == member_id],
    )
    for layer in layers:
        allow = deny = 0
        for overwrite in layer:
            allow |= overwrite.allow
            deny |= overwrite.deny
        held = held & ~deny | allow
    if not held & VIEW_CHANNEL:
        return 0
    if not held & SEND_MESSAGES:
        held &= ~(MENTION_EVERYONE | SEND_TTS_MESSAGES | ATTACH_FILES | EMBED_LINKS)
    return held
