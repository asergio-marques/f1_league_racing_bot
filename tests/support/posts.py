"""A made-up post, the bulletin, and a made-up timed step, the bell, for the tests of the shared part that
compares what should be up with what is and puts the difference right (#1206).

No module's post is used here, so that the tests pin what holds for every kind. A bulletin is a row
of `bulletins`, a table of the tests' own: its `subject` ("round:3"), the `queue` it goes through,
and what it shows. Its `words` are a fact that needs a new post, its `number` and its `role` facts
that only need an edit, and its `aside` is shown and not compared. `state` is what should be up:
"wanted", "nothing" or "leave" (what is up stays as it is). It is due at its `due_at`, and with
`after` it is wanted only once the post of that subject is up; where it is `timed`, only once the bot
has marked its moment as reached. `bulletin_channels` holds the channel of each queue, as a
division's row holds its own. A bell is a row of `bells`: its `subject`, its `queue` and the
`due_at` it rings at, which writes its subject into `scratch`.

`posting_env` is the fixture the files use, `post_queue` its queue with the kinds given, and
`save_bulletin` and `save_rows` change these tables through a save of the queue, as a command
would. `asked` is what the bot has asked to be put right and not done yet, `post_rows` its record of
every post, `step_states` what became of each moment of the bells, and `bulletin_channel` a channel
that takes, refuses, holds and loses posts. `start_again` is a restart of the bot. `listen` has the
bot hear of each message deleted, its own deletions included, as Discord tells it, and
`delete_by_hand` and `delete_channel` are somebody else's.

The parts are read here as follows, all under `leaguebot.framework`:

- `models/posts.py`: `Wanted(new, edit={}, shown={}, notify=(), due_at=None)`, each of the first
  three a dict of facts JSON can hold and `notify` the ids of the roles the post mentions when it
  first goes up; `NOTHING` and `LEAVE`; `Moment(subject, at)`; `PostState`, whose values are the
  seven states in capitals (`WAITING`, `UP`, `DISCARDED`, `GONE`, `COMING_DOWN`, `LEFT`, `CLOSED`),
  and `StepState` (`REACHED`, `DONE`, `DISCARDED`, `GIVEN_UP`).
- `services/posting/post_kinds.py`: `ChannelOf(called, command, read)`, whose `read(db, queue)`
  gives the channel's id or None; `PostKind`, a class a module's kind is a subclass of, which gives
  `kind`, `place`, `channel`, `waits_for_kinds` (the one with a default, none), and the methods
  `read(db, queues, now)`, awaited once for every queue in hand (None: all of them),
  `subjects(read)`, each subject with its queue, `wanted(read, subject)`, `called(read, subject)`,
  `moments(read)`, `caption(facts)`, what stands beside the picture, `text(facts)`, one string or
  the pieces of one, and `picture(facts)`, awaited, a `discord.File` or None with the lines saying
  why it was not drawn. *facts* are the three dicts of a `Wanted` in one, so a post is drawn again
  from its record alone. `TimedStep`, likewise: `kind`, `read`, `subjects`, `called`, `moments`,
  `again_at_start` (the one with a default, False), whether the next start of the bot brings back a
  step that was discarded, as it does a draw of weather's and not a bell, and
  `save(db, moment, now)`, awaited, which gives a `StepResult`.
- `services/posting/post_register.py`: `PostRegister.add(kind)`, which raises naming the kind and
  what is wrong with it. The queue's own is `ChangeQueue.post_register`.
- `models/change.py`: `StepResult.touches`, the names of the queues a save touched; None, as every
  one of today's saves leaves it, compares them all.
- The table `posts`: `id`, `kind`, `subject`, `queue`, `channel_id`, `message_ids` (a JSON list),
  `facts` (a JSON object), `due_at`, `first_up_at` and `state`; one row for each time a post is
  issued.
- What is asked is a `PostJob` of one of four kinds, its payload naming the post's `kind` and
  `subject`: `post.put_up`, `post.edit`, `post.move` and `post.take_down`.
- The table `timed_steps`: `kind`, `subject`, `due_at` and `state`, one row for each moment reached,
  of a kind of post as of a timed step.
- `services/posting/wake_up.py`: `WakeUp`, the queue's own being `ChangeQueue.wake_up`. The
  dispatcher sleeps no longer than until the earliest moment of any kind, and both it and
  `run_until_idle` first have what is due marked, by a save of the bot's own, which asks the steps
  and is one of the `steps` that function counts. Nothing is marked while the queue stands still.
  `reach(db, kind, subject)`, awaited in a save, marks one moment before its time, as the advance
  command does.
- `services/posting/say.py`: `say(db, *, channel, queue, words, called, notify=(),
  read_first=False)`, awaited in a save. *channel* is a `ChannelOf` of a kind in the register. With
  *read_first*, the deletions the same save asks for in that queue wait until it is up or discarded.
- `cogs/deletions_cog.py`: `DeletionsCog(bot)`, which listens to `on_raw_message_delete`,
  `on_raw_bulk_message_delete` and `on_guild_channel_delete`.
- `ChangeQueue.compare_all()`, awaited: asks for the comparison of everything, as a save of the
  bot's own. The start-up sweep calls it last.
- `ChangeQueue.bring_back_discarded(db, subjects)`, awaited in a save: every post and step of
  *subjects* that was discarded may come back, as a re-arming has it.
"""
from __future__ import annotations

