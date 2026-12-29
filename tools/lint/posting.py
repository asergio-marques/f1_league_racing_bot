"""The rules about what reaches a channel: who posts, that it is done in a job, and who divides a text."""
from __future__ import annotations

import ast
from collections import Counter

from lint.report import check, compare, outlived
from lint.source import all_nodes, call_name, functions_among


# ── Only the router writes the log channel ──────────────────────────────────────────────────────


#: Every file that may name the log channel, and why. Only the first posts to it.
LOG_CHANNEL_NAMED_BY = {
    "framework/services/posting/output_router.py": "the one writer of the log channel",
    "core/models/server_config.py": "the setting itself",
    "core/services/settings/config_service.py": "reads the setting",
    "core/stores/league_store.py": "stores and clears the setting",
    "core/cogs/bot_cog.py": "the commands that set it",
    "core/services/settings/channel_registry_service.py": "lists it among the channels in use",
    "core/services/upkeep/pack_service.py": "audits it as the bot is packed",
    "core/services/settings/bot_settings.py": "the setting that sets it",
    "core/services/settings/bot_init_change.py": "the change that first claims it",
    "framework/models/league_settings.py": (
        "the framework's protocol names the setting the log writer asks of the league"
    ),
}


def _files_naming_the_log_channel() -> set[str]:
    found: set[str] = set()
    for path, _function, node in all_nodes():
        if (
            (isinstance(node, ast.Attribute) and node.attr == "log_channel_id")
            or (isinstance(node, ast.Name) and node.id == "log_channel_id")
            or (isinstance(node, ast.keyword) and node.arg == "log_channel_id")
            or (isinstance(node, ast.Constant) and node.value == "log_channel_id")
        ):
            found.add(path)
    return found


@check("log-channel", "ARC-ERR-009")
def only_the_router_writes_the_log_channel() -> list[str]:
    """Every log line goes through `OutputRouter` [ARC-ERR-009], which keeps the rules for log lines in
    one place: no one is mentioned, a long record is split, and a failed line is retried. A new file
    naming the log channel is a new writer, until shown otherwise and added above with its reason."""
    naming = _files_naming_the_log_channel()
    return [f"{path} names the log channel" for path in sorted(naming - set(LOG_CHANNEL_NAMED_BY))] + outlived(
        "LOG_CHANNEL_NAMED_BY", LOG_CHANNEL_NAMED_BY, naming
    )


# ── Posts go through the output handlers ────────────────────────────────────────────────────────


#: The four output handlers, whose posts the posting check passes over: the log writer (the router),
#: the notice handler, the standing-post handler and the bot-owned channel handler [ARC-PST-001].
POSTING_ALLOWED = frozenset({
    "framework/services/posting/output_router.py",
    "framework/services/posting/notice_handler.py",
    "framework/services/posting/standing_post_handler.py",
    "framework/services/posting/owned_channel_handler.py",
})


#: The one file the job check passes over: the router, whose log lines, stop notice and turn-away
#: stay off the queue. Every other handler's functions carry `posts_in_a_job`.
JOB_CHECK_ALLOWED = frozenset({"framework/services/posting/output_router.py"})


#: A `.send` that is not a post, and why.
NOT_A_POST = {
    ("__main__.py", "build.guild_sync"): (
        "the owner's own `!sync` command, which deletes the owner's message and posts a note "
        "that deletes itself: a prefix command's reply"
    ),
    ("framework/services/queue/change_queue.py", "ChangeQueue._update_reply"): (
        "edits the member's own ephemeral acknowledgement, or a command's reply lent to a "
        "change, a WebhookMessage the follow-up returned, which answers a member and posts in "
        "no channel"
    ),
}


def _is_a_follow_up(func: ast.Attribute) -> bool:
    """Whether a `.send` is a follow-up to an interaction, which answers a member and is no post."""
    receiver = func.value
    return (isinstance(receiver, ast.Attribute) and receiver.attr == "followup") or (
        isinstance(receiver, ast.Name) and receiver.id == "followup"
    )


#: The calls that put something in a channel or take it away: a message sent, deleted or edited,
#: a batch of messages deleted, and a channel deleted, whatever it is called on.
_POSTING_CALLS = frozenset({"send", "delete", "edit", "delete_messages"})


def _is_a_post(call: ast.Call) -> bool:
    """Whether *call* posts, deletes or edits in a channel. A follow-up answers a member, and an
    `.edit(overwrites=…)` sets a channel's permissions; neither is a post."""
    func = call.func
    if not isinstance(func, ast.Attribute) or func.attr not in _POSTING_CALLS:
        return False
    if func.attr == "send":
        return not _is_a_follow_up(func)
    if func.attr == "edit":
        return not any(keyword.arg == "overwrites" for keyword in call.keywords)
    return True


