"""What a member does with the bot, and what the bot answers: commands, presses, forms and autocompletes.

An interaction is made by the tester (`tester.py`) and told to the bot over the gateway. The bot answers it
once, within three seconds, and may then change that answer or add to it for a quarter of an hour, by the
interaction's own token. A late answer is refused as Discord refuses it, and is a fault of the run besides:
the member would have been told that the bot did not respond. So is a second one.

**What only the tester sees is a message like any other**, with a flag that says so. It is kept, and every
change to it, as the posts in the channels are.

**A channel that is deleted takes every reply in it along.** Discord does not document what it then answers to a
change of one. This server says that there is no such message, which is what the bot's change queue is written for.
"""
from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from .channel_routes import told
from .forms import checked
from .messages import EPHEMERAL, LOADING, Message, write
from .permissions import in_channel
from .refusals import Errors, Refusal, Unknown, only, unknown_channel, unknown_message
from .routes import GUILD_MESSAGES, NO_CONTENT, Asked, Route
from .state import EDITED, POSTED, Channel, State

# The kinds of interaction, by Discord's own numbers.
COMMAND, PRESS, AUTOCOMPLETE, FORM = 2, 3, 4, 5
# The kinds of answer to one.
SAY, THINK, ACCEPT, CHANGE, OFFER, ASK = 4, 5, 6, 7, 8, 9

SECONDS_TO_ANSWER = 3.0
SECONDS_TO_FOLLOW_UP = 15 * 60

MOST_CHOICES = 25
#: The biggest file a member may send, which each interaction says.
FILE_LIMIT = 20 * 1024 * 1024


@dataclass
class Interaction:
    id: str
    token: str
    kind: int
    channel_id: str
    data: dict[str, Any]
    #: The message whose button was pressed, or whose button brought up the form.
    message: Message | None = None
    #: When it was made, by a clock that only runs on.
    made: float = field(default_factory=time.monotonic)
    #: The kind of answer it got, or None while it waits for one.
    answered: int | None = None
    #: The message that is its answer, and those added to it, the first first.
    replies: list[Message] = field(default_factory=list)
    #: Where it was answered with a form: the form, and its fields.
    form: dict[str, Any] | None = None
    fields: list[dict[str, Any]] = field(default_factory=list)
    choices: list[dict[str, Any]] = field(default_factory=list)
    #: Of a command, what the bot offered for an option of it before anything was typed there, where that was asked.
    offered: dict[str, list[str]] = field(default_factory=dict)
    #: Whether its channel has been deleted, and every reply in it, which nobody can then wait for.
    gone: bool = False

    @property
    def original(self) -> Message | None:
        """The message Discord calls the interaction's original answer."""
        if self.answered in (ACCEPT, CHANGE):
            return self.message
        return self.replies[0] if self.answered in (SAY, THINK) else None

    @property
    def waiting(self) -> bool:
        """Whether the member still waits: for an answer, or for what the bot said it was thinking of."""
        return self.answered is None or (self.answered == THINK and self.replies[0].loading and not self.gone)


def make(
    state: State, kind: int, channel: Channel, data: dict[str, Any], message: Message | None = None,
) -> tuple[Interaction, dict[str, Any]]:
    """A new interaction of the tester's in *channel*, and the event that tells the bot of it."""
    interaction = Interaction(state.ids.next(), secrets.token_urlsafe(64), kind, channel.id, data, message)
    state.interactions[interaction.token] = interaction
    server, member = state.server, state.server.members[state.tester.id]
    may = str(in_channel(server, state.tester.id, channel))
    event = {
        "id": interaction.id, "application_id": state.application_id, "type": kind, "token": interaction.token,
        "version": 1, "data": data, "guild_id": server.id,
        "guild": {"id": server.id, "locale": "en-US", "features": []},
        "channel_id": channel.id, "channel": {**channel.payload(), "guild_id": server.id, "permissions": may},
        "member": {**member.payload(), "permissions": may},
        "app_permissions": str(in_channel(server, state.bot.id, channel)),
        "locale": "en-GB", "guild_locale": "en-US", "entitlements": [], "entitlement_sku_ids": [], "context": 0,
        "authorizing_integration_owners": {"0": server.id}, "attachment_size_limit": FILE_LIMIT,
        **({"message": message.payload(state)} if message is not None else {}),
    }
    return interaction, event


