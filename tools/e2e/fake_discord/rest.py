"""The requests the fake Discord answers, and the refusal of every other.

`ROUTES` is the whole of what it knows: each request, with the function that answers it. A request that is
not there, or that carries a query or a field its route does not name, is a fault of the run. It is answered
501, which discord.py neither retries nor takes for a thing that is gone.
"""
from __future__ import annotations

import json
import re
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from aiohttp import web

from .commands import errors_in, unknown_in
from .record import Record
from .state import State

PREFIX = "/api/v10"


class Refusal(Exception):
    """Discord's own refusal of a request: its HTTP *status*, its *code* and *message*, and, for a form
    it finds wrong, what is wrong in it."""

    def __init__(self, status: int, code: int, message: str, errors: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.payload = {"message": message, "code": code, **({"errors": errors} if errors else {})}


class Unknown(Exception):
    """The request holds something this server has no answer for."""


@dataclass(frozen=True)
class Asked:
    """A request that has been let in: what it was sent to, by the names its route gives, and its body."""

    state: State
    path: dict[str, str]
    body: Any


@dataclass(frozen=True)
class Route:
    method: str
    #: The path, an ID in it written `{name}`.
    path: str
    answer: Callable[[Asked], Any]
    #: Whether it takes a body, which the answer then checks field by field, raising `Unknown`.
    takes_body: bool = False

    def match(self, method: str, path: str) -> dict[str, str] | None:
        if method != self.method:
            return None
        found = re.fullmatch(re.sub(r"\{(\w+)\}", r"(?P<\1>\\d+)", self.path), path)
        return None if found is None else found.groupdict()


def _me(asked: Asked) -> Any:
    return asked.state.bot.payload()


def _application(asked: Asked) -> Any:
    state = asked.state
    return {
        "id": state.application_id, "name": state.bot.username, "icon": None, "description": "",
        "bot_public": False, "bot_require_code_grant": False, "verify_key": "0" * 64, "team": None,
        "owner": state.tester.payload(), "bot": state.bot.payload(),
    }


def _sync_commands(asked: Asked) -> Any:
    state, server_id = asked.state, asked.path.get("server_id")
    if asked.path["application_id"] != state.application_id:
        raise Refusal(403, 20012, "You are not authorized to perform this action on this application")
    if server_id is not None and server_id != state.server.id:
        raise Refusal(403, 50001, "Missing Access")
    unknown = unknown_in(asked.body)
    if unknown:
        raise Unknown(f"it syncs what this server does not know: {'; '.join(unknown)}")
    errors = errors_in(asked.body)
    if errors:
        raise Refusal(400, 50035, "Invalid Form Body", errors)
    return state.sync_commands(asked.body, server_id=server_id)


ROUTES = (
    Route("GET", "/users/@me", _me),
    Route("GET", "/oauth2/applications/@me", _application),
    Route("PUT", "/applications/{application_id}/commands", _sync_commands, takes_body=True),
    Route("PUT", "/applications/{application_id}/guilds/{server_id}/commands", _sync_commands, takes_body=True),
)


class Rest:
    """Answers the requests of one fake Discord."""

    def __init__(self, state: State, record: Record, *, token: str) -> None:
        self._state = state
        self._record = record
        self._token = token

    async def handle(self, request: web.Request) -> web.Response:
        """Answer *request*, and record it with its answer."""
        raw = await request.read()
        body: Any = None
        try:
            body = self._body(request, raw)
            status, payload = 200, self._answer(request, body)
        except Refusal as refusal:
            status, payload = refusal.status, refusal.payload
        except Unknown as unknown:
            status, payload = self._fault(f"{request.method} {request.path}: {unknown}", request, raw)
        except Exception as error:  # noqa: BLE001 - a defect of this server fails the run, never the bot
            status, payload = self._fault(
                f"{request.method} {request.path}: the fake server itself failed: {error!r}", request, raw,
                traceback=traceback.format_exc(),
            )
        self._record.write(
            "request", method=request.method, path=request.path, query=dict(request.query), body=body,
            status=status, answer=payload,
        )
        # discord.py reads an answer only where its type is exactly this, with no charset after it.
        return web.Response(body=json.dumps(payload).encode(), status=status, content_type="application/json")

    def _body(self, request: web.Request, raw: bytes) -> Any:
        if not raw:
            return None
        if request.content_type != "application/json":
            raise Unknown(f"it carries a body of the type {request.content_type}, which this server does not read")
        try:
            return json.loads(raw)
        except ValueError:
            raise Refusal(400, 50109, "The request body contains invalid JSON.") from None

    def _answer(self, request: web.Request, body: Any) -> Any:
        path = request.path.removeprefix(PREFIX)
        found = [
            (route, names) for route in ROUTES
            if path != request.path and (names := route.match(request.method, path)) is not None
        ]
        if not found:
            raise Unknown("this server does not know the request")
        route, names = found[0]
        if request.headers.get("Authorization") != f"Bot {self._token}":
            self._record.fault(f"{request.method} {request.path}: it came with a token that is not the run's own")
            raise Refusal(401, 0, "401: Unauthorized")
        if request.query:
            raise Unknown(f"it asks for {sorted(request.query)}, which this server does not know")
        if body is not None and not route.takes_body:
            raise Unknown("it carries a body, which this server does not expect")
        return route.answer(Asked(self._state, names, body))

    def _fault(self, fault: str, request: web.Request, raw: bytes, **detail: Any) -> tuple[int, Any]:
        self._record.fault(fault, query=dict(request.query), body=raw[:20000].decode(errors="replace"), **detail)
        return 501, {"message": f"The fake Discord does not know this: {fault}", "code": 0}
