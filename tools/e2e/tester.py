"""The tester, as a script acts for them: typing commands and messages, picking what is offered, pressing buttons
and filling in forms.

**A command is written as the spec writes it,** `/bot base-role role:@Members`, and read as Discord's app
reads what is typed. **The tester can do only what the app would let them do:** run a command that is synced,
give it an option it has, choose what is offered, press a button that is there and can be pressed, and send a
form whose fields hold what they may. Anything else is `CannotDo`, and the spec cannot go on.
"""
from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Collection
from typing import Any

from .fake_discord import forms, interactions, permissions
from .fake_discord.channel_routes import type_message
from .fake_discord.interactions import Interaction
from .fake_discord.messages import BUTTON, MENU, Attachment, Message, Upload
from .fake_discord.refusals import Refusal
from .fake_discord.routes import GUILD_MEMBERS, GUILD_MESSAGES, GUILDS
from .fake_discord.server import FakeDiscord
from .fake_discord.state import Channel, Overwrite, Role, add_channel, add_role, remove_channel

SUB_COMMAND, GROUP, STRING, INTEGER, BOOLEAN, USER, CHANNEL, ROLE, NUMBER, FILE = 1, 2, 3, 4, 5, 6, 7, 8, 10, 11

#: How long the tester waits for the bot to answer at all. Discord gives up after three seconds, which the fake
#: Discord holds the bot to: this only says when to stop waiting for an answer that never comes.
SECONDS_TO_WAIT = 15.0


class CannotDo(Exception):
    """The tester cannot do what the step says, and what follows from it cannot be done either."""