def _answer(asked: Asked) -> Any:
    """The bot's one answer to an interaction."""
    interaction = asked.state.interactions.get(asked.path["token"])
    if interaction is None or interaction.id != asked.path["interaction_id"]:
        raise _unknown_interaction()
    if interaction.answered is not None:
        asked.record.fault("The bot answered one interaction twice", interaction=interaction.id)
        raise Refusal(400, 40060, "Interaction has already been acknowledged.")
    took = time.monotonic() - interaction.made
    if took > SECONDS_TO_ANSWER:
        asked.record.fault(
            f"The bot took {took:.1f} seconds to answer an interaction, and Discord allows {SECONDS_TO_ANSWER:.0f}: "
            "the bot is at fault, or this machine is too slow", interaction=interaction.id,
        )
        raise _unknown_interaction()
    only(asked.body, {"type", "data"}, "the answer")
    kind, data = asked.body["type"], asked.body.get("data") or {}
    allowed = {
        COMMAND: {SAY, THINK, ASK}, AUTOCOMPLETE: {OFFER}, PRESS: {SAY, THINK, ACCEPT, CHANGE, ASK},
        # A form is about a message, which its answer may change, only where a button on one brought it up.
        FORM: {SAY, THINK, ACCEPT} | ({CHANGE} if interaction.message is not None else set()),
    }[interaction.kind]
    if kind not in allowed:
        raise Unknown(f"it answers an interaction of the kind {interaction.kind} with an answer of the kind {kind}")
    if asked.files and kind not in (SAY, CHANGE):
        raise Unknown("the answer carries a file and is no message")

    if kind == SAY:
        _reply(asked, interaction, data)
    elif kind == THINK:
        only(data, {"flags"}, "the answer that the bot is thinking")
        if (data.get("flags") or 0) & ~EPHEMERAL:
            raise Unknown(f"the answer that the bot is thinking has flags this server does not know: {data['flags']}")
        _think(asked, interaction, data)
    elif kind == ACCEPT:
        only(data, set(), "the answer that a press was taken")
    elif kind == CHANGE:
        assert interaction.message is not None
        _change(asked, interaction.message, data)
    elif kind == OFFER:
        interaction.choices = _choices(data)
    else:
        interaction.fields = checked(data)
        interaction.form = data
    interaction.answered = kind
    if not int(asked.query.get("with_response", "0")):
        return NO_CONTENT
    shown = interaction.original if kind in (SAY, THINK, CHANGE) else None
    said = {"id": interaction.id, "type": interaction.kind}
    if shown is not None:
        said |= {"response_message_id": shown.id, "response_message_loading": shown.loading,
                 "response_message_ephemeral": shown.private}
    resource: dict[str, Any] = {"type": kind}
    if shown is not None and kind != THINK:
        resource["message"] = shown.payload(asked.state)
    return {"interaction": said, "resource": resource}


def _unknown_interaction() -> Refusal:
    return Refusal(404, 10062, "Unknown interaction")


def _by_token(asked: Asked) -> Interaction:
    """The interaction whose token the request came with, where it can still be used."""
    interaction = asked.state.interactions.get(asked.path["token"])
    if interaction is None or asked.path["application_id"] != asked.state.application_id:
        raise Refusal(404, 10015, "Unknown Webhook")
    if time.monotonic() - interaction.made > SECONDS_TO_FOLLOW_UP:
        raise Refusal(401, 50027, "Invalid Webhook Token")
    if interaction.answered is None:
        raise Refusal(404, 10015, "Unknown Webhook")
    return interaction


