"""Messages: what a bot may put in one, what Discord refuses, and whom it notifies.

The limits and the permissions are those of Discord's documentation, "Message", "Component Reference" and
"Uploading Files". Discord does not document what it answers to a file sent without Attach Files; this server
refuses it for the missing permission, as it refuses a message sent without Send Messages. Nor does it document
what becomes of an embed sent without Embed Links, which is therefore not known here.

Of an embed, a title, a colour and fields are known. Replies, stickers and Discord's newer layouts are not.
"""
from __future__ import annotations

import re
import struct
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any

from .permissions import EMBED_LINKS, MENTION_EVERYONE, in_channel
from .refusals import Errors, Refusal, Unknown, only

if TYPE_CHECKING:
    from .state import Channel, State

MOST_CONTENT = 2000
MOST_FILES = 10
#: For a file, and for the whole request.
MOST_FILE_BYTES = 20 * 1024 * 1024
MOST_REQUEST_BYTES = 25 * 1024 * 1024
#: Where a file that came with a message or a command can be had, by its ID and its name.
FILES = "/attachments"
MOST_ROWS = MOST_BUTTONS = 5
#: In a menu to choose from.
MOST_OPTIONS = 25
MOST_EMBEDS = 10
MOST_EMBED_FIELDS = 25
MOST_EMBED_TITLE = MOST_EMBED_NAME = 256
MOST_EMBED_VALUE = 1024
#: In all the embeds of a message together.
MOST_EMBED_TEXT = 6000

EPHEMERAL, LOADING = 1 << 6, 1 << 7
#: The flag of a message that sets off no notification on anybody's device. A bot may give it to a new message.
SILENT = 1 << 12

ROW, BUTTON, MENU = 1, 2, 3
LINK = 5

_FIELDS = {
    "content", "tts", "nonce", "enforce_nonce", "embeds", "components", "attachments", "allowed_mentions", "flags",
}
_MENTIONS = {"users": re.compile(r"<@!?(\d+)>"), "roles": re.compile(r"<@&(\d+)>")}


@dataclass
class Upload:
    """A file as a request carries it."""

    filename: str
    content_type: str
    data: bytes


@dataclass
class Attachment:
    id: str
    filename: str
    content_type: str
    size: int
    #: Where it is a PNG.
    width: int | None = None
    height: int | None = None
    #: The file itself, which a saved server does not keep.
    data: bytes = field(default=b"", repr=False)

    def payload(self, server: str) -> dict[str, Any]:
        """The file as the bot is told of it, which can be had from the fake *server*, by its host and port."""
        address = f"http://{server}{FILES}/{self.id}/{self.filename}"
        return {
            "id": self.id, "filename": self.filename, "content_type": self.content_type, "size": self.size,
            "url": address, "proxy_url": address, "width": self.width, "height": self.height,
        }


@dataclass
class Message:
    id: str
    channel_id: str
    author_id: str
    content: str = ""
    components: list[dict[str, Any]] = field(default_factory=list)
    attachments: list[Attachment] = field(default_factory=list)
    embeds: list[dict[str, Any]] = field(default_factory=list)
    flags: int = 0
    #: Those named in the text whom the message was allowed to notify, and the roles.
    mentions: list[str] = field(default_factory=list)
    mention_roles: list[str] = field(default_factory=list)
    #: The roles and members it was to notify as it was posted, whoever is on no account among them, a fake driver, and
    #: those of them it did notify: Discord lets a bot notify a role only where anyone may, or where the bot may mention
    #: all roles. An edit notifies nobody.
    to_notify: list[str] = field(default_factory=list)
    pings: list[str] = field(default_factory=list)
    created_at: str = ""
    edited_at: str | None = None
    #: Who has reacted to it with each emoji.
    reactions: dict[str, list[str]] = field(default_factory=dict)

    @property
    def private(self) -> bool:
        """Whether only the member it answers can see it."""
        return bool(self.flags & EPHEMERAL)

    @property
    def silent(self) -> bool:
        """Whether it was posted so that nobody's device notifies them of it."""
        return bool(self.flags & SILENT)

    @property
    def loading(self) -> bool:
        """Whether it still says that the bot is thinking."""
        return bool(self.flags & LOADING)

    def payload(self, state: State) -> dict[str, Any]:
        return {
            "id": self.id, "channel_id": self.channel_id, "type": 0, "content": self.content,
            "author": state.user(self.author_id).payload(), "embeds": self.embeds, "components": self.components,
            "attachments": [each.payload(state.address) for each in self.attachments], "flags": self.flags,
            "mentions": [state.user(each).payload() for each in self.mentions],
            "mention_roles": list(self.mention_roles), "mention_everyone": False, "pinned": False, "tts": False,
            "timestamp": self.created_at, "edited_timestamp": self.edited_at,
            **({"reactions": [
                {
                    "emoji": {"id": None, "name": emoji}, "count": len(who), "me": state.bot.id in who, "me_burst": False,
                    "count_details": {"burst": 0, "normal": len(who)}, "burst_colors": [],
                } for emoji, who in self.reactions.items()
            ]} if self.reactions else {}),
        }


