"""The live connection the bot holds to the fake Discord: Discord's gateway, version 10, as JSON.

Messages go out as plain text, which discord.py takes whatever compression it asked for.
"""
from __future__ import annotations

import asyncio
import json
import secrets
import traceback
from collections.abc import Callable
from typing import Any

from aiohttp import WSMsgType, web

from .record import Record
from .state import State

# The kinds of message, by Discord's own numbers.
DISPATCH, HEARTBEAT, IDENTIFY, RESUME, REQUEST_MEMBERS, HELLO, HEARTBEAT_ACK = 0, 1, 2, 6, 8, 10, 11

#: How often Discord asks for a heartbeat, in milliseconds.
HEARTBEAT_INTERVAL_MS = 41250

#: How long a heartbeat waits for its answer. discord.py notes when it sent one just after sending it, in a thread of
#: its own, so an answer that comes before that is taken for one to the heartbeat before, and warned of as 41 seconds
#: late. On a slow machine that thread takes its time. It warns of an answer that really takes 10 seconds.
SECONDS_TO_ANSWER_A_HEARTBEAT = 2.0

#: Discord sends a server's members this many at a time.
MEMBERS_PER_CHUNK = 1000

# What a bot declares it wants to hear of.
GUILDS, GUILD_MEMBERS, GUILD_PRESENCES, MESSAGE_CONTENT = 1 << 0, 1 << 1, 1 << 8, 1 << 15

#: The two privileged intents the README has a league switch on for its bot. Presences are not among them.
SWITCHED_ON = GUILD_MEMBERS | MESSAGE_CONTENT
PRIVILEGED = SWITCHED_ON | GUILD_PRESENCES

#: The same two, as the application's flags say them for a bot on fewer than 100 servers.
APPLICATION_FLAGS = 1 << 15 | 1 << 19

#: The fields of each message this server understands, and those that must be there.
FIELDS: dict[int, tuple[set[str], set[str]]] = {
    IDENTIFY: ({"token", "properties", "intents"}, {"compress", "large_threshold"}),
    REQUEST_MEMBERS: ({"guild_id", "query", "limit"}, {"presences", "nonce"}),
}

# Why Discord closes a connection.
UNKNOWN_OPCODE, DECODE_ERROR, NOT_AUTHENTICATED = 4001, 4002, 4003
AUTHENTICATION_FAILED, ALREADY_AUTHENTICATED, DISALLOWED_INTENTS = 4004, 4005, 4014


#: What the connection is closed with after a fault, whatever Discord would have used. discord.py takes this
#: one as final, and the bot ends. Most others it answers by connecting again at once, and again, each time a
#: fault more, though the run has failed already.
FINAL = AUTHENTICATION_FAILED


