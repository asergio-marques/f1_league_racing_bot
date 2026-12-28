"""The rules about where code sits and what it may use, beside the import contracts of `.importlinter`.

The first checks hold what the contracts can see: a module's folder they do not name, a file outside
the kind folders they name by wildcard, and a run-time import behind their one permanent exception
would each pass them unnoticed.
"""
from __future__ import annotations

import ast
import configparser
import re
from collections import Counter

from lint.bot import (
    annotated_class,
    bot_attributes,
    files_by_module_name,
    imported_names,
    service_on_the_bot,
)
from lint.lookups import BELOW_THE_MODULES
from lint.report import check, compare
from lint.source import ENTRY_POINT, PACKAGE, ROOT, all_nodes, all_sources, call_name, classify, walk


# ── What the contracts can see ──────────────────────────────────────────────────────────────────


#: The import contracts, which `__main__.py` runs.
CONTRACTS = ROOT / ".importlinter"

#: The kinds of code a module's folder holds, each in a folder of its own [ARC-LAY-012]. The contracts
#: name code by these folders.
KINDS = frozenset({"cogs", "services", "stores", "models", "utils"})
#: The layers below core and the modules: `utils`, which imports nothing of the bot, and the framework,
#: which imports nothing of core or of any module [ARC-LAY-002]. Neither is a module: neither has a
#: switch or a wiring.
LAYERS = frozenset({"utils", "framework"})
#: A module's part of the builder, one file beside its kind folders and under the entry point's rules,
#: imported by the entry point alone [ARC-LAY-019, ARC-LAY-020]. Core has none: its part is the
#: builder's own.
WIRING = "wiring.py"
#: The contract that keeps every module's wiring to the entry point.
WIRING_CONTRACT = "nothing-imports-a-module-s-wiring-but-the-entry-point"
#: The name of a module's own contract, which states the modules it may use: its row of the dependency
#: table [ARC-MOD-002].
_MODULE_CONTRACT = re.compile(r"(?P<module>[a-z]+)-uses-no-other-module(?:-but-(?P<allowed>[a-z-]+))?")


def _contracts() -> configparser.ConfigParser:
    parser = configparser.ConfigParser()
    parser.read(CONTRACTS, encoding="utf-8")
    return parser


def _named(section: str, option: str) -> set[str]:
    """The modules a contract lists under *option*, without the package's name; none where there is no
    such contract."""
    listed = _contracts().get(f"importlinter:contract:{section}", option, fallback="")
    return {
        line.strip().removeprefix("leaguebot.")
        for line in listed.splitlines()
        if line.strip() and not line.strip().startswith("#")
    }


def modules() -> set[str]:
    """Every module's folder under `src/leaguebot/`, core's and the layers' aside."""
    return {path.name for path in PACKAGE.iterdir() if (path / "__init__.py").is_file()} - {"core"} - LAYERS


def _differs(section: str, option: str, wanted: set[str]) -> list[str]:
    """A line where the contract *section* does not list exactly *wanted* under *option*."""
    listed = _named(section, option)
    return [] if listed == wanted else [
        f".importlinter, {section}: {option} lacks {sorted(wanted - listed)} and "
        f"should not hold {sorted(listed - wanted)}"
    ]


@check("contracts-between-modules", "ARC-MOD-001", "ARC-MOD-002")
def every_module_is_under_the_rules_between_modules() -> list[str]:
    """The rules between modules name each module by hand, so a module's folder the contracts do not name
    would be under none of them: core could use it, and it could use anything. Adding a module adds it to
    `.importlinter`. Each module's contract says in its name which modules it may use, and forbids exactly
    the rest, so a module left out of another's forbidden list is found here.

    The modules a contract allows are the module's row of the dependency table in
    `core/models/module_dependencies.py`, with the image module besides, which every module may call
    without an entry, so the contracts and the table the switches read cannot drift apart."""
    from leaguebot.core.models.module_dependencies import needs

    every = modules()
    found = _differs("core-uses-no-module", "forbidden_modules", every)
    found += _differs("nothing-imports-the-entry-point", "source_modules", every | {"core"} | LAYERS)
    rows = {}
    for section in _contracts().sections():
        match = _MODULE_CONTRACT.fullmatch(section.removeprefix("importlinter:contract:"))
        if match is None:
            continue
        module, allowed = match["module"], set((match["allowed"] or "").split("-and-")) - {""}
        found += _differs(match[0], "source_modules", {module})
        found += _differs(match[0], "forbidden_modules", every - {module} - allowed)
        rows[module] = allowed
    found += [f".importlinter: no contract says which modules {module} may use" for module in sorted(every - set(rows))]
    for module, allowed in sorted(rows.items()):
        wanted = set() if module == "image" else set(needs(module)) | {"image"}
        if allowed != wanted:
            found.append(
                f".importlinter: {module}'s contract allows {sorted(allowed)}, and the dependency table "
                f"with image {sorted(wanted)}"
            )
    return found


