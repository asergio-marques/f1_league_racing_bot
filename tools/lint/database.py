"""The rules about the database: where its code sits, what a save may do, and whose table each is."""
from __future__ import annotations

import ast
import re
import sqlite3
import tempfile
from collections import Counter
from functools import cache
from pathlib import Path

from lint.report import check, compare, outlived
from lint.source import (
    ROOT,
    all_nodes,
    all_sources,
    call_name,
    docstrings_among,
    docstrings_of,
    kind_of,
    module_of,
    sql_text,
)
from lint.tables import DESIGN_FILES, KNOWN_WRITES, OWN_COLUMNS, STILL_SPREAD, TABLE_OWNER, writer_name, writers_named


# ── Database code lives only in services and stores ─────────────────────────────────────────────


#: The calls that run SQL, whatever they are called on.
SQL_CALLS = frozenset({"execute", "executemany", "executescript", "execute_fetchall", "execute_insert"})


def opens_a_connection(call: ast.Call) -> bool:
    """Whether *call* opens a database connection: `get_connection(...)` or a driver's `connect`."""
    func = call.func
    if isinstance(func, ast.Name):
        return func.id == "get_connection"
    return isinstance(func, ast.Attribute) and (
        func.attr == "get_connection"
        or (func.attr == "connect" and isinstance(func.value, ast.Name)
            and func.value.id in ("aiosqlite", "sqlite3"))
    )


def _database_code_outside_services() -> Counter[tuple[str, str]]:
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in all_nodes():
        if kind_of(path) in ("services", "db") or not isinstance(node, ast.Call):
            continue
        if (call_name(node) in SQL_CALLS and kind_of(path) != "stores") or opens_a_connection(node):
            found[(path, function)] += 1
    return found


KNOWN_DATABASE_CODE_OUTSIDE_SERVICES: dict[tuple[str, str], tuple[int, str]] = {}


@check("database-code-in-services", "ARC-DAT-001", "ARC-DAT-029", "ARC-LAY-022")
def database_code_lives_only_in_services() -> list[str]:
    """A cog, and the start-up code, open no connection and run no SQL [ARC-DAT-001], and a store, which
    runs SQL on the connection it is handed, opens none [ARC-DAT-029]. Each call to `execute` and the
    like, and each connection opened, counts once."""
    return compare(
        _database_code_outside_services(),
        KNOWN_DATABASE_CODE_OUTSIDE_SERVICES,
    )


# ── Nothing is awaited between a write and its commit, but the connection itself ────────────────


#: SQL that changes the database, as the first word of a statement.
_WRITE = re.compile(r"^\s*(INSERT|UPDATE|DELETE|REPLACE)\b", re.IGNORECASE)


#: What may be awaited on a cursor while a write is open: reading its rows, or closing it.
_CURSOR_CALLS = frozenset({"fetchone", "fetchall", "fetchmany", "close"})


#: `leaguebot.framework.db.database`'s helper that reads a cursor's one row, which is a cursor call by another name.
_CURSOR_HELPERS = frozenset({"sole_row"})