class Tester:
    """The tester on *discord*, typing in the channel *channel*."""

    def __init__(self, discord: FakeDiscord, channel: str) -> None:
        self._discord = discord
        self._state = discord.state
        self.channel = self.find_channel(channel)

    # ── What there is on the server ───────────────────────────────────────

    def find_role(self, name: str) -> Role:
        """The role called *name*, with or without its `@`."""
        return _one(self._state.server.roles.values(), name.removeprefix("@"), "role")

    def find_channel(self, name: str) -> Channel:
        """The channel called *name*, with or without its `#`."""
        return _one(self._state.server.channels.values(), name.removeprefix("#"), "channel")

    # ── What the tester does ──────────────────────────────────────────────

    async def command(
        self, line: str, *, picks: Collection[str] = (), typed_out: Collection[str] = (), files: Collection[Upload] = (),
    ) -> Interaction:
        """Run the command *line* and wait for the bot's first answer. Each option among *picks* must be one the bot
        offers choices for, and what it offers before anything is typed is kept (`Interaction.offered`). Where it does,
        what the line gives is picked from them, save for the options *typed_out*, whose text is sent as it is typed,
        whatever is offered. An option that takes a file is given the one of *files* that the line names."""
        command, path, options, typed = self._read(line)
        resolved: dict[str, dict[str, Any]] = {}
        given: list[dict[str, Any]] = []
        asked: dict[str, list[str]] = {}

        def data() -> dict[str, Any]:
            nested = given
            for kind, name in reversed(path):
                nested = [{"type": kind, "name": name, "options": nested}]
            held = {"id": command["id"], "name": command["name"], "type": 1, "options": nested}
            if command.get("guild_id"):
                held["guild_id"] = command["guild_id"]
            return {**held, **({"resolved": resolved} if resolved else {})}

        for option in options:
            if option["name"] not in typed:
                if option.get("required"):
                    raise CannotDo(f"`{line}` leaves out {option['name']}, which the command needs")
                continue
            value = typed[option["name"]]
            entry: dict[str, Any] = {"type": option["type"], "name": option["name"], "value": value}
            given.append(entry)
            if option["name"] in picks and not option.get("autocomplete"):
                raise CannotDo(f"`{line}`: nothing is offered for {option['name']}")
            if option.get("autocomplete"):
                entry["focused"] = True
                if option["name"] in picks:
                    untyped = await self._do(interactions.AUTOCOMPLETE, {**data(), "options": _untyped(data()["options"])})
                    asked[option["name"]] = [str(each["name"]) for each in untyped.choices]
                offered = await self._do(interactions.AUTOCOMPLETE, data())
                del entry["focused"]
                if option["name"] not in typed_out:
                    entry["value"] = _picked(offered.choices, value, f"`{line}`: {option['name']}")
            else:
                entry["value"] = self._value(option, value, resolved, line, files)
        done = await self._do(interactions.COMMAND, data())
        done.offered = asked
        return done

    async def send(self, channel: str, text: str, *files: Upload) -> Message:
        """Type *text* as a message in *channel*, by its name, attach the *files*, and send it. The bot owes it no answer."""
        if not self._discord.gateway.connected:
            raise CannotDo("The bot is not connected")
        where = self.find_channel(channel)
        try:
            message, event = type_message(self._state, where, text, list(files))
        except Refusal as refusal:
            raise CannotDo(f"Discord does not take the message in #{where.name}: {refusal.payload}") from None
        await self._discord.gateway.dispatch("MESSAGE_CREATE", event, intent=GUILD_MESSAGES)
        return message

    async def press(self, message: Message, label: str) -> Interaction:
        """Press the button *label* under *message*."""
        if message.id not in self._state.messages:
            raise CannotDo(f"The message with the button {label} is gone")
        buttons = {button["label"]: button for button in buttons_of(message)}
        if label not in buttons:
            raise CannotDo(f"There is no button {label}: the message has {list(buttons) or 'none'}")
        if buttons[label]["disabled"]:
            raise CannotDo(f"The button {label} cannot be pressed")
        button = buttons[label]
        return await self._do(interactions.PRESS, {
            "id": button["id"], "component_type": button["type"], "custom_id": button["custom_id"],
        }, message)

    async def pick(self, message: Message, menu: str, *labels: str) -> Interaction:
        """Open the menu under *message* that reads *menu*, pick the *labels* in it and close it."""
        if message.id not in self._state.messages:
            raise CannotDo(f"The message with the menu {menu} is gone")
        held = {each["placeholder"]: each for each in menus_of(message)}
        if menu not in held or held[menu]["disabled"]:
            raise CannotDo(f"There is no menu {menu} to open: the message has {list(held) or 'none'}")
        found = held[menu]
        if not found["min_values"] <= len(labels) <= found["max_values"]:
            raise CannotDo(f"The menu {menu} takes {found['min_values']} to {found['max_values']} choices")
        shown = [{"name": option["label"], "value": option["value"]} for option in found["options"]]
        return await self._do(interactions.PRESS, {
            "id": found["id"], "component_type": found["type"], "custom_id": found["custom_id"],
            "values": [_picked(shown, label, f"The menu {menu}") for label in labels],
        }, message)

    async def fill_in(self, asked: Interaction, title: str, answers: dict[str, str]) -> Interaction:
        """Send the form called *title* that the bot showed for *asked*, each of *answers* under its field's label.
        The form must have those fields and no other."""
        if asked.form is None:
            raise CannotDo(f"The bot showed no form {title}")
        if asked.form["title"] != title:
            raise CannotDo(f"The form is called {asked.form['title']}, not {title}")
        labels = [field["label"] for field in asked.fields]
        if sorted(answers) != sorted(labels):
            raise CannotDo(f"The form {title} has the fields {labels}, not {list(answers)}")
        resolved: dict[str, dict[str, Any]] = {}
        components = []
        for number, field in enumerate(asked.fields, start=1):
            sent = {"type": field["type"], "id": 2 * number, "custom_id": field["custom_id"]}
            sent |= self._filled(field, answers[field["label"]], resolved, title)
            holder = {"id": 2 * number - 1}
            components.append(
                {"type": forms.LABEL, **holder, "component": sent} if field["in_a_label"]
                else {"type": forms.ROW, **holder, "components": [sent]}
            )
        return await self._do(interactions.FORM, {
            "custom_id": asked.form["custom_id"], "components": components,
            **({"resolved": resolved} if resolved else {}),
        }, asked.message)

    # ── What the tester does by hand, as the server's owner ───────────────
    #
    # Discord tells the bot of each: of a channel only where the bot can see it, and of a member with all their roles.

    async def make_channel(self, name: str, *, allow: int = 0, deny: int = 0) -> Channel:
        """Make the text channel *name*, and then have it *allow* and *deny* the bot's own role that much."""
        channel = add_channel(self._state, name.removeprefix("#"))
        await self._tell_of("CHANNEL_CREATE", channel)
        if allow or deny:
            own = next(role for role in self._state.server.roles.values() if role.managed)
            channel.overwrites.append(Overwrite(own.id, permissions.ROLE, allow, deny))
            await self._tell_of("CHANNEL_UPDATE", channel)
        return channel

    async def delete_channel(self, name: str) -> None:
        channel = self.find_channel(name)
        remove_channel(self._state, channel)
        await self._tell_of("CHANNEL_DELETE", channel)

    async def make_role(self, name: str) -> Role:
        """Make the role *name*, beneath the bot's own, which its owner then drags above it."""
        role = add_role(self._state, name.removeprefix("@"))
        server = self._state.server
        own = next(each for each in server.roles.values() if each.managed)
        for event, each in (("GUILD_ROLE_CREATE", role), ("GUILD_ROLE_UPDATE", own)):
            await self._discord.gateway.dispatch(event, {"guild_id": server.id, "role": each.payload()}, intent=GUILDS)
        return role

    async def set_role(self, name: str, *, held: bool) -> None:
        """Give the tester the role *name*, or take it from them where it is not to be *held*."""
        server, role = self._state.server, self.find_role(name)
        member = server.members[self._state.tester.id]
        if (role.id in member.roles) == held:
            raise CannotDo(f"The tester {'has' if held else 'does not have'} the role {role.name} already")
        member.roles = [*member.roles, role.id] if held else [each for each in member.roles if each != role.id]
        await self._discord.gateway.dispatch(
            "GUILD_MEMBER_UPDATE", {"guild_id": server.id, **member.payload()}, intent=GUILD_MEMBERS,
        )

    async def _tell_of(self, event: str, channel: Channel) -> None:
        server = self._state.server
        if permissions.in_channel(server, self._state.bot.id, channel) & permissions.VIEW_CHANNEL:
            await self._discord.gateway.dispatch(event, {**channel.payload(), "guild_id": server.id}, intent=GUILDS)

    # ── How ───────────────────────────────────────────────────────────────

    async def _do(self, kind: int, data: dict[str, Any], message: Message | None = None) -> Interaction:
        if not self._discord.gateway.connected:
            raise CannotDo("The bot is not connected")
        # A button is pressed, and the form it brings up sent, in the channel its message is in.
        where = self.channel if message is None else self._state.server.channels[message.channel_id]
        faults = len(self._discord.record.faults)
        interaction, event = interactions.make(self._state, kind, where, data, message)
        await self._discord.gateway.dispatch("INTERACTION_CREATE", event, intent=None)
        until = time.monotonic() + SECONDS_TO_WAIT
        while interaction.answered is None:
            if time.monotonic() > until or len(self._discord.record.faults) > faults:
                raise CannotDo("The bot did not respond")
            await asyncio.sleep(0.005)
        return interaction

    def _read(self, line: str) -> tuple[dict[str, Any], list[tuple[int, str]], list[dict[str, Any]], dict[str, str]]:
        """The command that *line* names, the way down to its subcommand, the options that has, and what the line
        gives for each."""
        name, _space, rest = line.removeprefix("/").partition(" ")
        found = [each for place in self._state.commands.values() for each in place if each["name"] == name]
        if len(found) != 1:
            raise CannotDo(f"Discord shows {len(found) or 'no'} commands called /{name}")
        command, options, path = found[0], found[0]["options"], []
        while options and options[0]["type"] in (SUB_COMMAND, GROUP):
            name, _space, rest = rest.partition(" ")
            below = [each for each in options if each["name"] == name]
            if not below:
                raise CannotDo(f"There is no `{name}` in `{line}`")
            path.append((below[0]["type"], name))
            options = below[0].get("options") or []
        if not rest:
            return command, path, options, {}
        names = "|".join(re.escape(each["name"]) for each in options)
        parts = re.split(rf"(?:^| )({names}):", rest) if names else [rest]
        if parts[0]:
            raise CannotDo(f"`{line}` gives {parts[0]!r}, which the command has no option for")
        return command, path, options, dict(zip(parts[1::2], parts[2::2], strict=True))

    def _value(
        self, option: dict[str, Any], typed: str, resolved: dict[str, dict[str, Any]], line: str, files: Collection[Upload],
    ) -> Any:
        """What Discord sends for the *option* the tester *typed*, adding whom or what it names to *resolved*."""
        kind = option["type"]
        if option.get("choices"):
            return _picked(option["choices"], typed, f"`{line}`: {option['name']}")
        if kind == STRING:
            return typed
        if kind == BOOLEAN:
            if typed not in ("True", "False"):
                raise CannotDo(f"`{line}`: {option['name']} is True or False, not {typed}")
            return typed == "True"
        if kind == ROLE:
            role = self.find_role(typed)
            resolved.setdefault("roles", {})[role.id] = role.payload()
            return role.id
        if kind == CHANNEL:
            channel = self.find_channel(typed)
            if option.get("channel_types") and channel.type not in option["channel_types"]:
                raise CannotDo(f"`{line}`: {option['name']} does not take a channel like {typed}")
            resolved.setdefault("channels", {})[channel.id] = {**channel.payload(), "permissions": "0"}
            return channel.id
        if kind == INTEGER:
            if not re.fullmatch(r"-?\d+", typed) or not (
                option.get("min_value", int(typed)) <= int(typed) <= option.get("max_value", int(typed))
            ):
                raise CannotDo(f"`{line}`: {option['name']} does not take {typed}")
            return int(typed)
        if kind == FILE:
            file = _one(files, typed, "file")
            held = Attachment(self._state.ids.next(), file.filename, file.content_type, len(file.data), data=file.data)
            self._state.given[held.id] = held
            resolved.setdefault("attachments", {})[held.id] = {**held.payload(self._state.address), "ephemeral": True}
            return held.id
        raise CannotDo(f"`{line}`: the tester does not know yet how to give an option of the kind {kind}")

    def _filled(
        self, field: dict[str, Any], answer: str, resolved: dict[str, dict[str, Any]], title: str,
    ) -> dict[str, Any]:
        """What Discord sends for one *field* of the form *title* that was given *answer*."""
        needed = field.get("required", True)
        what = f"The field {field['label']} of the form {title}"
        if field["type"] == forms.TEXT:
            text = answer
            least, most = field.get("min_length") or 0, field.get("max_length") or forms.MOST_TEXT
            if (needed and not text) or (text and not least <= len(text) <= most):
                raise CannotDo(f"{what} takes {max(least, 1 if needed else 0)} to {most} characters, not {len(text)}")
            return {"value": text}
        if field["type"] == forms.SELECT:
            if not answer:
                if needed:
                    raise CannotDo(f"{what} needs a choice")
                return {"values": []}
            shown = [{"name": option["label"], "value": option["value"]} for option in field["options"]]
            return {"values": [_picked(shown, answer, what)]}
        chosen = [self.find_role(answer).id] if answer else []
        if needed and not chosen:
            raise CannotDo(f"{what} needs a role")
        for each in chosen:
            resolved.setdefault("roles", {})[each] = self._state.server.roles[each].payload()
        return {"values": chosen}


