"""A made-up post, the bulletin, and a made-up timed step, for the tests of the shared part that
compares what should be up with what is and puts the difference right (#1206).

No module's post is used here, so that the tests pin what holds for every kind. A bulletin is a row
of `bulletins`, a table of the tests' own: its `subject` ("round:3"), the `queue` it goes through,
and what it shows. Its `words` are a fact that needs a new post, its `number` and its `role` facts
that only need an edit, and its `aside` is shown and not compared. `state` is what should be up:
"wanted", "nothing" or "leave" (what is up stays as it is). It is due at its `due_at`, and with
`after` it is wanted only once the post of that subject is up. `bulletin_channels` holds the channel
of each queue, as a division's row holds its own.

`posting_env` is the fixture the files use, `post_queue` its queue with the kinds given, and
`save_bulletin` and `save_rows` change the two tables through a save of the queue, as a command
would. `asked` is what the bot has asked to be put right and not done yet, `post_rows` its record of
every post, and `bulletin_channel` a channel that takes, refuses, holds and loses posts.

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
  from its record alone. `TimedStep`, likewise: `kind`, `read`, `subjects`, `called`, `moments`, and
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
    seed_server,
)
from tests.support.queue_jobs import post_channel

NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)
PRO = "division:1"
AM = "division:2"
PRO_CHANNEL = 501
AM_CHANNEL = 502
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
    is raised by the kind's reading while set, `reads` the queues each reading was for, and
    `picture` what drawing gives: None for a bulletin of text alone, "drawn" for a picture, or the
    error drawing raises."""

    breaks: set[str] = field(default_factory=set)
    read_fails: BaseException | None = None
    reads: list[Any] = field(default_factory=list)
    picture: str | BaseException | None = None
    pictures: int = 0


