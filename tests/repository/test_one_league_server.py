"""What the code must hold for one bot to serve one league, read from the source.

Every view and form derives from the league's own base classes and every event listener asks whether
the server is the league's, so that none skips the check a command gets from the tree
(`src/leaguebot/framework/utils/league_server.py`). An item built at run time takes its handler when
it is made.
"""
from __future__ import annotations

import ast
import glob
import os

from tests.support.source import package_sources

#: discord.py's own bases for what a member presses or submits. `LayoutView` (Components v2)
#: is not a `View`, and a `DynamicItem` is answered by a plain view the library builds for it,
#: so either would skip `LeagueView`'s check as surely as a direct `View` would (#282).
_DISCORD_UI_BASES = ("View", "Modal", "LayoutView", "BaseView", "DynamicItem")


def _src_trees():
    """Every file of the package, as ``(path relative to it, parsed tree)``, from the parse the
    source checks share (`tests/support/source.py`)."""
    for source in package_sources():
        yield source.path, source.tree


def test_every_view_and_modal_derives_from_the_league_s_own():
    """A view derived from discord.py's own class directly would skip the check, silently.

    Read from the source rather than from the live classes, because several views are
    defined inside the function that posts them and exist only once it runs. A base written
    with a subscript, as `DynamicItem[Button]` is, is read without it.
    """
    direct = []
    for path, tree in _src_trees():
        if path == "framework/utils/league_server.py":
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            for base in node.bases:
                named = base.value if isinstance(base, ast.Subscript) else base
                if ast.unparse(named).split(".")[-1] in _DISCORD_UI_BASES:
                    direct.append(f"{path}: {node.name}({ast.unparse(base)})")
    assert direct == []


#: Event handlers that do not ask whether the server is the league's, and why.
_LISTENERS_NOT_ABOUT_A_SERVER = {
    ("__main__.py", "on_ready"): "starts the bot, before any server is in question",
    ("__main__.py", "on_disconnect"): "reports a lost connection to the host, whichever server",
    ("__main__.py", "_warn_if_serving_several"): (
        "warns the host of every server the bot sits in, the league's included, by design "
        "(framework/utils/league_server.py, 'Upon another server the bot stays, and refuses')"
    ),
}


def _event_handlers(tree):
    """Every function in *tree* the bot calls on a Discord event, however it is registered."""
    registered = {
        node.args[0].id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr == "add_listener" and node.args and isinstance(node.args[0], ast.Name)
    }
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        decorators = [ast.unparse(d) for d in node.decorator_list]
        if node.name in registered or any(
            d.endswith("Cog.listener()") or d.endswith(".event") for d in decorators
        ):
            yield node


def test_every_event_listener_asks_whether_the_server_is_the_league_s():
    """The command tree does not see events, so each listener asks `is_foreign_guild` itself
    (#244). This covers the next listener as well as today's (#282), whether it is a cog's
    `@commands.Cog.listener()`, a `@bot.event` or a `bot.add_listener`."""
    unasked = []
    for path, tree in _src_trees():
        for handler in _event_handlers(tree):
            asks = any(
                isinstance(call, ast.Call) and ast.unparse(call.func).endswith("is_foreign_guild")
                for call in ast.walk(handler)
            )
            if not asks and (path, handler.name) not in _LISTENERS_NOT_ABOUT_A_SERVER:
                unasked.append(f"{path}: {handler.name}")
    assert unasked == []


def test_every_listener_excused_from_the_check_still_exists():
    """An excuse for a listener that has gone would quietly excuse the next one of its name."""
    present = {
        (path, handler.name) for path, tree in _src_trees() for handler in _event_handlers(tree)
    }
    assert sorted(set(_LISTENERS_NOT_ABOUT_A_SERVER) - present) == []


def test_no_item_has_its_callback_assigned():
    """A runtime-built button or menu takes its handler when it is made, which the type
    check can follow; an assignment to `.callback` it cannot."""
    src = os.path.join(os.path.dirname(__file__), "..", "..", "src", "leaguebot")
    offenders = sorted(
        f"{os.path.relpath(path, src)}:{number}"
        for path in glob.glob(os.path.join(src, "**", "*.py"), recursive=True)
        for number, line in enumerate(open(path, encoding="utf-8"), start=1)
        if ".callback = " in line
    )
    assert offenders == []