def _awaits_in_order(body: list[ast.stmt]) -> list[ast.Await]:
    """Every `await` in *body*, in source order, leaving out any nested function's own."""
    found: list[ast.Await] = []

    def visit(node: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                continue
            if isinstance(child, ast.Await):
                found.append(child)
            visit(child)

    for statement in body:
        if isinstance(statement, ast.Await):
            found.append(statement)
        visit(statement)
    return sorted(found, key=lambda node: (node.lineno, node.col_offset))


def _on_the_connection(awaited: ast.AST, connection: str) -> bool:
    """Whether *awaited* works on the open connection: a call on it, on a cursor, or given it."""
    if not isinstance(awaited, ast.Call):
        return False
    func = awaited.func
    if isinstance(func, ast.Attribute):
        if isinstance(func.value, ast.Name) and func.value.id == connection:
            return True
        if func.attr in _CURSOR_CALLS:
            return True
    if isinstance(func, ast.Name) and func.id in _CURSOR_HELPERS:
        return True
    arguments = list(awaited.args) + [keyword.value for keyword in awaited.keywords]
    return any(isinstance(argument, ast.Name) and argument.id == connection for argument in arguments)


#: How a function's annotation names a connection (`list[Connection]` is not one).
_CONNECTION_TYPES = frozenset({"aiosqlite.Connection", "Connection"})


def _handed_connection(function: ast.FunctionDef | ast.AsyncFunctionDef) -> str | None:
    """The name of the connection *function* is handed, or None where it is handed none: any
    parameter after `self` or `cls`, keyword-only included, that is named `db` or annotated as a
    connection. A function given the connection as a keyword is held as one given it first, for the
    scan lets a call that hands the connection on pass on the strength of the callee being held."""
    parameters = [*function.args.posonlyargs, *function.args.args, *function.args.kwonlyargs]
    for parameter in parameters:
        if parameter.arg in ("self", "cls"):
            continue
        annotation = (
            ast.unparse(parameter.annotation).replace("\"", "").replace("'", "")
            if parameter.annotation else ""
        )
        if parameter.arg == "db" or annotation.removesuffix(" | None") in _CONNECTION_TYPES:
            return parameter.arg
    return None


def _takes_it_optionally(function: ast.FunctionDef | ast.AsyncFunctionDef, name: str) -> bool:
    """Whether the parameter *name* of *function* may be left out: its default is `None`,
    positional or keyword-only, or its annotation says `| None`."""
    positional = [*function.args.posonlyargs, *function.args.args]
    defaults = [None] * (len(positional) - len(function.args.defaults)) + list(function.args.defaults)
    pairs = [*zip(positional, defaults), *zip(function.args.kwonlyargs, function.args.kw_defaults)]
    for parameter, default in pairs:
        if parameter.arg != name:
            continue
        if isinstance(default, ast.Constant) and default.value is None:
            return True
        return parameter.annotation is not None and ast.unparse(parameter.annotation).endswith("| None")
    return False


def _connections_it_opens(function: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    """The connections *function* opens itself, by name. Only a function that takes a connection
    *optionally* (`_takes_it_optionally`) may open its own where it is handed none: it is held to
    the rule on the handed one, and works on its own as any function that opens one does, the scan
    being unable to tell which branch ran, and the one with no save open being the one that opens.
    A function that must be given the connection opens none, and one it opens is counted."""
    return [
        item.optional_vars.id
        for node in ast.walk(function) if isinstance(node, ast.AsyncWith)
        for item in node.items
        if isinstance(item.context_expr, ast.Call) and opens_a_connection(item.context_expr)
        and isinstance(item.optional_vars, ast.Name)
    ]


def _step_functions(nodes: list[tuple[str, str, ast.AST]]) -> set[tuple[str, str]]:
    """The functions a `Step(...)` is given to run on the save's connection, as ``(file, name)``:
    the function passed as the run of a `StepKind.SAVE` step, and the `record=` of any step, where
    the call names it plainly. What the scan cannot see by name, it cannot follow."""
    named: set[tuple[str, str]] = set()
    for path, _function, node in nodes:
        if not (isinstance(node, ast.Call) and call_name(node) == "Step"):
            continue
        saves = (
            len(node.args) > 2 and isinstance(node.args[1], ast.Attribute) and node.args[1].attr == "SAVE"
        )
        given = [node.args[2]] if saves else []
        given += [keyword.value for keyword in node.keywords if keyword.arg == "record"]
        named |= {(path, each.id) for each in given if isinstance(each, ast.Name)}
    return named


@cache
def _store_names() -> dict[str, frozenset[str]]:
    """The names each file imports from a part's ``stores`` folder: a store, or a function of one. No other
    form of import reaches one (`stores-used-by-their-services`)."""
    return {
        path: frozenset(
            alias.asname or alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and re.match(r"leaguebot\.\w+\.stores\b", node.module or "")
            for alias in node.names
        )
        for path, tree in all_sources()
    }


def _calls_a_store(path: str, awaited: ast.AST) -> bool:
    """Whether *awaited*, in the file *path*, is a call of a store's function, which writes on the connection
    it is given."""
    if not isinstance(awaited, ast.Call):
        return False
    func = awaited.func
    name = func.value if isinstance(func, ast.Attribute) else func
    return isinstance(name, ast.Name) and name.id in _store_names()[path]


def _awaits_inside_a_write(nodes=None) -> Counter[tuple[str, str]]:
    """Each await, by file and function, that is not the open connection's while a save is open: in
    an `async with` that opens a connection, between a write and its commit; and in a function
    handed the connection of a save (`_handed_connection`) or given to a step as its save or its
    record (`_step_functions`), anywhere in its body, since the save is open throughout."""
    nodes = list(all_nodes() if nodes is None else nodes)
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in nodes:
        if not isinstance(node, ast.AsyncWith):
            continue
        for item in node.items:
            if not (isinstance(item.context_expr, ast.Call) and opens_a_connection(item.context_expr)
                    and isinstance(item.optional_vars, ast.Name)):
                continue
            connection = item.optional_vars.id
            writing = False
            for awaited in _awaits_in_order(node.body):
                call = awaited.value
                name = call_name(call) if isinstance(call, ast.Call) else ""
                on_connection = (
                    isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                    and isinstance(call.func.value, ast.Name) and call.func.value.id == connection
                )
                if on_connection and name in ("commit", "rollback"):
                    writing = False
                elif on_connection and name in SQL_CALLS:
                    text = sql_text(call.args[0]) if call.args else None
                    writing = writing or text is None or bool(_WRITE.match(text))
                elif _calls_a_store(path, call) and _on_the_connection(call, connection):
                    writing = True
                elif writing and not _on_the_connection(call, connection):
                    found[(path, function)] += 1
    steps = _step_functions(nodes)
    for path, function, node in nodes:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        connection = _handed_connection(node)
        if connection is None and (path, node.name) in steps and node.args.args:
            connection = node.args.args[0].arg
        if connection is None:
            continue
        name = node.name if function == "<module>" else f"{function}.{node.name}"
        own = _connections_it_opens(node) if _takes_it_optionally(node, connection) else []
        for awaited in _awaits_in_order(node.body):
            if not any(_on_the_connection(awaited.value, each) for each in (connection, *own)):
                found[(path, name)] += 1
    return found


KNOWN_AWAITS_INSIDE_A_WRITE: dict[tuple[str, str], tuple[int, str]] = {}


@check("awaits-inside-a-save", "ARC-DAT-006")
def nothing_else_is_awaited_while_a_write_is_open() -> list[str]:
    """Between a write and its commit, only the connection is awaited [ARC-DAT-006] (#155). SQLite
    admits one writer at a time, so a call to Discord made while a write is open holds up every
    other save in the bot until Discord answers, and a second connection that writes would wait on
    the first until it gave up and failed. SQL the check cannot read, being built elsewhere, counts
    as a write, and so does a call of a store's function. A function handed the connection of a save is held to the rule throughout, and so is
    one given to a step as its save or its record."""
    return compare(
        _awaits_inside_a_write(),
        KNOWN_AWAITS_INSIDE_A_WRITE,
    )


# ── Nothing writes to the database outside a queued change ──────────────────────────────────────


#: The calls that save: a commit, and a script, which commits as it runs.
_SAVING_CALLS = frozenset({"commit", "executescript"})


#: Where a save outside a queued change is allowed for good, and why. A function of ``"*"``
#: allows the whole file.
SAVES_ALLOWED = {
    ("framework/db/database.py", "run_migrations"): "the migrations, which build the schema",
    ("framework/db/database.py", "_enable_wal"): "the journal mode, set on the database file itself",
    ("framework/services/queue/change_queue.py", "*"): "the queue's own records of the changes it carries out",
    ("framework/services/queue/queue_records.py", "empty_queue_in"):
        "the queue's own records and the confirmations left open, emptied in a restored database "
        "before it is put in place",
    ("framework/services/queue/queue_records.py", "carry_job_numbering"):
        "the queue's own records, numbering a database put in place after the jobs already named",
    ("framework/services/posting/retry_service.py", "enqueue"): "the retry queue for log lines",
    ("framework/services/posting/retry_service.py", "mark_delivered"): "the retry queue for log lines",
    ("framework/services/posting/retry_service.py", "mark_failed"): "the retry queue for log lines",
    ("framework/services/posting/retry_service.py", "carry_pending_lines_sync"):
        "the retry queue for log lines, carried into a restored database at the start, before any "
        "service or queue is built",
    ("core/services/upkeep/backup_service.py", "_write_empty_database"):
        "writes the scheduler's empty file, not the league's",
    ("core/services/upkeep/pack_service.py", "pack"):
        "`/bot pack` stays off the queue, refused while any lane holds a job [ARC-CHG-002]",
    ("image/services/portraits/driver_portrait_service.py", "_record"):
        "the portrait register, written around the file it records and committed on its own, off "
        "the queue, so that a fetch cut off between the file and its key leaves the portrait the "
        "bot's [ARC-CHG-002]",
    ("image/services/portraits/driver_portrait_service.py", "_disown"):
        "the portrait register, its row removed after the file and committed on its own, off the "
        "queue [ARC-CHG-002]",
}


def _saves_among(nodes) -> Counter[tuple[str, str]]:
    """The saves among *nodes*, each ``(file, function, node)``, counted by file and function:
    every `.commit()` and `.executescript()` call. A function writing on a connection handed to
    it commits nothing and is not counted; the caller that commits is."""
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in nodes:
        if (path, function) in SAVES_ALLOWED or (path, "*") in SAVES_ALLOWED:
            continue
        if isinstance(node, ast.Call) and call_name(node) in _SAVING_CALLS:
            found[(path, function)] += 1
    return found


KNOWN_SAVES_OUTSIDE_A_CHANGE: dict[tuple[str, str], tuple[int, str]] = {
}


@check("saves-outside-a-change", "ARC-CHG-001", "ARC-DAT-005")
def nothing_writes_to_the_database_outside_a_queued_change() -> list[str]:
    """A change is carried out on the change queue, which saves each step with its mark, so a
    stop leaves nothing half-done that a restart cannot finish [ARC-CHG-001]. Every commit and
    script outside it is counted per function, the saves allowed for good excepted
    (`SAVES_ALLOWED`), and today's listed under the design pass that moves its flow onto the
    queue; a pass with none has no heading."""
    return compare(
        _saves_among(all_nodes()),
        KNOWN_SAVES_OUTSIDE_A_CHANGE,
    )


@check("saves-allowed-still-made", "ARC-CHG-001")
def every_save_allowed_for_good_still_exists() -> list[str]:
    """Each function named in `SAVES_ALLOWED` still saves, and each file allowed whole still holds a
    save: a rename or a move cannot leave the exception pointing at nothing."""
    saving = {
        (path, function)
        for path, function, node in all_nodes()
        if isinstance(node, ast.Call) and call_name(node) in _SAVING_CALLS
    }
    return outlived("SAVES_ALLOWED", SAVES_ALLOWED, saving | {(path, "*") for path, _function in saving})


# ── A lent connection carries only what the database code sets on it ────────────────────────────


#: The calls that leave something on a connection for whoever is lent it next.
_CONNECTION_SETTING_CALLS = frozenset({"create_function", "set_authorizer"})


#: The attributes of a connection whose assignment changes it for whoever is lent it next.
_CONNECTION_SETTINGS = frozenset({"row_factory", "isolation_level"})


#: SQL that changes the connection rather than the database, as its first words.
_CONNECTION_SQL = re.compile(r"^\s*(PRAGMA|ATTACH|CREATE\s+TEMP(ORARY)?)\b", re.IGNORECASE)


#: The functions allowed for good to set a connection up, and why: each works on a connection it
#: opened itself with `sqlite3.connect` and closes, which `get_connection` never lends.
CONNECTIONS_OF_THEIR_OWN = {
    ("core/services/upkeep/backup_service.py", "is_readable_database"):
        "checks a copy's integrity on a connection of its own",
    ("core/services/upkeep/backup_service.py", "_write_empty_database"):
        "writes the scheduler's empty file on a connection of its own",
    ("core/services/upkeep/factory_reset_service.py", "_self_contained"):
        "takes a backup copy out of WAL on a connection of its own",
    ("framework/services/jobs/scheduler.py", "prepare_jobstore"):
        "sets the scheduler's job store to WAL on a connection of its own",
}


def _connection_settings_among(nodes) -> Counter[tuple[str, str]]:
    """What sets a connection up among *nodes*, each ``(file, function, node)``, outside the
    database code and the functions working on a connection of their own: each call to
    `create_function` or `set_authorizer`, each assignment to `row_factory` or `isolation_level`,
    and each PRAGMA, ATTACH or CREATE TEMP run."""
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in nodes:
        if kind_of(path) == "db" or (path, function) in CONNECTIONS_OF_THEIR_OWN:
            continue
        if isinstance(node, ast.Call):
            name = call_name(node)
            sql = sql_text(node.args[0]) if name in SQL_CALLS and node.args else None
            if name in _CONNECTION_SETTING_CALLS or (sql is not None and _CONNECTION_SQL.match(sql)):
                found[(path, function)] += 1
        elif isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            found[(path, function)] += sum(
                isinstance(target, ast.Attribute) and target.attr in _CONNECTION_SETTINGS
                for target in targets
            )
    return +found


@check("lent-connections", "ARC-DAT-003")
def a_lent_connection_carries_only_what_the_database_code_sets() -> list[str]:
    """Nothing outside the database code leaves anything on a connection that `get_connection`
    could lend the next caller [ARC-DAT-003]: no SQL function or authoriser, no `row_factory` or
    `isolation_level`, no PRAGMA, ATTACH or temporary table. A conversation's save confines its
    connection through the database code's `never_lend`, which closes it rather than lend it
    again."""
    return compare(
        _connection_settings_among(all_nodes()),
        {},
    )


@check("own-connections-still-opened", "ARC-DAT-003")
def every_function_setting_up_a_connection_of_its_own_opens_one() -> list[str]:
    """Each function allowed to set a connection up opens one itself with `sqlite3.connect`, so the
    list cannot pass over a connection `get_connection` lent."""
    opened = {
        (path, function)
        for path, function, node in all_nodes()
        if isinstance(node, ast.Call) and opens_a_connection(node)
        and isinstance(node.func, ast.Attribute) and node.func.attr == "connect"
    }
    return outlived("CONNECTIONS_OF_THEIR_OWN", CONNECTIONS_OF_THEIR_OWN, opened)


# ── Each table is written by the module that owns it ────────────────────────────────────────────


#: A statement that changes a table, in upper case as the bot writes its SQL, so prose ("update
#: the round") is not taken for one.
WRITES = re.compile(
    r"\b(?P<verb>INSERT(?:\s+OR\s+[A-Z]+)?\s+INTO|REPLACE\s+INTO|UPDATE(?:\s+OR\s+[A-Z]+)?|DELETE\s+FROM)\s+"
    r"\"?(?P<table>[a-z_][a-z0-9_]*)\"?"
)


#: The columns an `UPDATE` sets: everything from `SET` to the `WHERE`, or to the end.
_SET = re.compile(r"\A\s+SET\s+(?P<columns>.*?)(?:\bWHERE\b|\bRETURNING\b|\Z)", re.S)


def _columns_set(update_tail: str) -> set[str] | None:
    """The columns an `UPDATE` sets, from the text after its table name; None where they
    cannot all be read, as when a column is spliced in at run time."""
    match = _SET.match(update_tail)
    if match is None:
        return None
    columns: set[str] = set()
    for assignment in match.group("columns").split(","):
        name, equals, _value = assignment.partition("=")
        if not equals:
            continue  # a comma inside a value
        name = name.strip()
        if not re.fullmatch(r"[a-z_][a-z0-9_]*", name):
            return None
        columns.add(name)
    return columns or None


def _columns_of_other_modules(table: str, module: str) -> frozenset[str]:
    """The columns of *table* that belong to a module other than *module*."""
    return frozenset().union(
        *(columns.get(table, frozenset()) for owner, columns in OWN_COLUMNS.items() if owner != module)
    )


#: The column list of an `INSERT`, right after its table's name.
_INSERTED = re.compile(r"\A\s*\((?P<columns>[^)]*)\)")


def _columns_inserted(insert_tail: str) -> set[str] | None:
    """The columns an `INSERT` sets, from the text after its table name; None where it names
    none, and so sets every column in turn."""
    match = _INSERTED.match(insert_tail)
    if match is None:
        return None
    columns = {column.strip() for column in match.group("columns").split(",")}
    if not all(re.fullmatch(r"[a-z_][a-z0-9_]*", column) for column in columns):
        return None
    return columns


def _writes_refused(sql: str, module: str) -> list[tuple[str, bool]]:
    """Every write in *sql* that *module* may not make, one entry per statement, as ``(table,
    whether the columns it sets could not be read)``.

    A table's owner creates and deletes its rows. On a core table that holds a module's own
    columns, a write is weighed by the columns it sets: the module may set its own columns in an
    `UPDATE` and no others, and the owner every column but those, whether it updates a row or
    creates one. Where the columns cannot be read, as when one is spliced in at run time or an
    `INSERT` names none, it is refused.
    """
    refused = []
    for match in WRITES.finditer(sql):
        table = match.group("table")
        owner = TABLE_OWNER.get(table)
        if owner is None:
            continue
        others = _columns_of_other_modules(table, module)
        if match.group("verb").startswith("UPDATE") and (others or owner != module):
            own = OWN_COLUMNS.get(module, {}).get(table, frozenset())
            if owner != module and not own:
                refused.append((table, False))
                continue
            columns = _columns_set(sql[match.end():])
            if columns is None:
                refused.append((table, True))
            elif columns & others or (owner != module and not columns <= own):
                refused.append((table, False))
        elif owner != module:
            refused.append((table, False))
        elif others and not match.group("verb").startswith("DELETE"):
            columns = _columns_inserted(sql[match.end():])
            if columns is None:
                refused.append((table, True))
            elif columns & others:
                refused.append((table, False))
    return refused


#: Functions whose `UPDATE` of a table holding a module's columns sets columns chosen at run time,
#: read by hand and found to set none of a module's: how many such statements, and where their
#: columns come from. The count is held exactly, so a statement added later is read by hand too.
COLUMNS_READ_BY_HAND: dict[tuple[str, str], tuple[int, str]] = {
    ("core/services/settings/config_service.py", "ConfigService.set_core_setting_on"):
        (1, "sets only a column named in `_SETTABLE_COLUMNS`, none of them a module's"),
}


#: A statement that changes a table named at run time: the SQL up to the table, whose name is
#: spliced into an f-string.
_SPLICED_WRITE = re.compile(
    r"\b(?:INSERT(?:\s+OR\s+[A-Z]+)?\s+INTO|REPLACE\s+INTO|UPDATE(?:\s+OR\s+[A-Z]+)?|DELETE\s+FROM)"
    r"\s+\"?\Z"
)


#: Functions that change tables named at run time, read by hand and found to name only tables
#: their own module owns: how many such statements, and the tables they name, which count as written
#: there. The count is held exactly, so a statement added later is read by hand too.
TABLES_READ_BY_HAND: dict[tuple[str, str], tuple[int, tuple[str, ...]]] = {
    ("results/services/module/results_purge_service.py", "_delete_rows"):
        (2, ("penalty_records", "appeal_records", "session_results", "session_results_posts",
         "round_standings_posts", "driver_standings_snapshots", "team_standings_snapshots",
         "round_submission_channels", "config_choices")),
    ("results/services/review/verdict_announcement_service.py", "_record_announcement_on"):
        (1, ("penalty_records", "appeal_records")),
    ("results/services/review/verdict_records.py", "delete_verdicts"):
        (1, ("penalty_records", "appeal_records")),
    ("results/services/round_amendment/amendment_writes.py", "_detach_verdicts"):
        (1, ("penalty_records", "appeal_records")),
    ("results/services/round_amendment/amendment_writes.py", "_repoint_verdicts"):
        (1, ("penalty_records", "appeal_records")),
    ("results/services/round_amendment/amendment_writes.py", "_restore_from_snapshot_on"):
        (3, ("qualifying_session_results", "race_session_results",
             "penalty_records", "appeal_records")),
}


def spliced_writes(node: ast.JoinedStr) -> int:
    """How many statements in the f-string *node* change a table whose name is spliced in."""
    return sum(
        1
        for part, following in zip(node.values, node.values[1:])
        if isinstance(part, ast.Constant) and isinstance(part.value, str)
        and isinstance(following, ast.FormattedValue) and _SPLICED_WRITE.search(part.value)
    )


@cache
def _writes_by_function() -> tuple[Counter, Counter, Counter]:
    """Per function: writes refused, writes whose columns could not be read, and writes to a
    table named at run time. The first includes the second, and neither includes the third."""
    refused: Counter[tuple[str, str]] = Counter()
    unread: Counter[tuple[str, str]] = Counter()
    spliced: Counter[tuple[str, str]] = Counter()
    docstrings = {id_ for _path, tree in all_sources() for id_ in docstrings_of(tree)}
    for path, function, node in all_nodes():
        if isinstance(node, ast.JoinedStr):
            spliced[(path, function)] += spliced_writes(node)
        if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                and id(node) not in docstrings):
            module = module_of(path)
            for _table, columns_unread in _writes_refused(node.value, module):
                refused[(path, function)] += 1
                unread[(path, function)] += columns_unread
    return +refused, +unread, +spliced


def _tables_written_by_another_module() -> Counter[tuple[str, str]]:
    refused, unread, spliced = _writes_by_function()
    found = Counter(refused)
    for key in COLUMNS_READ_BY_HAND:
        found[key] -= unread[key]
    for key, count in spliced.items():
        if key not in TABLES_READ_BY_HAND:
            found[key] += count
    return +found


#: Today's writes to a table outside its owner. None is left: core writes the framework's audit log
#: through the framework's audit writers.
KNOWN_TABLES_WRITTEN_BY_ANOTHER_MODULE: dict[tuple[str, str], tuple[int, str]] = {}


@check("tables-written-by-their-owner", "ARC-DAT-008")
def each_table_is_written_by_the_module_that_owns_it() -> list[str]:
    """Every statement that changes a table lives in the module that owns it, and another module
    asks that module to make the change [ARC-DAT-008]. A module's own columns on a core table,
    which the architecture names, are that module's alone: core may not set them either. The entry
    point owns no table and writes none. SQL written out in upper case is read. A statement whose
    table or columns are named at run time is counted, unless its function is listed in
    `TABLES_READ_BY_HAND` or `COLUMNS_READ_BY_HAND` with what it names. A breach is keyed by the
    writing function, and listed with the issue that will fix it."""
    return compare(
        _tables_written_by_another_module(),
        KNOWN_TABLES_WRITTEN_BY_ANOTHER_MODULE,
    )


@check("writes-read-by-hand", "ARC-DAT-008")
def what_was_read_by_hand_is_still_what_it_was() -> list[str]:
    """Each function read by hand is excused the statements that were read, and no more: one added
    since, or one gone, fails here until it is read again and the count set to match."""
    _refused, unread, spliced = _writes_by_function()
    return [
        f"{path} :: {function}: {counted[(path, function)]} found, {count} read by hand; read it again"
        for counted, listed in ((unread, COLUMNS_READ_BY_HAND), (spliced, TABLES_READ_BY_HAND))
        for (path, function), (count, _reason) in sorted(listed.items())
        if counted[(path, function)] != count
    ]


# ── A table is written by one store, which its owner's design file names ─────────────────────────


@cache
def _writes() -> dict[tuple[str, str, str], tuple[tuple[str, str], int]]:
    """Every write in the package, as ``(what is written, file, function)``, to its writer, ``(file,
    class)``, the class empty for a function outside one, and how many statements write it. A statement is
    where its text stands: one kept in a constant is its file's, whoever runs it. What is written is the table, or, where the file
    is not of the table's owner, each column it sets, as ``table.column``. A table the schema does not give
    an owner is passed over."""
    classes = {
        (path, node.name) for path, tree in all_sources() for node in tree.body if isinstance(node, ast.ClassDef)
    }
    docstrings = docstrings_among(all_nodes())
    found: dict[tuple[str, str, str], tuple[tuple[str, str], int]] = {}

    def write(what: str, path: str, function: str) -> None:
        name = function.split(".")[0]
        _writer, count = found.get((what, path, function), (None, 0))
        found[(what, path, function)] = ((path, name if (path, name) in classes else ""), count + 1)

    for path, function, node in all_nodes():
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)) or id(node) in docstrings:
            continue
        for match in WRITES.finditer(node.value):
            table = match.group("table")
            if table not in TABLE_OWNER:
                continue
            if TABLE_OWNER[table] == module_of(path):
                write(table, path, function)
            else:
                for column in _columns_set(node.value[match.end():]) or ():
                    write(f"{table}.{column}", path, function)
    for (path, function), (_count, tables) in TABLES_READ_BY_HAND.items():
        for table in tables:
            write(table, path, function)
    return found