def write(
    state: State, message: Message, channel: Channel, body: dict[str, Any], files: list[Upload], *,
    webhook: bool = False, new: bool = False,
) -> None:
    """Put into *message* what *body* and *files* hold, or refuse it as Discord does and change nothing.

    A field the body leaves out stays as it is. A *webhook* message, which every reply to an interaction is,
    notifies only the users it names unless it says otherwise. Only a *new* message notifies anybody.
    """
    only(body, _FIELDS, "the message")
    if body.get("tts"):
        raise Unknown("the message is to be read aloud, which this server does not know")
    if (body.get("flags") or 0) & ~(EPHEMERAL | message.flags & SILENT):
        raise Unknown(f"the message has flags this server does not know: {body['flags']}")
    if sum(len(each.data) for each in files) > MOST_REQUEST_BYTES or any(
        len(each.data) > MOST_FILE_BYTES for each in files
    ):
        raise Refusal(413, 40005, "Request entity too large")

    errors = Errors()
    content = (body["content"] or "") if "content" in body else message.content
    if len(content) > MOST_CONTENT:
        errors.add(("content",), "BASE_TYPE_MAX_LENGTH", f"Must be {MOST_CONTENT} or fewer in length.")
    components = message.components
    if "components" in body:
        components = _components(body["components"] or [], errors)
    attachments = _attachments(state, message, body, files)
    if len(attachments) > MOST_FILES:
        errors.add(("attachments",), "BASE_TYPE_MAX_LENGTH", f"Must be {MOST_FILES} or fewer in length.")
    embeds = message.embeds
    if "embeds" in body:
        embeds = _embeds(body["embeds"] or [], errors)
        if embeds and not in_channel(state.server, message.author_id, channel) & EMBED_LINKS:
            raise Unknown("the bot sends an embed where it may not embed links, and Discord does not say what comes of it")
    allowed = _allowed(body.get("allowed_mentions"), webhook, errors)
    errors.raise_any()
    if not content.strip() and not components and not attachments and not embeds:
        raise Refusal(400, 50006, "Cannot send an empty message")

    message.content, message.components, message.attachments = content, components, attachments
    message.embeds = embeds
    message.flags &= ~LOADING
    if "content" in body:
        named = {kind: list(dict.fromkeys(mention.findall(content))) for kind, mention in _MENTIONS.items()}
        asked = [each for each in named["users"] if allowed("users", each)]
        users = [each for each in asked if each in state.server.members]
        roles = [each for each in named["roles"] if each in state.server.roles and allowed("roles", each)]
        may_ping_all = in_channel(state.server, message.author_id, channel) & MENTION_EVERYONE
        message.mentions, message.mention_roles = users, roles
        if new:
            # A bot is not notified, its own messages least of all, and a private reply notifies nobody.
            message.to_notify = [] if message.private else [
                *roles, *(each for each in asked if each not in users or not state.user(each).bot),
            ]
            message.pings = [
                each for each in message.to_notify
                if each in users or each in roles and (state.server.roles[each].mentionable or may_ping_all)
            ]
        if re.search(r"@(everyone|here)\b", content) and allowed("everyone", ""):
            raise Unknown("the message may notify everyone, which this server does not know")