import asyncio
import io
import itertools
import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import discord
import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.change_queue import (
    Clock,
    attach_queue,
    change_rows,
    http_error,
    league_double,
    member_interaction,
    restart_queue,
    run_queue,
    seed_server,
)
from tests.support.queue_jobs import post_channel

NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)
PRO = "division:1"
AM = "division:2"
PRO_CHANNEL = 501
AM_CHANNEL = 502
#: A channel no bulletin goes to until a test sends them there.
OTHER_CHANNEL = 503
#: How long Discord knows a message again by its nonce: a few minutes.
NONCE_KEPT = timedelta(minutes=5)
#: The command a bulletin's channel is set with.
COMMAND = "/bulletin channel"
WHAT = "`/bulletin`"

#: What each kind of job does to a post, as `asked` names it.
_WORK = {"post.put_up": "post", "post.edit": "edit", "post.move": "move",
         "post.take_down": "delete"}

_MESSAGE_IDS = itertools.count(70001)


@dataclass
class Bulletins:
    """What the bulletins meet: `breaks` are the subjects working out which raises, `read_fails`
    is raised by the kind's reading while set, `reads` the queues each reading in a save was for, and
    `picture` what drawing gives: None for a bulletin of text alone, "drawn" for a picture, or the
    error drawing raises."""

    breaks: set[str] = field(default_factory=set)
    read_fails: BaseException | None = None
    reads: list[Any] = field(default_factory=list)
    picture: str | BaseException | None = None
    pictures: int = 0


@dataclass
class Bells:
    """What the bells meet: `fails` is raised by the ringing of each subject it names."""

    fails: dict[str, BaseException] = field(default_factory=dict)


async def _channel(db: Any, queue: str) -> int | None:
    cursor = await db.execute("SELECT channel_id FROM bulletin_channels WHERE queue = ?", (queue,))
    row = await cursor.fetchone()
    return None if row is None else row["channel_id"]


def channel_of() -> Any:
    """The `ChannelOf` the bulletins go to."""
    from leaguebot.framework.services.posting.post_kinds import ChannelOf

    return ChannelOf(called="bulletin channel", command=COMMAND, read=_channel)


