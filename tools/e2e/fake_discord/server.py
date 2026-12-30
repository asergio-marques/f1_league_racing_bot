"""The fake Discord as one thing to start and stop, on this machine alone and on a port nothing else uses."""
from __future__ import annotations

import secrets

from aiohttp import web

from .gateway import Gateway
from .messages import FILES, MOST_REQUEST_BYTES
from .record import Record
from .rest import Rest
from .state import State, new_state


class FakeDiscord:
    """A fake Discord holding *state*. It outlives the bot's restarts, as the real one does.

    The token it takes is its own, made up afresh for every run.
    """

    def __init__(self, record: Record, state: State | None = None) -> None:
        self.record = record
        self.state = state or new_state()
        self.token = f"fake.{secrets.token_hex(16)}"
        self.address = ""
        self.gateway = Gateway(
            self.state, record, token=self.token, url=lambda: f"ws://{self.address}/gateway",
        )
        self.rest = Rest(self.state, record, token=self.token, dispatch=self.gateway.dispatch)
        self._runner: web.AppRunner | None = None

    async def start(self) -> None:
        application = web.Application(client_max_size=4 * MOST_REQUEST_BYTES)
        application.router.add_get("/gateway", self.gateway.connect)
        application.router.add_get(f"{FILES}/{{id}}/{{name}}", self._file)
        application.router.add_route("*", "/{path:.*}", self.rest.handle)
        self._runner = web.AppRunner(application, access_log=None)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        host, port = self._runner.addresses[0][:2]
        self.address = self.state.address = f"{host}:{port}"
        self.record.write("server started", address=self.address)

    async def _file(self, request: web.Request) -> web.Response:
        """A file, for whoever has its address, as Discord gives one: it asks for no token."""
        file = self.state.file(request.match_info["id"])
        found = file is not None and file.filename == request.match_info["name"]
        self.record.write("request", method="GET", path=request.path, status=200 if found else 404)
        if file is None or not found:
            self.record.fault(f"The bot asked for a file that is not there: {request.path}")
            return web.Response(status=404)
        return web.Response(body=file.data, content_type=file.content_type)

    async def stop(self) -> None:
        await self.gateway.close()
        if self._runner is not None:
            await self._runner.cleanup()
        self.record.write("server stopped")