@check("contracts-of-the-layers", "ARC-LAY-002", "ARC-LAY-003", "ARC-LAY-004")
def the_layers_below_core_use_no_league_rule() -> list[str]:
    """Each layer's contract forbids exactly core, every module and the entry point, and for `utils` the
    framework too [ARC-LAY-002]. The modules are named by hand, so a module added to the package and left
    out of a layer's contract would be one the layer could import: it is found here."""
    found = []
    for contract, layer, also_forbidden in (
        ("utils-imports-nothing-of-the-bot", "utils", {"framework"}),
        ("the-framework-uses-no-league-rule", "framework", set()),
    ):
        found += _differs(contract, "source_modules", {layer})
        found += _differs(contract, "forbidden_modules", modules() | {"core", "__main__"} | also_forbidden)
    return found


@check("folders-are-packages", "ARC-LAY-001")
def every_folder_of_the_package_is_a_package() -> list[str]:
    """import-linter reads only regular packages: a folder with no `__init__.py`, and every file beneath
    it, is left out of the import graph, and every contract passes without reading it."""
    return [
        f"{folder} has no __init__.py"
        for folder in sorted(
            {
                folder.as_posix()
                for path in PACKAGE.rglob("*.py")
                for folder in path.relative_to(PACKAGE).parents
                if not (PACKAGE / folder / "__init__.py").is_file()
            }
        )
    ]


def _placed(parts: tuple[str, ...]) -> bool:
    """Whether a file of the package, by the parts of its path, sits where its part or layer places it. A
    module's wiring is the one file a module keeps outside its kind folders; core and the framework keep
    none, and any other file there is out of place. The framework holds its kind folders as a part does,
    and its database code in `db/`; `stores/` holds its files directly; `utils` holds its helpers directly, one file to a topic, with no
    folders, and none named for a kind or the wiring, whose dotted name the contracts'
    `leaguebot.*.<kind>` would take for a kind folder."""
    if len(parts) == 1:
        return parts[0] in ("__init__.py", "__main__.py")
    if parts[0] == "utils":
        return len(parts) == 2 and parts[1].removesuffix(".py") not in KINDS | {"db", "wiring"}
    if len(parts) == 2:
        return parts[1] == "__init__.py" or (parts[1] == WIRING and parts[0] not in {"core"} | LAYERS)
    if parts[1] == "stores":
        return len(parts) == 3
    return parts[1] in KINDS or parts[:2] == ("framework", "db")


@check("files-in-their-folders", "ARC-LAY-012")
def every_file_sits_in_a_folder_the_contracts_name() -> list[str]:
    """A file outside its module's folders for each kind would escape every contract naming a kind
    (`leaguebot.*.services` and the rest), and a kind folder of a new name likewise."""
    return [
        f"{path} is outside the folders for each kind of code"
        for path, _tree in all_sources()
        if not _placed(tuple(path.split("/")))
    ]


@check("modules-have-a-wiring", "ARC-LAY-019", "ARC-LAY-020")
def every_module_has_its_wiring_and_only_the_entry_point_imports_it() -> list[str]:
    """Each module's wiring signs it up as the builder asks, and nothing but the entry point imports one:
    not a module's own services, cogs, models or utilities, not core, and not another module's wiring. A
    source module the contract names is a kind folder, not the module, as import-linter passes over an
    import between a module and what lies within it."""
    return [
        f"{module} has no {WIRING}" for module in sorted(modules()) if not (PACKAGE / module / WIRING).is_file()
    ] + _differs(WIRING_CONTRACT, "forbidden_modules", {"*.wiring"}) + _differs(
        WIRING_CONTRACT, "source_modules", {f"*.{kind}" for kind in KINDS} | {"*.wiring", "*.db"}
    )


