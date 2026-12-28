"""What the source says of the bot's own object: the attributes `LeagueBot` declares, the ways the code
reaches the bot, and the names it is bound to. The checks of `lookups.py` and `layout.py` read it.
"""
from __future__ import annotations

import ast
from functools import cache

from lint.source import all_sources, call_name, walk


#: The file declaring the bot's attributes, read for the class each one holds.
LEAGUE_BOT = "framework/utils/league_bot.py"


@cache
def files_by_module_name() -> dict[str, str]:
    """``"leaguebot.framework.services.posting.retry_service"`` to ``"framework/services/posting/retry_service.py"``, for
    every file of the package."""
    names: dict[str, str] = {}
    for path, _tree in all_sources():
        dotted = "leaguebot." + path[: -len(".py")].replace("/", ".")
        names[dotted.removesuffix(".__init__")] = path
    return names


def imported_names(tree: ast.Module, files: dict[str, str]) -> dict[str, str]:
    """Each name *tree* imports from a file of the package, to that file's dotted module: a
    class, a function or a constant named in a ``from … import …``, under the name it is bound
    to. Imports made only for the type check count, as an annotation names them."""
    names: dict[str, str] = {}
    for node in walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module in files:
            for alias in node.names:
                names[alias.asname or alias.name] = node.module
    return names


def annotated_class(annotation: ast.expr | None, imported: dict[str, str]) -> tuple[str, str] | None:
    """The ``(module, class)`` an annotation names, where it names one class the file imports
    from the package: ``Thing``, ``"Thing"``, ``Thing | None`` or ``"Thing | None"``. Anything
    else is left unresolved."""
    if annotation is None:
        return None
    if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
        try:
            annotation = ast.parse(annotation.value, mode="eval").body
        except SyntaxError:
            return None
    if isinstance(annotation, ast.BinOp) and isinstance(annotation.op, ast.BitOr):
        sides = [side for side in (annotation.left, annotation.right)
                 if not (isinstance(side, ast.Constant) and side.value is None)]
        if len(sides) != 1:
            return None
        annotation = sides[0]
    if isinstance(annotation, ast.Name) and annotation.id in imported:
        return imported[annotation.id], annotation.id
    return None


def bot_attributes(sources, files: dict[str, str]) -> dict[str, tuple[str, str]]:
    """Each attribute `LeagueBot` declares, to the ``(module, class)`` it holds."""
    for path, tree in sources:
        if path != LEAGUE_BOT:
            continue
        imported = imported_names(tree, files)
        return {
            node.target.id: found
            for cls in walk(tree)
            if isinstance(cls, ast.ClassDef) and cls.name == "LeagueBot"
            for node in cls.body
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
            for found in (annotated_class(node.annotation, imported),)
            if found is not None
        }
    return {}


def is_the_bot(node: ast.expr) -> bool:
    """Whether *node* is the bot as the code reaches it: ``bot``, ``….bot`` (``self.bot``,
    ``ctx.bot``) or ``bot_of(…)``."""
    return (
        (isinstance(node, ast.Name) and node.id == "bot")
        or (isinstance(node, ast.Attribute) and node.attr == "bot")
        or (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "bot_of")
    )


def service_on_the_bot(node: ast.expr, bot: dict[str, tuple[str, str]]) -> tuple[str, str] | None:
    """The ``(module, class)`` of the bot's attribute *node* reads: ``bot.X``, ``self.bot.X``,
    ``ctx.bot.X``, ``bot_of(…).X`` or ``getattr(bot, "X"[, default])``."""
    if isinstance(node, ast.Attribute) and is_the_bot(node.value):
        return bot.get(node.attr)
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr"
            and len(node.args) >= 2 and is_the_bot(node.args[0])
            and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str)):
        return bot.get(node.args[1].value)
    return None


def reaches_the_bot(node: ast.expr) -> bool:
    """Whether *node* is the bot as a service may reach it: as `is_the_bot` reads it, or as
    ``self._bot``, ``interaction.client`` or ``getattr(interaction, "client"[, d])``."""
    return (
        is_the_bot(node)
        or (isinstance(node, ast.Attribute) and node.attr in ("_bot", "client"))
        or (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "getattr" and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant) and node.args[1].value == "client")
    )


def attribute_read_on_the_bot(node: ast.AST) -> str | None:
    """The name of the bot's attribute *node* reads, ``bot.X`` or ``getattr(bot, "X"[, d])``,
    the bot reached as `reaches_the_bot` reads it; else None."""
    if (isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load)
            and reaches_the_bot(node.value)):
        return node.attr
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr"
            and len(node.args) >= 2 and reaches_the_bot(node.args[0])
            and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str)):
        return node.args[1].value
    return None


def visible(bound: dict[tuple[str, str], set[str]], path: str, function: str) -> set[str]:
    """The names bound to the bot that *function* in *path* sees: its own, and those of every
    function it is nested in, as a closure does."""
    return {
        name
        for (file, scope), names in bound.items()
        if file == path and (function == scope or function.startswith(f"{scope}."))
        for name in names
    }


def locals_bound_to_the_bot(nodes) -> dict[tuple[str, str], set[str]]:
    """The local names each function among *nodes* binds to the bot, keyed by file and function.

    A name is bound to the bot by a plain assignment of it, ``_bot = bot_of(…)`` or
    ``b: LeagueBot = self.bot``, the bot reached as `reaches_the_bot` reads it or through a name
    already bound to it; and by unpacking a call to a function of the same file that returns the
    bot, ``ok, _bot, _user_id = await self._guard(…)``, at the place in the tuple it returns the
    bot. A function returns the bot where one of its ``return`` statements gives it back whole or
    at that place in a tuple. Bindings are followed to a fixed point, so a helper returning what
    another helper returned is seen too. A function nested in another sees its enclosing
    function's names (`visible`)."""
    nodes = list(nodes)
    bound: dict[tuple[str, str], set[str]] = {}
    #: Each function returning the bot, by file and name, to the places it returns it at: an index
    #: into the tuple it returns, or None where it returns the bot whole.
    returns: dict[tuple[str, str], set[int | None]] = {}

    def is_the_bot(path: str, function: str, node: ast.expr) -> bool:
        return reaches_the_bot(node) or (
            isinstance(node, ast.Name) and node.id in visible(bound, path, function)
        )

    changed = True
    while changed:
        changed = False

        def add(table: dict, key: tuple[str, str], item) -> None:
            nonlocal changed
            if item not in table.setdefault(key, set()):
                table[key].add(item)
                changed = True

        for path, function, node in nodes:
            if isinstance(node, ast.Return) and node.value is not None:
                key = (path, function.rsplit(".", 1)[-1])
                if isinstance(node.value, ast.Tuple):
                    for index, element in enumerate(node.value.elts):
                        if is_the_bot(path, function, element):
                            add(returns, key, index)
                elif is_the_bot(path, function, node.value):
                    add(returns, key, None)
                continue
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                target, value = node.targets[0], node.value
            elif isinstance(node, ast.AnnAssign) and node.value is not None:
                target, value = node.target, node.value
            else:
                continue
            if isinstance(value, ast.Await):
                value = value.value
            places = (
                returns.get((path, call_name(value)), set()) if isinstance(value, ast.Call)
                else set()
            )
            if isinstance(target, ast.Name):
                if is_the_bot(path, function, value) or None in places:
                    add(bound, (path, function), target.id)
            elif isinstance(target, ast.Tuple):
                for index, element in enumerate(target.elts):
                    if index in places and isinstance(element, ast.Name):
                        add(bound, (path, function), element.id)
    return bound