class _Closed(Exception):
    """Discord would close the connection with *code*, for *reason*."""

    def __init__(self, code: int, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


class Gateway:
    """The gateway of one fake Discord. It holds one connection at a time, a run having one bot."""

    def __init__(self, state: State, record: Record, *, token: str, url: Callable[[], str]) -> None:
        self._state = state
        self._record = record
        self._token = token
        self._url = url
        self._socket: web.WebSocketResponse | None = None
        self._sequence = 0
        self._intents: int | None = None
        self._answers: set[asyncio.Task[None]] = set()

    @property
    def connected(self) -> bool:
        """Whether a bot is connected and has identified itself."""
        return self._socket is not None and self._intents is not None

    async def connect(self, request: web.Request) -> web.WebSocketResponse:
        """Serve one connection from its opening to its close."""
        socket = web.WebSocketResponse(max_msg_size=0)
        await socket.prepare(request)
        if self._socket is not None:
            self._record.fault("A second connection to the gateway while the first was open: two bots on one token")
            await socket.close(code=FINAL)
            return socket
        self._socket, self._sequence, self._intents = socket, 0, None
        self._record.write("gateway opened", query=dict(request.query))
        try:
            if request.query.get("v") != "10" or request.query.get("encoding") != "json":
                raise _Closed(DECODE_ERROR, f"It asked for {request.query_string}, not version 10 as JSON")
            await self._send(HELLO, {"heartbeat_interval": HEARTBEAT_INTERVAL_MS})
            async for message in socket:
                if message.type is not WSMsgType.TEXT:
                    raise _Closed(DECODE_ERROR, f"It sent a message of the kind {message.type.name}")
                await self._received(message.data)
        except _Closed as closed:
            self._record.fault(f"The gateway closed the connection ({closed.code}): {closed.reason}")
            await socket.close(code=FINAL)
        except Exception as error:  # noqa: BLE001 - a defect of this server fails the run by its own name
            self._record.fault(f"The fake gateway itself failed: {error!r}", traceback=traceback.format_exc())
            await socket.close(code=FINAL)
        finally:
            self._socket, self._intents = None, None
            self._record.write("gateway closed", code=socket.close_code)
        return socket

    async def dispatch(self, event: str, data: dict[str, Any], *, intent: int | None) -> None:
        """Tell the bot of *event*, where it is connected and declared the *intent* that covers it. An event
        Discord sends whatever the bot declared has None."""
        if self._intents is None or (intent is not None and not self._intents & intent):
            return
        if event in ("MESSAGE_CREATE", "MESSAGE_UPDATE") and not self._intents & MESSAGE_CONTENT:
            me = self._state.bot.id
            if data["author"]["id"] != me and all(each["id"] != me for each in data["mentions"]):
                # Discord keeps from it what others write, unless they mention it.
                data = {**data, "content": "", "embeds": [], "attachments": [], "components": []}
        self._sequence += 1
        self._record.write("event", event=event, data=data)
        await self._send(DISPATCH, data, event=event, sequence=self._sequence)

    async def close(self) -> None:
        for answer in self._answers:
            answer.cancel()
        if self._socket is not None:
            await self._socket.close(code=1001)

    async def _send(self, op: int, data: Any, *, event: str | None = None, sequence: int | None = None) -> None:
        if self._socket is not None and not self._socket.closed:
            await self._socket.send_str(json.dumps({"op": op, "d": data, "s": sequence, "t": event}))

    async def _answer_heartbeat(self, socket: web.WebSocketResponse | None) -> None:
        await asyncio.sleep(SECONDS_TO_ANSWER_A_HEARTBEAT)
        # The bot may have been stopped meanwhile, and started again.
        if socket is self._socket:
            await self._send(HEARTBEAT_ACK, None)

    async def _received(self, text: str) -> None:
        try:
            message = json.loads(text)
            op, data = message["op"], message["d"]
        except (ValueError, TypeError, KeyError) as error:
            raise _Closed(DECODE_ERROR, "It sent a message that cannot be read") from error
        if op == HEARTBEAT:
            # Beside whatever else it sends, which is not kept waiting.
            answer = asyncio.create_task(self._answer_heartbeat(self._socket))
            self._answers.add(answer)
            answer.add_done_callback(self._answers.discard)
            return
        if op == RESUME:
            raise _Closed(UNKNOWN_OPCODE, "It tried to resume a session, which this server does not imitate")
        if op not in FIELDS:
            raise _Closed(UNKNOWN_OPCODE, f"It sent a message of the kind {op}, which this server does not know")
        if not isinstance(data, dict):
            raise _Closed(DECODE_ERROR, f"Its message of the kind {op} holds no fields")
        needed, others = FIELDS[op]
        unknown, missing = set(data) - needed - others, needed - set(data)
        if unknown or missing:
            raise _Closed(DECODE_ERROR, (
                f"Its message of the kind {op} has fields this server does not know ({sorted(unknown)}) "
                f"or lacks some it needs ({sorted(missing)})"
            ))
        self._record.write("gateway message", op=op, data={k: v for k, v in data.items() if k != "token"})
        if op == IDENTIFY:
            await self._identify(data)
        elif self._intents is None:
            raise _Closed(NOT_AUTHENTICATED, f"It sent a message of the kind {op} before it identified itself")
        else:
            await self._send_members(data)

    async def _identify(self, data: dict[str, Any]) -> None:
        if self._intents is not None:
            raise _Closed(ALREADY_AUTHENTICATED, "It identified itself twice")
        if data["token"] != self._token:
            raise _Closed(AUTHENTICATION_FAILED, "It sent a token that is not the run's own")
        refused = data["intents"] & PRIVILEGED & ~SWITCHED_ON
        if refused:
            raise _Closed(DISALLOWED_INTENTS, f"It declared privileged intents not switched on for it: {refused}")
        self._intents = data["intents"]
        state = self._state
        await self.dispatch("READY", {
            "v": 10, "user": state.bot.payload(), "session_id": secrets.token_hex(16),
            "resume_gateway_url": self._url(), "guilds": [{"id": state.server.id, "unavailable": True}],
            "shard": [0, 1], "application": {"id": state.application_id, "flags": APPLICATION_FLAGS},
        }, intent=None)
        await self.dispatch("GUILD_CREATE", state.server.payload(
            seen_by=state.bot.id, large_threshold=data.get("large_threshold", 50),
        ), intent=GUILDS)

    async def _send_members(self, data: dict[str, Any]) -> None:
        """Answer the one question about members the bot asks: for all of them."""
        if data["query"] != "" or data["limit"] != 0 or data.get("presences"):
            raise _Closed(DECODE_ERROR, "It asked for some of the members, and this server only gives them all")
        if str(data["guild_id"]) != self._state.server.id:
            raise _Closed(DECODE_ERROR, f"It asked for the members of a server it is not on: {data['guild_id']}")
        if not (self._intents or 0) & GUILD_MEMBERS:
            raise _Closed(DISALLOWED_INTENTS, "It asked for every member without the intent for members")
        members = [member.payload() for member in self._state.server.members.values()]
        chunks = [members[at:at + MEMBERS_PER_CHUNK] for at in range(0, len(members), MEMBERS_PER_CHUNK)]
        for index, chunk in enumerate(chunks):
            await self.dispatch("GUILD_MEMBERS_CHUNK", {
                "guild_id": self._state.server.id, "members": chunk, "chunk_index": index,
                "chunk_count": len(chunks), "not_found": [], "nonce": data.get("nonce"),
            }, intent=GUILD_MEMBERS)
