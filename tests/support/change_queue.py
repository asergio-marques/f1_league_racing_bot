"""A real change queue for a test, on the test's own database, with "now" pinned (#439).

The queue is the one the bot builds (`leaguebot.framework.services.queue.change_queue.ChangeQueue`), made
through the builder's own function (`make_queue`) and handed the router the test gives it, or the
bot's own. `built_bot` is the real bot instead, every service
and change type as the entry point's `build` makes them (#283), its queue's clock pinned the same way.

`run_queue` runs the worker until nothing can run *now*: a change waiting on a retry that is not
yet due is left waiting, and the test moves the clock on (`Clock.advance`, or setting `now`) and
runs it again. `steps=n` stops after the n-th step is done, as a stop of the bot would, leaving the
change where it stood for `restart_queue` to carry on.

`league_double` and `member_interaction` are the Discord side the queue's own tests need: a bot whose
log channel records what it is sent, and a member's interaction recording its reply and the updates
to it. The interaction refuses an empty message as Discord does (#588): an edit of the reply, a
follow-up, or an edit of the follow-up, with no text and nothing else to show, raises
`400 Bad Request (error code: 50006)` and is noted in `refused_empty_replies`, which
`tests/conftest.py` fails the test on.

`posted_earlier` stands a message the bot posted earlier in a channel, with the buttons it carries,
and `read_back` gives the channel a history to read it back by.

A job that fails stops the queue until it is cleared (owner, 2026-10-02): `stopped_job` reads the
job the queue is stopped at, and `retry_job` and `discard_job` press Retry and Discard on its stop
notice, as a member holding the tier `tier_member` gives them.

A message a member types into a conversation's channel is a turn (#439, 6b): `typed_message` is
one, recording the marks the bot holds on it, and `ask_turn` does with it what a listener does,
turning it away where a turn in its channel still waits, else marking it and asking its turn.

A function that posts refuses to run outside a job (`posts_in_a_job`). A unit test calling one
directly, with no queue, wraps the call in `in_a_job()`, which runs it as a job would.

A queue `restart_queue` starts has a worker running in the background, and is stopped before the
test ends: `tests/conftest.py` calls `stop_started_queues` once the test has run, while its event
loop is still open. It runs the background work the test left part way until that has let go of its
connections, and waits there for any database thread a stopped worker left running.
"""
from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import sqlite3
import threading
import time
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import DEFAULT, AsyncMock, MagicMock

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.core.services.settings.config_service import ConfigService
from leaguebot.framework.services.posting.open_confirmations import LAPSED_WHEN_STOPPED, OPEN
from leaguebot.framework.utils import background
from leaguebot.framework.utils.log_lines import abandoned_line
from tests.support.connections import close_lent_connections

SERVER_ID = 12408
INTERACTION_CHANNEL_ID = 100
LOG_CHANNEL_ID = 101
MEMBER_ID = 4242
#: The league's two tier roles: the manager role is the league manager's.
MANAGER_ROLE_ID = 900
ADMIN_ROLE_ID = 901

#: The warning a member is given, seen by them alone, when the log channel cannot take a line.
LOG_CHANNEL_WARNING = (
    f"⚠️ Failed to write to log channel (id={LOG_CHANNEL_ID}). Please check bot permissions."
)


class Clock:
    """The queue's `clock`: called for "now", moved on by the test."""

    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


@dataclass
class _Setup:
    db_path: str
    clock: Clock
    router: Any
    real_types: bool
    types: list[Any] = field(default_factory=list)
    post_kinds: tuple[Any, ...] = ()


_SETUP = "_change_queue_test_setup"


def _register(bot: Any, queue: Any, setup: _Setup) -> None:
    if setup.real_types:
        from leaguebot.__main__ import register_change_types

        register_change_types(bot)
    for change_type in setup.types:
        queue.register(change_type)
    for kind in setup.post_kinds:
        queue.post_register.add(kind)


def make_queue(db_path: str, bot: Any, router: Any, config: Any, *, tiers: Any,
               clock: Any = None) -> Any:
    """A change queue with every part it is made of, through the function the entry point's `build`
    makes the bot's own with: `make_change_queue`, in the queue's module (#1206), which takes what
    is taken here. Until that function exists the queue makes its own parts, and `ChangeQueue` is
    called itself.

    Every test that makes a queue makes it here. `league_queue` and `built_bot` pin the clock of a
    queue the builder has made already by setting its `_clock`, so a part that tells the time asks
    the queue's `now` for it and keeps no clock of its own."""
    from leaguebot.framework.services.queue import change_queue

    make = getattr(change_queue, "make_change_queue", change_queue.ChangeQueue)
    return make(db_path, bot, router, config, tiers=tiers, clock=clock)


def attach_queue(bot: Any, db_path: str, *, now: datetime | Clock, router: Any = None,
                 types: Any = None, post_kinds: Any = ()) -> Any:
    """Build a real `ChangeQueue` on *db_path* for *bot*, attach it as `bot.change_queue`.

    It is handed *router*, or the bot's own `output_router`, and *now* as its clock. With no
    *types*, the bot's real change types are registered through `register_change_types`, as the
    builder registers them; with *types*, those alone. *post_kinds* are the made-up kinds of post
    and timed step added to the queue's register (`tests/support/posts.py`), and again on every
    queue `restart_queue` builds.
    """
    clock = now if isinstance(now, Clock) else Clock(now)
    chosen = router if router is not None else bot.output_router
    # The tiers are the league's own rule, which a real configuration service answers: the bot's
    # `config_service` is a double that would let every member through.
    queue = make_queue(db_path, bot, chosen, bot.config_service, tiers=ConfigService(db_path),
                       clock=clock)
    bot.change_queue = queue
    setup = _Setup(db_path, clock, chosen, real_types=types is None, types=list(types or ()),
                   post_kinds=tuple(post_kinds))
    setattr(bot, _SETUP, setup)
    _register(bot, queue, setup)
    return queue


async def built_bot(tmp_path: Any, *, now: datetime | Clock) -> Any:
    """The real bot, as the entry point's `build` makes it (#283), on settings under *tmp_path*
    (`bot.db` and `jobs.db`), its schema migrated first and its change queue's clock *now*.

    Every service is the builder's and every change type, timer kind and scheduler callback its
    registration, so a test gets the real set of services; nothing is started. `restart_queue`
    gives it a fresh queue as it does any other bot. A test needing one service keeps its
    hand-made double."""
    from leaguebot.__main__ import Settings, build
    from leaguebot.framework.db.database import run_migrations

    settings = Settings(token="not-a-real-token", db_path=str(tmp_path / "bot.db"),
                        jobstore_path=str(tmp_path / "jobs.db"))
    await run_migrations(settings.db_path)
    bot = await maybe_await(build(settings))
    clock = now if isinstance(now, Clock) else Clock(now)
    # The builder's queue reads the host's clock; the test's is pinned.
    bot.change_queue._clock = clock
    setattr(bot, _SETUP, _Setup(settings.db_path, clock, bot.output_router, real_types=True))
    return bot


def register(bot: Any, *change_types: Any) -> None:
    """Register *change_types* on the bot's queue, and again on every queue `restart_queue` builds."""
    setup: _Setup = getattr(bot, _SETUP)
    for change_type in change_types:
        bot.change_queue.register(change_type)
        setup.types.append(change_type)


