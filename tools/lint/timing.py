"""The rules about time: background tasks, the scheduler, the clocks and the kinds of a round's timer."""
from __future__ import annotations

import ast
import re
from collections import Counter

from lint.report import check, compare, outlived
from lint.source import all_nodes, all_sources, call_name, docstrings_among, docstrings_of, kind_of, module_names, module_of, names_among, owners_of, walk


# ── No background task is started and then dropped ──────────────────────────────────────────────


def _dropped_tasks() -> Counter[tuple[str, str]]:
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in all_nodes():
        if (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                and call_name(node.value) in ("create_task", "ensure_future")):
            found[(path, function)] += 1
    return found


KNOWN_DROPPED_TASKS: dict[tuple[str, str], tuple[int, str]] = {}


@check("dropped-tasks", "ARC-TIM-025")
def no_background_task_is_started_and_dropped() -> list[str]:
    """A task nobody keeps hold of can vanish part-way, and its failure goes unseen, because
    Python holds only a weak reference to it [ARC-TIM-025]."""
    return compare(_dropped_tasks(), KNOWN_DROPPED_TASKS)


# ── Nothing reaches past the scheduler service ──────────────────────────────────────────────────


SCHEDULER_SERVICE = "framework/services/jobs/scheduler.py"


def _scheduler_reached_around() -> Counter[tuple[str, str]]:
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in all_nodes():
        if path != SCHEDULER_SERVICE and isinstance(node, ast.Attribute) and node.attr == "_scheduler":
            found[(path, function)] += 1
    return found


KNOWN_SCHEDULER_REACHED_AROUND: dict[tuple[str, str], tuple[int, str]] = {}


@check("scheduler-reached-around", "ARC-TIM-004")
def nothing_reaches_past_the_scheduler_service() -> list[str]:
    """Jobs are made, found and removed only through `SchedulerService` [ARC-TIM-004], so its
    conventions (job names, no lateness limit) hold for every job."""
    return compare(
        _scheduler_reached_around(),
        KNOWN_SCHEDULER_REACHED_AROUND,
    )


#: What the scheduler may not name besides the modules: a round and the kinds of job core and the modules
#: arm, as the first words of their stored kinds.
SCHEDULER_NAMES_NONE_OF = frozenset({
    "round", "rounds", "season", "seasons", "division", "divisions", "session", "sessions", "track",
    "driver", "drivers", "mystery", "forecast", "cleanup", "rsvp", "wizard", "portrait", "portraits",
    "amend", "amendment", "correction", "submission", "review", "standings",
})


@check("scheduler-names-no-round-or-module", "ARC-TIM-005")
def the_scheduler_names_no_round_module_or_kind_of_job() -> list[str]:
    """The scheduler arms, lists and removes jobs by a kind and a key it is handed, so its code names no round,
    no module and no kind of job, in an identifier or a string. Its docstrings explain it by them, and are not
    read. That it alone imports APScheduler is an import contract's."""
    return names_among(SCHEDULER_SERVICE, module_names() | SCHEDULER_NAMES_NONE_OF)


# ── A module sets no timer ──────────────────────────────────────────────────────────────────────


#: The scheduler service's methods that set a timer, or sign up what one fires.
_TIMER_SETTING = frozenset({"arm_once", "arm_at", "arm_daily", "arm_every", "run_now", "register_timer"})


def _timers_set_among(nodes) -> Counter[tuple[str, str]]:
    """The timers set among *nodes*, outside the framework, counted by file and function: a method of the
    scheduler's read off it, whether called or handed on, and a call of one handed down under its name."""
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in nodes:
        if path.startswith("framework/"):
            continue
        if (isinstance(node, ast.Attribute) and node.attr in _TIMER_SETTING) or (
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _TIMER_SETTING
        ):
            found[(path, function)] += 1
    return found


