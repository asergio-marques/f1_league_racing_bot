"""The rule about league state kept in memory [ARC-MOD-030].

`/bot pack` and `/bot factory-reset` change the database under a running bot. A store in memory that
survived them would act on a league the database no longer holds, so `clear_in_memory_state`
(`core/services/upkeep/in_memory_state.py`) has to reach every one, core's own itself and each module's
through the hook the builder signs the module up to. That each clear does its work is the tests' to
show (`tests/core/test_in_memory_state.py`); that no store is forgotten is checked here.
"""
from __future__ import annotations

import ast

from lint.report import check, outlived
from lint.source import all_sources, call_name, walk

#: The containers a store is made with, called with nothing in them. A lock or an event is no store: it
#: holds nothing of the league's.
_CONTAINERS = frozenset({
    "dict", "set", "list", "defaultdict", "deque", "OrderedDict", "Counter", "WeakSet",
    "WeakKeyDictionary", "WeakValueDictionary",
})
#: The decorators that keep a function's answers.
_CACHES = frozenset({"cache", "lru_cache"})

#: The stores `clear_in_memory_state` clears, by (file, name), itself or through the subscribers the
#: builder signs up to the bot's hook for it.
CLEARED = {
    ("framework/services/queue/replies.py", "_held"):
        "the interactions held to update each change's reply: a factory reset deletes the changes they "
        "belong to, and a pack finds none, being refused while the queue holds a job",
    ("framework/services/queue/stop_notice.py", "_notice_tried"):
        "when each stop notice was last tried; `forget_held` clears it with the interactions",
    ("framework/services/queue/change_queue.py", "_retrying"):
        "each Retry under way; `forget_held` clears it with the interactions",
    ("framework/services/posting/comparer.py", "_told"):
        "the bugs in working out a post that the log channel has been told of, by kind and subject, "
        "which the next league's ids would meet again; `forget_held` clears it",
    ("framework/services/posting/wake_up.py", "_bugs"):
        "the bugs in working out what falls due, and which the log channel has been told of, by kind and "
        "subject, which the next league's ids would meet again; `forget_held` clears it",
    ("framework/services/queue/change_queue.py", "_tellings"):
        "what is still to be told of the saves made, in their order; `forget_held` drops it and the telling "
        "under way",
    ("framework/services/queue/stop_notice.py", "_unsaved_notices"):
        "each stop notice that landed and whose message id is not yet saved; `forget_held` clears it with "
        "the interactions",
    ("framework/services/posting/one_shot_view.py", "_OPEN"):
        "the one-decision panel open on each thing: the next league's ids start again from 1, so a panel "
        "of the old league may not be closed for the new one's",
    ("core/services/seasons/season_review_changes.py", "_PRESSES"):
        "what became of each standing review's button, by its question's id",
    ("results/services/review/review_state.py", "_HELD_REVIEWS"):
        "the penalty review a staging hands on to its change, by round",
    ("signup/services/signup_views.py", "_PENDING_REASONS"):
        "the pending reasons of Reject and Request Changes, with the lapse of each",
}

#: The stores that hold no league state, by (file, name), and why.
HOLDS_NO_LEAGUE_STATE = {
    ("framework/services/queue/change_queue.py", "_types"):
        "the change types the builder registers at start-up: the bot's wiring",
    ("framework/services/posting/post_register.py", "posts"):
        "the kinds of post the modules register at start-up: the bot's wiring",
    ("framework/services/posting/post_register.py", "steps"):
        "the timed steps the modules register at start-up: the bot's wiring",
    ("framework/services/queue/queue_locks.py", "_working"):
        "one lock for each lane, which its worker holds while it drains the lane: the queue's wiring",
    ("framework/services/queue/queue_locks.py", "_trying"):
        "the job each lane's worker is trying, set only while a job runs: a pack is refused while any lane "
        "holds a job, and a factory reset empties every lane",
    ("framework/services/queue/change_queue.py", "_workers"):
        "each running lane's worker task, cancelled by `stop()`: the queue's own tasks",
    ("framework/services/queue/change_queue.py", "_held_turns"):
        "the turn channels of the asks waiting out the catch-up after a restart, each dropped once its ask "
        "is saved or refused",
    ("framework/services/jobs/scheduler.py", "_timer_callbacks"):
        "the timer kinds' callables the builder registers at start-up: the bot's wiring",
    ("framework/services/jobs/scheduler.py", "_GLOBAL_SERVICE"):
        "the one scheduler service, for a stored job to reach: the bot's wiring",
    ("framework/services/jobs/start_up.py", "_started"):
        "whether start-up has run in this process, whichever league it serves",
    ("framework/services/switches/module_service.py", "_switch_readers"):
        "the module switch readers the builder signs up at start-up: the bot's wiring",
    ("framework/services/posting/output_router.py", "_warned"):
        "the interactions whose member has been warned that the log channel failed, by id; each lapses with "
        "its interaction's 14 minutes",
    ("framework/services/posting/retry_service.py", "_LOCKS"):
        "the lock a kept line is delivered under, one for each event loop",
    ("framework/db/database.py", "_idle"):
        "the connections kept idle to be lent again, each checked against the database file's identity "
        "before it is lent, so that none serves a file a factory reset or a restore replaced",
    ("framework/db/database.py", "_NEVER_LENT"):
        "the connections to be closed on return rather than lent again",
    ("framework/db/database.py", "_cursors"):
        "the cursors one connection has made, closed as it is given back",
    ("framework/db/database.py", "_closing"):
        "how many closings of the idle connections are under way",
    ("framework/utils/background.py", "_running"):
        "the background helper's running tasks, each dropped as it ends; the lapse of a signup's pending "
        "reason among them is cancelled by the clear of the reasons",
    ("framework/utils/hooks.py", "_subscribers"):
        "a hook's subscribers, signed up by the builder before the bot connects: the bot's wiring",
    ("core/services/test_mode/test_mode_service.py", "_steps"):
        "each round job kind's `/test-mode advance` step, signed up by the builder: the bot's wiring",
    ("core/services/rounds/round_jobs.py", "_kinds"):
        "each round job kind's advance phase, signed up by each module's wiring: the bot's wiring",
    ("core/services/modules/hub_service.py", "_options"):
        "the hub's options, signed up by the builder: the bot's wiring. A pack keeps the modules, so it "
        "keeps what they offer",
    ("results/cogs/rounds_commands.py", "selected"):
        "what the member ticked in the amendment's session chooser: it dies with the ephemeral view it "
        "belongs to",
    ("image/services/render/image_render_service.py", "_cache"):
        "where the converter was found on the host, and when",
    ("image/utils/svg_document.py", "by_id"): "one parsed SVG document's index of its own elements",
    ("image/utils/svg_document.py", "by_label"): "one parsed SVG document's index of its own elements",
    ("image/utils/svg_document.py", "positions"):
        "the order one parsed stylesheet's rules were declared in: it dies with the stylesheet",
    ("image/utils/svg_document.py", "_by_class"):
        "what each class combination resolved to under one parsed stylesheet: it dies with the stylesheet",
    ("image/utils/font_metrics.py", "font_index"): "the fonts installed on the host",
    ("image/utils/font_metrics.py", "face_index"): "the faces of the fonts installed on the host",
    ("image/utils/font_metrics.py", "_metrics"): "the widths in one font file",
    ("image/utils/font_metrics.py", "_cmap"): "the characters one font file covers",
    ("utils/timezones.py", "zone_names"): "the names of the time zones the host knows",
}


