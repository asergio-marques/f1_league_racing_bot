"""The bot's source, read and parsed once for every check of a run.

The source is read, never imported, so a rule holds for code that only runs on a path no test takes.
A path is relative to the package, `src/leaguebot/`, with forward slashes on every host, and the files
come in sorted order, so nothing here depends on the host. The trees are shared: a check reads them
and never changes one.
"""
from __future__ import annotations

import ast
import re
from functools import cache
from pathlib import Path

from coverage_by_module import classify

ROOT = Path(__file__).resolve().parents[2]
#: The bot, as the one package it is installed as [ARC-LAY-001].
PACKAGE = ROOT / "src" / "leaguebot"

#: The entry point: it makes every hook, and signs up in their order the modules of each hook that
#: several join [ARC-LAY-018].
ENTRY_POINT = "__main__.py"


@cache
def all_sources() -> tuple[tuple[str, ast.Module], ...]:
    """Every file of the package, as ``(path relative to it, parsed tree)``, in sorted order."""
    return tuple(
        (path.relative_to(PACKAGE).as_posix(), ast.parse(path.read_text(encoding="utf-8"), str(path)))
        for path in sorted(PACKAGE.rglob("*.py"))
    )


@cache
def walk(tree: ast.Module) -> tuple[ast.AST, ...]:
    """Every node of *tree*, walked once for every check that reads it: the checks spend most of their time
    walking."""
    return tuple(ast.walk(tree))


def kind_of(path: str) -> str:
    """The kind of code a file of the package holds: the folder inside its part's or the
    framework's folder (``cogs``, ``services``, ``utils``, ``models`` or ``db``), ``utils`` for a
    file of the `utils` layer, which holds its helpers directly, or ``""`` for the entry point and a
    module's wiring (``<module>/wiring.py``), which keeps the entry point's rules."""
    parts = path.split("/")
    if parts[0] == "utils" and len(parts) == 2:
        return "utils"
    return parts[1] if len(parts) > 2 else ""


def module_of(path: str) -> str:
    """The module a file belongs to, or ``"entry point"`` for the entry point, which owns no table."""
    return "entry point" if path == "__main__.py" else classify(f"src/leaguebot/{path}")


@cache
def owners_of(tree: ast.Module) -> dict[ast.AST, str]:
    """Map every node of *tree* to the dotted name of the function or class it sits in."""
    owner: dict[ast.AST, str] = {}

    def visit(node: ast.AST, name: str) -> None:
        for child in ast.iter_child_nodes(node):
            owner[child] = name
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                visit(child, child.name if name == "<module>" else f"{name}.{child.name}")
            else:
                visit(child, name)

    visit(tree, "<module>")
    return owner


@cache
def all_nodes() -> tuple[tuple[str, str, ast.AST], ...]:
    """Every node in the package, as ``(file, function, node)``, walked once for all the rules."""
    return tuple(
        (path, owners.get(node, "<module>"), node)
        for path, tree in all_sources()
        for owners in (owners_of(tree),)
        for node in walk(tree)
    )


def nodes_of(source: str, path: str) -> list[tuple[str, str, ast.AST]]:
    """The nodes of *source*, read as the package file *path*: what `all_nodes` gives of one file, for
    trying a check on a sample by hand."""
    tree = ast.parse(source)
    owners = owners_of(tree)
    return [(path, owners.get(node, "<module>"), node) for node in walk(tree)]


def functions_among(nodes) -> dict[tuple[str, str], ast.AST]:
    """Every function among *nodes*, by ``(file, dotted name)``."""
    return {
        (path, node.name if owner == "<module>" else f"{owner}.{node.name}"): node
        for path, owner, node in nodes
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def call_name(call: ast.Call) -> str:
    """The name a call is made by: ``x`` for ``x(...)``, ``y`` for ``a.b.y(...)``."""
    func = call.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def sql_text(node: ast.AST) -> str | None:
    """The SQL a call passes, where it is written out in the call; None where it is not."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value for v in node.values if isinstance(v, ast.Constant))
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = sql_text(node.left), sql_text(node.right)
        return None if left is None else left + (right or "")
    return None


@cache
def docstrings_of(tree: ast.Module) -> set[int]:
    """The ids of every docstring's node in *tree*, which describe SQL rather than run it."""
    found = set()
    for node in walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                found.add(id(body[0].value))
    return found


def docstrings_among(nodes) -> set[int]:
    """The ids of the docstrings among *nodes*, each ``(file, function, node)``: those of every
    file whose module node is among them (`docstrings_of`)."""
    return {id_ for _path, _function, node in nodes if isinstance(node, ast.Module) for id_ in docstrings_of(node)}


def module_names() -> frozenset[str]:
    """Every module's name, core and the layers below it aside, as its folder has it; and each in the
    singular or the plural besides, as `images` is the image module's switch key."""
    folders = {path.name for path in PACKAGE.iterdir() if (path / "__init__.py").is_file()}
    names = folders - {"core", "framework", "utils"}
    return frozenset(names | {f"{name}s" for name in names} | {name.removesuffix("s") for name in names})


def names_among(path: str, words: frozenset[str]) -> list[str]:
    """A line for each of *words* that the code of the package file *path* names: as a word of an identifier,
    its parts split at each underscore and capital, or of a string. A docstring and a comment are prose and
    are not read."""
    tree = dict(all_sources())[path]
    docstrings = docstrings_of(tree)
    found = []
    for node in walk(tree):
        texts = [
            value for _field, value in ast.iter_fields(node)
            if isinstance(value, str) and id(node) not in docstrings
        ]
        for text in texts:
            parts = {part.lower() for part in re.findall(r"[A-Z]?[a-z]+|[A-Z]+", text)}
            found += [
                f"{path}:{getattr(node, 'lineno', '?')}: `{text.strip()[:60]}` names `{word}`"
                for word in sorted(parts & words)
            ]
    return sorted(set(found))