@check("table-writers", "ARC-DAT-027", "ARC-DAT-011")
def each_table_is_written_by_the_store_its_design_file_names() -> list[str]:
    """A table is written by one store at most, which the owner's design file names for it under "Who writes
    each table"; a module's own column on a core table is named so in that module's file. A write from
    anywhere else is a breach, and so are a store named that no longer writes the table and a table the
    section leaves out.

    A part in `STILL_SPREAD` has yet to move its writes into stores: its design file may name several files
    for a table, each with its class where the writer is one, and `KNOWN_WRITES` holds today's writes from a
    file it does not name. Each line of either is under the issue that will move it."""
    named, found = {}, []
    for owner in DESIGN_FILES:
        writers, faults = writers_named(owner)
        named[owner] = writers
        found += faults
        several = [
            f"docs/design/{DESIGN_FILES[owner]} names {' and '.join(writer_name(*each) for each in sorted(files))} "
            f"for `{what}`; one store alone may write it"
            for what, files in sorted(writers.items())
            if len(files) > 1 or any(cls or kind_of(path) != "stores" for path, cls in files)
        ]
        if owner not in STILL_SPREAD:
            found += several
        elif not several:
            found.append(f"STILL_SPREAD names {owner}, whose tables are each written by one store ({STILL_SPREAD[owner]}); delete its line")
    writing: set[tuple[str, str, str]] = set()
    for (what, path, function), ((_path, cls), count) in sorted(_writes().items()):
        if (what, path, function) in KNOWN_WRITES:
            listed, issue = KNOWN_WRITES[(what, path, function)]
            if count != listed:
                found.append(f"KNOWN_WRITES: {path} :: {function} writes `{what}` {count} times, {listed} listed ({issue})")
            continue
        writing.add((what, path, cls))
        owner = module_of(path)
        if (path, cls) not in named.get(owner, {}).get(what, ()):
            found.append(
                f"{path} :: {function} writes `{what}`; docs/design/{DESIGN_FILES.get(owner, '?')} does not name "
                f"{writer_name(path, cls)} for it"
            )
    for owner, writers in named.items():
        found += [
            f"docs/design/{DESIGN_FILES[owner]} names {writer_name(path, cls)} for `{what}`, which it does not write"
            for what, files in sorted(writers.items())
            for path, cls in sorted(files)
            if (what, path, cls) not in writing
        ]
    return found + [
        f"KNOWN_WRITES: {path} :: {function} no longer writes `{what}` ({issue}); delete its line"
        for (what, path, function), (_count, issue) in sorted(KNOWN_WRITES.items())
        if (what, path, function) not in _writes()
    ]