KNOWN_MODULE_TIMERS: dict[tuple[str, str], tuple[int, str]] = {
    ("__main__.py", "register_change_types"): (1, "#1206"),
    ("attendance/wiring.py", "register_scheduler_callbacks"): (4, "#1206"),
    ("core/services/rounds/round_jobs.py", "RoundJobs.arm_leads"): (1, "#1206"),
    ("core/services/rounds/round_jobs.py", "RoundJobs.run_lead_now"): (1, "#1206"),
    ("core/services/seasons/season_review_changes.py", "season_review_post_change.arm_expiry"): (1, "#1206"),
    ("image/services/config/image_settings.py", "_daily_portraits"): (1, "#1206"),
    ("image/services/config/image_settings.py", "_portraits"): (1, "#1206"),
    ("image/services/config/module_switch_settings.py", "module_on_images"): (1, "#1206"),
    ("image/services/portraits/driver_portrait_service.py", "schedule_portrait_refresh"): (1, "#1206"),
    ("image/wiring.py", "register_scheduler_callbacks"): (1, "#1206"),
    ("results/services/review/review_lock_change.py", "lock_change.arm_clear"): (1, "#1206"),
    ("results/services/round_amendment/amend_changes.py", "prompt_steps.arm_lapse"): (1, "#1206"),
    ("results/services/round_amendment/amendment_writes.py", "schedule_amendment_sweep"): (1, "#1206"),
    ("results/wiring.py", "register_change_types"): (7, "#1206"),
    ("results/wiring.py", "register_scheduler_callbacks"): (2, "#1206"),
    ("signup/services/close_time_settings.py", "_arm.run"): (1, "#1206"),
    ("signup/services/closing_steps.py", "closing_steps._hold"): (1, "#1206"),
    ("signup/services/closing_steps.py", "closing_steps.arm_deletion"): (1, "#1206"),
    ("signup/services/held_channel_moves.py", "held_channel_steps.move"): (1, "#1206"),
    ("signup/services/review_changes.py", "choices_change.arm_lapse"): (1, "#1206"),
    ("signup/services/review_changes.py", "choose_change.arm_inactivity"): (1, "#1206"),
    ("signup/services/window_changes.py", "window_open_change.arm_close"): (1, "#1206"),
    ("signup/services/window_close.py", "close_timer_arm_change.arm"): (1, "#1206"),
    ("signup/services/wizard_answers.py", "answer_change.arm_inactivity"): (1, "#1206"),
    ("signup/services/wizard_changes.py", "start_change.arm_inactivity"): (1, "#1206"),
    ("signup/wiring.py", "register_change_types"): (13, "#1206"),
    ("signup/wiring.py", "register_scheduler_callbacks"): (1, "#1206"),
    ("signup/wiring.py", "sign_up_to_season_end_steps"): (1, "#1206"),
}


@check("no-module-timers", "ARC-TIM-031")
def a_module_sets_no_timer() -> list[str]:
    """Core, a module and the entry point set no timer: they say what falls due, and the framework wakes
    for it [ARC-TIM-031]."""
    return compare(_timers_set_among(all_nodes()), KNOWN_MODULE_TIMERS)


# ── No job is armed with a lateness limit ───────────────────────────────────────────────────────


def _has_no_lateness_limit(call: ast.Call) -> bool:
    """Whether *call* passes ``misfire_grace_time=None``, so APScheduler never drops the job."""
    return any(
        keyword.arg == "misfire_grace_time"
        and isinstance(keyword.value, ast.Constant) and keyword.value.value is None
        for keyword in call.keywords
    )


def _jobs_with_a_lateness_limit() -> Counter[tuple[str, str]]:
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in all_nodes():
        if (isinstance(node, ast.Call) and call_name(node) == "add_job"
                and not _has_no_lateness_limit(node)):
            found[(path, function)] += 1
    return found


KNOWN_JOBS_WITH_A_LATENESS_LIMIT: dict[tuple[str, str], tuple[int, str]] = {
    # Each owned by the pass whose handler must first judge a missed event of its kind.
}


@check("jobs-without-a-lateness-limit", "ARC-TIM-006")
def no_job_is_armed_with_a_lateness_limit() -> list[str]:
    """Each `add_job` passes `misfire_grace_time=None` [ARC-TIM-006]. What becomes of a job due
    while the bot was down is its kind's handler's to decide, never the scheduler's, which its
    default grace, or any number here, would decide by dropping it."""
    return compare(
        _jobs_with_a_lateness_limit(),
        KNOWN_JOBS_WITH_A_LATENESS_LIMIT,
    )


# ── The time is passed in ───────────────────────────────────────────────────────────────────────