def buttons_of(message: Message) -> list[dict[str, Any]]:
    return [each for row in message.components for each in row["components"] if each["type"] == BUTTON]


def menus_of(message: Message) -> list[dict[str, Any]]:
    return [each for row in message.components for each in row["components"] if each["type"] == MENU]


def _untyped(options: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The *options* of a command with nothing typed yet in the one being filled in."""
    return [
        {**each, "value": ""} if each.get("focused") else
        {**each, "options": _untyped(each["options"])} if "options" in each else each for each in options
    ]


def _one(things: Any, name: str, what: str) -> Any:
    found = [thing for thing in things if (thing.filename if isinstance(thing, Upload) else thing.name) == name]
    if len(found) != 1:
        raise CannotDo(f"The server has {len(found) or 'no'} {what}s called {name}")
    return found[0]


def _picked(choices: list[dict[str, Any]], typed: str, where: str) -> Any:
    """The value of the one of *choices* that is shown as what the tester *typed*, or that stands for just that: a team
    is typed by its shorthand, and offered with its name beside it."""
    found = [choice["value"] for choice in choices if choice["name"] == typed] or [
        choice["value"] for choice in choices if choice["value"] == typed
    ]
    if len(found) == 1:
        return found[0]
    raise CannotDo(f"{where} does not offer {typed}, only {[choice['name'] for choice in choices]}")