async def run_queue(bot: Any, *, steps: int | None = None) -> None:
    """Run the bot's queue until nothing can run now, or until *steps* steps are done.

    Every lane is run, the league's and each conversation's, one change at a time: the queue's own
    `run_until_idle` is the tests' serial runner, taking the runnable change asked first."""
    if steps is None:
        await bot.change_queue.run_until_idle()
    else:
        await bot.change_queue.run_until_idle(steps=steps)


#: How long `stop_started_queues` waits, in all, for a test's background work to let go of its
#: connections and for aiosqlite's threads to finish.
#:
#: A test that pays the whole of it has, on any but a very slow host, left a connection open that
#: nothing will close: a task it abandoned still holding one, as a hung autocomplete did until its
#: test let the hang go and waited for it. Work the bot started in the background seldom costs it,
#: being run until it lets go of its connections (`_finish_background_work`). Isolated stalls of several seconds on the Windows runner are not
#: this wait: they did not recur from run to run, and are the garbage collector's and the runner's
#: own.
THREAD_GRACE_SECONDS = 5.0

#: Every queue `restart_queue` has started, with the event loop its worker runs on.
_STARTED: list[tuple[Any, asyncio.AbstractEventLoop]] = []


async def restart_queue(bot: Any) -> Any:
    """A fresh queue on the same database, clock and router, as after a restart, and started.

    The old queue is stopped first where it was started. The same change types are registered.
    The queue is remembered, for `stop_started_queues` to stop once the test has run.
    """
    setup: _Setup = getattr(bot, _SETUP)
    old = bot.change_queue
    if getattr(old, "_task", None) is not None:
        await old.stop()
    queue = make_queue(setup.db_path, bot, setup.router, bot.config_service,
                       tiers=ConfigService(setup.db_path), clock=setup.clock)
    bot.change_queue = queue
    _register(bot, queue, setup)
    await maybe_await(queue.start())
    _STARTED.append((queue, asyncio.get_running_loop()))
    return queue


def stop_started_queues(*, started_before: Collection[threading.Thread] = ()) -> int:
    """Stop every queue `restart_queue` started, on the loop it runs on, and forget them; then run
    the test's background work until it lets go of its connections, and wait for aiosqlite's threads
    to finish. Returns how many had not when the wait ran out, for `tests/conftest.py` to warn of.

    Called by `tests/conftest.py` after the test's call and before its teardown, while the test's
    event loop is open and idle. A worker left running is cancelled only as the loop closes, part
    way through a read of the database: aiosqlite's thread then answers a closed loop, and pytest
    reports a `PytestUnhandledThreadExceptionWarning` ("Event loop is closed") against whichever
    test is running when it fires.

    Stopping cancels the worker wherever it stands, which may be part way through opening a
    connection: aiosqlite's thread finishes the opening after the cancel, and answers the loop
    when it does. The same holds for a queue the test started and stopped itself. So each
    aiosqlite thread still alive is waited for, up to `THREAD_GRACE_SECONDS` in all, before the
    loop is left to close; none is alive where nothing was cut off. A connection held by
    background work the test left part way is another matter: the work goes no further while the
    loop is idle, so it is run first until it lets go, within the same limit
    (`_finish_background_work`). A thread in *started_before*,
    alive before the test's call began (a connection a fixture holds until its teardown), is not
    waited for: it would never finish in time, and every test holding one would pay the whole
    grace period.

    **The connections the bot keeps idle to lend again are closed first**, once the queues are
    stopped and before anything is waited for (`tests/support/connections.py`). Each idle one keeps
    its thread alive until it is closed, so a test that only gave its connections back would
    otherwise pay the whole grace period.
    """
    _stop_queues()
    close_lent_connections()
    deadline = time.monotonic() + THREAD_GRACE_SECONDS  # from here: a slow stop takes none of it
    _finish_background_work(started_before, deadline)
    _wait_for_database_threads(started_before, deadline)
    return len(_database_threads(started_before))


def _stop_queues() -> None:
    """Stop every queue `restart_queue` started, on the loop it runs on, and forget them."""
    started, _STARTED[:] = list(_STARTED), []
    for queue, loop in started:
        if not loop.is_closed() and not loop.is_running():
            loop.run_until_complete(queue.stop())


def _database_threads(started_before: Collection[threading.Thread]) -> list[threading.Thread]:
    """Each aiosqlite thread alive now and not in *started_before*."""
    earlier = set(started_before)
    # aiosqlite names no thread; Python names it after its target.
    return [thread for thread in threading.enumerate()
            if thread.name.endswith("(_connection_worker_thread)") and thread not in earlier]


def _finish_background_work(started_before: Collection[threading.Thread], deadline: float) -> None:
    """Run the work the bot started in the background (`start_background`) and the test left part
    way, until no database thread but those in *started_before* is alive, or until *deadline*.

    A confirmation is noted open in the background, and a test that ends before the note is saved
    leaves it holding a connection: nothing runs the loop any more, so the connection never closes
    and the wait for its thread runs to its end (#1159).

    **It ends when the threads do, not when the work does.** Some of it sleeps for minutes and
    holds no connection, as the lapse of a signup review's reason does, and goes as the loop
    closes. So the loop is run a short slice at a time and the threads looked at after each. A
    loop that is closed, or running already, is left alone, as `_stop_queues` leaves it.
    """
    while _database_threads(started_before) and time.monotonic() < deadline:
        by_loop: dict[asyncio.AbstractEventLoop, list[asyncio.Task[None]]] = {}
        for task in background._running:
            loop = task.get_loop()
            if not loop.is_closed() and not loop.is_running():
                by_loop.setdefault(loop, []).append(task)
        if not by_loop:
            return
        for loop, tasks in by_loop.items():
            loop.run_until_complete(
                asyncio.wait(tasks, timeout=0.05, return_when=asyncio.FIRST_COMPLETED)
            )
        close_lent_connections()  # one the work gave back is kept idle, its thread alive


def _wait_for_database_threads(
    started_before: Collection[threading.Thread], deadline: float
) -> None:
    """Wait for each aiosqlite thread not in *started_before*, until *deadline* in all."""
    for thread in _database_threads(started_before):
        thread.join(max(deadline - time.monotonic(), 0))


async def maybe_await(value: Any) -> Any:
    """Await *value* where it is awaitable: a queue method the test need not know the colour of."""
    if hasattr(value, "__await__"):
        return await value
    return value


async def queued_log_lines(db_path: str) -> list[str]:
    """Every log line still waiting in the retry queue, oldest first."""
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT content FROM pending_messages ORDER BY id")
        return [row["content"] for row in await cursor.fetchall()]


def _content(call: Any) -> str:
    if call.args:
        return str(call.args[0])
    return str(call.kwargs.get("content", ""))


def _closed_in_place(interaction: Any) -> bool:
    """Whether *interaction*, a press, was answered by editing the panel it was pressed on, as a
    one-shot panel closes in place (#750)."""
    edited = getattr(interaction.response, "edit_message", None)
    return isinstance(edited, AsyncMock) and bool(edited.await_args_list)