#: SQLite's clock in a statement: a function of `'now'`, or one of the `CURRENT_...` keywords.
_SQL_CLOCK = re.compile(
    r"\bCURRENT_(?:TIMESTAMP|DATE|TIME)\b"
    r"|\b(?:datetime|date|time|julianday|unixepoch|strftime)\s*\([^()]*'now'",
    re.IGNORECASE,
)


#: The functions allowed for good to read the wall clock in a service, and why.
WALL_CLOCK_ALLOWED = {
    ("framework/services/queue/change_queue.py", "ChangeQueue.__init__"):
        "the change queue's own default clock, `ChangeQueue.now`, which hands every service its time",
}


def _sql_clock_reads_among(nodes) -> Counter[tuple[str, str]]:
    """The reads of SQLite's clock among *nodes*, each ``(file, function, node)``, counted by file
    and function: each match in a string of SQL, a docstring aside."""
    nodes = list(nodes)
    docstrings = docstrings_among(nodes)
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in nodes:
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            found[(path, function)] += len(_SQL_CLOCK.findall(node.value))
    return +found


def _is_a_wall_clock(node: ast.AST) -> bool:
    """Whether *node* is a read of the wall clock: ``datetime.now``, ``datetime.utcnow``,
    ``date.today``, ``datetime.today`` or ``time.time``, under the module's name or the class's."""
    if not isinstance(node, ast.Attribute):
        return False
    base = node.value
    name = base.id if isinstance(base, ast.Name) else base.attr if isinstance(base, ast.Attribute) else ""
    return (
        (node.attr in ("now", "utcnow") and name == "datetime")
        or (node.attr == "today" and name in ("date", "datetime"))
        or (node.attr == "time" and isinstance(base, ast.Name) and name == "time")
    )


def _wall_clock_reads_among(nodes) -> Counter[tuple[str, str]]:
    """The reads of the wall clock among *nodes*, each ``(file, function, node)``, made in a
    ``services`` or ``stores`` file (any module's) outside the functions allowed for good, counted by file and
    function. A reference to the clock, as a default argument, counts as a call does."""
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in nodes:
        if kind_of(path) in ("services", "stores") and (path, function) not in WALL_CLOCK_ALLOWED \
                and _is_a_wall_clock(node):
            found[(path, function)] += 1
    return found


KNOWN_SQL_CLOCK_READS: dict[tuple[str, str], tuple[int, str]] = {}


KNOWN_WALL_CLOCK_READS: dict[tuple[str, str], tuple[int, str]] = {}


@check("sqlite-clock", "ARC-TIM-029")
def no_statement_reads_sqlites_clock() -> list[str]:
    """A stored time is written from the `now` handed in, never by SQLite's `datetime('now')`
    [ARC-TIM-029]: no string of SQL anywhere in the package names `datetime('now')`,
    `date('now')`, `CURRENT_TIMESTAMP` and the like. A breach is keyed by the function holding the
    statement, and listed with the issue that will fix it. That no column of the schema defaults
    to the clock is checked against the schema the migrations build, in
    `tests/core/test_schema_rules.py`."""
    return compare(
        _sql_clock_reads_among(all_nodes()), KNOWN_SQL_CLOCK_READS
    )


@check("wall-clock", "ARC-TIM-027")
def no_service_reads_the_wall_clock() -> list[str]:
    """A service or a store takes a `now` argument rather than reading the clock [ARC-TIM-027]:
    `datetime.now`, `datetime.utcnow`, `date.today` and `time.time` are not read in a `services`
    or `stores` file of any module, except the change queue's own default clock (`WALL_CLOCK_ALLOWED`). A
    breach is keyed by the reading function, and listed with the issue that will fix it."""
    return compare(_wall_clock_reads_among(all_nodes()), KNOWN_WALL_CLOCK_READS)


@check("clocks-allowed-still-read", "ARC-TIM-027")
def every_clock_allowed_for_good_still_exists() -> list[str]:
    """The change queue's default clock is read where it is allowed."""
    read = {(path, function) for path, function, node in all_nodes() if _is_a_wall_clock(node)}
    return outlived("WALL_CLOCK_ALLOWED", WALL_CLOCK_ALLOWED, read)


# ── Core names no kind of a round's timer ───────────────────────────────────────────────────────