# ── A table is read by its owner alone ──────────────────────────────────────────────────────────


#: A table a statement reads: the name after `FROM` or `JOIN`, in upper case as the bot writes its
#: SQL. A `DELETE FROM` changes the table and is the write check's, not this one's.
_READS = re.compile(r"(?P<delete>\bDELETE\s+)?\b(?:FROM|JOIN)\s+\"?(?P<table>[a-z_][a-z0-9_]*)\"?")


#: The functions whose read of a core table names nothing but their module's own columns on it
#: (`OWN_COLUMNS`) and the keys it joins on, allowed for good, each with the one table its
#: allowance covers and why: those columns are the module's alone, to read and to set
#: [ARC-DAT-010]. A function that reads anything else on the table is not here, and its read
#: of any other table still counts.
READS_OF_OWN_COLUMNS: dict[tuple[str, str], tuple[str, str]] = {
    ("weather/services/draw_guard.py", "weather_enabled_on"): (
        "server_configs",
        "reads `server_configs.weather_module_enabled`, the weather module's own column",
    ),
    ("signup/services/signup_module_service.py", "signup_enabled_on"): (
        "server_configs",
        "reads `server_configs.signup_module_enabled`, the signup module's own column",
    ),
    ("weather/services/forecast_channel.py", "set_division_forecast_channel"): (
        "divisions",
        "reads `divisions.forecast_channel_id`, the weather module's own column",
    ),
    ("attendance/services/hooks/test_mode_steps.py", "check_ins_cleared"): (
        "rounds",
        "reads `rounds.checkin_cleared`, the attendance module's own column",
    ),
    ("weather/services/round_phases.py", "phases_drawn_on"): (
        "rounds",
        "reads `rounds.phase1_done` to `phase3_done` and `cancellation_note_given`, the weather "
        "module's own columns",
    ),
    ("weather/services/forecast_channel.py", "forecast_channels_on"): (
        "divisions",
        "reads `divisions.forecast_channel_id`, the weather module's own column",
    ),
    ("weather/services/round_phases.py", "phase2_slot_types_on"): (
        "sessions",
        "reads `sessions.phase2_slot_type`, the weather module's own column",
    ),
}