def acknowledgement(interaction: Any) -> str:
    """What the member was first answered with: the interaction's response, or, where the
    response was a deferral or the press's panel closing in place, its first follow-up, which
    takes the response's place."""
    calls = interaction.response.send_message.await_args_list
    if calls:
        return _content(calls[0])
    if interaction.response.defer.await_args_list or _closed_in_place(interaction):
        followed = interaction.followup.send.await_args_list
        return _content(followed[0]) if followed else ""
    return ""


def followup_edits(interaction: Any) -> list[str]:
    """The edits of the follow-ups of a deferred press or command, which is how the queue updates
    the acknowledgement in place of the response the deferral took; none where none was edited.
    Every follow-up of the double is one message, so these are its edits, whichever follow-up
    they meant: those of the acknowledgement, or of a reply a command lent to the queue."""
    edit = getattr(interaction.followup.send.return_value, "edit", None)
    if not isinstance(edit, AsyncMock):
        return []
    return [_content(call) for call in edit.await_args_list]


def updated_reply(interaction: Any) -> str:
    """The reply as updated: the edits of the acknowledgement, then the follow-ups, in order, and
    the edits of a follow-up that acknowledged a deferred press. Where the press closed its panel
    in place and its acknowledgement follow-up was then edited, the edits stand in that
    follow-up's place, as the member sees it, ahead of the follow-ups after it: the reply is then
    what it was updated to, as for a press whose acknowledgement was its response."""
    parts = [_content(call) for call in interaction.edit_original_response.await_args_list]
    followed = [_content(call) for call in interaction.followup.send.await_args_list]
    edits = followup_edits(interaction)
    if _closed_in_place(interaction) and followed and edits:
        parts += edits + followed[1:]
    else:
        parts += followed + edits
    return "\n".join(part for part in parts if part)


# ---------------------------------------------------------------------------
# The Discord side
# ---------------------------------------------------------------------------


def text_channel(channel_id: int) -> Any:
    """A text channel recording what it is sent; set `fails` to an exception to refuse.

    `sent` holds the content of each message, and `posted` each message as Discord returned it:
    its `id`, `content` and `view`, which an `edit` with `view=` replaces, and a `delete` that
    takes it out of `posted`. `fetch_message` and `get_partial_message` find a posted message by
    id; one removed from `posted` is gone, and `NotFound` is raised for it: by an edit, a delete,
    or a reaction added, removed or cleared.
    """
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = channel_id
    channel.sent = []
    channel.posted = []
    channel.fails = None

    async def _send(content: str = "", **kwargs: Any) -> Any:
        if channel.fails is not None:
            raise channel.fails
        channel.sent.append(content)
        message = MagicMock(
            id=len(channel.sent), jump_url=f"https://discord.test/{len(channel.sent)}",
            content=content, view=kwargs.get("view"),
        )
        message.channel = channel

        async def _edit(**changes: Any) -> Any:
            if message not in channel.posted:
                raise http_error(discord.NotFound, status=404, text="Unknown Message")
            for name in ("content", "view"):
                if name in changes:
                    setattr(message, name, changes[name])
            return message

        async def _delete(*_args: Any, **_kwargs: Any) -> None:
            if message not in channel.posted:
                raise http_error(discord.NotFound, status=404, text="Unknown Message")
            channel.posted.remove(message)

        message.edit = AsyncMock(side_effect=_edit)
        message.delete = AsyncMock(side_effect=_delete)
        channel.posted.append(message)
        return message

    def _gone(message_id: int) -> Any:
        gone = MagicMock(id=message_id)
        for name in ("edit", "delete", "add_reaction", "remove_reaction", "clear_reaction"):
            setattr(gone, name, AsyncMock(
                side_effect=http_error(discord.NotFound, status=404, text="Unknown Message")
            ))
        return gone

    def _partial(message_id: int) -> Any:
        found = [m for m in channel.posted if m.id == message_id]
        return found[0] if found else _gone(message_id)

    async def _fetch(message_id: int) -> Any:
        found = [m for m in channel.posted if m.id == message_id]
        if not found:
            raise http_error(discord.NotFound, status=404, text="Unknown Message")
        return found[0]

    channel.send = AsyncMock(side_effect=_send)
    channel.fetch_message = AsyncMock(side_effect=_fetch)
    channel.get_partial_message = MagicMock(side_effect=_partial)
    return channel


def history_channel(channel_id: int) -> Any:
    """A text channel whose messages stand newest first in `messages`, and each one deleted is kept
    in `deleted`. `history` reads what stands when it is read; `get_partial_message` and
    `fetch_message` find a message standing, and `NotFound` is raised for one gone. The bot may
    manage its messages. A message is added by `post_in`.

    `delete_messages` is Discord's bulk delete: each call's ids, in the order given, are kept in
    `bulk_calls`, and it raises `bulk_fails` where that is set, deleting nothing. Otherwise it
    deletes every message standing among those given and passes over an id already gone, as a
    bulk request does."""
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = channel_id
    channel.mention = f"<#{channel_id}>"
    channel.messages = []
    channel.deleted = []
    channel.bulk_calls = []
    channel.bulk_fails = None
    channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=True))

    async def _delete_messages(messages: Any, *_args: Any, **_kwargs: Any) -> None:
        ids = [message.id for message in messages]
        channel.bulk_calls.append(ids)
        if channel.bulk_fails is not None:
            raise channel.bulk_fails
        for message in [m for m in channel.messages if m.id in ids]:
            channel.messages.remove(message)
            channel.deleted.append(message)

    async def _history(*, limit: int = 100, **_kwargs: Any) -> Any:
        for message in list(channel.messages)[:limit]:
            yield message

    def _find(message_id: int) -> Any:
        found = [m for m in channel.messages if m.id == message_id]
        if found:
            return found[0]
        gone = MagicMock(id=message_id)
        gone.delete = AsyncMock(
            side_effect=http_error(discord.NotFound, status=404, text="Unknown Message")
        )
        return gone

    async def _fetch(message_id: int) -> Any:
        found = [m for m in channel.messages if m.id == message_id]
        if not found:
            raise http_error(discord.NotFound, status=404, text="Unknown Message")
        return found[0]

    channel.history = _history
    channel.get_partial_message = MagicMock(side_effect=_find)
    channel.fetch_message = AsyncMock(side_effect=_fetch)
    channel.delete_messages = AsyncMock(side_effect=_delete_messages)
    return channel


class Account:
    """An account, equal to any other of the same id, as discord.py's users and members are."""

    def __init__(self, account_id: int) -> None:
        self.id = account_id

    def __eq__(self, other: object) -> bool:
        return getattr(other, "id", None) == self.id

    def __hash__(self) -> int:
        return hash(self.id)


def button_rows(view: discord.ui.View | None) -> list[discord.ActionRow]:
    """*view*'s buttons as Discord gives a message's back, row by row."""
    return [] if view is None else [discord.ActionRow(row) for row in view.to_components()]


def read_back(chan: Any, *, fails: BaseException | None = None) -> None:
    """Give *chan* a history: what stands in it as it is read, newest first, or *fails* raised
    as the read begins."""

    async def _history(*, limit: int | None = 100, **_kwargs: Any) -> Any:
        if fails is not None:
            raise fails
        standing = sorted(chan.messages.values(), key=lambda message: message.id, reverse=True)
        for message in standing if limit is None else standing[:limit]:
            yield message

    chan.history = _history


