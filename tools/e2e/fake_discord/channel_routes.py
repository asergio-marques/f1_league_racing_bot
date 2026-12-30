"""The requests about the server's channels, their messages and the server's members."""
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from . import permissions
from .messages import SILENT, Message, Upload, write
from .permissions import IN_DIRECT, in_channel, on_server
from .refusals import (
    Errors, Refusal, Unknown, missing_access, missing_permissions, only, unknown_channel, unknown_message,
)
from .routes import DIRECT_MESSAGES, GUILD_MESSAGE_REACTIONS, GUILD_MESSAGES, GUILDS, NO_CONTENT, Asked, Route
from .state import (
    CATEGORY, DELETED, EDITED, MADE, MARKED, PERMITTED, POSTED, REMOVED, TEXT_CHANNEL, TYPED, UNMARKED, Channel, Overwrite,
    State, direct_channel, made_at, remove_channel,
)

#: Discord deletes no message older than this in bulk.
TOO_OLD = timedelta(days=14)
#: The emoji the bot reacts with. Discord knows many more, and refuses a text that is none.
EMOJI = ("⏳",)
#: On a server, its categories counted, and in one category.
MOST_CHANNELS, MOST_IN_A_CATEGORY = 500, 50


def _channel(asked: Asked) -> tuple[Channel, int]:
    """The channel asked for, and what the bot may do in it: at the least, see it."""
    channel = asked.state.channel(asked.path["channel_id"])
    if channel is None:
        raise unknown_channel()
    if channel is asked.state.direct:
        return channel, IN_DIRECT
    may = in_channel(asked.state.server, asked.state.bot.id, channel)
    if not may & permissions.VIEW_CHANNEL:
        raise missing_access()
    return channel, may


def _message(asked: Asked, channel: Channel) -> Message:
    message = asked.state.messages.get(asked.path["message_id"])
    if message is None or message.channel_id != channel.id or message.private:
        raise unknown_message()
    return message


def _read(asked: Asked) -> Any:
    channel, may = _channel(asked)
    if not may & permissions.READ_MESSAGE_HISTORY:
        raise missing_permissions()
    message = _message(asked, channel)
    if message.author_id != asked.state.bot.id:
        raise Unknown("it reads back a message that is not its own")
    return message.payload(asked.state)


def _history(asked: Asked) -> Any:
    """The messages that stand in a channel, the newest first, no more than asked for, and all of them older than the
    one named where one is. A bot that may not read the history is given none, and is not refused."""
    channel, may = _channel(asked)
    try:
        most = int(asked.query.get("limit", "50"))
    except ValueError:
        most = 0
    if not 1 <= most <= 100:
        errors = Errors()
        errors.add(("limit",), "NUMBER_TYPE_MAX", "int value should be between 1 and 100.")
        errors.raise_any()
    if not may & permissions.READ_MESSAGE_HISTORY:
        return []
    before = asked.query.get("before")
    held = [
        each for each in asked.state.messages.values()
        if each.channel_id == channel.id and not each.private and (before is None or int(each.id) < int(before))
    ]
    held.sort(key=lambda each: int(each.id), reverse=True)
    return [each.payload(asked.state) for each in held[:most]]


def _open_direct(asked: Asked) -> Any:
    """Open the channel in which the bot writes to one user alone: the same one each time."""
    only(asked.body, {"recipient_id"}, "the direct channel")
    state = asked.state
    if str(asked.body["recipient_id"]) != state.tester.id:
        raise Unknown(f"it writes to {asked.body['recipient_id']} alone, who is not the tester")
    if state.direct is None:
        state.direct = direct_channel(state.ids.next())
    return {
        "id": state.direct.id, "type": state.direct.type, "last_message_id": None, "flags": 0,
        "recipients": [state.tester.payload()],
    }


def _where(state: State, channel: Channel) -> tuple[dict[str, Any], int]:
    """What an event about a message in *channel* says of its server, and the intent that covers it."""
    return ({}, DIRECT_MESSAGES) if channel is state.direct else ({"guild_id": state.server.id}, GUILD_MESSAGES)


def told(state: State, message: Message) -> dict[str, Any]:
    """*message* as an event tells of it: with its server, and its author as a member there, where it is on one."""
    if state.direct is not None and message.channel_id == state.direct.id:
        return message.payload(state)
    member = state.server.members[message.author_id].payload()
    del member["user"]
    return {**message.payload(state), "guild_id": state.server.id, "member": member}


