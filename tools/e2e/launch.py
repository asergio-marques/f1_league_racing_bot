"""Start the bot against the fake Discord, as `python -m leaguebot` starts it against the real one.

`bot_process.py` runs this, in the bot host folder of a run, with the address of the fake Discord in
`E2E_DISCORD`. The bot and discord.py are not changed: discord.py keeps Discord's three addresses in three
class attributes, and they are set here before the bot is loaded. Its pictures are drawn by the Inkscape it
finds, through a script that writes down how long each took.

Four guards are set before it too:

- **The bot under test is the run's copy.** Where `leaguebot` would load from anywhere else, nothing starts.
- **Nothing leaves this machine.** A connection to anywhere else is refused, and said on a line that starts
  with `GUARD`, which fails the run. It is an audit hook, which nothing the bot does can take off. It does not
  reach into the programs the bot starts, git and Inkscape, which have no business with the network.
- **Ctrl-C works.** A program started from a background shell is told to ignore it, and so is every program
  it starts in turn: the bot could then be stopped only by killing it.
- **The bot does not outlive its run.** Its standard input is a pipe from the run, which closes when the run
  ends however it ends. The bot is then stopped as Ctrl-C stops it, and ended if that does not do it, with
  whatever it started.
"""
from __future__ import annotations

import importlib.util
import os
import runpy
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

GUARD = "GUARD"

#: How long the bot has to stop once its run has gone.
SECONDS_TO_STOP = 30

_HERE = {"127.0.0.1", "::1", "localhost"}


def _say(line: str) -> None:
    os.write(2, f"{GUARD}: {line}\n".encode())


def _refuse_other_machines(event: str, args: tuple[Any, ...]) -> None:
    if event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
        address = args[1]
        # Anything but a pair or more is the path of a socket on this machine.
        host = address[0] if isinstance(address, tuple) else None
    elif event in ("socket.getaddrinfo", "socket.gethostbyname"):
        host = args[0]
    else:
        return
    if isinstance(host, bytes):
        host = host.decode(errors="replace")
    if host is not None and host not in _HERE:
        _say(f"the bot tried to reach another machine, {host}, and was refused")
        raise PermissionError(f"An end-to-end run may not reach {host}")


def _stop_with_the_run() -> None:
    while os.read(0, 1024):
        pass
    _say("the run has gone, so the bot is stopped")
    os.kill(os.getpid(), signal.SIGINT)
    time.sleep(SECONDS_TO_STOP)
    os.killpg(0, signal.SIGKILL)


def _time_inkscape() -> None:
    """Have the bot draw through `inkscape_timer.sh`, which runs the Inkscape the bot itself finds."""
    from leaguebot.image.services.render import image_render_service

    found = image_render_service.find_converter()
    if found is not None:
        os.environ["E2E_INKSCAPE"] = found
        os.environ[image_render_service.INKSCAPE_ENV_VAR] = str(Path(__file__).with_name("inkscape_timer.sh"))
    image_render_service.reset_converter_cache()


def main() -> None:
    signal.signal(signal.SIGINT, signal.default_int_handler)

    found = importlib.util.find_spec("leaguebot")
    copy = Path.cwd() / "src"
    if found is None or found.origin is None or not Path(found.origin).is_relative_to(copy):
        _say(f"the bot would load from {found and found.origin}, not from the run's copy in {copy}")
        sys.exit(1)

    import discord.asset
    import discord.gateway
    import discord.http
    import yarl

    address = os.environ["E2E_DISCORD"]
    discord.http.Route.BASE = f"http://{address}/api/v10"
    discord.gateway.DiscordWebSocket.DEFAULT_GATEWAY = yarl.URL(f"ws://{address}/gateway")
    discord.asset.Asset.BASE = f"http://{address}/cdn"

    sys.addaudithook(_refuse_other_machines)
    _time_inkscape()
    threading.Thread(target=_stop_with_the_run, daemon=True).start()
    runpy.run_module("leaguebot", run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