def bulletin_kind(world: Bulletins, kind: str = "bulletin", *, place: int = 6,
                  waits_for_kinds: tuple[str, ...] = (), without: str | None = None) -> Any:
    """The kind of post a bulletin is, under the name *kind*, which every bulletin row names.
    *without* leaves that part of the form out."""
    from leaguebot.framework.models.posts import LEAVE, NOTHING, Moment, Wanted
    from leaguebot.framework.services.posting.post_kinds import PostKind

    async def read(_self: Any, db: Any, queues: Any, now: datetime) -> Any:
        if db.in_transaction:
            world.reads.append(None if queues is None else sorted(queues))
        if world.read_fails is not None:
            raise world.read_fails
        cursor = await db.execute(
            "SELECT b.*, EXISTS (SELECT 1 FROM posts p WHERE p.subject = b.after "
            "AND p.state = 'UP') AS after_up, EXISTS (SELECT 1 FROM timed_steps t WHERE "
            "t.kind = b.kind AND t.subject = b.subject) AS reached FROM bulletins b "
            "WHERE b.kind = ?", (kind,))
        return {row["subject"]: dict(row) for row in await cursor.fetchall()
                if queues is None or row["queue"] in queues}

    def wanted(_self: Any, rows: Any, subject: str) -> Any:
        if subject in world.breaks:
            raise RuntimeError(f"a fault in working out {subject}")
        row = rows.get(subject)
        if row is None or row["state"] == "nothing" or (row["after"] and not row["after_up"]):
            return NOTHING
        if row["timed"] and not row["reached"]:
            return NOTHING
        if row["state"] == "leave":
            return LEAVE
        return Wanted(
            new={"words": row["words"]}, edit={"number": row["number"], "role": row["role"]},
            shown={"aside": row["aside"]}, notify=(row["role"],) if row["role"] else (),
            due_at=datetime.fromisoformat(row["due_at"]) if row["due_at"] else None,
        )

    def caption(_self: Any, facts: Any) -> str:
        return f"<@&{facts['role']}> No {facts['number']}" if facts["role"] else f"No {facts['number']}"

    def text(self: Any, facts: Any) -> Any:
        parts = facts["words"].split("|")
        first = f"{self.caption(facts)}: {parts[0]} ({facts['aside']})"
        return first if len(parts) == 1 else [first, *parts[1:]]

    async def picture(_self: Any, facts: Any) -> Any:
        world.pictures += world.picture is not None
        if isinstance(world.picture, BaseException):
            raise world.picture
        if world.picture is None:
            return None, ()
        return discord.File(
            io.BytesIO(facts["words"].encode()), filename=f"{facts['words']}-{facts['number']}.png"), ()

    form = {
        "kind": kind, "place": place, "waits_for_kinds": waits_for_kinds,
        "channel": channel_of(),
        "read": read,
        "subjects": lambda _self, rows: {name: row["queue"] for name, row in rows.items()},
        "wanted": wanted,
        "called": lambda _self, _rows, subject: f"the {kind} of {subject}",
        "moments": lambda _self, rows: [
            Moment(name, datetime.fromisoformat(row["due_at"]))
            for name, row in rows.items() if row["due_at"]],
        "caption": caption, "text": text, "picture": picture,
    }
    if without is not None:
        del form[without]
    return type("BulletinKind", (PostKind,), form)()


def step_kind(kind: str = "bell", *, world: Bells | None = None, without: str | None = None) -> Any:
    """The timed step a bell is, under the name *kind*. *without* leaves that part of the form out."""
    from leaguebot.framework.models.change import StepResult
    from leaguebot.framework.models.posts import Moment
    from leaguebot.framework.services.posting.post_kinds import TimedStep

    async def read(_self: Any, db: Any, queues: Any, _now: datetime) -> Any:
        cursor = await db.execute("SELECT * FROM bells")
        return {row["subject"]: dict(row) for row in await cursor.fetchall()
                if queues is None or row["queue"] in queues}

    async def save(_self: Any, db: Any, moment: Any, _now: datetime) -> Any:
        await db.execute("INSERT INTO scratch (v) VALUES (?)", (moment.subject,))
        if world is not None and moment.subject in world.fails:
            raise world.fails[moment.subject]
        return StepResult()

    form = {
        "kind": kind, "read": read,
        "subjects": lambda _self, rows: {name: row["queue"] for name, row in rows.items()},
        "called": lambda _self, _rows, subject: f"the {kind} of {subject}",
        "moments": lambda _self, rows: [
            Moment(name, datetime.fromisoformat(row["due_at"])) for name, row in rows.items()],
        "save": save,
    }
    if without is not None:
        del form[without]
    return type("BellStep", (TimedStep,), form)()


# ---------------------------------------------------------------------------
# The league
# ---------------------------------------------------------------------------