def _post(asked: Asked) -> Any:
    channel, may = _channel(asked)
    if not may & permissions.SEND_MESSAGES or (asked.files and not may & permissions.ATTACH_FILES):
        raise missing_permissions()
    flags = asked.body.get("flags") or 0
    if flags & ~SILENT:
        raise Unknown(f"a post in a channel has flags this server does not know: {flags}")
    state = asked.state
    message = Message(state.ids.next(), channel.id, state.bot.id, flags=flags, created_at=datetime.now(UTC).isoformat())
    write(state, message, channel, asked.body, asked.files, new=True)
    state.messages[message.id] = message
    state.happened(POSTED, message)
    asked.tell("MESSAGE_CREATE", told(state, message), _where(state, channel)[1])
    return message.payload(state)


def type_message(
    state: State, channel: Channel, text: str, files: list[Upload],
) -> tuple[Message, dict[str, Any]]:
    """A message the tester types in *channel*, with *files* attached, and the event that tells the bot of it. Raises a
    refusal of Discord's, and types nothing, where it takes no such message."""
    may = in_channel(state.server, state.tester.id, channel)
    if not may & permissions.VIEW_CHANNEL or not may & permissions.SEND_MESSAGES:
        raise missing_permissions()
    message = Message(state.ids.next(), channel.id, state.tester.id, created_at=datetime.now(UTC).isoformat())
    write(state, message, channel, {"content": text}, files, new=True)
    state.messages[message.id] = message
    state.happened(TYPED, message)
    return message, told(state, message)


def _edit(asked: Asked) -> Any:
    channel, _may = _channel(asked)
    message = _message(asked, channel)
    if message.author_id != asked.state.bot.id:
        raise Refusal(403, 50005, "Cannot edit a message authored by another user")
    write(asked.state, message, channel, asked.body, asked.files)
    message.edited_at = datetime.now(UTC).isoformat()
    asked.state.happened(EDITED, message)
    asked.tell("MESSAGE_UPDATE", told(asked.state, message), _where(asked.state, channel)[1])
    return message.payload(asked.state)


def _delete(asked: Asked) -> Any:
    channel, may = _channel(asked)
    message = _message(asked, channel)
    if message.author_id != asked.state.bot.id and not may & permissions.MANAGE_MESSAGES:
        raise missing_permissions()
    _take_down(asked.state, message)
    server, intent = _where(asked.state, channel)
    asked.tell("MESSAGE_DELETE", {"id": message.id, "channel_id": channel.id, **server}, intent)
    return NO_CONTENT


def _delete_several(asked: Asked) -> Any:
    channel, may = _channel(asked)
    if not may & permissions.MANAGE_MESSAGES:
        raise missing_permissions()
    only(asked.body, {"messages"}, "the deletion")
    ids = [str(each) for each in asked.body["messages"]]
    if not 2 <= len(ids) <= 100:
        raise Refusal(400, 50016, "Provided too few or too many messages to delete.")
    if len(set(ids)) != len(ids):
        errors = Errors()
        errors.add(("messages",), "SET_TYPE_ALREADY_CONTAINS_VALUE", "The set already contains this value")
        errors.raise_any()
    if any(datetime.now(UTC) - made_at(each) > TOO_OLD for each in ids):
        raise Refusal(400, 50034, "A message provided was too old to bulk delete")
    standing = (asked.state.messages.get(each) for each in ids)
    found = [each for each in standing if each is not None and each.channel_id == channel.id and not each.private]
    for message in found:
        _take_down(asked.state, message)
    if found:
        asked.tell("MESSAGE_DELETE_BULK", {
            "ids": [each.id for each in found], "channel_id": channel.id, "guild_id": asked.state.server.id,
        }, GUILD_MESSAGES)
    return NO_CONTENT


def _take_down(state: State, message: Message) -> None:
    del state.messages[message.id]
    state.happened(DELETED, message)


def _mark(asked: Asked) -> Any:
    """React to a message. The permission to add a reaction is needed only where nobody has reacted with it yet."""
    channel, may = _channel(asked)
    message, emoji = _message(asked, channel), _emoji(asked)
    who = message.reactions.get(emoji, [])
    if not may & permissions.READ_MESSAGE_HISTORY or (not who and not may & permissions.ADD_REACTIONS):
        raise missing_permissions()
    me = asked.state.bot.id
    if me in who:
        raise Unknown(f"it reacts twice to one message with {emoji}")
    message.reactions[emoji] = [*who, me]
    asked.state.happened(MARKED, message, emoji)
    member = asked.state.server.members[me].payload()
    asked.tell("MESSAGE_REACTION_ADD", {
        **_reaction(asked, message, emoji), "member": member, "message_author_id": message.author_id, "burst_colors": [],
    }, GUILD_MESSAGE_REACTIONS)
    return NO_CONTENT