#: A kind of a round's timer that only a module arms, in any string of core's: weather's phases
#: (`weather_p1` to `weather_p3`) and attendance's check-in timers (`rsvp_notice` and the rest).
_MODULE_TIMER_KIND = re.compile(r"(?<![A-Za-z0-9_])(?:weather_p|rsvp_)")


#: The kinds of a round's timer that are ordinary words besides, weather's forecast clean-up and
#: results' submission: counted only in a timer's place (`_in_a_timer_s_place`).
_WORD_TIMER_KINDS = frozenset({"cleanup", "results"})


#: The keyword arguments that name a timer's kind: the kind a timer is armed under, and the kinds
#: a round's cancellation is limited to.
_KIND_ARGUMENTS = frozenset({"kind", "kinds", "only"})


def _name_of(node: ast.AST) -> str:
    """The name *node* reads, lower-cased: ``x`` for a name, ``y`` for ``a.y``, a call's name for a
    call (`call_name`), or ``""``."""
    if isinstance(node, ast.Name):
        return node.id.lower()
    if isinstance(node, ast.Attribute):
        return node.attr.lower()
    if isinstance(node, ast.Call):
        return call_name(node).lower()
    return ""


def _in_a_timer_s_place(constant: ast.Constant, parents: dict[ast.AST, ast.AST]) -> bool:
    """Whether *constant*, one of `_WORD_TIMER_KINDS`, stands where a timer's kind does: whole in a
    job's id (``"results_s7_d1_r3_id21"``) or at its head (``f"results{suffix}"``); in a keyword
    argument naming a kind (`_KIND_ARGUMENTS`); compared with something named for a kind
    (``kind == "results"``); in what is bound to a name of kinds or phases (``PHASE_KINDS = {4:
    "results"}``); or as the key of something named for moments (``moments["results"]``). A
    module's name handed to its switch (``is_enabled("results")``) is none of these."""
    value = constant.value
    if value.startswith(("results_s", "cleanup_s")):
        return True
    parent = parents.get(constant)
    if (isinstance(parent, ast.JoinedStr) and parent.values[0] is constant
            and len(parent.values) > 1 and isinstance(parent.values[1], ast.FormattedValue)):
        return True
    node: ast.AST = constant
    while node in parents and not isinstance(node, ast.stmt):
        child, node = node, parents[node]
        if isinstance(node, ast.keyword) and node.arg in _KIND_ARGUMENTS:
            return True
        if isinstance(node, ast.Compare) and any(
            "kind" in _name_of(side) for side in (node.left, *node.comparators)
        ):
            return True
        if isinstance(node, ast.Subscript) and child is node.slice and "moment" in _name_of(node.value):
            return True
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        return any(word in _name_of(target) for target in targets for word in ("kind", "phase"))
    return False


def _timer_kinds_in_core_among(sources) -> Counter[tuple[str, str]]:
    """The strings in core naming a kind of a round's timer, among *sources*, each ``(file, parsed
    tree)``, counted by file and function: any naming one of weather's or attendance's
    (`_MODULE_TIMER_KIND`), and `cleanup` or `results` where it stands in a timer's place
    (`_in_a_timer_s_place`). A docstring is prose and not counted."""
    found: Counter[tuple[str, str]] = Counter()
    for path, tree in sources:
        if module_of(path) != "core":
            continue
        owners = owners_of(tree)
        docstrings = docstrings_of(tree)
        parents = {child: node for node in walk(tree) for child in ast.iter_child_nodes(node)}
        for node in walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)) \
                    or id(node) in docstrings:
                continue
            if _MODULE_TIMER_KIND.search(node.value) or (
                (node.value in _WORD_TIMER_KINDS or node.value.startswith(("results_s", "cleanup_s")))
                and _in_a_timer_s_place(node, parents)
            ):
                found[(path, owners.get(node, "<module>"))] += 1
    return found


@check("timer-kinds-in-core", "ARC-TIM-010")
def core_names_no_kind_of_a_round_s_timer() -> list[str]:
    """Each module hands core the leads it wants set for a round, each with the kind its timer is
    stored under, and core arms them under its own naming [ARC-TIM-008, ARC-TIM-010], so no file of
    core names a kind of a round's timer: neither weather's phases and clean-up nor attendance's
    check-in timers nor results' submission, whether to arm one, to cancel by it, to place its
    moment or to map test mode's phases."""
    return compare(_timer_kinds_in_core_among(all_sources()), {})
