"""The rules about what is read on the bot: the services, the change queue and the modules' services."""
from __future__ import annotations

import ast
from collections import Counter
from functools import cache

from lint.bot import (
    LEAGUE_BOT,
    annotated_class,
    attribute_read_on_the_bot,
    bot_attributes,
    files_by_module_name,
    imported_names,
    locals_bound_to_the_bot,
    reaches_the_bot,
    visible,
)
from lint.report import check, compare, outlived
from lint.source import (
    all_nodes,
    all_sources,
    call_name,
    functions_among,
    kind_of,
    module_names,
    module_of,
    names_among,
    walk,
)


# ── No service reaches the change queue through the bot ─────────────────────────────────────────


#: The bot's attribute that holds the change queue (`framework/utils/league_bot.py`).
CHANGE_QUEUE = "change_queue"


def _is_a_service_or_helper(path: str) -> bool:
    """Whether *path* is a service, a store or a helper: a file in a module's ``services``, ``stores`` or
    ``utils``."""
    return kind_of(path) in ("services", "stores", "utils")


def _queue_reached_through_the_bot_among(nodes) -> Counter[tuple[str, str]]:
    """The reads of the bot's change queue among *nodes* made in a service or a helper, counted
    by file and function."""
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in nodes:
        if _is_a_service_or_helper(path) and attribute_read_on_the_bot(node) == CHANGE_QUEUE:
            found[(path, function)] += 1
    return found


KNOWN_QUEUE_REACHED_THROUGH_THE_BOT: dict[tuple[str, str], tuple[int, str]] = {}


@check("queue-handed-to-services", "ARC-LAY-036")
def no_service_reaches_the_change_queue_through_the_bot() -> list[str]:
    """A service, a store or a helper is handed the change queue by whoever builds or calls it, and never
    looks it up on the bot [ARC-LAY-036] (#439 slice 6b, fold-in 6). A cog may read it there, as
    every command and press asks the queue on the bot. Today's reads are the callbacks of the
    views and forms in results' services files, listed under results' pass, which moves them
    (decision 20)."""
    return compare(
        _queue_reached_through_the_bot_among(all_nodes()),
        KNOWN_QUEUE_REACHED_THROUGH_THE_BOT,
    )


# ── No service looks another service up on the bot ──────────────────────────────────────────────


#: What `LeagueBot` (`framework/utils/league_bot.py`) declares that is not a service or a hook the
#: lookup check counts: the bot's own state, and the change queue, which the queue check counts.
_BOT_STATE_NOT_LOOKED_UP = frozenset({
    "db_path", "running_version", "running_version_date", CHANGE_QUEUE,
})


@cache
def _bot_attributes_looked_up() -> frozenset[str]:
    """The names a service or a helper may not look up on the bot: every attribute `LeagueBot`
    declares, which is each service, the router and the posters, each hook and the callbacks the
    builder sets, but not what the bot itself holds (`_BOT_STATE_NOT_LOOKED_UP`) or what discord.py's
    own `Bot` carries, which the class does not declare."""
    tree = dict(all_sources())[LEAGUE_BOT]
    league_bot = next(
        node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "LeagueBot"
    )
    return frozenset(
        node.target.id for node in league_bot.body
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
    ) - _BOT_STATE_NOT_LOOKED_UP


#: The helpers in core the cogs use, which reach core's services through the bot as a cog does
#: [ARC-LAY-035], by file and function, what a function nests included: the tier guards on a
#: command, the autocomplete, the checks that admit an interaction to the league's server, and the
#: bot's handler of an event's error, which the builder attaches to the bot as its `on_error`. The
#: lookup check does not count them.
COG_FACING_HELPERS = frozenset({
    ("core/utils/team_autocomplete.py", "team_autocomplete"),
    ("core/utils/channel_guard.py", "_tier_guard"),
    ("core/utils/channel_guard.py", "bot_setup_only"),
    ("core/utils/channel_guard.py", "server_owner_only"),
    ("framework/utils/league_server.py", "admits"),
    ("framework/utils/league_server.py", "is_foreign_guild"),
    ("framework/utils/league_server.py", "on_event_error"),
})