#: What stands in a dotted name for a store: `leaguebot.<part>.stores`, and the store after it.
_STORES = re.compile(r"leaguebot\.(?P<part>\w+)\.stores(?:\.\w+)*")


@check("stores-used-by-their-services", "ARC-LAY-040", "ARC-LAY-030", "ARC-LAY-032")
def only_a_part_s_own_services_import_its_stores() -> list[str]:
    """A store is imported by the services of its own part and by nothing else: not by a cog, a helper, a
    model, a wiring or the entry point, not by another store, and not by another part, which asks the
    owner's service [ARC-LAY-040]. An import for the type checker counts. A service names the store it
    imports, ``from leaguebot.<part>.stores import <store>``, or what it wants of one: the folder imported
    whole, a plain ``import`` and a relative one are refused, as `awaits-inside-a-save` would not know a
    call through them for a store's."""
    found = []
    for path, tree in all_sources():
        for node in walk(tree):
            if isinstance(node, ast.ImportFrom):
                names = [f"{node.module or ''}.{alias.name}" for alias in node.names]
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            else:
                continue
            for name in names:
                match = _STORES.match(name)
                if isinstance(node, ast.ImportFrom) and node.level and "stores" in name.split("."):
                    found.append(f"{path}:{node.lineno}: imports a store by a relative import")
                elif match is None:
                    continue
                elif not path.startswith(f"{match['part']}/services/"):
                    found.append(f"{path}:{node.lineno}: imports `{name}`, a store of {match['part']}'s")
                elif isinstance(node, ast.Import) or name == f"leaguebot.{match['part']}.stores":
                    found.append(f"{path}:{node.lineno}: imports `{name}`; name the store, `from leaguebot.{match['part']}.stores import ...`")
    return found


#: The topic folders of each part whose services are grouped [ARC-LAY-013]. Core's each hold a league
#: rule of core's own, the hub and what core asks of the modules (`modules/`) among them: core holds no
#: plumbing since the framework took it. The framework's are the change queue, posting to Discord, the
#: modules' switches, and the scheduler's timers with the start-up sweep.
SERVICE_FOLDERS = {
    "core": frozenset(
        {"seasons", "cancellations", "rounds", "drivers", "settings", "test_mode", "upkeep", "modules"}
    ),
    "framework": frozenset({"queue", "posting", "switches", "jobs"}),
}


@check("services-in-topic-folders", "ARC-LAY-013")
def services_sit_in_topic_folders() -> list[str]:
    """Core's and the framework's services are grouped by topic into packages, so that a later review of
    what each holds can move a whole folder rather than sort its files again. Every named folder is there,
    none other is, and no file sits outside them."""
    found = []
    for part, topics in SERVICE_FOLDERS.items():
        services = PACKAGE / part / "services"
        found += [
            f"{part}/services/{path.name} is in no topic folder"
            for path in sorted(services.glob("*.py")) if path.name != "__init__.py"
        ]
        folders = {path.name for path in services.iterdir() if (path / "__init__.py").is_file()}
        found += [f"{part}/services/{name} is no topic in SERVICE_FOLDERS" for name in sorted(folders - topics)]
        found += [f"SERVICE_FOLDERS names {part}/services/{name}, which is gone" for name in sorted(topics - folders)]
    return found


@check("bot-type-imports", "ARC-LAY-005")
def the_bot_s_type_names_the_services_for_the_type_checker_only() -> list[str]:
    """The one permanent exception in `.importlinter` lets the bot's type import every service, the
    modules' among them, because it does so under `TYPE_CHECKING` and nothing runs because of it
    [ARC-LAY-005]. Imported at run time, core would load the modules' code the moment anything imports the
    bot's type."""
    tree = dict(all_sources())["framework/utils/league_bot.py"]
    guarded = {
        id(inner)
        for node in walk(tree)
        if isinstance(node, ast.If) and ast.unparse(node.test) in ("TYPE_CHECKING", "typing.TYPE_CHECKING")
        for statement in node.body
        for inner in ast.walk(statement)
    }
    return [
        f"framework/utils/league_bot.py:{node.lineno}: `{ast.unparse(node)}` runs outside TYPE_CHECKING"
        for node in walk(tree)
        if id(node) not in guarded
        and (
            (isinstance(node, ast.ImportFrom) and ".services" in (node.module or ""))
            or (isinstance(node, ast.Import) and any(".services" in alias.name for alias in node.names))
        )
    ]