#: A statement that reads a table named at run time: the SQL up to the table, whose name is spliced
#: into an f-string. A `DELETE FROM` changes the table and is the write check's, not this one's.
_SPLICED_READ = re.compile(r"(?P<delete>\bDELETE\s+)?\b(?:FROM|JOIN)\s+\"?\Z")


def _spliced_reads(node: ast.JoinedStr) -> int:
    """How many tables the f-string *node* reads whose names are spliced in."""
    return sum(
        1
        for part, following in zip(node.values, node.values[1:])
        if isinstance(part, ast.Constant) and isinstance(part.value, str)
        and isinstance(following, ast.FormattedValue)
        and (match := _SPLICED_READ.search(part.value)) is not None
        and not match.group("delete")
    )


#: Functions that read tables named at run time, read by hand and found to name only tables their
#: own module owns: how many such statements, and which tables. The scan cannot tell whose table a
#: spliced name is, so every other such read counts as a read outside the owner. The count of
#: statements is held exactly (`reads-read-by-hand`), so a
#: statement added later is read by hand too; the count does not see a table added to a tuple a
#: listed function iterates, which `SPLICED_SOURCES` pins
#: (`tables-in-spliced-reads`).
SPLICED_READS_READ_BY_HAND: dict[tuple[str, str], tuple[int, str]] = {
    ("core/services/settings/channel_registry_service.py", "find_channel_use"):
        (2, "core's own settings tables, `SERVER_SOURCES` and `DIVISION_SOURCES`"),
    ("core/services/upkeep/factory_reset_service.py", "gather_targets"): (
        1,
        "core's own settings tables, `SERVER_SOURCES` and `DIVISION_SOURCES`, and core's "
        "`season_review_prompts`",
    ),
    ("results/services/points/amendment_mode_service.py", "_staged_rows_on"):
        (1, "results' own live and staged points tables"),
    ("results/services/points/season_points_service.py", "_points_table"):
        (2, "results' own live and staged points tables, handed by its callers"),
    ("results/services/review/review_posting.py", "withdraw_round_standings_on"):
        (1, "results' own standings snapshots"),
    ("results/services/review/verdict_records.py", "delete_verdicts"):
        (1, "the session result tables, results' own"),
    ("results/services/review/verdict_records.py", "select_verdicts"):
        (2, "`VERDICT_TABLES` and the session result tables, results' own"),
    ("results/services/round_amendment/amendment_writes.py", "_repoint_verdicts"):
        (1, "results' own session result tables"),
    ("results/services/round_amendment/amendment_writes.py", "snapshot_before_amendment_on"):
        (1, "results' own session result tables"),
    ("results/services/standings/standings_service.py", "previous_standing_positions"):
        (1, "results' own standings snapshots"),
}