def _direct_posts_among(nodes) -> Counter[tuple[str, str]]:
    """The posts among *nodes*, each ``(file, function, node)``, counted by file and function. A
    handler's file, a call that is no post and a post named off the queue are passed over: a post
    off the queue runs outside a job, and so cannot go through a handler, which runs in jobs only."""
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in nodes:
        key = (path, function)
        if path in POSTING_ALLOWED or key in NOT_A_POST or key in POSTS_OFF_THE_QUEUE:
            continue
        if isinstance(node, ast.Call) and _is_a_post(node):
            found[(path, function)] += 1
    return found


KNOWN_DIRECT_POSTS: dict[tuple[str, str], tuple[int, str]] = {
}


@check("posts-through-handlers", "ARC-PST-001")
def posts_go_through_the_output_handlers() -> list[str]:
    """A post to a channel goes through the handler for its kind: log line, standing post, notice
    or bot-owned channel [ARC-PST-001]. A post is a message sent, deleted or edited, a batch of
    messages deleted, or a channel deleted (`_is_a_post`). The four handlers' own files are passed
    over (`POSTING_ALLOWED`), as is a post named off the queue (`POSTS_OFF_THE_QUEUE`), which runs
    outside a job and so cannot go through a handler; every other such call is listed under the
    pass of the module that makes it, which moves it onto its handler."""
    return compare(_direct_posts_among(all_nodes()), KNOWN_DIRECT_POSTS)


# ── Every post is made in a job ─────────────────────────────────────────────────────────────────


#: The decorator that marks a function as posting, and refuses to run it outside a job
#: (`framework/utils/in_a_job.py`).
POSTS_IN_A_JOB = "posts_in_a_job"


#: A post made off the change queue, and why (#439 slice 6b). Every other function that posts
#: carries `posts_in_a_job`.
POSTS_OFF_THE_QUEUE: dict[tuple[str, str], str] = {
    ("core/services/upkeep/factory_reset_service.py", "clean_discord"): (
        "the factory reset's clean-up: the database the queue lives in is emptied, and no log "
        "channel or roles remain for Retry and Discard"
    ),
    ("core/services/upkeep/factory_reset_service.py", "_delete_own_messages"): (
        "the factory reset's clean-up, which passes over a channel it cannot clean"
    ),
    ("core/cogs/bot_cog.py", "_open_progress"): (
        "the factory reset's progress, the reply to the owner's own command"
    ),
    ("core/cogs/bot_cog.py", "BotCog._factory_reset.report"): (
        "the factory reset's progress, the reply to the owner's own command"
    ),
    ("core/cogs/bot_cog.py", "_close_progress"): (
        "the factory reset's closing report, the reply to the owner's own command"
    ),
}


#: The calls that make a channel, which the job check counts beside the posts.
_CHANNEL_MAKING_CALLS = frozenset({"create_text_channel", "create_category"})


def _is_made_in_a_job(call: ast.Call) -> bool:
    """Whether *call* reaches a channel as a post must be made in a job: a post, a delete or an
    edit (`_is_a_post`), a channel made, or a message sent to be deleted later."""
    func = call.func
    if not isinstance(func, ast.Attribute):
        return False
    return (
        _is_a_post(call)
        or func.attr in _CHANNEL_MAKING_CALLS
        or (func.attr == "send" and any(k.arg == "delete_after" for k in call.keywords))
    )


def _names_the_guard(decorator: ast.expr) -> bool:
    target = decorator.func if isinstance(decorator, ast.Call) else decorator
    return (isinstance(target, ast.Name) and target.id == POSTS_IN_A_JOB) or (
        isinstance(target, ast.Attribute) and target.attr == POSTS_IN_A_JOB
    )


def _posts_outside_a_job_among(nodes) -> Counter[tuple[str, str]]:
    """The posts among *nodes* made by a function that does not carry `posts_in_a_job` and is
    not a post off the queue, counted by file and function."""
    nodes = list(nodes)
    guarded = {
        key for key, node in functions_among(nodes).items()
        if any(_names_the_guard(d) for d in node.decorator_list)
    }
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in nodes:
        key = (path, function)
        if path in JOB_CHECK_ALLOWED or key in NOT_A_POST or key in POSTS_OFF_THE_QUEUE:
            continue
        if key in guarded:
            continue
        if isinstance(node, ast.Call) and _is_made_in_a_job(node):
            found[key] += 1
    return found


@check("posts-in-a-job", "ARC-PST-003", "ARC-PST-004")
def no_post_is_made_outside_a_job_but_those_named_off_the_queue() -> list[str]:
    """The job check, absolute (slice 6b, C102): every message the bot posts, edits or deletes,
    and every channel it makes or deletes, is a job of a change on the change queue, but a log
    line, a reply to a member's command or press, the stop notice, the turn-away's note and
    deletion (made at once while an earlier turn waits, a refusal of either lost, not retried),
    and the posts named in `POSTS_OFF_THE_QUEUE` [ARC-PST-003, ARC-PST-004]. A function that posts
    carries `posts_in_a_job`, which raises where it runs outside a job, or is named in
    `POSTS_OFF_THE_QUEUE` with its reason; no function anywhere posts outside a job, with no list of
    exceptions left to grow. The router alone is excepted (`JOB_CHECK_ALLOWED`): its log lines, stop
    notice and turn-away stay off the queue, and it posts nothing else. The other three handlers are
    not: each of their functions carries `posts_in_a_job`, which this check holds them to."""
    return compare(_posts_outside_a_job_among(all_nodes()), {})