#: The helpers a service calls that may look a core service up on the bot, for good, with the reason.
LOOKUPS_ALLOWED: dict[tuple[str, str], str] = {
    ("framework/utils/league_server.py", "league_guild"): (
        "the one route from a job or a service to the league's server, which asks the "
        "framework's settings protocol, `league_settings`, to find it: handing the settings "
        "instead to every service that posts would add a parameter to each, for no rule gained "
        "[ARC-LAY-031]"
    ),
    ("framework/utils/interaction_errors.py", "report_failure"): (
        "the one failure path, which a service's view or a change's step calls with the "
        "interaction and which writes the failure's line through the bot's log writer: handing "
        "the router to each caller would add a parameter to each, for no rule gained "
        "[ARC-ERR-003]"
    ),
    ("framework/utils/log_lines.py", "record_refusal"): (
        "called only by `refuse`, whose reason it shares: it writes the one line of a refusal "
        "through the bot's log writer [ARC-ERR-008]"
    ),
    ("framework/utils/log_lines.py", "refuse"): (
        "the one way a command, button or form refuses, which a service's view or a change's "
        "step calls and which writes the refusal's line through the bot's log writer: handing the "
        "router to each caller would add a parameter to each, for no rule gained "
        "[ARC-ERR-008]"
    ),
    ("framework/utils/log_lines.py", "record_abandoned"): (
        "records a confirmation cancelled or left to lapse through the bot's log writer, for a "
        "service's view or a scheduled lapse, which have no router to hand it [ARC-ERR-008]"
    ),
}


def _passed_over_by_the_lookup_check(path: str, function: str) -> bool:
    """Whether *function* in *path* is, or is nested in, a cog-facing helper or an allowed lookup."""
    return any(
        file == path and (function == name or function.startswith(f"{name}."))
        for file, name in COG_FACING_HELPERS | LOOKUPS_ALLOWED.keys()
    )


def _service_lookups_among(nodes) -> Counter[tuple[str, str]]:
    """The services and hooks among *nodes* that a service or a helper looks up on the bot, ``bot.X``
    or ``getattr(bot, "X")`` for an `X` that `_bot_attributes_looked_up` names, the bot reached as `reaches_the_bot` reads it or through a
    local name bound to it (`locals_bound_to_the_bot`), counted by file and function. The change
    queue is the queue check's, and not counted here; nor are the cog-facing helpers
    (`COG_FACING_HELPERS`) and the lookups allowed for good (`LOOKUPS_ALLOWED`)."""
    nodes = list(nodes)
    bound = locals_bound_to_the_bot(nodes)

    def bot_local(path: str, function: str, node: ast.expr) -> bool:
        return isinstance(node, ast.Name) and node.id in visible(bound, path, function)

    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in nodes:
        if not _is_a_service_or_helper(path) or _passed_over_by_the_lookup_check(path, function):
            continue
        name = attribute_read_on_the_bot(node)
        if name is None and isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load) \
                and bot_local(path, function, node.value):
            name = node.attr
        elif (name is None and isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "getattr" and len(node.args) >= 2
                and bot_local(path, function, node.args[0])
                and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str)):
            name = node.args[1].value
        if name is not None and name in _bot_attributes_looked_up():
            found[(path, function)] += 1
    return found


KNOWN_SERVICE_LOOKUPS: dict[tuple[str, str], tuple[int, str]] = {
}


@check("services-handed-to-services", "ARC-LAY-035", "ARC-LAY-021")
def no_service_looks_another_service_up_on_the_bot() -> list[str]:
    """A service, a store or a helper is handed the services it needs by whoever builds it, and never looks
    one up on the bot [ARC-LAY-035] (#439 slice 6b, folded in at Gate 1). A cog may look a service
    up there, and so may a helper in core the cogs use, as a cog does; of the helpers a service
    calls, only those in `LOOKUPS_ALLOWED` may, for good, each with its reason. What is looked up is
    every service and hook `LeagueBot` declares, and the router. Today's lookups are listed under
    the pass of the module whose file makes them; a lookup a design pass removes deletes its line in
    that commit."""
    return compare(
        _service_lookups_among(all_nodes()),
        KNOWN_SERVICE_LOOKUPS,
    )