def _allowed(asked: dict[str, Any] | None, webhook: bool, errors: Errors) -> Any:
    """Whether a message may notify the one of a kind that is asked about."""
    if asked is None:
        return lambda kind, _id: kind == "users" or not webhook
    only(asked, {"parse", "users", "roles", "replied_user"}, "allowed_mentions")
    parse = asked.get("parse") or []
    for kind in ("users", "roles"):
        if kind in parse and asked.get(kind):
            errors.add(("allowed_mentions",), "MESSAGE_ALLOWED_MENTIONS_PARSE_EXCLUSIVE",
                       f'parse:["{kind}"] and {kind}: [ids...] are mutually exclusive.')
    given = {kind: {str(each) for each in asked.get(kind) or []} for kind in ("users", "roles")}
    return lambda kind, id_: kind in parse or id_ in given.get(kind, ())


def _attachments(state: State, message: Message, body: dict[str, Any], files: list[Upload]) -> list[Attachment]:
    """The message's files once *body* is through: those it keeps, and the new ones after them."""
    kept = message.attachments
    if "attachments" in body:
        # One of the request's own files is listed here by its place among them, and one kept by its ID.
        for each in body["attachments"]:
            only(each, {"id", "filename", "description"}, "an attachment")
        ids = {str(each["id"]) for each in body["attachments"]}
        kept = [each for each in kept if each.id in ids]
    return [*kept, *(
        Attachment(state.ids.next(), each.filename, each.content_type, len(each.data), *png_size(each.data), each.data)
        for each in files
    )]


def _embeds(given: list[dict[str, Any]], errors: Errors) -> list[dict[str, Any]]:
    """The embeds of a message, as Discord gives them back: without the spaces a text begins or ends with, which
    count towards none of its limits either."""
    if len(given) > MOST_EMBEDS:
        errors.add(("embeds",), "BASE_TYPE_MAX_LENGTH", f"Must be {MOST_EMBEDS} or fewer in length.")
    made = []
    characters = 0
    for at, embed in enumerate(given):
        only(embed, {"type", "title", "color", "fields", "flags"}, "an embed")
        if embed.get("flags"):
            raise Unknown(f"the message has an embed with the flags {embed['flags']}")
        if embed.get("type", "rich") != "rich":
            raise Unknown(f"the message has an embed of the type {embed['type']}")
        fields = []
        if len(embed.get("fields") or []) > MOST_EMBED_FIELDS:
            errors.add(("embeds", at, "fields"), "BASE_TYPE_MAX_LENGTH", f"Must be {MOST_EMBED_FIELDS} or fewer in length.")
        title = (embed.get("title") or "").strip()
        if len(title) > MOST_EMBED_TITLE:
            errors.add(("embeds", at, "title"), "BASE_TYPE_MAX_LENGTH", f"Must be {MOST_EMBED_TITLE} or fewer in length.")
        characters += len(title)
        for index, each in enumerate(embed.get("fields") or []):
            only(each, {"name", "value", "inline"}, "a field of an embed")
            held = {name: each[name].strip() for name in ("name", "value")}
            for name, most in (("name", MOST_EMBED_NAME), ("value", MOST_EMBED_VALUE)):
                errors.length(("embeds", at, "fields", index, name), held[name], 1, most)
                characters += len(held[name])
            fields.append({**held, "inline": bool(each.get("inline"))})
        if not title and not fields:
            raise Unknown("the message has an embed with nothing in it")
        made.append({"type": "rich", "title": title, "color": embed.get("color"), "fields": fields})
    if characters > MOST_EMBED_TEXT:
        errors.add(("embeds",), "MAX_EMBED_SIZE_EXCEEDED", f"Embed size exceeds maximum size of {MOST_EMBED_TEXT}")
    return made