def posted_earlier(
    chan: Any, message_id: int, *, author: int, content: str = "",
    view: discord.ui.View | None = None, edit_fails: BaseException | None = None,
) -> Any:
    """A message *author* posted in *chan* earlier, standing there with *view*'s buttons. An edit
    gives it the buttons of the view it is handed (none for ``view=None``), raising *edit_fails*
    where given."""
    message = MagicMock(spec=discord.Message)
    message.id = message_id
    message.author = Account(author)
    message.content = content
    message.channel = chan
    message.components = button_rows(view)

    async def _edit(**changes: Any) -> Any:
        if edit_fails is not None:
            raise edit_fails
        if "view" in changes:
            message.components = button_rows(changes["view"])
        if "content" in changes:
            message.content = changes["content"]
        return message

    message.edit = AsyncMock(side_effect=_edit)
    chan.messages[message_id] = message
    return message


#: The ids `post_in` gives the messages it posts.
_POSTED_IDS = itertools.count(9001)


def post_in(channel: Any, author: Any, *, fails: Exception | None = None,
            at: datetime | None = None) -> Any:
    """A message *author* posts in *channel*, now its newest. `fails` refuses its deletion.

    Its id is a snowflake of *at* where given, so that its age is read from its id as Discord's
    is; else a small number, which as a snowflake dates from 2015."""
    message = MagicMock(spec=discord.Message)
    message.id = next(_POSTED_IDS)
    if at is not None:
        # The serial goes in the bits below the time, so two messages posted at once differ.
        message.id = discord.utils.time_snowflake(at) + message.id % (1 << 22)
        message.created_at = at
    message.author = author
    message.channel = channel
    message.jump_url = f"https://discord.test/{channel.id}/{message.id}"
    message.fails = fails

    async def _delete(*_args: Any, **_kwargs: Any) -> None:
        if message not in channel.messages:
            raise http_error(discord.NotFound, status=404, text="Unknown Message")
        if message.fails is not None:
            raise message.fails
        channel.messages.remove(message)
        channel.deleted.append(message)

    message.delete = AsyncMock(side_effect=_delete)
    channel.messages.insert(0, message)
    return message


def http_error(cls: type[discord.HTTPException] = discord.HTTPException, *, status: int = 500,
               text: str = "Discord failed", code: int | None = None) -> discord.HTTPException:
    """An exception of *cls* as discord.py raises it, carrying Discord's JSON error *code* where
    one is given."""
    response = MagicMock(status=status, reason=text)
    if code is None:
        return cls(response, text)
    return cls(response, {"code": code, "message": text})