@check("posts-off-the-queue-still-there", "ARC-PST-003")
def every_post_off_the_queue_names_a_function() -> list[str]:
    """Each post off the queue names a function the source holds."""
    return outlived("POSTS_OFF_THE_QUEUE", POSTS_OFF_THE_QUEUE, functions_among(all_nodes()))


# ── A post's text is divided by its handler alone ───────────────────────────────────────────────


#: The functions that divide a text for Discord's limit (`utils/messages.py`).
_DIVIDERS = frozenset({"chunk_message", "messages_of", "paginate_fenced"})


#: The handlers' functions that post or edit a text.
_TEXT_HANDLERS = frozenset({
    "send_notice", "post_standing", "edit_standing", "post_in_owned_channel",
    "edit_in_owned_channel",
})


#: The files that divide a text by design: the log writer, whose lines are no handler's post, and
#: the one place the three handlers divide theirs.
DIVIDING_ALLOWED = frozenset({
    "framework/services/posting/output_router.py",
    "framework/services/posting/long_posts.py",
})


def _names_in(node: ast.AST) -> set[str]:
    return {each.id for each in ast.walk(node) if isinstance(each, ast.Name)}


def _holds(node: ast.AST, call: ast.Call) -> bool:
    return any(each is call for each in ast.walk(node))


def _parts_of(function: list[ast.AST], call: ast.Call) -> set[str]:
    """The names *function*'s nodes give the parts *call* divides a text into: those it is
    assigned to, and those a loop over it, or over a name already found, gives each part."""
    parts: set[str] = set()
    while True:
        found: set[str] = set()
        for node in function:
            if isinstance(node, ast.Assign) and _holds(node.value, call):
                found |= {name for target in node.targets for name in _names_in(target)}
            elif isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)) and (
                _holds(node.iter, call) or _names_in(node.iter) & parts
            ):
                found |= _names_in(node.target)
        if found <= parts:
            return parts
        parts |= found


def _is_a_private_reply(call: ast.Call) -> bool:
    """Whether *call* answers a member privately, as an ephemeral reply does."""
    return any(
        each.arg == "ephemeral" and isinstance(each.value, ast.Constant) and each.value.value is True
        for each in call.keywords
    )


def _given(call: ast.Call) -> set[str]:
    """The names *call* is given as they stand, not read from inside a longer argument."""
    given = [*call.args, *(each.value for each in call.keywords)]
    return {each.id for each in given if isinstance(each, ast.Name)}


def _texts_divided_outside_the_handlers_among(nodes) -> Counter[tuple[str, str]]:
    """The texts among *nodes* divided for a post outside the handlers, counted by file and
    function: a divider's call whose parts are not a private reply's, and a handler given a
    loop's own part as its text, however that part was cut."""
    functions: dict[tuple[str, str], list[ast.AST]] = {}
    for path, function, node in nodes:
        if path not in DIVIDING_ALLOWED:
            functions.setdefault((path, function), []).append(node)
    found: Counter[tuple[str, str]] = Counter()
    for key, inside in functions.items():
        calls = [node for node in inside if isinstance(node, ast.Call)]
        for call in calls:
            if call_name(call) in _DIVIDERS:
                parts = _parts_of(inside, call)
                answered = any(_is_a_private_reply(each) and _given(each) & parts for each in calls)
                posted = any(
                    call_name(each) in _TEXT_HANDLERS and _given(each) & parts for each in calls
                )
                found[key] += int(posted or not answered)
        for loop in inside:
            if isinstance(loop, (ast.For, ast.AsyncFor)):
                each_part = _names_in(loop.target)
                found[key] += sum(
                    1 for call in ast.walk(loop)
                    if isinstance(call, ast.Call) and call_name(call) in _TEXT_HANDLERS
                    and {arg.id for arg in call.args[1:] if isinstance(arg, ast.Name)} & each_part
                )
    return +found


@check("texts-divided-by-handlers", "ARC-PST-020")
def no_post_s_text_is_divided_outside_the_handlers() -> list[str]:
    """A handler divides a text too long for one message, so nothing that posts divides its own:
    not with a divider of `utils/messages.py`, whether it posts the parts or hands them on, and
    not by sending the handler one part of a loop after another. A private reply and a log line
    are no handler's post, and are divided where they are sent."""
    return compare(
        _texts_divided_outside_the_handlers_among(all_nodes()), {})