@check("lookups-allowed-still-there", "ARC-LAY-035")
def every_helper_the_lookup_check_passes_over_is_in_the_source() -> list[str]:
    """Each cog-facing helper and each allowed lookup names a function the source holds."""
    return outlived(
        "COG_FACING_HELPERS or LOOKUPS_ALLOWED",
        LOOKUPS_ALLOWED | dict.fromkeys(COG_FACING_HELPERS, "a helper the cogs use"),
        functions_among(all_nodes()),
    )


# ── Core reads no module's service on the bot, and the framework none of core's ─────────────────


#: Core and the two layers below the modules [ARC-LAY-002]: none of them reaches a module but
#: through the hooks it subscribes, so none reads a module's service on the bot.
BELOW_THE_MODULES = frozenset({"core", "framework", "utils"})


@cache
def _module_attributes_of_the_bot() -> frozenset[str]:
    """The attributes `LeagueBot` declares with a type from a module's package: a module's service,
    or the module's share of a hook. What core's own services and the framework's are typed with is
    not among them."""
    return frozenset(
        name
        for name, (dotted, _cls) in bot_attributes(all_sources(), files_by_module_name()).items()
        if dotted.split(".")[1] not in BELOW_THE_MODULES
    )


def _module_lookups_in_core_among(
    nodes, attributes: frozenset[str], parts: frozenset[str] = BELOW_THE_MODULES
) -> Counter[tuple[str, str]]:
    """The reads among *nodes*, each ``(file, function, node)``, of one of *attributes* on the bot
    from a file of core (its cogs, services and utils; the entry point builds the bot and is not
    core) or of a layer below the modules, or of *parts* where they are named, counted by file and function. The bot is reached as `reaches_the_bot` reads it, or
    through a local name bound to it (`locals_bound_to_the_bot`), as the lookup check follows it."""
    nodes = list(nodes)
    bound = locals_bound_to_the_bot(nodes)
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in nodes:
        if module_of(path) not in parts:
            continue
        name = attribute_read_on_the_bot(node)
        if name is None and isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load) \
                and isinstance(node.value, ast.Name) and node.value.id in visible(bound, path, function):
            name = node.attr
        elif (name is None and isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "getattr" and len(node.args) >= 2
                and isinstance(node.args[0], ast.Name) and node.args[0].id in visible(bound, path, function)
                and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str)):
            name = node.args[1].value
        if name in attributes:
            found[(path, function)] += 1
    return found


KNOWN_MODULE_LOOKUPS_IN_CORE: dict[tuple[str, str], tuple[int, str]] = {
}


@check("module-services-in-core", "ARC-MOD-001", "ARC-MOD-003")
def core_reads_no_module_s_service_on_the_bot() -> list[str]:
    """Core reaches a module only through the hooks the module subscribes [ARC-MOD-003], and the
    framework and `utils` reach one no more than core does, so no file of theirs or of core reads on
    the bot an attribute that `LeagueBot` types from a module's package: ``bot.X``, ``self.bot.X``,
    ``interaction.client.X``, ``bot_of(…).X``, ``getattr(bot, "X")``, or either through a local
    bound to the bot. A breach is keyed by the reading function, and listed with the issue that will
    fix it."""
    return compare(
        _module_lookups_in_core_among(all_nodes(), _module_attributes_of_the_bot()),
        KNOWN_MODULE_LOOKUPS_IN_CORE,
    )


#: The two layers below core [ARC-LAY-002].
BELOW_CORE = frozenset({"framework", "utils"})


#: The hooks that are the framework's own moments rather than core's: the bot starting.
FRAMEWORK_HOOKS = frozenset({"starting"})