# ── No private name crosses a module ────────────────────────────────────────────────────────────


def _is_private(name: str) -> bool:
    return name.startswith("_") and not name.startswith("__")


def _private_names_among(sources, files: dict[str, str]) -> Counter[tuple[str, str]]:
    """The private names each file of *sources* uses from another module, counted by file and
    name. A name is reached through a module the file imports (``module._name``, or ``from
    module import _name``), or through an object whose class the code states (#439 slice 6b):
    the bot's attribute, read as `service_on_the_bot` reads it, and a parameter or local
    annotated with a class the file imports, or bound from either, each keyed as
    ``module.Class._name``. A receiver whose class the code does not state is left alone."""
    bot = bot_attributes(sources, files)
    found: Counter[tuple[str, str]] = Counter()
    for path, tree in sources:
        here = classify(f"src/leaguebot/{path}")
        aliases: dict[str, str] = {}
        uses: list[tuple[str, str]] = []
        for node in walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.asname and alias.name in files:
                        aliases[alias.asname] = alias.name
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                for alias in node.names:
                    as_module = f"{node.module}.{alias.name}"
                    if as_module in files:
                        aliases[alias.asname or alias.name] = as_module
                    elif _is_private(alias.name) and node.module in files:
                        uses.append((node.module, alias.name))
        for node in walk(tree):
            if (isinstance(node, ast.Attribute) and _is_private(node.attr)
                    and isinstance(node.value, ast.Name) and node.value.id in aliases):
                uses.append((aliases[node.value.id], node.attr))
        imported = imported_names(tree, files)

        def visit(scope: ast.AST, known: dict[str, tuple[str, str]]) -> None:
            """Count the private names read through a stated class in *scope*, which sees the
            names its enclosing functions bound as well as its own."""
            known = dict(known)
            if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
                arguments = scope.args
                for arg in [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]:
                    stated = annotated_class(arg.annotation, imported)
                    if stated is not None:
                        known[arg.arg] = stated
            body: list[ast.AST] = []
            nested: list[ast.AST] = []
            pending = list(ast.iter_child_nodes(scope))
            while pending:
                node = pending.pop()
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    nested.append(node)
                    continue
                body.append(node)
                pending.extend(ast.iter_child_nodes(node))
            for node in body:
                if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                    stated = annotated_class(node.annotation, imported)
                    if stated is not None:
                        known[node.target.id] = stated
                elif isinstance(node, ast.Assign) and len(node.targets) == 1 \
                        and isinstance(node.targets[0], ast.Name):
                    stated = service_on_the_bot(node.value, bot)
                    if stated is None and isinstance(node.value, ast.Name):
                        stated = known.get(node.value.id)
                    if stated is not None:
                        known[node.targets[0].id] = stated
            for node in body:
                if not (isinstance(node, ast.Attribute) and _is_private(node.attr)):
                    continue
                receiver = node.value
                stated = service_on_the_bot(receiver, bot)
                if stated is None and isinstance(receiver, ast.Name):
                    stated = known.get(receiver.id)
                if stated is not None:
                    module, cls = stated
                    uses.append((module, f"{cls}.{node.attr}"))
            for node in nested:
                visit(node, known)

        visit(tree, {})
        for module, name in uses:
            if classify(f"src/leaguebot/{files[module]}") != here:
                found[(path, f"{module}.{name}")] += 1
    return found


KNOWN_PRIVATE_NAMES_ACROSS_MODULES: dict[tuple[str, str], tuple[int, str]] = {
}


@check("private-names", "ARC-MOD-031")
def no_private_name_crosses_a_module() -> list[str]:
    """A name starting with an underscore is used only inside its own module [ARC-MOD-031] (PEP
    8). A module is what `classify()` in `tools/coverage_by_module.py` says it is. Here a
    breach is keyed by the file using the name and the name it uses, and the issue is the pass
    of the module that owns the name: it either makes the name public or moves the code that
    needs it."""
    return compare(
        _private_names_among(all_sources(), files_by_module_name()),
        KNOWN_PRIVATE_NAMES_ACROSS_MODULES,
    )