@pytest.fixture
async def posting_env(tmp_path: Any) -> Any:
    """A league with two divisions' queues, `PRO` and `AM`, each with its bulletin channel, `pro`
    and `am`. `events` is what Discord was made to do, in order, as (what, channel id, message id)."""
    db_path = str(tmp_path / "posts.db")
    await run_migrations(db_path)
    await seed_server(db_path)
    async with get_connection(db_path) as db:  # the tests' own tables
        await db.execute("CREATE TABLE scratch (v TEXT)")
        await db.execute(
            "CREATE TABLE bulletins (subject TEXT PRIMARY KEY, kind TEXT NOT NULL DEFAULT "
            "'bulletin', queue TEXT NOT NULL, words TEXT NOT NULL DEFAULT 'rain', number INTEGER "
            "NOT NULL DEFAULT 1, role INTEGER, aside TEXT NOT NULL DEFAULT 'by hand', due_at TEXT, "
            "state TEXT NOT NULL DEFAULT 'wanted', after TEXT, timed INTEGER NOT NULL DEFAULT 0)")
        await db.execute("CREATE TABLE bells (subject TEXT PRIMARY KEY, queue TEXT NOT NULL, "
                         "due_at TEXT NOT NULL)")
        await db.execute(
            "CREATE TABLE bulletin_channels (queue TEXT PRIMARY KEY, channel_id INTEGER)")
        await db.executemany("INSERT INTO bulletin_channels VALUES (?, ?)",
                             [(PRO, PRO_CHANNEL), (AM, AM_CHANNEL)])
        await db.commit()
    env = SimpleNamespace(db_path=db_path, bot=league_double(db_path), clock=Clock(NOW), events=[],
                          cog=None, hearing=[])

    async def _fetch(channel_id: int) -> Any:
        found = env.bot.get_channel(channel_id)
        if found is None:
            raise http_error(discord.NotFound, status=404, text="Unknown Channel", code=10003)
        return found

    env.bot.fetch_channel.side_effect = _fetch
    env.pro = bulletin_channel(env, PRO_CHANNEL)
    env.am = bulletin_channel(env, AM_CHANNEL)
    return env


def post_queue(env: Any, *kinds: Any, types: Iterable[Any] = ()) -> Any:
    """The env's queue, with the post and step *kinds* given, the save `save_rows` asks for and any
    other *types* of change."""
    return attach_queue(env.bot, env.db_path, now=env.clock, types=[write_kind(env), *types],
                        post_kinds=kinds)


def write_kind(env: Any) -> Any:
    """The save `save_rows` asks for: its payload's `statements`, each with its values, then what it
    `reaches`, `brings_back` and `says`; it raises where `fails`, and gives the queues it touched."""
    from leaguebot.framework.models.change import StepResult, Verdict
    from leaguebot.framework.services.queue.job_kinds import SaveJob

    async def _check(_db: Any, _ctx: Any) -> Any:
        return Verdict.go()

    async def _run(db: Any, ctx: Any) -> Any:
        for statement, values in ctx.payload["statements"]:
            await db.execute(statement, values)
        for kind, subject in ctx.payload["reaches"]:
            await env.bot.change_queue.wake_up.reach(db, kind, subject)
        if ctx.payload["brings_back"]:
            await env.bot.change_queue.bring_back_discarded(db, ctx.payload["brings_back"])
        if ctx.payload["says"] is not None:
            from leaguebot.framework.services.posting.say import say

            await say(db, channel=channel_of(), **ctx.payload["says"])
        if ctx.payload["fails"]:
            raise RuntimeError("a fault in the save")
        touches = ctx.payload["touches"]
        return StepResult(touches=None if touches is None else tuple(touches))

    return SaveJob(
        kind="bulletin.write", check=_check, run=_run, doing=lambda _payload: "Saving the bulletin",
        queue=lambda _payload: "league", repeatable=True,
        name=lambda payload: f"write:{json.dumps(payload, sort_keys=True)}",
    )


async def save_rows(env: Any, *statements: tuple[str, tuple[Any, ...]],
                    touches: Iterable[str] | None = None, interaction: Any = None,
                    fails: bool = False, reaches: Iterable[tuple[str, str]] = (),
                    brings_back: Iterable[str] = (), says: dict[str, Any] | None = None
                    ) -> int | None:
    """Ask for one save of *statements*, a member's, that says it touched the queues *touches*, or
    names none. It then reaches the moment of each kind and subject in *reaches*, lets what was
    discarded of the subjects *brings_back* come back, and says *says*, what `say` is given beside
    its channel. Nothing runs until the queue does."""
    return await env.bot.change_queue.ask(
        "bulletin.write",
        {"statements": [[sql, list(values)] for sql, values in statements], "fails": fails,
         "touches": None if touches is None else list(touches),
         "reaches": [list(each) for each in reaches], "brings_back": list(brings_back),
         "says": says},
        what=WHAT, interaction=interaction or member_interaction(env.bot))