@cache
def _core_attributes_of_the_bot() -> frozenset[str]:
    """The attributes `LeagueBot` declares with a type from core's package, core's services, and
    every hook it declares but the framework's own moments (`FRAMEWORK_HOOKS`): the hooks are core's
    moments, typed by the framework's hook types, which the framework and `utils` never read on the
    bot."""
    return frozenset(
        name
        for name, (dotted, _cls) in bot_attributes(all_sources(), files_by_module_name()).items()
        if dotted.split(".")[1] == "core"
        or (dotted == "leaguebot.framework.utils.hooks" and name not in FRAMEWORK_HOOKS)
    )


@check("core-services-in-the-framework", "ARC-LAY-007")
def the_framework_reads_no_service_of_core_s_on_the_bot() -> list[str]:
    """The framework asks and core answers [ARC-LAY-007]: what the machinery needs of the league it
    learns through a protocol of its own, which core's settings service fulfils and the builder
    hands over, never by reading one of core's services on the bot, which no import contract can
    see. Nor does `utils`, which knows nothing of the bot. Read as the module check reads a lookup
    in core (`_module_lookups_in_core_among`)."""
    return compare(
        _module_lookups_in_core_among(all_nodes(), _core_attributes_of_the_bot(), BELOW_CORE),
        {},
    )


# ── Every attribute attached to the bot is declared on it ───────────────────────────────────────

#: The attributes set on the bot by name that `LeagueBot` does not declare, and why.
SET_BY_NAME_ALLOWED = {
    "on_error": "discord.py's own method, replaced by the one handler of a listener's failure: the type check "
    "reads an assignment to it as one to a method",
}


@check("attributes-set-by-name", "ARC-LAY-037")
def every_attribute_set_on_the_bot_by_name_is_declared() -> list[str]:
    """The type check refuses an assignment to an attribute `LeagueBot` does not declare, and does not see one
    set with `setattr`, so this reads those: the bot reached as any other check reaches it, and the attribute
    declared on `LeagueBot`, or named in `SET_BY_NAME_ALLOWED` with its reason. One whose name is worked out
    at run time cannot be read, and is refused."""
    declared = {
        node.target.id
        for cls in walk(dict(all_sources())[LEAGUE_BOT])
        if isinstance(cls, ast.ClassDef) and cls.name == "LeagueBot"
        for node in cls.body
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
    }
    nodes = all_nodes()
    bound = locals_bound_to_the_bot(nodes)
    stated: set[tuple[str, str, str]] = set()
    for path, function, node in nodes:
        if isinstance(node, ast.arg) and node.annotation is not None and (
            annotated_class(node.annotation, imported_names(dict(all_sources())[path], files_by_module_name()))
            == ("leaguebot.framework.utils.league_bot", "LeagueBot")
        ):
            stated.add((path, function, node.arg))
    found, used = [], set()
    for path, function, node in nodes:
        if not (isinstance(node, ast.Call) and call_name(node) == "setattr" and len(node.args) == 3):
            continue
        held, name = node.args[0], node.args[1]
        if not reaches_the_bot(held) and not (
            isinstance(held, ast.Name)
            and (held.id in visible(bound, path, function) or (path, function, held.id) in stated)
        ):
            continue
        attribute = name.value if isinstance(name, ast.Constant) else None
        used.add(attribute)
        if attribute not in declared and attribute not in SET_BY_NAME_ALLOWED:
            found.append(f"{path} :: {function} sets `{ast.unparse(name)}` on the bot, which LeagueBot does not declare")
    return found + outlived("SET_BY_NAME_ALLOWED", SET_BY_NAME_ALLOWED, used - {None})


# ── The framework's module service names no module ──────────────────────────────────────────────

MODULE_SERVICE = "framework/services/switches/module_service.py"


@check("module-service-names-no-module", "ARC-MOD-011")
def the_module_service_names_no_module() -> list[str]:
    """Each module signs up the reader of its own switch under a key of its own, so the framework's module
    service names none: no name in its code and no string in it, a docstring aside, holds a module's name."""
    return names_among(MODULE_SERVICE, module_names())