def _reads_outside_the_owner_among(nodes) -> Counter[tuple[str, str]]:
    """The reads among *nodes*, each ``(file, function, node)``, of a table the file's module does
    not own, counted by file and function: each table named after `FROM` or `JOIN` in a string of
    SQL. The entry point owns no table, so each table it reads counts. The scan sees tables, not
    columns, so a module's read of a core table it has columns of its own on (`OWN_COLUMNS`) is
    counted unless its function is named in `READS_OF_OWN_COLUMNS`; such a function is passed over
    for the one table its entry names, and a read of any other table in it still counts. A table
    whose name is spliced into an f-string after `FROM` or `JOIN` cannot be told, so each counts,
    unless its function was read by hand (`SPLICED_READS_READ_BY_HAND`). A table spliced by
    concatenation, `.format` or `%` is not seen, so the bot splices table names in f-strings
    alone."""
    nodes = list(nodes)
    docstrings = docstrings_among(nodes)
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in nodes:
        if isinstance(node, ast.JoinedStr):
            if (path, function) not in SPLICED_READS_READ_BY_HAND:
                found[(path, function)] += _spliced_reads(node)
            continue
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)) or id(node) in docstrings:
            continue
        module = module_of(path)
        allowed = READS_OF_OWN_COLUMNS.get((path, function))
        passed_over = allowed[0] if allowed else None
        found[(path, function)] += sum(
            1
            for match in _READS.finditer(node.value)
            if not match.group("delete")
            and match.group("table") != passed_over
            and TABLE_OWNER.get(match.group("table"), module) != module
        )
    return +found


#: Today's reads of a table outside its owner. None is left: core reads the framework's queue tables
#: through the framework's queue records. A table whose name is spliced into the statement at run
#: time counts here, unless its function was read by hand (`SPLICED_READS_READ_BY_HAND`).
KNOWN_READS_OUTSIDE_THE_OWNER: dict[tuple[str, str], tuple[int, str]] = {}


@check("tables-read-by-their-owner", "ARC-DAT-009")
def each_table_is_read_by_the_module_that_owns_it() -> list[str]:
    """A table is read by its owner alone, core's tables included, and another module asks the
    owner [ARC-DAT-009]. A string of SQL that names a table after `FROM` or `JOIN` is a read,
    wherever the string is built. The entry point owns no table, so every read in it counts. The
    scan sees tables and not columns, so a module's read of its own columns on a core table
    (`OWN_COLUMNS`) is counted as well, unless its function is named for good in
    `READS_OF_OWN_COLUMNS`. A table spliced in at run time is a read the scan cannot tell, and
    counts unless its function was read by hand (`SPLICED_READS_READ_BY_HAND`). A breach is keyed
    by the reading function, and listed with the issue that will fix it."""
    return compare(
        _reads_outside_the_owner_among(all_nodes()),
        KNOWN_READS_OUTSIDE_THE_OWNER,
    )