def row(subject: str, **columns: Any) -> tuple[str, tuple[Any, ...]]:
    """The statement that gives the bulletin *subject* the *columns* named, adding it where there is
    none: its queue then says which, or `PRO`."""
    given = {"queue": PRO, **columns}
    for name, value in given.items():
        if isinstance(value, datetime):
            given[name] = value.isoformat()
    names = ", ".join(given)
    changes = ", ".join(f"{name} = excluded.{name}" for name in columns) or "subject = subject"
    return (f"INSERT INTO bulletins (subject, {names}) VALUES (?{', ?' * len(given)}) "
            f"ON CONFLICT (subject) DO UPDATE SET {changes}", (subject, *given.values()))


async def save_bulletin(env: Any, subject: str = "round:3", *, interaction: Any = None,
                        **columns: Any) -> int | None:
    """Ask for a member's save that gives the bulletin *subject* these *columns* (`row`)."""
    return await save_rows(env, row(subject, **columns), interaction=interaction)


def channel_row(queue: str, channel_id: int | None) -> tuple[str, tuple[Any, ...]]:
    """The statement that points the bulletins of *queue* at *channel_id*, as a command does."""
    return "UPDATE bulletin_channels SET channel_id = ? WHERE queue = ?", (channel_id, queue)


def bell(subject: str, due_at: datetime, queue: str = PRO) -> tuple[str, tuple[Any, ...]]:
    """The statement that has the bell *subject* due at *due_at*, adding it where there is none."""
    return ("INSERT INTO bells VALUES (?, ?, ?) ON CONFLICT (subject) DO UPDATE SET "
            "due_at = excluded.due_at", (subject, queue, due_at.isoformat()))


async def start_again(env: Any) -> None:
    """Restart the bot: a fresh queue, started, and everything compared, as at the end of the
    start-up sweep; then run what can run now."""
    await restart_queue(env.bot)
    await env.bot.change_queue.compare_all()
    await run_queue(env.bot)


# ---------------------------------------------------------------------------
# What came of it
# ---------------------------------------------------------------------------


async def asked(env: Any) -> list[tuple[str, str]]:
    """Each post the bot has asked to put right and not done yet, as what is to be done to it
    ("post", "edit", "move" or "delete") and its subject, in the order asked."""
    return [(_WORK[row["kind"]], json.loads(row["payload"])["subject"])
            for row in await change_rows(env.db_path)
            if row["kind"] in _WORK and row["state"] in ("QUEUED", "RUNNING")]


async def post_rows(env: Any, subject: str | None = None) -> list[dict[str, Any]]:
    """The bot's record of every post it issued, or of those of *subject*, oldest first, with its
    `message_ids` and `facts` read back from JSON."""
    async with get_connection(env.db_path) as db:
        cursor = await db.execute("SELECT * FROM posts ORDER BY id")
        rows = [dict(row) for row in await cursor.fetchall()]
    for each in rows:
        each["message_ids"] = json.loads(each["message_ids"] or "[]")
        each["facts"] = json.loads(each["facts"] or "{}")
    return [each for each in rows if subject is None or each["subject"] == subject]


async def states(env: Any, subject: str = "round:3") -> list[str]:
    """The state of each post issued for *subject*, oldest first."""
    return [row["state"] for row in await post_rows(env, subject)]


async def set_state(env: Any, state: str, subject: str = "round:3") -> None:
    """Record the latest post of *subject* as being in *state*, as what put it there would have."""
    async with get_connection(env.db_path) as db:
        await db.execute("UPDATE posts SET state = ? WHERE id = (SELECT MAX(id) FROM posts WHERE subject = ?)",
                         (state, subject))
        await db.commit()