# ── A hook one module joins is signed up in that module's wiring ────────────────────────────────


def _root_of_the_subscriber(expr: ast.expr) -> tuple[str, str] | None:
    """What a subscriber is reached through: ``("bot", attribute)`` for one of the bot's services,
    ``("name", name)`` for a name, or None. A `partial` and a call are followed to the function
    they wrap, an attribute to what it is read on."""
    while True:
        if isinstance(expr, ast.Call):
            if call_name(expr) == "partial" and expr.args:
                expr = expr.args[0]
            else:
                expr = expr.func
        elif isinstance(expr, ast.Attribute):
            if isinstance(expr.value, ast.Name) and expr.value.id == "bot":
                return ("bot", expr.attr)
            expr = expr.value
        elif isinstance(expr, ast.Name):
            return ("name", expr.id)
        else:
            return None


def _sign_ups_among(nodes, bot: dict[str, str]) -> dict[str, set[str]]:
    """Each hook signed up among *nodes* of the entry point, by how its subscription reads it
    (``bot.round_leads_read``), to the modules whose functions it signs up. A subscriber's module
    is the package it is imported from, the module of the bot's attribute it is read on (*bot*,
    attribute to module), or, for a loop's name, the modules of everything the loop runs over; a
    subscriber of core's, or one no module can be told for, names none."""
    nodes = [(path, function, node) for path, function, node in nodes if path == ENTRY_POINT]
    imported: dict[tuple[str, str], dict[str, str]] = {}
    #: Each node inside a loop over a written-out sequence, to the loop's name and what it runs over.
    looped: dict[int, tuple[str, list[ast.expr]]] = {}
    for _path, function, node in nodes:
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("leaguebot."):
            for alias in node.names:
                imported.setdefault((ENTRY_POINT, function), {})[alias.asname or alias.name] = (
                    node.module.split(".")[1]
                )
        elif isinstance(node, ast.For) and isinstance(node.target, ast.Name) \
                and isinstance(node.iter, (ast.Tuple, ast.List)):
            for statement in node.body:
                for inner in ast.walk(statement):
                    looped[id(inner)] = (node.target.id, list(node.iter.elts))

    def modules_of(expr: ast.expr, function: str, call: ast.Call) -> set[str]:
        root = _root_of_the_subscriber(expr)
        if root is None:
            return set()
        how, name = root
        if how == "bot":
            return {bot[name]} - BELOW_THE_MODULES if name in bot else set()
        loop_name, over = looped.get(id(call), ("", []))
        if name == loop_name:
            return {module for each in over for module in modules_of(each, function, call)}
        module = {
            imported_name: package
            for (_file, scope), names in imported.items()
            if scope in ("<module>", function) or function.startswith(f"{scope}.")
            for imported_name, package in names.items()
        }.get(name)
        return {module} - BELOW_THE_MODULES if module else set()

    joined: dict[str, set[str]] = {}
    for _path, function, node in nodes:
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "subscribe" and node.args:
            joined.setdefault(ast.unparse(node.func.value), set()).update(
                modules_of(node.args[0], function, node)
            )
    return joined


def _modules_of_the_bot_s_attributes() -> dict[str, str]:
    """Each attribute `LeagueBot` declares, to the module (or core) whose type it holds."""
    return {
        name: dotted.split(".")[1]
        for name, (dotted, _cls) in bot_attributes(all_sources(), files_by_module_name()).items()
    }


@check("hooks-signed-up-in-wirings", "ARC-LAY-019")
def the_entry_point_signs_up_no_hook_one_module_joins() -> list[str]:
    """A hook one module joins is signed up in that module's wiring (`<module>/wiring.py`); the entry point
    signs up only the hooks several modules join, each in the order its subscribers are called
    [ARC-LAY-019]."""
    joined = _sign_ups_among(all_nodes(), _modules_of_the_bot_s_attributes())
    return [
        f"{ENTRY_POINT}: `{hook}` is joined by {min(modules_)} alone; sign it up in {min(modules_)}/{WIRING}"
        for hook, modules_ in sorted(joined.items()) if len(modules_) == 1
    ]