@check("reads-of-own-columns-still-made", "ARC-DAT-010")
def every_read_of_own_columns_allowed_for_good_still_reads_one() -> list[str]:
    """Each function in `READS_OF_OWN_COLUMNS` still reads the core table its entry names, on which its
    module has columns of its own (`OWN_COLUMNS`)."""
    docstrings = docstrings_among(all_nodes())
    held = set()
    for path, function, node in all_nodes():
        if (path, function) not in READS_OF_OWN_COLUMNS or id(node) in docstrings:
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            table = READS_OF_OWN_COLUMNS[(path, function)][0]
            own = OWN_COLUMNS.get(module_of(path), {}).get(table, ())
            for match in _READS.finditer(node.value):
                if match.group("table") == table and any(column in node.value for column in own):
                    held.add((path, function))
    return outlived("READS_OF_OWN_COLUMNS", READS_OF_OWN_COLUMNS, held)


@check("reads-read-by-hand", "ARC-DAT-009")
def every_spliced_read_read_by_hand_is_still_what_it_was() -> list[str]:
    """Each function in `SPLICED_READS_READ_BY_HAND` reads as many tables spliced in as were read by
    hand: one added since, or one gone, fails here until it is read again and the count set to
    match."""
    spliced: Counter[tuple[str, str]] = Counter()
    for path, function, node in all_nodes():
        if (path, function) in SPLICED_READS_READ_BY_HAND and isinstance(node, ast.JoinedStr):
            spliced[(path, function)] += _spliced_reads(node)
    return [
        f"{path} :: {function}: {spliced[(path, function)]} found, {count} read by hand; read it again"
        for (path, function), (count, _reason) in sorted(SPLICED_READS_READ_BY_HAND.items())
        if spliced[(path, function)] != count
    ]


#: The tuples of table names a function in `SPLICED_READS_READ_BY_HAND` feeds its spliced
#: statements, by (file, name): every table each names must be the file's own module's.
SPLICED_SOURCES: tuple[tuple[str, str], ...] = (
    ("core/services/settings/channel_registry_service.py", "SERVER_SOURCES"),
    ("core/services/settings/channel_registry_service.py", "DIVISION_SOURCES"),
    ("core/services/upkeep/factory_reset_service.py", "_OTHER_SOURCES"),
    ("results/services/review/verdict_records.py", "VERDICT_TABLES"),
)


#: The tables of another owner a spliced read's tuple names, until its owner is asked for them.
#: None is left: the factory reset asks the framework for its undelivered log lines.
KNOWN_SPLICED_TABLES_OF_ANOTHER_OWNER: dict[tuple[str, str, str], str] = {}


@check("tables-in-spliced-reads", "ARC-DAT-009")
def every_table_a_listed_spliced_read_iterates_is_its_own_module_s() -> list[str]:
    """Each tuple a hand-read spliced read iterates (`SPLICED_SOURCES`) names tables, and every table it
    names is owned by the module of the file it is declared in: a module's table put into one of core's
    fails here naming the table and the tuple, though the count of spliced statements is unchanged."""
    found = []
    trees = dict(all_sources())
    for path, name in SPLICED_SOURCES:
        values = [
            node.value for node in (trees[path].body if path in trees else ())
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None
            and any(
                isinstance(target, ast.Name) and target.id == name
                for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
            )
        ]
        tables = {
            const.value for value in values for const in ast.walk(value)
            if isinstance(const, ast.Constant) and const.value in TABLE_OWNER
        }
        if len(values) != 1 or not tables:
            found.append(f"SPLICED_SOURCES: {path} no longer declares {name} once, naming tables")
            continue
        foreign = {table for table in tables if TABLE_OWNER[table] != module_of(path)}
        listed = {t for (p, n, t) in KNOWN_SPLICED_TABLES_OF_ANOTHER_OWNER if (p, n) == (path, name)}
        found += [f"{path} :: {name} names `{table}`, {TABLE_OWNER[table]}'s" for table in sorted(foreign - listed)]
        found += [f"{path} :: {name} no longer names `{table}`; delete its line" for table in sorted(listed - foreign)]
    return found + [
        f"KNOWN_SPLICED_TABLES_OF_ANOTHER_OWNER: {path} :: {name} is a tuple no longer read"
        for path, name, _table in sorted(KNOWN_SPLICED_TABLES_OF_ANOTHER_OWNER)
        if (path, name) not in SPLICED_SOURCES
    ]


# ── A module's own column is that module's alone ────────────────────────────────────────────────


#: Each module's own column on a core table (`OWN_COLUMNS`), by its name, with the module it belongs
#: to.
_COLUMN_OWNER = {
    column: module
    for module, tables in OWN_COLUMNS.items()
    for columns in tables.values()
    for column in columns
}


#: A module's own column named in a string: as a word, so a longer name is not taken for it.
_OWN_COLUMN = re.compile(r"\b(?P<column>" + "|".join(sorted(_COLUMN_OWNER)) + r")\b")


def _own_columns_outside_the_owner_among(nodes) -> Counter[tuple[str, str]]:
    """The mentions among *nodes*, each ``(file, function, node)``, of a module's own column on a
    core table (`OWN_COLUMNS`) in a file of another module, counted by file and function: each
    such column named in a string, in SQL or as a row's key, outside a docstring, and each
    attribute named for one, read or set (`division.forecast_channel_id`). The entry point is no
    module's, so each it names counts."""
    nodes = list(nodes)
    docstrings = docstrings_among(nodes)
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in nodes:
        if isinstance(node, ast.Attribute):
            owner = _COLUMN_OWNER.get(node.attr)
            if owner is not None and owner != module_of(path):
                found[(path, function)] += 1
            continue
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)) or id(node) in docstrings:
            continue
        module = module_of(path)
        found[(path, function)] += sum(
            1 for match in _OWN_COLUMN.finditer(node.value)
            if _COLUMN_OWNER[match.group("column")] != module
        )
    return +found


#: Today's mentions of a module's own column outside it, under the design pass that removes each:
#: core's under its own, each module's under its own, its wiring's included.
KNOWN_OWN_COLUMNS_OUTSIDE_THE_OWNER: dict[tuple[str, str], tuple[int, str]] = {
}