async def step_states(env: Any, subject: str) -> list[str]:
    """What became of each moment of *subject* that was reached, in the order due."""
    async with get_connection(env.db_path) as db:
        cursor = await db.execute(
            "SELECT state FROM timed_steps WHERE subject = ? ORDER BY due_at", (subject,))
        return [row["state"] for row in await cursor.fetchall()]


def standing(channel: Any) -> list[str]:
    """What each message standing in *channel* says, oldest first."""
    return [message.content for message in channel.posted]


def bulletin_channel(env: Any, channel_id: int, **granted: bool) -> Any:
    """A channel found by its id, in which the bot may see, post and attach files unless *granted*
    says otherwise. Each message it posts has an id no other channel's has.

    `tries` is each message sent to it, refused ones included: its `content`, its `file`'s name,
    the roles it notifies (`notifies`), whether it is `silent` and its `nonce`. As on Discord, a message sent again with the
    nonce of one it took in the last `NONCE_KEPT` is not posted: the earlier one is given back, or,
    where that one has been deleted since, the message is refused as `discord.NotFound`. The test sets:

    - `fails`, what it raises, or a function of a try giving that or None;
    - `loses_the_answer`, what it raises once having posted the message all the same;
    - `fails_edit` and `fails_delete`, what an edit or a deletion raises, `fails_edit` also as a
      function of an edit's changes giving that or None;
    - `hold()`, which holds its next try: `entered` is set then, and it goes on once `release` is.

    `edit_tries` counts the edits tried on its messages, refused ones included.
    """
    allowed = {"view_channel": True, "send_messages": True, "attach_files": True, **granted}
    channel = post_channel(env, channel_id, **allowed)
    channel.guild.id = SERVER
    send_plain = channel.send.side_effect
    channel.tries = []
    channel.edit_tries = 0
    channel.fails = channel.loses_the_answer = channel.fails_edit = channel.fails_delete = None
    gates: list[Any] = []
    by_nonce: dict[Any, tuple[Any, datetime]] = {}

    def _hold() -> SimpleNamespace:
        gates.append(SimpleNamespace(entered=asyncio.Event(), release=asyncio.Event()))
        return gates[-1]

    async def _send(content: str | None = None, **given: Any) -> Any:
        mentions = given.get("allowed_mentions")
        notified = getattr(mentions, "roles", None) or ()
        this = SimpleNamespace(
            content=content or "", file=getattr(given.get("file"), "filename", None),
            notifies=[each.id for each in notified] if notified is not True else True,
            silent=bool(given.get("silent")), nonce=given.get("nonce"))
        channel.tries.append(this)
        if gates:
            gate = gates.pop(0)
            gate.entered.set()
            await gate.release.wait()
        refusal = channel.fails(this) if callable(channel.fails) else channel.fails
        if refusal is not None:
            raise refusal
        if this.nonce is not None and this.nonce in by_nonce:
            earlier, taken = by_nonce[this.nonce]
            if env.clock() - taken < NONCE_KEPT:
                if earlier not in channel.posted:
                    raise http_error(discord.NotFound, status=404, text="Unknown Message")
                return earlier
        refuses, channel.fails = channel.fails, None  # `text_channel` raises `fails` as it is
        try:
            message = await send_plain(content or "")
        finally:
            channel.fails = refuses
        _as_bulletin(env, channel, message, this.file)
        by_nonce[this.nonce] = (message, env.clock())
        env.events.append(("post", channel_id, message.id))
        if channel.loses_the_answer is not None:
            lost, channel.loses_the_answer = channel.loses_the_answer, None
            raise lost
        return message

    async def _delete_several(messages: Any, **_kwargs: Any) -> None:
        if channel.fails_delete is not None:
            raise channel.fails_delete
        wanted = {message.id for message in messages}
        for message in [each for each in channel.posted if each.id in wanted]:
            channel.posted.remove(message)
            env.events.append(("delete", channel_id, message.id))
        _tell_deleted(env, channel, wanted)

    channel.hold = _hold
    channel.send.side_effect = _send
    channel.delete_messages.side_effect = _delete_several
    return channel


#: The league's server, as `league_double` has it.
SERVER = 12408