def _follow_up(asked: Asked) -> Any:
    """A further message. The first after the bot said it was thinking takes that one's place, and stays as
    private as that one was, whatever it says itself."""
    interaction = _by_token(asked)
    if interaction.answered == THINK and interaction.replies[0].loading:
        message = interaction.replies[0]
        _change(asked, message, asked.body)
    else:
        message = _reply(asked, interaction, asked.body)
    return message.payload(asked.state) if int(asked.query.get("wait", "0")) else NO_CONTENT


def _change_original(asked: Asked) -> Any:
    message = _by_token(asked).original
    if message is None or message.id not in asked.state.messages:
        raise unknown_message()
    _change(asked, message, asked.body)
    return message.payload(asked.state)


def _change_reply(asked: Asked) -> Any:
    interaction = _by_token(asked)
    message = asked.state.messages.get(asked.path["message_id"])
    if message is None or not any(message is each for each in (interaction.original, *interaction.replies)):
        raise unknown_message()
    _change(asked, message, asked.body)
    return message.payload(asked.state)


def _think(asked: Asked, interaction: Interaction, data: dict[str, Any]) -> None:
    state = asked.state
    if interaction.channel_id not in state.server.channels:
        raise unknown_channel()
    message = Message(
        state.ids.next(), interaction.channel_id, state.bot.id, flags=LOADING | (data.get("flags") or 0),
        created_at=datetime.now(UTC).isoformat(),
    )
    _put_up(asked, interaction, message)


def _reply(asked: Asked, interaction: Interaction, body: dict[str, Any]) -> Message:
    state = asked.state
    message = Message(
        state.ids.next(), interaction.channel_id, state.bot.id, flags=(body.get("flags") or 0) & EPHEMERAL,
        created_at=datetime.now(UTC).isoformat(),
    )
    channel = state.server.channels.get(interaction.channel_id)
    if channel is None:
        raise unknown_channel()
    write(state, message, channel, body, asked.files, webhook=True, new=True)
    _put_up(asked, interaction, message)
    return message


def _put_up(asked: Asked, interaction: Interaction, message: Message) -> None:
    interaction.replies.append(message)
    asked.state.messages[message.id] = message
    asked.state.happened(POSTED, message)
    if not message.private:
        asked.tell("MESSAGE_CREATE", told(asked.state, message), GUILD_MESSAGES)


def _change(asked: Asked, message: Message, body: dict[str, Any]) -> None:
    state = asked.state
    if message.id not in state.messages:
        raise unknown_message()
    write(state, message, state.server.channels[message.channel_id], body, asked.files, webhook=True)
    message.edited_at = datetime.now(UTC).isoformat()
    state.happened(EDITED, message)
    if not message.private:
        asked.tell("MESSAGE_UPDATE", told(state, message), GUILD_MESSAGES)


def _choices(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The choices an autocomplete offers."""
    only(data, {"choices"}, "the choices")
    choices = data["choices"]
    errors = Errors()
    if len(choices) > MOST_CHOICES:
        errors.add(("data", "choices"), "BASE_TYPE_BAD_LENGTH", f"Must be {MOST_CHOICES} or fewer in length.")
    for at, choice in enumerate(choices):
        only(choice, {"name", "value"}, "a choice")
        errors.length(("data", "choices", at, "name"), choice.get("name"), 1, 100)
        if isinstance(choice.get("value"), str):
            errors.length(("data", "choices", at, "value"), choice["value"], 1, 100)
    errors.raise_any()
    return list(choices)


_WITH = frozenset({"wait", "with_components"})
ROUTES = (
    Route("POST", "/interactions/{interaction_id}/{token}/callback", _answer, takes_body=True,
          query=frozenset({"with_response"}), by_token=True),
    Route("POST", "/webhooks/{application_id}/{token}", _follow_up, takes_body=True, query=_WITH, by_token=True),
    Route("PATCH", "/webhooks/{application_id}/{token}/messages/@original", _change_original, takes_body=True,
          query=_WITH, by_token=True),
    Route("PATCH", "/webhooks/{application_id}/{token}/messages/{message_id}", _change_reply, takes_body=True,
          query=_WITH, by_token=True),
)