def png_size(data: bytes) -> tuple[int, int] | tuple[None, None]:
    """The width and height *data* gives itself, where it starts as a PNG does."""
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None, None
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def _components(rows: list[dict[str, Any]], errors: Errors) -> list[dict[str, Any]]:
    """The buttons and the menus of a message, as Discord gives them back: each with a number of its own. A menu stands in
    a row by itself."""
    if len(rows) > MOST_ROWS:
        errors.add(("components",), "BASE_TYPE_BAD_LENGTH", f"Must be between 1 and {MOST_ROWS} in length.")
    made: list[dict[str, Any]] = []
    taken: set[str] = set()
    number = 0
    for at, row in enumerate(rows):
        if row.get("type") != ROW:
            raise Unknown(f"the message has a component of the kind {row.get('type')}, which this server does not know")
        only(row, {"type", "id", "components"}, "a row of components")
        number += 1
        held: list[dict[str, Any]] = []
        made.append({"type": ROW, "id": number, "components": held})
        if not 1 <= len(row["components"]) <= MOST_BUTTONS:
            errors.add(("components", at, "components"), "BASE_TYPE_BAD_LENGTH",
                       f"Must be between 1 and {MOST_BUTTONS} in length.")
        if [each.get("type") for each in row["components"]] == [MENU]:
            number += 1
            held.append({**_menu(row["components"][0], ("components", at, "components", 0), taken, errors), "id": number})
            continue
        for index, button in enumerate(row["components"]):
            where = ("components", at, "components", index)
            if button.get("type") != BUTTON or button.get("style") == LINK or button.get("emoji"):
                raise Unknown(f"the message has a component this server does not know: {button}")
            only(button, {"type", "id", "style", "label", "custom_id", "disabled", "emoji", "url"}, "a button")
            errors.length((*where, "label"), button.get("label"), 1, 80)
            errors.length((*where, "custom_id"), button.get("custom_id"), 1, 100)
            if button.get("custom_id") in taken:
                errors.add((*where, "custom_id"), "COMPONENT_CUSTOM_ID_DUPLICATED",
                           "Component custom id cannot be duplicated")
            taken.add(button.get("custom_id"))
            number += 1
            held.append({
                "type": BUTTON, "id": number, "style": button["style"], "label": button.get("label"),
                "custom_id": button.get("custom_id"), "disabled": bool(button.get("disabled")),
            })
    return made


def _menu(menu: dict[str, Any], where: tuple[str | int, ...], taken: set[str], errors: Errors) -> dict[str, Any]:
    """The *menu* of a message, whose custom ID is none of those *taken*."""
    only(menu, {
        "type", "id", "custom_id", "placeholder", "min_values", "max_values", "required", "disabled", "options",
    }, "a menu")
    errors.length((*where, "custom_id"), menu.get("custom_id"), 1, 100)
    if menu.get("custom_id") in taken:
        errors.add((*where, "custom_id"), "COMPONENT_CUSTOM_ID_DUPLICATED", "Component custom id cannot be duplicated")
    taken.add(menu.get("custom_id"))
    if menu.get("placeholder"):
        errors.length((*where, "placeholder"), menu["placeholder"], 1, 150)
    options = menu.get("options") or []
    check_options(options, (*where, "options"), errors)
    least, most = menu.get("min_values", 1), menu.get("max_values", 1)
    if not 0 <= least <= MOST_OPTIONS:
        errors.add((*where, "min_values"), "NUMBER_TYPE_MAX", f"Must be between 0 and {MOST_OPTIONS}.")
    if not max(least, 1) <= most <= max(len(options), 1):
        errors.add((*where, "max_values"), "NUMBER_TYPE_MAX", f"Must be between {max(least, 1)} and {len(options)}.")
    return {
        "type": MENU, "custom_id": menu.get("custom_id"), "placeholder": menu.get("placeholder"), "min_values": least,
        "max_values": most, "disabled": bool(menu.get("disabled")), "options": options,
    }


def check_options(options: list[dict[str, Any]], where: tuple[str | int, ...], errors: Errors) -> None:
    """Hold the *options* of something to choose from against what Discord takes."""
    if not 1 <= len(options) <= MOST_OPTIONS:
        errors.add(where, "BASE_TYPE_BAD_LENGTH", f"Must be between 1 and {MOST_OPTIONS} in length.")
    for at, option in enumerate(options):
        only(option, {"label", "value", "description", "default"}, "a choice of the field")
        for name in ("label", "value"):
            errors.length((*where, at, name), option.get(name), 1, 100)
        if option.get("description") is not None:
            errors.length((*where, at, "description"), option["description"], 1, 100)
    if len({option.get("value") for option in options}) != len(options):
        errors.add(where, "SELECT_COMPONENT_OPTION_VALUE_DUPLICATED", "The specified option value is already used")


def saved(message: Message) -> dict[str, Any]:
    """*message* as a saved server keeps it: whole, but for its files' contents."""
    held = asdict(message)
    for attachment in held["attachments"]:
        del attachment["data"]
    return held


def opened(held: dict[str, Any]) -> Message:
    """The message `saved` made *held* of."""
    return Message(**{**held, "attachments": [Attachment(**each) for each in held["attachments"]]})
