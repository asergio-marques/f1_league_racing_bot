"""The requests the fake Discord answers, and the refusal of every other.

`ROUTES`, here and in `channel_routes.py` and `interactions.py`, is the whole of what it knows: each request,
with the function that answers it. A request that is not there, or that carries a query or a field its route
does not name, is a fault of the run. It is answered 501, which discord.py neither retries nor takes for a
thing that is gone.
"""
from __future__ import annotations

import json
import re
import traceback
from collections.abc import Awaitable, Callable
from typing import Any

from aiohttp import web

from . import channel_routes, interactions
from .commands import errors_in, unknown_in
from .messages import Upload
from .record import Record
from .refusals import Refusal, Unknown
from .routes import NO_CONTENT, Asked, Route
from .state import State

PREFIX = "/api/v10"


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


ROUTES: tuple[Route, ...] = (
    Route("GET", "/users/@me", _me),
    Route("GET", "/oauth2/applications/@me", _application),
    Route("PUT", "/applications/{application_id}/commands", _sync_commands, takes_body=True),
    Route("PUT", "/applications/{application_id}/guilds/{server_id}/commands", _sync_commands, takes_body=True),
    *channel_routes.ROUTES,
    *interactions.ROUTES,
)


class Rest:
    """Answers the requests of one fake Discord, and tells the bot of what each changed through *dispatch*."""

    def __init__(
        self, state: State, record: Record, *, token: str, dispatch: Callable[..., Awaitable[None]],
    ) -> None:
        self._state = state
        self._record = record
        self._token = token
        self._dispatch = dispatch
        #: How many requests are being answered now.
        self.busy = 0
        #: Every request that was refused, and why.
        self.refused: list[str] = []

    async def handle(self, request: web.Request) -> web.Response:
        """Answer *request*, and record it with its answer."""
        self.busy += 1
        try:
            return await self._handle(request)
        finally:
            self.busy -= 1

    async def _handle(self, request: web.Request) -> web.Response:
        body: Any = None
        files: list[Upload] = []
        asked: Asked | None = None
        payload: Any
        try:
            body, files = await self._read(request)
            asked = self._let_in(request, body, files)
            status, payload = 200, asked.route.answer(asked)
        except Refusal as refusal:
            status, payload = refusal.status, refusal.payload
            self.refused.append(f"{request.method} {request.path}: {status}, {payload}")
        except Unknown as unknown:
            status, payload = self._fault(f"{request.method} {request.path}: {unknown}", request, body)
        except Exception as error:  # noqa: BLE001 - a defect of this server fails the run, never the bot
            status, payload = self._fault(
                f"{request.method} {request.path}: the fake server itself failed: {error!r}", request, body,
                traceback=traceback.format_exc(),
            )
        if payload is NO_CONTENT:
            status, payload = 204, None
        self._record.write(
            "request", method=request.method, path=request.path, query=dict(request.query), body=body,
            status=status, answer=payload,
            **({"files": [{"filename": each.filename, "size": len(each.data)} for each in files]} if files else {}),
        )
        if asked is not None and status < 300:
            for event, data, intent in asked.events:
                await self._dispatch(event, data, intent=intent)
        if status == 204:
            return web.Response(status=204)
        # discord.py reads an answer only where its type is exactly this, with no charset after it.
        return web.Response(body=json.dumps(payload).encode(), status=status, content_type="application/json")

    async def _read(self, request: web.Request) -> tuple[Any, list[Upload]]:
        """The body of *request*, and the files that came with it."""
        if request.content_type == "multipart/form-data":
            return await self._read_form(request)
        raw = await request.read()
        if not raw:
            return None, []
        if request.content_type != "application/json":
            raise Unknown(f"it carries a body of the type {request.content_type}, which this server does not read")
        return self._json(raw), []

    async def _read_form(self, request: web.Request) -> tuple[Any, list[Upload]]:
        body: Any = None
        files: list[Upload] = []
        async for part in await request.multipart():
            if not hasattr(part, "filename"):
                raise Unknown("it carries a form within a form")
            data = bytes(await part.read())
            if part.name == "payload_json":
                body = self._json(data)
            elif re.fullmatch(r"files\[\d+\]", part.name or "") and part.filename:
                kind = part.headers.get("Content-Type", "application/octet-stream")
                files.append(Upload(part.filename, kind, data))
            else:
                raise Unknown(f"it carries a form with a field this server does not know: {part.name}")
        return body, files

    @staticmethod
    def _json(raw: bytes) -> Any:
        try:
            return json.loads(raw)
        except ValueError:
            raise Refusal(400, 50109, "The request body contains invalid JSON.") from None

    def _let_in(self, request: web.Request, body: Any, files: list[Upload]) -> Asked:
        path = request.path.removeprefix(PREFIX)
        found = [
            (route, names) for route in ROUTES
            if path != request.path and (names := route.match(request.method, path)) is not None
        ]
        if not found:
            raise Unknown("this server does not know the request")
        route, names = found[0]
        if not route.by_token and request.headers.get("Authorization") != f"Bot {self._token}":
            self._record.fault(f"{request.method} {request.path}: it came with a token that is not the run's own")
            raise Refusal(401, 0, "401: Unauthorized")
        unknown = set(request.query) - route.query
        if unknown:
            raise Unknown(f"it asks for {sorted(unknown)}, which this server does not know")
        if (body is not None or files) and not route.takes_body:
            raise Unknown("it carries a body, which this server does not expect")
        if route.takes_body and body is None:
            raise Unknown("it carries no body")
        return Asked(self._state, self._record, route, names, dict(request.query), body, files)

    def _fault(self, fault: str, request: web.Request, body: Any, **detail: Any) -> tuple[int, Any]:
        self._record.fault(fault, query=dict(request.query), body=body, **detail)
        return 501, {"message": f"The fake Discord does not know this: {fault}", "code": 0}
