"""What the code must hold for one bot to serve one league, read from the source.

Every view and form derives from the league's own base classes, and every event listener asks whether the
server is the league's, so that none skips the check a command gets from the tree
(`src/leaguebot/framework/utils/league_server.py`). An item built at run time takes its handler when it is
made.
"""
from __future__ import annotations

import ast
from collections.abc import Iterator

from lint.report import check, outlived
from lint.source import all_sources, walk

#: discord.py's own bases for what a member presses or submits. `LayoutView` (Components v2) is not a
#: `View`, and a `DynamicItem` is answered by a plain view the library builds for it, so either would skip
#: `LeagueView`'s check as surely as a direct `View` would.
_DISCORD_UI_BASES = ("View", "Modal", "LayoutView", "BaseView", "DynamicItem")


@check("league-views", "ARC-PST-017", "ARC-SRV-001")
def every_view_and_modal_derives_from_the_league_s_own() -> list[str]:
    """A view derived from discord.py's own class directly would skip the check, silently.

    Read from the source rather than from the live classes, because several views are defined inside the
    function that posts them and exist only once it runs. A base written with a subscript, as
    `DynamicItem[Button]` is, is read without it."""
    found = []
    for path, tree in all_sources():
        if path == "framework/utils/league_server.py":
            continue
        for node in walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            for base in node.bases:
                named = base.value if isinstance(base, ast.Subscript) else base
                if ast.unparse(named).split(".")[-1] in _DISCORD_UI_BASES:
                    found.append(f"{path}:{node.lineno}: {node.name}({ast.unparse(base)}) is not the league's own")
    return found


#: Event handlers that do not ask whether the server is the league's, and why.
LISTENERS_NOT_ABOUT_A_SERVER = {
    ("__main__.py", "on_ready"): "starts the bot, before any server is in question",
    ("__main__.py", "on_disconnect"): "reports a lost connection to the host, whichever server",
    ("__main__.py", "_warn_if_serving_several"): (
        "warns the host of every server the bot sits in, the league's included, by design "
        "(framework/utils/league_server.py, 'Upon another server the bot stays, and refuses')"
    ),
}


def _event_handlers(tree: ast.Module) -> Iterator[ast.FunctionDef | ast.AsyncFunctionDef]:
    """Every function in *tree* the bot calls on a Discord event, however it is registered."""
    registered = {
        node.args[0].id
        for node in walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr == "add_listener" and node.args and isinstance(node.args[0], ast.Name)
    }
    for node in walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        decorators = [ast.unparse(d) for d in node.decorator_list]
        if node.name in registered or any(
            d.endswith("Cog.listener()") or d.endswith(".event") for d in decorators
        ):
            yield node


@check("listeners-ask-the-server", "ARC-SRV-001")
def every_event_listener_asks_whether_the_server_is_the_league_s() -> list[str]:
    """The command tree does not see events, so each listener asks `is_foreign_guild` itself, whether it is
    a cog's `@commands.Cog.listener()`, a `@bot.event` or a `bot.add_listener`."""
    found, present = [], set()
    for path, tree in all_sources():
        for handler in _event_handlers(tree):
            present.add((path, handler.name))
            asks = any(
                isinstance(call, ast.Call) and ast.unparse(call.func).endswith("is_foreign_guild")
                for call in ast.walk(handler)
            )
            if not asks and (path, handler.name) not in LISTENERS_NOT_ABOUT_A_SERVER:
                found.append(f"{path}:{handler.lineno}: {handler.name} does not ask `is_foreign_guild`")
    return found + outlived("LISTENERS_NOT_ABOUT_A_SERVER", LISTENERS_NOT_ABOUT_A_SERVER, present)


@check("callbacks-assigned")
def no_item_has_its_callback_assigned() -> list[str]:
    """A runtime-built button or menu takes its handler when it is made, which the type check can follow; an
    assignment to `.callback` it cannot."""
    return [
        f"{path}:{node.lineno}: hand the item its callback as it is made"
        for path, tree in all_sources()
        for node in walk(tree)
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
        for each in ast.walk(target)
        if isinstance(each, ast.Attribute) and isinstance(each.ctx, ast.Store) and each.attr == "callback"
    ]