def _unmark(asked: Asked) -> Any:
    """Take the bot's own reaction off a message."""
    channel, _may = _channel(asked)
    message, emoji = _message(asked, channel), _emoji(asked)
    me = asked.state.bot.id
    if me not in message.reactions.get(emoji, []):
        raise Unknown(f"it takes off a reaction it never gave, {emoji}")
    message.reactions[emoji].remove(me)
    if not message.reactions[emoji]:
        del message.reactions[emoji]
    asked.state.happened(UNMARKED, message, emoji)
    asked.tell("MESSAGE_REACTION_REMOVE", _reaction(asked, message, emoji), GUILD_MESSAGE_REACTIONS)
    return NO_CONTENT


def _emoji(asked: Asked) -> str:
    emoji = asked.path["emoji"]
    if emoji not in EMOJI:
        raise Unknown(f"it reacts with {emoji!r}, which this server does not know for an emoji")
    return emoji


def _reaction(asked: Asked, message: Message, emoji: str) -> dict[str, Any]:
    """What an event tells of a reaction of the bot's."""
    return {
        "user_id": asked.state.bot.id, "channel_id": message.channel_id, "message_id": message.id,
        "guild_id": asked.state.server.id, "emoji": {"id": None, "name": emoji}, "burst": False, "type": 0,
    }


def _look_up(asked: Asked) -> Any:
    channel, _may = _channel(asked)
    return {**channel.payload(), "guild_id": asked.state.server.id}


def _change(asked: Asked) -> Any:
    """Replace who may do what in a channel, the one change to a channel known here."""
    channel, may = _channel(asked)
    only(asked.body, {"permission_overwrites"}, "the change to the channel")
    if not may & permissions.MANAGE_CHANNELS or not may & permissions.MANAGE_ROLES:
        raise missing_permissions()
    overwrites = _overwrites(asked.state, asked.body["permission_overwrites"] or [])
    _check_handed_out(asked.state, channel, overwrites)
    return _permit(asked, channel, overwrites)


def _check_handed_out(state: State, channel: Channel, overwrites: list[Overwrite]) -> None:
    """The bot can hand out only what it has on the server, unless the channel itself lets it manage permissions."""
    me = state.bot.id
    mine = {me, *state.server.members[me].roles}
    if not any(each.id in mine and each.allow & permissions.MANAGE_ROLES for each in channel.overwrites):
        has = on_server(state.server, me)
        if any((each.allow | each.deny) & ~has for each in overwrites):
            raise missing_permissions()


def _permit(asked: Asked, channel: Channel, overwrites: list[Overwrite]) -> dict[str, Any]:
    state = asked.state
    channel.overwrites = overwrites
    state.happened_to_channel(PERMITTED, channel)
    payload = {**channel.payload(), "guild_id": state.server.id}
    asked.tell("CHANNEL_UPDATE", payload, GUILDS)
    return payload


def _permit_one(asked: Asked) -> Any:
    """Set what a channel allows and denies one role or one member, in place of what it did."""
    channel, may = _channel(asked)
    only(asked.body, {"id", "type", "allow", "deny"}, "the permissions of one role or member")
    if not may & permissions.MANAGE_ROLES:
        raise missing_permissions()
    (one,) = _overwrites(asked.state, [{**asked.body, "id": asked.path["target_id"]}])
    _check_handed_out(asked.state, channel, [one])
    at = next((at for at, each in enumerate(channel.overwrites) if each.id == one.id), len(channel.overwrites))
    _permit(asked, channel, [*channel.overwrites[:at], one, *channel.overwrites[at + 1:]])
    return NO_CONTENT


def _permit_no_more(asked: Asked) -> Any:
    """Take away what a channel allows and denies one role or one member."""
    channel, may = _channel(asked)
    if not may & permissions.MANAGE_ROLES:
        raise missing_permissions()
    left = [each for each in channel.overwrites if each.id != asked.path["target_id"]]
    if len(left) == len(channel.overwrites):
        raise Unknown(f"it takes away permissions that #{channel.name} does not set")
    _permit(asked, channel, left)
    return NO_CONTENT


def _overwrites(state: State, given: list[dict[str, Any]]) -> list[Overwrite]:
    overwrites = []
    for each in given:
        only(each, {"id", "type", "allow", "deny"}, "an overwrite")
        overwrite = Overwrite(str(each["id"]), each["type"], int(each["allow"]), int(each["deny"]))
        known = state.server.roles if overwrite.type == permissions.ROLE else state.server.members
        if overwrite.id not in known:
            raise Unknown(f"it sets the permissions of {overwrite.id}, which is no role and no member of the server")
        overwrites.append(overwrite)
    return overwrites