@check("own-columns", "ARC-DAT-010")
def a_module_s_own_column_is_read_and_set_by_that_module_alone() -> list[str]:
    """A module's own column on a core table is that module's alone, to read and to set
    [ARC-DAT-010]: the table check sees tables, not columns, so this one counts each such column
    another module's file names in a string, in SQL or as a row's key, or as an attribute it reads
    or sets. A breach is keyed by the naming function, and listed with the issue that will fix
    it."""
    return compare(
        _own_columns_outside_the_owner_among(all_nodes()),
        KNOWN_OWN_COLUMNS_OUTSIDE_THE_OWNER,
    )


# ── The lists of tables and columns match the schema ────────────────────────────────────────────


@cache
def schema() -> dict[str, tuple[str, ...]]:
    """Every table of the schema the migrations build, SQLite's own and the versions' table aside, to
    its columns."""
    import asyncio

    from leaguebot.framework.db.database import run_migrations

    with tempfile.TemporaryDirectory(prefix="f1-lint-") as scratch:
        path = str(Path(scratch) / "schema.db")
        asyncio.run(run_migrations(path))
        db = sqlite3.connect(path)
        try:
            tables = [
                row[0]
                for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
                    "AND name != 'schema_migrations' ORDER BY name"
                )
            ]
            return {
                table: tuple(row[1] for row in db.execute(f'PRAGMA table_info("{table}")'))
                for table in tables
            }
        finally:
            db.close()


@check("tables-have-an-owner", "ARC-DAT-007")
def every_table_has_an_owner() -> list[str]:
    """A table added to the schema is given its owner in `TABLE_OWNER`, so that the rules on writes and
    reads cover it, and an owner names a table the schema holds."""
    return [f"`{table}` has no owner in TABLE_OWNER" for table in sorted(set(schema()) - set(TABLE_OWNER))] + [
        f"TABLE_OWNER names `{table}`, which the schema does not hold"
        for table in sorted(set(TABLE_OWNER) - set(schema()))
    ]


@check("own-columns-in-the-schema", "ARC-DAT-010")
def every_module_column_is_in_the_schema() -> list[str]:
    """A module's own column that the schema renamed or dropped would drop out of the rules on writes and
    reads without a word."""
    return [
        f"OWN_COLUMNS names `{table}.{column}`, which the schema does not hold"
        for columns_of in OWN_COLUMNS.values()
        for table, columns in sorted(columns_of.items())
        for column in sorted(columns)
        if column not in schema().get(table, ())
    ]


# ── A column nothing reads is removed ───────────────────────────────────────────────────────────

#: The columns kept though nothing reads them, by ``table.column``, each with the specification's rule that
#: keeps it as history.
KEPT_UNREAD = {
    "driver_history_entries.final_position": "[COR-ARC-004] a driver's final position in a past season",
    "driver_history_entries.final_points": "[COR-ARC-004] a driver's final points in a past season",
    "driver_history_entries.points_gap_to_winner": "[COR-ARC-004] a driver's gap to the winner of a past season",
}

#: What a statement only writes: the column list of an `INSERT`, the values a clash would have inserted, and
#: the column an assignment sets.
_INSERTED_INTO = re.compile(r"(\bINTO\s+\"?[a-z_][a-z0-9_]*\"?\s*)\([^)]*\)")
_EXCLUDED = re.compile(r"\bexcluded\.[a-z_][a-z0-9_]*")
_SET_LIST = re.compile(r"\bSET\s+(?P<columns>.*?)(?=\bWHERE\b|\bRETURNING\b|\Z)", re.S)
_ASSIGNED = re.compile(r"(?P<before>\A|,)\s*[a-z_][a-z0-9_]*\s*=")


def _names_read(text: str) -> set[str]:
    """The names in *text*, a string of the bot's, that it does more than write."""
    text = _EXCLUDED.sub("", _INSERTED_INTO.sub(r"\1", text))
    text = _SET_LIST.sub(lambda m: "SET " + _ASSIGNED.sub(r"\g<before> ", m.group("columns")), text)
    return set(re.findall(r"[a-z_][a-z0-9_]*", text))


@check("columns-nothing-reads", "ARC-DAT-025")
def every_column_is_read() -> list[str]:
    """Every column of the schema is named by the code somewhere it is read: in a statement, outside the lists
    that only write it, as a row's key, or as an attribute. A column a specification keeps as history is in
    `KEPT_UNREAD`, with the rule. It is held in part: a column counts as read where its name stands anywhere it could
    be read, another table's column of the name and an attribute whose value is being written included."""
    docstrings = docstrings_among(all_nodes())
    read: set[str] = set()
    for _path, _function, node in all_nodes():
        if isinstance(node, ast.Attribute):
            read.add(node.attr)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            read |= _names_read(node.value)
    unread = {f"{table}.{column}" for table, columns in schema().items() for column in columns if column not in read}
    return [f"nothing reads `{column}`; remove it" for column in sorted(unread - set(KEPT_UNREAD))] + [
        f"KEPT_UNREAD names `{column}`, which is no longer in the schema"
        for column in sorted(KEPT_UNREAD)
        if column.split(".")[1] not in schema().get(column.split(".")[0], ())
    ]


# ── No sqlite3 connection is left to its own `with` ─────────────────────────────────────────────


@check("sqlite3-connections-closed")
def no_sqlite3_connection_is_left_to_its_own_with() -> list[str]:
    """No `with sqlite3.connect(...)` in `src/`, `tests/` or `tools/`: a sqlite3 connection's own `with`
    commits and does not close. The connection it leaves open is freed only when the garbage collector
    reaches it, and until then it holds the database file, its `-wal` and its `-shm` open. Linux lets a
    file held open be deleted; Windows does not, and its tests fail whenever the collector has not yet
    run. Close it by name: in `contextlib.closing(...)`, adding the connection's own `with` beside it
    where it should commit on the way out, or with `close()` in a `finally`."""
    return [
        f"{path.relative_to(ROOT).as_posix()}:{node.lineno}: close it with contextlib.closing(...)"
        for folder in ("src", "tests", "tools")
        for path in sorted((ROOT / folder).rglob("*.py"))
        for text in (path.read_text(encoding="utf-8"),)
        if "sqlite3.connect" in text
        for node in ast.walk(ast.parse(text, str(path)))
        if isinstance(node, (ast.With, ast.AsyncWith))
        for item in node.items
        if isinstance(item.context_expr, ast.Call)
        and ast.unparse(item.context_expr.func) == "sqlite3.connect"
    ]