def _as_bulletin(env: Any, channel: Any, message: Any, file: str | None) -> None:
    """Make *message* one of `bulletin_channel`'s: an id of its own, the name of its picture's
    `file`, and edits and a deletion that are noted and may be refused."""
    message.id = next(_MESSAGE_IDS)
    message.jump_url = f"https://discord.test/{channel.id}/{message.id}"
    message.file = file
    edit_plain, delete_plain = message.edit.side_effect, message.delete.side_effect

    async def _edit(**changes: Any) -> Any:
        channel.edit_tries += 1
        refusal = channel.fails_edit(changes) if callable(channel.fails_edit) else channel.fails_edit
        if refusal is not None:
            raise refusal
        await edit_plain(**changes)
        if "attachments" in changes:
            files = changes["attachments"]
            message.file = getattr(files[0], "filename", None) if files else None
        env.events.append(("edit", channel.id, message.id))
        return message

    async def _delete(*_args: Any, **_kwargs: Any) -> None:
        if channel.fails_delete is not None:
            raise channel.fails_delete
        await delete_plain()
        env.events.append(("delete", channel.id, message.id))
        _tell_deleted(env, channel, {message.id})

    message.edit.side_effect = _edit
    message.delete.side_effect = _delete


# ---------------------------------------------------------------------------
# Deletions, and hearing of them
# ---------------------------------------------------------------------------


def listen(env: Any) -> None:
    """Have the bot hear from Discord of every message deleted in the env's channels from now on,
    its own deletions included, as the cog that listens for them does."""
    from leaguebot.framework.cogs.deletions_cog import DeletionsCog

    env.cog = DeletionsCog(env.bot)


def _tell_deleted(env: Any, channel: Any, message_ids: set[int], server: int = SERVER) -> None:
    """Discord tells the bot, in its own time, that *message_ids* of *channel* were deleted, where
    it listens: `heard` waits for it."""
    if env.cog is None:
        return
    told = {"guild_id": server, "channel_id": channel.id}
    if len(message_ids) == 1:
        [message_id] = message_ids
        hearing = env.cog.on_raw_message_delete(
            SimpleNamespace(**told, message_id=message_id, cached_message=None))
    else:
        hearing = env.cog.on_raw_bulk_message_delete(
            SimpleNamespace(**told, message_ids=message_ids, cached_messages=[]))
    env.hearing.append(asyncio.ensure_future(hearing))


async def heard(env: Any, *, run: bool = True) -> None:
    """Have the bot hear every deletion it was told of and, unless *run* is False, as where the
    started queue does it, run what can run now."""
    hearing, env.hearing[:] = list(env.hearing), []
    await asyncio.gather(*hearing)
    if run:
        await run_queue(env.bot)


async def delete_by_hand(env: Any, channel: Any, *message_ids: int, server: int = SERVER,
                         run: bool = True) -> None:
    """Somebody deletes *message_ids* of *channel* at once, and the bot is told where it listens
    (`listen`, `heard`). With another *server*, the messages are that server's and *channel* keeps
    its own."""
    if server == SERVER:
        channel.posted[:] = [each for each in channel.posted if each.id not in message_ids]
    _tell_deleted(env, channel, set(message_ids), server)
    await heard(env, run=run)


async def delete_channel(env: Any, channel: Any) -> None:
    """Somebody deletes *channel* from the server with all that stands in it, and the bot is told
    where it listens."""
    channel.posted.clear()
    others = env.bot.get_channel.side_effect
    env.bot.get_channel.side_effect = (
        lambda asked_for: None if asked_for == channel.id else others(asked_for))
    channel.send.side_effect = http_error(
        discord.NotFound, status=404, text="Unknown Channel", code=10003)
    if env.cog is not None:
        await env.cog.on_guild_channel_delete(channel)
    await run_queue(env.bot)


def no_server() -> discord.HTTPException:
    """Discord failing for a while: a temporary fault."""
    return http_error(status=503, text="Service Unavailable")


def only_a_picture(error: BaseException) -> Callable[[Any], BaseException | None]:
    """For a channel's `fails`: refuse with *error* each message that carries a picture."""
    return lambda this: error if this.file is not None else None


def only_a_swapped_picture(error: BaseException) -> Callable[[Any], BaseException | None]:
    """For a channel's `fails_edit`: refuse with *error* each edit that gives a message a picture."""
    return lambda changes: error if changes.get("attachments") else None