def _make(asked: Asked) -> Any:
    """Make a text channel, in a category or in none."""
    state = asked.state
    if asked.path["server_id"] != state.server.id:
        raise missing_access()
    only(asked.body, {"type", "name", "parent_id", "permission_overwrites"}, "the new channel")
    has = on_server(state.server, state.bot.id)
    if not has & permissions.MANAGE_CHANNELS:
        raise missing_permissions()
    if asked.body["type"] != TEXT_CHANNEL:
        raise Unknown(f"it makes a channel of the kind {asked.body['type']}")
    name, parent_id = asked.body["name"], asked.body.get("parent_id")
    errors = Errors()
    errors.length(("name",), name, 1, 100)
    errors.raise_any()
    if not re.fullmatch(r"[a-z0-9_-]+", name.lower()):
        raise Unknown(f"it calls a channel {name!r}, and this server does not know what Discord makes of that")
    channels = state.server.channels
    if len(channels) >= MOST_CHANNELS:
        raise Refusal(400, 30013, f"Maximum number of guild channels reached ({MOST_CHANNELS})")
    if parent_id is not None:
        parent_id = str(parent_id)
        if parent_id not in channels or channels[parent_id].type != CATEGORY:
            errors.add(("parent_id",), "CHANNEL_PARENT_INVALID", "Category does not exist")
        elif sum(each.parent_id == parent_id for each in channels.values()) >= MOST_IN_A_CATEGORY:
            errors.add(("parent_id",), "CHANNEL_PARENT_MAX_CHANNELS",
                       f"Maximum number of channels in category reached ({MOST_IN_A_CATEGORY})")
        errors.raise_any()
    overwrites = _overwrites(state, asked.body.get("permission_overwrites") or [])
    # The bot can hand out only what it has on the server, and the right to manage permissions only as administrator.
    if any(
        (each.allow | each.deny) & ~has or ((each.allow | each.deny) & permissions.MANAGE_ROLES and has != permissions.EVERYTHING)
        for each in overwrites
    ):
        raise missing_permissions()
    # Discord writes the name of a text channel in small letters.
    channel = Channel(state.ids.next(), name.lower(), len(channels), overwrites=overwrites, parent_id=parent_id)
    channels[channel.id] = channel
    state.happened_to_channel(MADE, channel)
    payload = {**channel.payload(), "guild_id": state.server.id}
    if in_channel(state.server, state.bot.id, channel):
        asked.tell("CHANNEL_CREATE", payload, GUILDS)
    return payload


def _remove(asked: Asked) -> Any:
    """Delete a channel, and with it every message that stands in it."""
    channel, may = _channel(asked)
    if not may & permissions.MANAGE_CHANNELS:
        raise missing_permissions()
    if channel.type != TEXT_CHANNEL:
        raise Unknown(f"it deletes a channel of the kind {channel.type}")
    state = asked.state
    remove_channel(state, channel)
    state.happened_to_channel(REMOVED, channel)
    payload = {**channel.payload(), "guild_id": state.server.id}
    asked.tell("CHANNEL_DELETE", payload, GUILDS)
    return payload


def _member(asked: Asked) -> Any:
    if asked.path["server_id"] != asked.state.server.id:
        raise missing_access()
    member = asked.state.server.members.get(asked.path["user_id"])
    if member is None:
        # The one account outside the server that this one knows of is none: a fake driver's.
        raise Refusal(404, 10013, "Unknown User")
    return member.payload()


ROUTES = (
    Route("GET", "/channels/{channel_id}", _look_up),
    Route("PATCH", "/channels/{channel_id}", _change, takes_body=True),
    Route("DELETE", "/channels/{channel_id}", _remove),
    Route("PUT", "/channels/{channel_id}/permissions/{target_id}", _permit_one, takes_body=True),
    Route("DELETE", "/channels/{channel_id}/permissions/{target_id}", _permit_no_more),
    Route("POST", "/guilds/{server_id}/channels", _make, takes_body=True),
    Route("POST", "/users/@me/channels", _open_direct, takes_body=True),
    Route("GET", "/channels/{channel_id}/messages", _history, query=frozenset({"limit", "before"})),
    Route("GET", "/channels/{channel_id}/messages/{message_id}", _read),
    Route("POST", "/channels/{channel_id}/messages", _post, takes_body=True),
    Route("PATCH", "/channels/{channel_id}/messages/{message_id}", _edit, takes_body=True),
    Route("DELETE", "/channels/{channel_id}/messages/{message_id}", _delete),
    Route("POST", "/channels/{channel_id}/messages/bulk-delete", _delete_several, takes_body=True),
    Route("PUT", "/channels/{channel_id}/messages/{message_id}/reactions/{emoji}/@me", _mark),
    Route("DELETE", "/channels/{channel_id}/messages/{message_id}/reactions/{emoji}/@me", _unmark),
    Route("GET", "/guilds/{server_id}/members/{user_id}", _member),
)