def _is_an_empty_container(value: ast.expr) -> bool:
    """Whether *value* makes a container with nothing in it: a keyword, such as a `deque`'s length, puts
    nothing in it, nor does the first argument of a `defaultdict`."""
    if isinstance(value, ast.Dict):
        return not value.keys
    if isinstance(value, ast.List):
        return not value.elts
    if not isinstance(value, ast.Call):
        return False
    name = call_name(value)
    return name in _CONTAINERS and (name == "defaultdict" or not value.args)


def _assigned(node: ast.Assign | ast.AnnAssign) -> list[tuple[ast.expr, ast.expr]]:
    """Each target of *node* with the value it is given, a tuple given a tuple taken place by place."""
    if node.value is None:
        return []
    pairs = []
    for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
        if isinstance(target, ast.Tuple) and isinstance(node.value, ast.Tuple):
            pairs += zip(target.elts, node.value.elts)
        else:
            pairs.append((target, node.value))
    return pairs


def _stores() -> set[tuple[str, str]]:
    """Every store in the package, as ``(file, name)``: a container set up empty at the top of a file, in
    a class's body or on `self`, a name a function rebinds through `global`, and a function whose answers are kept. A function's
    own locals die with the call, and are none."""
    found: set[tuple[str, str]] = set()
    for path, tree in all_sources():
        lasting = {id(each) for each in tree.body}
        lasting |= {id(each) for cls in walk(tree) if isinstance(cls, ast.ClassDef) for each in cls.body}
        for node in walk(tree):
            if isinstance(node, ast.Global):
                found |= {(path, name) for name in node.names}
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                decorators = (d.func if isinstance(d, ast.Call) else d for d in node.decorator_list)
                if any(ast.unparse(d).split(".")[-1] in _CACHES for d in decorators):
                    found.add((path, node.name))
            elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
                for target, value in _assigned(node):
                    if not _is_an_empty_container(value):
                        continue
                    if isinstance(target, ast.Name) and id(node) in lasting:
                        found.add((path, target.id))
                    elif isinstance(target, ast.Attribute) and ast.unparse(target.value) == "self":
                        found.add((path, target.attr))
    return found


@check("stores-in-memory", "ARC-MOD-030")
def every_store_is_cleared_or_holds_no_league_state() -> list[str]:
    """A new store is cleared by `clear_in_memory_state`, or through a subscriber the builder signs up to the
    bot's hook for the clear, and listed in `CLEARED`; or it is listed in `HOLDS_NO_LEAGUE_STATE` with the
    reason. A name in both, or one the source no longer holds, fails too."""
    stores = _stores()
    return [
        f"{path} :: {name} is a store neither cleared nor said to hold no league state"
        for path, name in sorted(stores - set(CLEARED) - set(HOLDS_NO_LEAGUE_STATE))
    ] + [
        f"{path} :: {name} is in CLEARED and in HOLDS_NO_LEAGUE_STATE"
        for path, name in sorted(set(CLEARED) & set(HOLDS_NO_LEAGUE_STATE))
    ] + outlived("CLEARED or HOLDS_NO_LEAGUE_STATE", CLEARED | HOLDS_NO_LEAGUE_STATE, stores)