def bulletin_kind(world: Bulletins, kind: str = "bulletin", *, place: int = 6,
                  waits_for_kinds: tuple[str, ...] = (), without: str | None = None) -> Any:
    """The kind of post a bulletin is, under the name *kind*, which every bulletin row names.
    *without* leaves that part of the form out."""
    from leaguebot.framework.models.posts import LEAVE, NOTHING, Moment, Wanted
    from leaguebot.framework.services.posting.post_kinds import ChannelOf, PostKind

    async def _channel(db: Any, queue: str) -> int | None:
        cursor = await db.execute(
            "SELECT channel_id FROM bulletin_channels WHERE queue = ?", (queue,))
        row = await cursor.fetchone()
        return None if row is None else row["channel_id"]

    async def read(_self: Any, db: Any, queues: Any, now: datetime) -> Any:
        world.reads.append(None if queues is None else sorted(queues))
        if world.read_fails is not None:
            raise world.read_fails
        cursor = await db.execute(
            "SELECT b.*, EXISTS (SELECT 1 FROM posts p WHERE p.subject = b.after "
            "AND p.state = 'UP') AS after_up FROM bulletins b WHERE b.kind = ?", (kind,))
        return {row["subject"]: dict(row) for row in await cursor.fetchall()
                if queues is None or row["queue"] in queues}

    def wanted(_self: Any, rows: Any, subject: str) -> Any:
        if subject in world.breaks:
            raise RuntimeError(f"a fault in working out {subject}")
        row = rows.get(subject)
        if row is None or row["state"] == "nothing" or (row["after"] and not row["after_up"]):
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
        return discord.File(io.BytesIO(facts["words"].encode()), filename=f"{facts['words']}.png"), ()

    form = {
        "kind": kind, "place": place, "waits_for_kinds": waits_for_kinds,
        "channel": ChannelOf(called="bulletin channel", command=COMMAND, read=_channel),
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


def step_kind(kind: str = "bell", *, without: str | None = None) -> Any:
    """A timed step under the name *kind*, due never and saving nothing. *without* leaves that part
    of the form out."""
    from leaguebot.framework.models.change import StepResult
    from leaguebot.framework.services.posting.post_kinds import TimedStep

    async def read(_self: Any, _db: Any, _queues: Any, _now: datetime) -> Any:
        return {}

    async def save(_self: Any, _db: Any, _moment: Any, _now: datetime) -> Any:
        return StepResult()

    form = {
        "kind": kind, "read": read, "subjects": lambda _self, _read: {},
        "called": lambda _self, _read, subject: f"the {kind} of {subject}",
        "moments": lambda _self, _read: [], "save": save,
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
            "state TEXT NOT NULL DEFAULT 'wanted', after TEXT)")
        await db.execute(
            "CREATE TABLE bulletin_channels (queue TEXT PRIMARY KEY, channel_id INTEGER)")
        await db.executemany("INSERT INTO bulletin_channels VALUES (?, ?)",
                             [(PRO, PRO_CHANNEL), (AM, AM_CHANNEL)])
        await db.commit()
    env = SimpleNamespace(db_path=db_path, bot=league_double(db_path), clock=Clock(NOW), events=[])
    env.pro = bulletin_channel(env, PRO_CHANNEL)
    env.am = bulletin_channel(env, AM_CHANNEL)
    return env


def post_queue(env: Any, *kinds: Any, types: Iterable[Any] = ()) -> Any:
    """The env's queue, with the post and step *kinds* given, the save `save_rows` asks for and any
    other *types* of change."""
    return attach_queue(env.bot, env.db_path, now=env.clock, types=[write_kind(), *types],
                        post_kinds=kinds)


def write_kind() -> Any:
    """The save `save_rows` asks for: its payload's `statements`, each with its values, then raises
    where `fails`, having touched the queues it names."""
    from leaguebot.framework.models.change import StepResult, Verdict
    from leaguebot.framework.services.queue.job_kinds import SaveJob

    async def _check(_db: Any, _ctx: Any) -> Any:
        return Verdict.go()

    async def _run(db: Any, ctx: Any) -> Any:
        for statement, values in ctx.payload["statements"]:
            await db.execute(statement, values)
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
                    fails: bool = False) -> int | None:
    """Ask for one save of *statements*, a member's, that says it touched the queues *touches*, or
    names none. Nothing runs until the queue does."""
    return await env.bot.change_queue.ask(
        "bulletin.write",
        {"statements": [[sql, list(values)] for sql, values in statements], "fails": fails,
         "touches": None if touches is None else list(touches)},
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


def standing(channel: Any) -> list[str]:
    """What each message standing in *channel* says, oldest first."""
    return [message.content for message in channel.posted]


def bulletin_channel(env: Any, channel_id: int, **granted: bool) -> Any:
    """A channel found by its id, in which the bot may see, post and attach files unless *granted*
    says otherwise. Each message it posts has an id no other channel's has.

    `tries` is each message sent to it, refused ones included: its `content`, its `file`'s name,
    the roles it notifies (`notifies`) and its `nonce`. As on Discord, a message sent again with the
    nonce of one it took in the last `NONCE_KEPT` is not posted: the earlier one is given back, or,
    where that one has been deleted since, the message is refused as `discord.NotFound`. The test sets:

    - `fails`, what it raises, or a function of a try giving that or None;
    - `loses_the_answer`, what it raises once having posted the message all the same;
    - `fails_edit` and `fails_delete`, what an edit or a deletion raises;
    - `hold()`, which holds its next try: `entered` is set then, and it goes on once `release` is.
    """
    allowed = {"view_channel": True, "send_messages": True, "attach_files": True, **granted}
    channel = post_channel(env, channel_id, **allowed)
    channel.guild.id = SERVER
    send_plain = channel.send.side_effect
    channel.tries = []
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
            nonce=given.get("nonce"))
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
        if channel.fails_edit is not None:
            raise channel.fails_edit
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

    message.edit.side_effect = _edit
    message.delete.side_effect = _delete


def no_server() -> discord.HTTPException:
    """Discord failing for a while: a temporary fault."""
    return http_error(status=503, text="Service Unavailable")


def only_a_picture(error: BaseException) -> Callable[[Any], BaseException | None]:
    """For a channel's `fails`: refuse with *error* each message that carries a picture."""
    return lambda this: error if this.file is not None else None