async def seed_server(db_path: str) -> None:
    """The league's server, set up with its interaction and log channels."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, league_admin_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, ?, ?, ?, ?)",
            (SERVER_ID, MANAGER_ROLE_ID, ADMIN_ROLE_ID, INTERACTION_CHANNEL_ID, LOG_CHANNEL_ID),
        )
        await db.commit()


def league_double(db_path: str, *, now: Any = None) -> Any:
    """A bot double with the league's log and interaction channels, and a real `OutputRouter`.

    The router's clock is *now* where given, else the change queue's, read through the bot as the
    builder hands it, so that a test attaching a queue moves the router's time with the queue's.

    `bot.log_channel` and `bot.interaction_channel` record what each is sent. The league's server
    is `SERVER_ID`, as `league_settings.get_league_server_id` gives it; `bot.get_guild` finds no
    guild for it until a test gives one.
    `bot.attendance_after_review` is the attendance hook the builder hands the review's change
    types (#439), as a league with attendance off sees it (`attendance_hook_double`). A test that
    runs the hook replaces it.
    """
    from leaguebot.framework.services.posting.output_router import OutputRouter

    bot = MagicMock()
    bot.db_path = db_path
    bot.standstill.active = False
    _stub_discord(bot)
    bot.output_router = OutputRouter(
        bot, bot.config_service, retry_db_path=db_path,
        now=now if now is not None else (lambda: bot.change_queue.now()),
    )
    bot.attendance_after_review = attendance_hook_double()
    return bot


def _stub_discord(bot: Any, *, real_config: bool = False) -> None:
    """The Discord side `league_double` gives, over *bot*: the log and interaction channels,
    recording what each is sent and found by id, no guild, a double of every partial messageable,
    the persistent views it is given recorded and not served, and, unless *real_config*, the
    league's server and channels as the config service reads them."""
    bot.log_channel = text_channel(LOG_CHANNEL_ID)
    bot.interaction_channel = text_channel(INTERACTION_CHANNEL_ID)
    channels = {LOG_CHANNEL_ID: bot.log_channel, INTERACTION_CHANNEL_ID: bot.interaction_channel}
    bot.get_channel = MagicMock(side_effect=channels.get)
    bot.fetch_channel = AsyncMock(side_effect=lambda cid: channels[cid])
    bot.get_guild = MagicMock(return_value=None)
    # A message reached by id alone, as the views' recoveries reach theirs.
    bot.get_partial_messageable = MagicMock()
    bot.add_view = MagicMock()
    # The command tree's syncs, which would reach Discord: recorded, answering that nothing was
    # synced (#600). The `/driver` swap after a toggle or a season's end succeeds only where a
    # test gives the bot the league's server; with none found, as here, it ends on a fault.
    bot.tree.sync = AsyncMock(return_value=[])
    if real_config:
        return
    # The hub's channel is read from the database once, here, rather than fixed: a test that
    # writes `hub_channel_id` before building the bot (as setting the hub up for a refresh does)
    # is seen, and one that never sets one, or whose migrations have not run yet (some build the
    # bot first), is correctly read as having none — a MagicMock attribute left to its default is
    # truthy, and every module switch's hub-refresh follow-on (#283) would try a hub that is not
    # there. A static `return_value`, as every other attribute keeps, so a test may still set one
    # by hand afterwards (`.return_value.attr = …`).
    hub_channel_id = None
    try:
        with contextlib.closing(sqlite3.connect(bot.db_path)) as conn, conn:
            row = conn.execute(
                "SELECT hub_channel_id FROM server_configs WHERE server_id IS NOT NULL"
            ).fetchone()
    except sqlite3.OperationalError:
        row = None
    if row is not None:
        hub_channel_id = row[0]
    bot.config_service.get_server_config = AsyncMock(
        return_value=MagicMock(
            server_id=SERVER_ID,
            log_channel_id=LOG_CHANNEL_ID,
            interaction_channel_id=INTERACTION_CHANNEL_ID,
            manager_role_id=MANAGER_ROLE_ID,
            league_admin_role_id=ADMIN_ROLE_ID,
            hub_channel_id=hub_channel_id,
        )
    )
    bot.config_service.get_league_server_id = AsyncMock(return_value=SERVER_ID)
    # The log writer reads the log channel on the caller's connection, as the league's own
    # configuration service reads it there: the row the database holds, None while unclaimed.
    bot.config_service.get_server_config_on = ConfigService(bot.db_path).get_server_config_on
    # The framework's view of the league's settings, as the builder hands it over.
    bot.league_settings = bot.config_service


def attendance_hook_double() -> Any:
    """Attendance's share of a round's review as a league with attendance off sees it: every
    method does nothing, no driver is owed a sanction or warned of one, no channel of attendance's
    stands in an amendment's way, no check-in reading is planned for a round ended not held, an
    amendment's snapshot keeps no pardons, no driver has an attendance row for the pardon form to read, no
    division has a scored round, no round has a pardon for the staged review to read, and the
    sync hint names `/attendance sync`."""
    hook = MagicMock()
    for name in ("record_on", "rewrite_pardons_on", "put_back_pardons_on", "recalculate_on",
                 "post_sheet",
                 "apply_sanction", "announce_sanction", "refresh_lineup", "record_sheet_on",
                 "check_sanction", "apply_sanction_on", "change_sanction_roles"):
        setattr(hook, name, AsyncMock(return_value=None))
    hook.sanction_candidates = AsyncMock(return_value=[])
    hook.sanction_warnings = AsyncMock(return_value=[])
    hook.recalculation_faults = AsyncMock(return_value=[])
    hook.check_in_read_on = AsyncMock(return_value=[])
    hook.pardons_of_on = AsyncMock(return_value=[])
    hook.attendance_row_of = AsyncMock(return_value=None)
    hook.latest_scored_round = AsyncMock(return_value=None)
    hook.recorded_pardons = AsyncMock(return_value=[])
    hook.recorded_pardons_on = AsyncMock(return_value=[])
    hook.sync_hint = AsyncMock(return_value="Repair the cause, then run `/attendance sync`.")
    hook.pardons_to_review = AsyncMock(side_effect=lambda pardons: list(pardons))
    return hook


#: The classes `league_bot` hands the builder a double of, so that the change types it
#: registers hold the double: by name, as `build` imports them.
#: The season service is doubled only where a league gives one.
_DOUBLED_AT_BUILD = {
    "scheduler": ("leaguebot.framework.services.jobs.scheduler", "SchedulerService"),
    "round_jobs": ("leaguebot.core.services.rounds.round_jobs", "RoundJobs"),
    "attendance_hook": ("leaguebot.attendance.services.hooks.attendance_after_review",
                        "AttendanceAfterReview"),
    "season_service": ("leaguebot.core.services.seasons.season_service", "SeasonService"),
}


async def league_bot(db_path: str, *, scheduler: Any = None, round_jobs: Any = None,
                     attendance_hook: Any = None, attendance_hook_of: Any = None,
                     season_service: Any = None, real_config: bool = False) -> Any:
    """The bot of a test league on *db_path*, the Discord side `league_double` gives stubbed over
    it, its scheduler *scheduler* (a bare double if None), core's round jobs *round_jobs* (a bare
    double if None), its attendance hook
    *attendance_hook* (`attendance_hook_double`'s if None) and, where given, its season service
    *season_service*; its queue is attached by `league_queue`, once the league has set its own
    services (#283). With *real_config*, the league's config service reads the database, as a
    league building its own `ConfigService` has it.

    *attendance_hook_of*, where given, makes the hook in place of *attendance_hook*: called with
    the bot and *db_path* as the builder makes attendance's hook, so that a league can hand it
    the real `AttendanceAfterReview`, which holds the bot, with a placement service of its own.
    A factory calling the real class holds it from before the call, since the builder's is the
    double for the build's length.

    The bot is the one the entry point's `build` makes, on settings for *db_path* (the job store
    `jobs.db` beside it), handed the doubles in place of the scheduler, attendance's hook and the
    season service as it builds them, so the change types it registers hold the doubles; every
    other service is the builder's. The round jobs' double is handed in place of core's
    `RoundJobs` the same way, and is the bot's `round_jobs`."""
    import importlib
    import os
    from contextlib import ExitStack
    from unittest.mock import patch

    scheduler = scheduler if scheduler is not None else MagicMock()
    round_jobs = round_jobs if round_jobs is not None else MagicMock()
    if attendance_hook is None and attendance_hook_of is None:
        attendance_hook = attendance_hook_double()
    from leaguebot.__main__ import Settings, build

    settings = Settings(token="not-a-real-token", db_path=db_path,
                        jobstore_path=os.path.join(os.path.dirname(db_path), "jobs.db"))
    import leaguebot.__main__ as entry_point

    doubles = {"scheduler": scheduler, "round_jobs": round_jobs, "attendance_hook": attendance_hook or attendance_hook_of,
               "season_service": season_service}
    with ExitStack() as stack:
        for key, (module_name, name) in _DOUBLED_AT_BUILD.items():
            if doubles[key] is None:
                continue
            made = MagicMock(return_value=doubles[key])
            if key == "attendance_hook" and attendance_hook_of is not None:
                made = MagicMock(side_effect=lambda bot, *_args, **_kwargs: attendance_hook_of(
                    bot, db_path))
            module = importlib.import_module(module_name)
            stack.enter_context(patch.object(module, name, made))
            if hasattr(entry_point, name):
                stack.enter_context(patch.object(entry_point, name, made))
        bot = await maybe_await(build(settings))
    bot.round_jobs = round_jobs
    _stub_discord(bot, real_config=real_config)
    # A bot that has not logged in has no user of its own.
    bot._connection.user = MagicMock()
    return bot


def set_guilds(bot: Any, guilds: list[Any]) -> None:
    """The servers *bot* is in, as its connection holds them, since a `discord.Client`'s
    `guilds` cannot be set."""
    bot._connection._guilds = {guild.id: guild for guild in guilds}


def set_user(bot: Any, user: Any) -> None:
    """The bot's own Discord user, as its connection holds it, since a `discord.Client`'s `user`
    cannot be set."""
    bot._connection.user = user


def league_queue(bot: Any, db_path: str, *, now: datetime | Clock) -> Any:
    """The league's change queue, its clock *now*: the builder's queue with the change types it
    registered, the clock pinned."""
    clock = now if isinstance(now, Clock) else Clock(now)
    # The builder's queue reads the host's clock; the test's is pinned.
    bot.change_queue._clock = clock
    setattr(bot, _SETUP, _Setup(db_path, clock, bot.output_router, real_types=True))
    return bot.change_queue


class _Member:
    def __init__(self, member_id: int, display_name: str, name: str) -> None:
        self.id = member_id
        self.display_name = display_name
        self.name = name
        self.bot = False

    def __str__(self) -> str:
        return self.name


def member(member_id: int = MEMBER_ID, display_name: str = "Admin",
           name: str = "Admin#0001") -> Any:
    """A member as Discord gives one: an id, a display name, and `str()` as the audit records it."""
    return _Member(member_id, display_name, name)


def tier_member(tier: str | None, *, member_id: int = MEMBER_ID, display_name: str = "Admin",
                name: str = "Admin#0001") -> Any:
    """A member of the league's server holding the league admin role (*tier* "admin"), the league
    manager's manager role ("manager"), or neither (None)."""
    held = {"admin": [ADMIN_ROLE_ID], "manager": [MANAGER_ROLE_ID], None: []}[tier]
    person = MagicMock(spec=discord.Member)
    person.id = member_id
    person.display_name = display_name
    person.name = name
    person.mention = f"<@{member_id}>"
    person.bot = False
    person.roles = [MagicMock(id=role_id) for role_id in held]
    person.__str__.return_value = name
    return person


def another_manager() -> Any:
    """Sam (user 78), a member other than whoever a test's own helper asks as, holding the league
    admin role: who runs a confirming command after another manager left its panel open (#922)."""
    return tier_member("admin", member_id=78, display_name="Sam", name="Sam#0002")


def member_interaction(bot: Any, *, user: Any = None, created_at: datetime | None = None) -> Any:
    """A member's interaction, not yet answered: its response, its edit of the message pressed,
    its edits and its follow-ups are recorded."""
    interaction = MagicMock()
    interaction.client = bot
    interaction.guild_id = SERVER_ID
    interaction.channel_id = INTERACTION_CHANNEL_ID
    interaction.user = user or member()
    interaction.command = None
    if created_at is not None:
        interaction.created_at = created_at
    answered = {"done": False}

    async def _answer(*_args: Any, **_kwargs: Any) -> None:
        answered["done"] = True

    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.defer = AsyncMock(side_effect=_answer)
    # A press answered by editing the message its buttons are on, as a panel closes in place.
    interaction.response.edit_message = AsyncMock(side_effect=_answer)
    interaction.response.is_done = MagicMock(side_effect=lambda: answered["done"])
    interaction.edit_original_response = AsyncMock(
        side_effect=_refusing_empty("edit_original_response", edit=True))
    # A follow-up sent with `wait=True` is a message the queue edits, as Discord's is.
    followed = MagicMock()
    followed.edit = AsyncMock(side_effect=_refusing_empty("followup message edit", edit=True))
    interaction.followup.send = AsyncMock(
        side_effect=_refusing_empty("followup.send", edit=False), return_value=followed)
    return interaction


#: Discord's JSON error code for a message with nothing in it.
EMPTY_MESSAGE_CODE = 50006
#: What Discord says with it.
EMPTY_MESSAGE_TEXT = "Cannot send an empty message"
#: What a member's interaction refused as empty since the test began, as "<what>: <content>".
_REFUSED_EMPTY: list[str] = []
#: What else than text can fill a message, so that one carrying it is not empty.
_SHOWN_OTHERWISE = ("embed", "embeds", "file", "files", "attachments", "view")


def _refusing_empty(what: str, *, edit: bool) -> Any:
    """A side effect refusing an empty message as Discord does: `400 Bad Request (error code:
    50006)`. A send is empty where it carries no text and nothing else to show; an edit, where it
    sets the text to nothing and adds nothing else, an edit leaving the text alone being no
    change to it. The refusal is noted in `refused_empty_replies`."""

    def _check(*args: Any, **kwargs: Any) -> Any:
        if args:
            content: Any = args[0]
        elif "content" in kwargs:
            content = kwargs["content"]
        elif edit:
            return DEFAULT
        else:
            content = None
        if any(kwargs.get(name) for name in _SHOWN_OTHERWISE):
            return DEFAULT
        if content is not None and str(content).strip():
            return DEFAULT
        _REFUSED_EMPTY.append(f"{what}: {content!r}")
        raise http_error(status=400, text=EMPTY_MESSAGE_TEXT, code=EMPTY_MESSAGE_CODE)

    return _check


def refused_empty_replies() -> list[str]:
    """Every empty message a member's interaction refused since the test began, oldest first."""
    return list(_REFUSED_EMPTY)


def forget_refused_empty_replies() -> None:
    """Forget the empty messages refused so far, as each test begins and as a test that refuses
    one on purpose ends."""
    _REFUSED_EMPTY.clear()


def panel_closings(*edits: Any) -> list[str]:
    """The texts a one-shot panel was closed with, its buttons taken away, through any of *edits*:
    a press's own `response.edit_message`, or the edit the panel was bound to (#750)."""
    return [
        call.kwargs.get("content")
        for edit in edits
        for call in edit.await_args_list
        if "view" in call.kwargs and call.kwargs["view"] is None
    ]


#: What a one-shot panel reads once a newer one on the same thing has taken its place (#922).
REPLACED_PANEL = (
    "ℹ️ A newer confirmation has replaced this one. Nothing was done from this one."
)


def assert_only_the_newer_stands(older: Any, newer: Any, older_edit: Any) -> None:
    """Of two one-shot panels opened on the same thing, the *older* has closed where it stood,
    through *older_edit*, reading that a newer confirmation has replaced it, with no buttons, and
    the *newer* is live (#922)."""
    assert panel_closings(older_edit) == [REPLACED_PANEL]
    assert older.is_finished()
    assert not newer.is_finished()


def assert_both_stand(first: Any, second: Any, *edits: Any) -> None:
    """Two one-shot panels on different things are both live, neither closed through *edits*
    (#922)."""
    assert first is not second
    assert not first.is_finished() and not second.is_finished()
    assert panel_closings(*edits) == []


def lapses_at_next_start(asked: Any) -> list[str]:
    """The line the next start would record for each one-shot panel noted open, were the bot to
    stop while it stood (#750): its lapse line, built from the `confirmation.open` note as the
    start job builds it, "It lapsed when the bot stopped." beneath. *asked* is a stand-in queue's
    `ask`, or the rows of a real queue (`change_rows`).

    Compared with the lapse line a panel records itself, it pins that the panel notes itself open
    through the queue, naming the member who opened it and the panel as its own lapse does."""
    if isinstance(asked, list):
        notes = [json.loads(row["payload"]) for row in asked if row["kind"] == OPEN]
    else:
        notes = [
            call.args[1]
            for call in asked.await_args_list
            if call.args and call.args[0] == OPEN
        ]
    return [
        abandoned_line(
            note["member_named"],
            note["what"],
            lapsed=True,
            detail=f"{note['detail']}\n{LAPSED_WHEN_STOPPED}",
        )
        for note in notes
    ]


async def settle_background() -> None:
    """Let the work a panel started in the background, its open and end notes, run to its end."""
    for _ in range(5):
        await asyncio.sleep(0)
        if background._running:
            await asyncio.gather(*list(background._running), return_exceptions=True)


def reply_lost(interaction: Any) -> None:
    """Answer an edit of *interaction*'s reply, or a follow-up to it, as Discord does once the
    channel the reply stood in is deleted (#705)."""
    lost = http_error(discord.NotFound, status=404, text="Unknown Message")
    interaction.edit_original_response.side_effect = lost
    interaction.followup.send.side_effect = lost


class _InItsSlot:
    """*interaction*, its response read from discord.py's response slot (`_cs_response`), as a
    real interaction's is, so that what puts another response in the slot is answered through."""

    def __init__(self, interaction: Any) -> None:
        self.__dict__["_inner"] = interaction

    @discord.utils.cached_slot_property("_cs_response")
    def response(self) -> Any:
        return self._inner.response

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_cs_"):
            # An empty slot, which a double would otherwise invent.
            raise AttributeError(name)
        return getattr(self._inner, name)


def response_in_its_slot(interaction: Any) -> Any:
    """*interaction*, a double, answering through its response slot as a real interaction does
    (#440): a command held for the catch-up after a restart has its response replaced there by
    `after_the_catch_up`, which a double's own `response` attribute would never see. The double's
    response, follow-ups and everything else are still the ones it records."""
    return _InItsSlot(interaction)


async def change_rows(db_path: str) -> list[dict[str, Any]]:
    """Every change asked for, in the order asked."""
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT * FROM queued_changes ORDER BY id")
        return [dict(row) for row in await cursor.fetchall()]


async def _notices_in_their_table(db: aiosqlite.Connection) -> bool:
    """Whether the stop notices have their own table, `stop_notices` (#1206), rather than two
    columns of each job."""
    cursor = await db.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'stop_notices'")
    return await cursor.fetchone() is not None


async def record_stop_notice(db: aiosqlite.Connection, name: str, message_id: int | None,
                             channel_id: int = LOG_CHANNEL_ID) -> None:
    """Record, on *db*, the notice *name* as the message *message_id* of *channel_id*, or as one
    the log channel has not taken yet, with no *message_id*. A notice is named for what it is of:
    "job:<id>", "queue:<queue>" for the stuck post of a queue, or "edits:<channel id>" for the
    failed edits of a channel. `words` is what it says; any other column of the table can be left
    out. The caller commits."""
    if await _notices_in_their_table(db):
        await db.execute(
            "INSERT INTO stop_notices (name, channel_id, message_id, words) VALUES (?, ?, ?, ?)",
            (name, channel_id, message_id, "stopped"),
        )
        return
    await db.execute(
        "UPDATE queued_change_steps SET notice_message_id = ?, notice_channel_id = ? WHERE id = ?",
        (message_id, channel_id, int(name.removeprefix("job:"))),
    )


async def _add_notices(db: aiosqlite.Connection, rows: list[dict[str, Any]]) -> None:
    """Give each of *rows*, jobs, the message its stop notice is, as `notice_message_id` and
    `notice_channel_id`: its own notice, or its queue's where it is the post stuck there."""
    if not await _notices_in_their_table(db):
        return
    cursor = await db.execute("SELECT name, message_id, channel_id FROM stop_notices")
    notices = {row["name"]: row for row in await cursor.fetchall()}
    cursor = await db.execute("SELECT id, lane FROM queued_changes")
    queues = {row["id"]: row["lane"] for row in await cursor.fetchall()}
    for row in rows:
        notice = notices.get(f"job:{row['id']}")
        if notice is None and row["done_at"] is None and row["failing_since"] is not None:
            notice = notices.get(f"queue:{queues[row['change_id']]}")
        row["notice_message_id"] = None if notice is None else notice["message_id"]
        row["notice_channel_id"] = None if notice is None else notice["channel_id"]


async def step_rows(db_path: str, change_id: int | None = None) -> list[dict[str, Any]]:
    """The steps of *change_id*, or of every change, in order; `result` read back from JSON, and
    each with the message its stop notice is (`notice_message_id`, `notice_channel_id`)."""
    async with get_connection(db_path) as db:
        if change_id is None:
            cursor = await db.execute(
                "SELECT * FROM queued_change_steps ORDER BY change_id, position"
            )
        else:
            cursor = await db.execute(
                "SELECT * FROM queued_change_steps WHERE change_id = ? ORDER BY position",
                (change_id,),
            )
        rows = [dict(row) for row in await cursor.fetchall()]
        await _add_notices(db, rows)
    for row in rows:
        row["result"] = json.loads(row["result"]) if row["result"] else None
    return rows


# ---------------------------------------------------------------------------
# A stopped queue
# ---------------------------------------------------------------------------


async def stopped_job(db_path: str, lane: str | None = None) -> dict[str, Any] | None:
    """The job the queue is stopped at: not done, and failed since `failing_since`; or None.

    Only a job of a change still QUEUED or RUNNING counts: a change that has ended (discarded
    at a job, say) leaves the job it stopped at as it was. With *lane* (`"league"`, or a
    conversation's `"channel:<id>"`), only a job of a change on that lane; a change saved with no
    lane is the league's."""
    live = {row["id"] for row in await change_rows(db_path)
            if row["state"] in ("QUEUED", "RUNNING")
            and (lane is None or row.get("lane", "league") == lane)}
    stopped = [
        row for row in await step_rows(db_path)
        if row["change_id"] in live and row["done_at"] is None
        and row["failing_since"] is not None
    ]
    return stopped[0] if stopped else None


#: The words a change that overtakes a stop adds to its acknowledgement, after the queue's own.
PAST_THE_STOP = (
    " The queue is stopped at job #{job}, so this request runs at once, past the stop; that job "
    "stays stopped."
)


async def stop_the_league_lane(bot: Any, db_path: str) -> dict[str, Any]:
    """Stop the league's lane on another job: a change whose one job fails on a fault in the bot
    is asked and run. Gives the job it stopped at."""
    from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult, Verdict
    from leaguebot.framework.services.queue.change_types import ChangeType, Step

    async def fails(_ctx: Any) -> StepResult:
        raise RuntimeError("a fault in the bot")

    async def go(_ctx: Any) -> Verdict:
        return Verdict.go()

    register(bot, ChangeType(
        kind="test.stopping",
        opening=(PlannedStep("fail"),),
        steps={"fail": Step("fail", StepKind.ACT, fails)},
        check=go,
        key=lambda _payload: "test.stopping",
        doing=lambda _payload: "Doing another job",
        outcome=lambda _ctx: "Done.",
    ))
    other = await bot.change_queue.ask("test.stopping", {}, actor=member(), what="another job")
    await run_queue(bot)
    stopped = await stopped_job(db_path)
    assert stopped is not None and stopped["change_id"] == other
    return stopped


async def refuse_the_job(db_path: str, kind: str, job: str, refusing: bool) -> None:
    """While *refusing*, a fault of the database refuses to save the job *job* of any change of
    *kind* as done, so that its save fails and is rolled back and the queue stops at it; otherwise
    the fault is lifted. A league admin's Discard of the job is still saved."""
    async with get_connection(db_path) as db:
        if refusing:
            await db.execute(
                "CREATE TRIGGER refuse_the_job BEFORE UPDATE OF done_at ON queued_change_steps "
                f"WHEN NEW.name = '{job}' AND NEW.done_at IS NOT NULL "
                "AND COALESCE(NEW.result, '') NOT LIKE '%\"discarded\"%' AND (SELECT kind FROM "
                f"queued_changes WHERE id = NEW.change_id) = '{kind}' "
                "BEGIN SELECT RAISE(ABORT, 'disk fault'); END"
            )
        else:
            await db.execute("DROP TRIGGER refuse_the_job")
        await db.commit()


def one_database_fault(monkeypatch: Any, when: Callable[[str, tuple[Any, ...]], bool]) -> list[str]:
    """The first statement *when* picks out, by its text (on one line) and its values, fails once,
    as one does while another save holds the database. The list returned holds it once it has."""
    execute = aiosqlite.Connection.execute
    failed: list[str] = []

    def _execute(self: Any, sql: str, parameters: Any = None) -> Any:
        if not failed and when(" ".join(sql.split()), tuple(parameters or ())):
            failed.append(sql)
            raise sqlite3.OperationalError("database is locked")
        return execute(self, sql, parameters)

    monkeypatch.setattr(aiosqlite.Connection, "execute", _execute)
    return failed


async def refuse_notice_records(db_path: str, refusing: bool) -> None:
    """While *refusing*, a fault of the database refuses to save which message a job's stop notice
    is, so that the notice lands in the log channel and its id goes unrecorded; otherwise the fault
    is lifted. Clearing the id, as a stop that clears does, is still saved."""
    async with get_connection(db_path) as db:
        if await _notices_in_their_table(db):
            table, column, writes = "stop_notices", "message_id", ("INSERT", "UPDATE")
        else:
            table, column, writes = "queued_change_steps", "notice_message_id", ("UPDATE",)
        for write in writes:
            trigger = f"refuse_notice_records_{write.lower()}"
            await db.execute(
                f"CREATE TRIGGER {trigger} BEFORE {write} ON {table} "
                f"WHEN NEW.{column} IS NOT NULL BEGIN SELECT RAISE(ABORT, 'disk fault'); END"
                if refusing else f"DROP TRIGGER {trigger}"
            )
        await db.commit()


async def _press(bot: Any, action: str, user: Any, run: bool, lane: str | None = None) -> Any:
    job = await stopped_job(bot.db_path, lane)
    assert job is not None, f"no job stops the queue for {action} to act on"
    interaction = member_interaction(bot, user=user)
    interaction.message.id = job["notice_message_id"]
    await maybe_await(getattr(bot.change_queue, action)(job["notice_message_id"], interaction))
    if run:
        await run_queue(bot)
    return interaction


async def retry_job(bot: Any, *, user: Any = None, run: bool = True,
                    lane: str | None = None) -> Any:
    """Press Retry on the stop notice of the job the queue is stopped at, then run the queue.

    The presser is *user*, or a league manager. With *lane*, the job that lane is stopped at.
    Gives the presser's interaction.
    """
    return await _press(bot, "retry", user or tier_member("manager"), run, lane)


async def discard_job(bot: Any, *, user: Any = None, run: bool = True,
                      lane: str | None = None) -> Any:
    """Press Discard on the stop notice of the job the queue is stopped at, then run the queue.

    The presser is *user*, or a league admin. With *lane*, the job that lane is stopped at.
    Gives the presser's interaction.
    """
    return await _press(bot, "discard", user or tier_member("admin"), run, lane)


#: The job number `in_a_job` runs a unit test's call as.
TEST_JOB = 1


@contextmanager
def in_a_job(job_id: int = TEST_JOB) -> Iterator[None]:
    """Run the body as job *job_id* runs, for a unit test calling a function that posts directly,
    with no queue to run it in a job. Where the bot keeps no running job's number yet
    (`leaguebot.framework.utils.in_a_job`, #439 6b), no function refuses a post outside a job, and the
    body runs as it is."""
    try:
        from leaguebot.framework.utils.in_a_job import running_job
    except ModuleNotFoundError as missing:
        if missing.name != "leaguebot.framework.utils.in_a_job":
            raise
        yield
        return
    with running_job(job_id):
        yield


# ---------------------------------------------------------------------------
# A typed message, and a turn asked for it
# ---------------------------------------------------------------------------

#: Ids for the messages members type, apart from those the bot posts (numbered from 1).
_TYPED_IDS = itertools.count(5001)

#: The mark the bot adds to a typed message at once, and clears when its turn is done.
MARK = "\u23f3"


def typed_message(channel: Any, author: Any, content: str = "", *,
                  created_at: datetime) -> Any:
    """A message *author* typed into *channel* (a `text_channel`) at *created_at*.

    `marks` holds the reactions the bot holds on it: `add_reaction` adds one, and
    `remove_reaction` or `clear_reaction` takes it off. Set `fails_marks` to an exception to refuse
    a reaction, and `fails_delete` to refuse its deletion. It is found by the channel's
    `fetch_message` and `get_partial_message` until it is deleted, by `delete()` or
    `typed_message_deleted`; once deleted, every reaction and delete raises `NotFound`.
    """
    message = MagicMock(spec=discord.Message)
    message.id = next(_TYPED_IDS)
    message.channel = channel
    # Typed in a server: the server of the channel, as a listener asks which it came from.
    message.guild = getattr(channel, "guild", None)
    message.author = author
    message.content = content
    message.created_at = created_at
    message.attachments = []
    message.marks = set()
    message.fails_marks = None
    message.fails_delete = None
    message.gone = False
    message.jump_url = f"https://discord.test/{channel.id}/{message.id}"

    def _check(fails: Any) -> None:
        if message.gone:
            raise http_error(discord.NotFound, status=404, text="Unknown Message")
        if fails is not None:
            raise fails

    async def _add(emoji: Any) -> None:
        _check(message.fails_marks)
        message.marks.add(str(emoji))

    async def _remove(emoji: Any, *_member: Any) -> None:
        _check(message.fails_marks)
        message.marks.discard(str(emoji))

    async def _delete(*_args: Any, **_kwargs: Any) -> None:
        _check(message.fails_delete)
        typed_message_deleted(message)

    message.add_reaction = AsyncMock(side_effect=_add)
    message.remove_reaction = AsyncMock(side_effect=_remove)
    message.clear_reaction = AsyncMock(side_effect=_remove)
    message.delete = AsyncMock(side_effect=_delete)
    channel.posted.append(message)
    return message


async def held_on(queue: Any, channel_id: int, *, timeout: float = 5.0) -> None:
    """Wait until a message typed in *channel_id* is held by the catch-up after a restart: its
    turn is asked and waits for the catch-up to end, the channel among the queue's held turn
    channels (#440)."""
    async def _held() -> None:
        while channel_id not in queue.held_turn_channels():
            await asyncio.sleep(0.01)

    await asyncio.wait_for(_held(), timeout)


def typed_message_deleted(message: Any) -> None:
    """*message* is deleted from its channel, by the member or by Discord."""
    message.gone = True
    if message in message.channel.posted:
        message.channel.posted.remove(message)


def turn_payload(message: Any) -> dict[str, Any]:
    """The payload a listener asks a typed message's turn with: its channel, its id, its author,
    what it says, its attachments' URLs and when it was typed."""
    return {
        "channel_id": message.channel.id,
        "message_id": message.id,
        "author_id": message.author.id,
        "content": message.content,
        "attachments": [attachment.url for attachment in message.attachments],
        "typed_at": message.created_at.isoformat(),
    }


async def ask_turn(bot: Any, kind: str, message: Any, *, types: Any = None,
                   what: str = "a typed answer") -> int | None:
    """Do what a listener does with a typed *message* it would act on, and give the change's id.

    Where a turn in the message's channel is still waiting, the message is turned away at once,
    off the queue, with the note (`typed_turns.turn_away`), and nothing is asked: None. Otherwise
    it is marked at once and the turn of *kind* asked for as the member's, with no interaction.
    *types* are the change types `turn_waiting` reads, by default those the test registered.
    """
    from leaguebot.framework.services.queue import typed_turns

    chosen = types if types is not None else getattr(bot, _SETUP).types
    if await typed_turns.turn_waiting(bot.db_path, chosen, message.channel.id):
        await typed_turns.turn_away(message, typed_turns.TURN_AWAY_NOTE)
        return None
    await typed_turns.mark(message)
    return await bot.change_queue.ask(
        kind, turn_payload(message), actor=message.author, what=what,
    )
