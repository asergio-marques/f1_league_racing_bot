"""The change queue: a change asked for is acknowledged, then carried out step by step (#439).

`docs/design/architecture.md`, "How a change is carried out", designs it. These tests use dummy
change types on a database built by the migrations, with "now" pinned, and a real `OutputRouter`
whose log channel records what it is sent. What Discord makes fail, and the retries, are in
`test_change_queue_retries.py`.
"""
from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import gc
import json
import logging
import sqlite3
import weakref
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import aiohttp
import aiosqlite
import discord
import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.change_queue import (
    EMPTY_MESSAGE_CODE,
    LOG_CHANNEL_WARNING,
    MEMBER_ID,
    Clock,
    acknowledgement,
    attach_queue,
    change_rows,
    discard_job,
    followup_edits,
    forget_refused_empty_replies,
    http_error,
    league_double,
    maybe_await,
    member,
    member_interaction,
    one_database_fault,
    queued_log_lines,
    refuse_the_job,
    refused_empty_replies,
    register,
    reply_lost,
    restart_queue,
    retry_job,
    run_queue,
    seed_server,
    step_rows,
    stopped_job,
    updated_reply,
)
from tests.support.queue_jobs import World, ask_job, post_kind, save_kind, until, work_kind


NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)
WHAT = "`/dummy`"
DOING = "Doing the dummy thing"
#: The member as a log line names them, the mention wrapped so it notifies nobody.
NAMED = f"`Admin` (`<@{MEMBER_ID}>`)"
#: The stop line's opening, the job and the request it names filled in.
STOPPED_AT = "❌ The queue is stopped at job #{id}: {job} for {request} ({asker}) failed ({fault})."
#: The lines of a stopped job, its number and what it was filled in.
WENT_THROUGH = "✅ Job #{id} ({job}) went through. The queue runs on."

#: Why the tests of the tries fail before the change.
_OLD_SCHEDULE = "#1206: a stopped job is still tried at six marks within the hour, whatever failed"
_NO_TRY_AT_A_RESTART = "#1206: a restart still leaves a stopped job untried"


def _acknowledges(text: str) -> bool:
    """Whether *text* is the member's acknowledgement: the change under way, to be updated when it
    is done. The job number it also names is pinned by its own test."""
    return (
        text.startswith("⏳")
        and DOING in text
        and "This message will be updated when it is done" in text
        and "the log channel will say so." in text
    )


# ---------------------------------------------------------------------------
# Dummy change types
# ---------------------------------------------------------------------------


def _api() -> SimpleNamespace:
    from leaguebot.framework.models import change
    from leaguebot.framework.services.queue import change_types

    return SimpleNamespace(
        ChangeOrigin=change.ChangeOrigin,
        StepKind=change.StepKind,
        Verdict=change.Verdict,
        AuditRecord=change.AuditRecord,
        PlannedStep=change.PlannedStep,
        FollowOn=change.FollowOn,
        StepResult=change.StepResult,
        StepFailedOnDiscord=change.StepFailedOnDiscord,
        ChangeType=change_types.ChangeType,
        Step=change_types.Step,
    )


def _type(kind: str = "dummy", *, steps, check=None, outcome="✅ Done.", repeatable=False,
          opening=None) -> Any:
    """A change type running *steps* in the order given, each opened with no payload.

    A change type has no outcome for a fault, since a failure stops the queue rather than ending
    the change; the queue built before that rule still demands one, so it is handed one only
    where `ChangeType` declares it.
    """
    api = _api()

    async def _go(_ctx):
        return api.Verdict.go()

    declared = {f.name for f in dataclasses.fields(api.ChangeType)}
    withdrawn: dict[str, Any] = (
        {"fault_outcome": lambda _ctx: "Nothing was changed."}
        if "fault_outcome" in declared else {}
    )
    return api.ChangeType(
        kind=kind,
        opening=(
            tuple(opening) if opening is not None
            else tuple(api.PlannedStep(s.name, {}) for s in steps)
        ),
        steps={s.name: s for s in steps},
        check=check or _go,
        key=lambda payload: f"{kind}|{json.dumps(payload, sort_keys=True)}",
        doing=lambda _payload: DOING,
        outcome=outcome if callable(outcome) else (lambda _ctx: outcome),
        repeatable=repeatable,
        **withdrawn,
    )


def _act(name: str, record: list, *, fails: BaseException | None = None, result=None,
         lines=(), audits=(), linked: int | None = None) -> Any:
    """An `ACT` step recording that it ran in *record*; *linked*, where given, names the one of
    its *lines* an outcome may link to."""
    api = _api()

    async def _run(_ctx):
        record.append(name)
        if fails is not None:
            raise fails
        named = {} if linked is None else {"linked": linked}
        return api.StepResult(
            result=result or {}, lines=tuple(lines), audits=tuple(audits), **named
        )

    return api.Step(name, api.StepKind.ACT, _run)


def _save(name: str, value: str, *, fails: BaseException | None = None, **returned) -> Any:
    """A `SAVE` step writing *value* into the test's own scratch table on the handed connection."""
    api = _api()

    async def _run(db, _ctx):
        await db.execute("INSERT INTO scratch (v) VALUES (?)", (value,))
        if fails is not None:
            raise fails
        return api.StepResult(**returned)

    return api.Step(name, api.StepKind.SAVE, _run)


# ---------------------------------------------------------------------------
# The league
# ---------------------------------------------------------------------------


@pytest.fixture
async def env(tmp_path):
    db_path = str(tmp_path / "queue.db")
    await run_migrations(db_path)
    await seed_server(db_path)
    async with get_connection(db_path) as db:
        await db.execute("CREATE TABLE scratch (v TEXT)")  # the test's own table
        await db.commit()
    return SimpleNamespace(db_path=db_path, bot=league_double(db_path), clock=Clock(NOW))


def _queue(env, *types) -> Any:
    queue = attach_queue(env.bot, env.db_path, now=env.clock, types=types)
    return queue


async def _ask(env, kind: str = "dummy", payload=None, *, interaction=None, origin=None,
               what: str = WHAT) -> Any:
    """Ask for a change: a member's through *interaction*, or the bot's where *origin* is BOT."""
    kwargs: dict[str, Any] = {"what": what}
    if origin is not None:
        kwargs["origin"] = origin
        kwargs["actor"] = member()
    else:
        kwargs["interaction"] = interaction or member_interaction(env.bot)
        kwargs["refusal_what"] = what
    return await env.bot.change_queue.ask(kind, payload or {}, **kwargs)


async def _lines(env) -> list[str]:
    """Every log line written: those the log channel took, then those waiting on a retry, each
    without the separator the router puts beneath it (`OutputRouter._as_log_line`)."""
    rule = "\n" + "\u2015" * 36
    lines = list(env.bot.log_channel.sent) + await queued_log_lines(env.db_path)
    return [line.removesuffix(rule) for line in lines]


async def _scratch(env) -> list[str]:
    async with get_connection(env.db_path) as db:
        cursor = await db.execute("SELECT v FROM scratch ORDER BY rowid")
        return [row["v"] for row in await cursor.fetchall()]


async def _states(env) -> list[str]:
    return [row["state"] for row in await change_rows(env.db_path)]


def _host_errors(caplog) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.levelno >= logging.ERROR and r.exc_info]


# ---------------------------------------------------------------------------
# Steps and their saves
# ---------------------------------------------------------------------------


async def test_a_change_runs_its_steps_in_order_and_marks_each_done(env):
    ran: list[str] = []
    _queue(env, _type(steps=[_act("a", ran), _act("b", ran), _act("c", ran)]))

    await _ask(env)
    await run_queue(env.bot)

    assert ran == ["a", "b", "c"]
    assert [s["name"] for s in await step_rows(env.db_path)] == ["a", "b", "c"]
    assert all(s["done_at"] for s in await step_rows(env.db_path))
    assert await _states(env) == ["DONE"]


async def test_a_fault_stops_the_change_and_keeps_what_earlier_steps_saved(env):
    """A job the bot faults on stops the queue there: the jobs before it keep what they saved,
    and neither the change's later jobs nor a change asked after it run."""
    ran: list[str] = []
    _queue(
        env,
        _type(steps=[
            _save("a", "first"), _save("b", "second", fails=RuntimeError("boom")), _act("c", ran),
        ]),
        _type("later", steps=[_act("later", ran)]),
    )

    await _ask(env)
    await _ask(env, "later")
    await run_queue(env.bot)

    assert await _scratch(env) == ["first"]
    assert [bool(s["done_at"]) for s in await step_rows(env.db_path)] == [
        True, False, False, False,
    ]
    assert ran == []
    assert await _states(env) == ["RUNNING", "QUEUED"]
    assert (await stopped_job(env.db_path))["name"] == "b"


#: What a stop notice promises of the tries to come, by the kind of fault, and what it must not.
_TRIES_ON = (("one minute", "every five minutes"), ("once more", "60 minutes"))
_TRIES_ONCE_MORE = (("once more", "restart"), ("every five minutes", "60 minutes"))


@pytest.mark.xfail(strict=True, reason=_OLD_SCHEDULE)
@pytest.mark.parametrize(
    ("kind", "error", "fault", "tries"),
    [
        ("ACT", RuntimeError("boom"), "the bot hit an internal fault", _TRIES_ONCE_MORE),
        # A delete or an edit failing for any reason but its message being gone is a fault,
        # logged as one: only `NotFound` is the quiet "already gone" case.
        ("DELETE", http_error(discord.Forbidden, status=403, text="Missing Access"),
         "Discord refused or failed a request from the bot", _TRIES_ON),
        ("EDIT", http_error(status=503, text="Service Unavailable"),
         "Discord refused or failed a request from the bot", _TRIES_ON),
    ],
)
async def test_a_fault_is_reported_to_the_member_the_log_channel_and_the_host(
    env, caplog, kind, error, fault, tries,
):
    """The stop notice is one ❌ message in the log channel naming job #N, what it was, the
    request, who asked and the kind of fault, carrying the Retry and Discard buttons. It says when
    the bot tries again: after one minute and then every five where Discord refused or failed, and
    once more, then at Retry or the next restart, where the bot has a bug [COR-QUE-059]. The
    member's acknowledgement says the request is stopped at that job; the traceback is in the
    host's log."""
    caplog.set_level(logging.INFO)
    api = _api()

    async def _boom(*_args):
        raise error

    async def _describe(_ctx):
        return "doing the dummy step"

    _queue(env, _type(steps=[api.Step("a", api.StepKind[kind], _boom, describe=_describe)]))
    interaction = member_interaction(env.bot)

    await _ask(env, interaction=interaction)
    await run_queue(env.bot)

    job = await stopped_job(env.db_path)
    stop = STOPPED_AT.format(
        id=job["id"], job="doing the dummy step", request=WHAT, asker=NAMED, fault=fault,
    )
    [notice] = [m for m in env.bot.log_channel.posted if m.content.startswith(stop)]
    assert "a league manager or admin may press Retry" in notice.content
    assert "a league admin may press Discard" in notice.content
    promised, not_promised = tries
    assert all(words in notice.content for words in promised)
    assert not any(words in notice.content for words in not_promised)
    assert {child.custom_id for child in notice.view.children} == {"queue:retry", "queue:discard"}
    assert job["notice_message_id"] == notice.id
    reply = updated_reply(interaction)
    assert reply.startswith("❌")
    assert f"job #{job['id']}" in reply
    assert any(r.exc_info[1] is error for r in _host_errors(caplog))
    assert not any("already gone" in r.getMessage() for r in caplog.records)


async def test_changes_run_one_at_a_time_in_the_order_asked(env):
    ran: list[str] = []

    def _slow(name: str) -> Any:
        api = _api()

        async def _run(_ctx):
            ran.append(f"{name} starts")
            await asyncio.sleep(0)
            ran.append(f"{name} ends")
            return api.StepResult()

        return api.Step("work", api.StepKind.ACT, _run)

    _queue(env, _type("one", steps=[_slow("one")]), _type("two", steps=[_slow("two")]),
           _type("three", steps=[_slow("three")]))

    await _ask(env, "one")
    await _ask(env, "two")
    await _ask(env, "three")
    await run_queue(env.bot)

    assert ran == ["one starts", "one ends", "two starts", "two ends", "three starts", "three ends"]


# ---------------------------------------------------------------------------
# The checks, and a request repeated
# ---------------------------------------------------------------------------


def _check_refusing_when(holder: dict, reply: str = "⚠️ Not now.") -> Any:
    async def _check(_ctx):
        api = _api()
        return api.Verdict.refuse(reply) if holder["refuse"] else api.Verdict.go()

    return _check


async def test_a_member_s_request_failing_its_check_is_refused_at_once_and_nothing_is_queued(env):
    ran: list[str] = []
    _queue(env, _type(steps=[_act("a", ran)], check=_check_refusing_when({"refuse": True})))
    interaction = member_interaction(env.bot)

    await _ask(env, interaction=interaction)
    await run_queue(env.bot)

    assert acknowledgement(interaction) == "⚠️ Not now."
    assert interaction.response.send_message.await_args.kwargs.get("ephemeral") is True
    assert await change_rows(env.db_path) == []
    assert ran == []


#: The line a check may give for the log channel as it drops a bot change no longer due.
DROPPED_LINE = "ℹ️ The dummy was not carried out: the season has ended."


@pytest.mark.parametrize("line", [
    pytest.param("", id="its check gives no line"),
    pytest.param(DROPPED_LINE, id="its check gives a line"),
])
async def test_a_bot_change_no_longer_due_is_dropped(env, caplog, line):
    """A bot change found no longer due when it runs is dropped, with a line in the host's log; the
    log channel is told of it only where its check gave a line for it, and then that line alone."""
    caplog.set_level(logging.INFO)
    holder = {"due": True}
    ran: list[str] = []

    async def _check(_ctx):
        api = _api()
        if holder["due"]:
            return api.Verdict.go()
        return api.Verdict.not_due("the season has ended", line=line)

    _queue(env, _type(steps=[_act("a", ran)], check=_check))
    api = _api()

    await _ask(env, origin=api.ChangeOrigin.BOT)
    holder["due"] = False
    await run_queue(env.bot)

    assert await _states(env) == ["DROPPED"]
    assert ran == []
    assert await _lines(env) == ([line] if line else [])
    assert any("the season has ended" in r.getMessage() for r in caplog.records)



async def test_a_bot_change_its_check_refuses_stops_the_queue_and_is_checked_at_each_try(env):
    """A bot change its check refuses stops the queue before it starts, the stop line giving the
    check's reason once, not once per try; the check runs again at each try, and once it lets the
    change go, the change and those behind it run."""
    holder = {"refused": False}
    checks: list[str] = []
    ran: list[str] = []

    async def _check(_ctx):
        api = _api()
        checks.append("checked")
        if holder["refused"]:
            return api.Verdict.refuse(
                "The forecast channel is missing.", "the forecast channel is missing",
            )
        return api.Verdict.go()

    _queue(env, _type(steps=[_act("a", ran)], check=_check),
           _type("later", steps=[_act("later", ran)]))
    api = _api()

    await _ask(env, origin=api.ChangeOrigin.BOT)
    await _ask(env, "later")
    holder["refused"] = True
    await run_queue(env.bot)

    assert await _states(env) == ["QUEUED", "QUEUED"]
    assert ran == []
    assert (await stopped_job(env.db_path))["name"] == "a"
    saying = [line for line in await _lines(env) if "the forecast channel is missing" in line]
    assert len(saying) == 1
    assert "The queue is stopped at job #" in saying[0]

    tried = len(checks)
    env.clock.advance(minutes=1)
    await run_queue(env.bot)

    assert len(checks) == tried + 1
    saying = [line for line in await _lines(env) if "the forecast channel is missing" in line]
    assert len(saying) == 1
    assert ran == []

    holder["refused"] = False
    env.clock.advance(minutes=5)
    await run_queue(env.bot)

    assert ran == ["a", "later"]
    assert await _states(env) == ["DONE", "DONE"]


async def test_a_request_repeating_the_last_change_asked_for_before_it_starts_is_refused_saying_so(env):
    _queue(env, _type(steps=[_act("a", [])]))
    first, second = member_interaction(env.bot), member_interaction(env.bot)

    await _ask(env, interaction=first)
    await _ask(env, interaction=second)

    reason = (
        f"{DOING} has already been asked for and has not started yet, "
        "so it was not asked for again."
    )
    assert _acknowledges(acknowledgement(first))
    assert acknowledgement(second) == f"⚠️ {reason}"
    assert len(await change_rows(env.db_path)) == 1
    # The line drops the reply's opening mark, which its own mark replaces.
    assert f"⛔ {WHAT} refused for {NAMED} — {reason}" in "\n".join(await _lines(env))



async def test_a_change_is_queued_again_once_another_has_been_asked_for_after_it(env):
    """Whatever became of the change asked for in between, on the same lane (here the league's):
    here it has already finished, ahead of changes held behind a stopped job, and the held one may
    still be asked for again."""
    api = _api()
    held = {"fail": api.StepFailedOnDiscord("Missing Access")}

    async def _fails(_ctx):
        if held["fail"] is not None:
            raise held["fail"]
        return api.StepResult()

    _queue(
        env,
        _type("stopping", steps=[api.Step("post", api.StepKind.ACT, _fails)]),
        _type("dummy", steps=[_act("a", [])]),
        _type("elsewhere", steps=[_act("b", [])]),
    )

    await _ask(env, "dummy")
    await _ask(env, "elsewhere")
    await _ask(env, "dummy")
    assert [r["kind"] for r in await change_rows(env.db_path)] == ["dummy", "elsewhere", "dummy"]

    await run_queue(env.bot)
    await _ask(env, "stopping")
    await run_queue(env.bot)
    await _ask(env, "dummy")
    await _ask(env, "elsewhere")
    await run_queue(env.bot)

    rows = await change_rows(env.db_path)
    assert [(r["kind"], r["state"]) for r in rows[3:]] == [
        ("stopping", "RUNNING"), ("dummy", "QUEUED"), ("elsewhere", "QUEUED"),
    ]

    await _ask(env, "dummy")

    rows = await change_rows(env.db_path)
    assert [(r["kind"], r["state"]) for r in rows[3:]] == [
        ("stopping", "RUNNING"), ("dummy", "QUEUED"), ("elsewhere", "QUEUED"), ("dummy", "QUEUED"),
    ]


async def test_a_confirmation_s_note_between_two_identical_requests_leaves_them_one_request(env):
    """The league's lane is stopped at a fault. Admin runs `/round amend` of round 3 and confirms
    it (the dummy change stands for the amendment), which waits QUEUED; the bot notes that
    confirmation ended, and the second's open and end, as its own bookkeeping (#750). Admin then
    confirms the same amendment again: it is refused as a repeat, since the notes are the bot's and
    nothing else was asked for in between."""
    from leaguebot.framework.services.posting.open_confirmations import (
        END,
        OPEN,
        open_confirmation_types,
    )

    api = _api()
    holder = {"fail": api.StepFailedOnDiscord("Missing Access")}
    _queue(env, _type("stopping", steps=[_fails_while(holder)]),
           _type("dummy", steps=[_act("a", [])]), *open_confirmation_types())
    await _ask(env, "stopping")
    await run_queue(env.bot)
    first, second = member_interaction(env.bot), member_interaction(env.bot)
    noted = {"member_named": NAMED, "member_id": MEMBER_ID, "what": WHAT, "detail": "Nothing."}

    await _ask(env, interaction=first)
    await _ask(env, END, {"token": "first"}, origin=api.ChangeOrigin.BOT)
    await _ask(env, OPEN, {"token": "second", **noted}, origin=api.ChangeOrigin.BOT)
    await _ask(env, END, {"token": "second"}, origin=api.ChangeOrigin.BOT)
    await _ask(env, interaction=second)

    reason = (
        f"{DOING} has already been asked for and has not started yet, "
        "so it was not asked for again."
    )
    assert _acknowledges(acknowledgement(first))
    assert acknowledgement(second) == f"⚠️ {reason}"
    assert [r["kind"] for r in await change_rows(env.db_path)] == [
        "stopping", "dummy", END, OPEN, END,
    ]


async def test_a_repeatable_change_is_queued_again_once_it_is_running(env):
    _queue(env, _type(steps=[_act("a", []), _act("b", [])], repeatable=True))

    await _ask(env)
    await run_queue(env.bot, steps=1)
    assert await _states(env) == ["RUNNING"]

    await _ask(env)

    assert await _states(env) == ["RUNNING", "QUEUED"]


async def test_a_once_only_change_already_done_is_refused_by_its_check(env):
    done = {"refuse": False}
    api = _api()

    async def _run(_ctx):
        done["refuse"] = True
        return api.StepResult()

    _queue(env, _type(steps=[api.Step("a", api.StepKind.ACT, _run)],
                      check=_check_refusing_when(done, "⚠️ That is already done.")))
    again = member_interaction(env.bot)

    await _ask(env)
    await run_queue(env.bot)
    await _ask(env, interaction=again)

    assert acknowledgement(again) == "⚠️ That is already done."
    assert await _states(env) == ["DONE"]


# ---------------------------------------------------------------------------
# The acknowledgement and its update
# ---------------------------------------------------------------------------


async def test_the_member_is_told_at_once_that_the_change_is_under_way(env):
    _queue(env, _type(steps=[_act("a", [])]))
    interaction = member_interaction(env.bot)

    await _ask(env, interaction=interaction)

    assert _acknowledges(acknowledgement(interaction))
    assert interaction.response.send_message.await_args.kwargs.get("ephemeral") is True
    assert interaction.edit_original_response.await_count == 0
    [row] = await change_rows(env.db_path)
    assert row["state"] == "QUEUED"
    assert row["acknowledged_at"] == NOW.isoformat()


async def test_the_acknowledgement_is_updated_with_the_outcome(env):
    _queue(env, _type(steps=[_act("a", [])], outcome="✅ The dummy thing is done."))
    interaction = member_interaction(env.bot)

    await _ask(env, interaction=interaction)
    await run_queue(env.bot)

    assert updated_reply(interaction) == "✅ The dummy thing is done."


async def test_a_member_s_change_whose_outcome_is_empty_is_refused_as_discord_refuses_it(
    env, caplog,
):
    """A member asks for a dummy change whose outcome is "", and it runs to its end. Discord, as
    the double stands it in, refuses the edit of the reply with 400, error code 50006: the reply
    is left at its ⏳ acknowledgement, the change is done all the same, and the queue logs that it
    could not update the reply. The refusal is noted for the suite's guard
    (`no_member_reply_left_empty` in `tests/conftest.py`), which would fail the test; this one
    refuses on purpose, so it forgets the note itself."""
    _queue(env, _type(steps=[_act("a", [])], outcome=""))
    interaction = member_interaction(env.bot)

    try:
        with caplog.at_level(logging.ERROR):
            await _ask(env, interaction=interaction)
            await run_queue(env.bot)
        refused = refused_empty_replies()
    finally:
        forget_refused_empty_replies()

    assert await _states(env) == ["DONE"]
    assert _acknowledges(acknowledgement(interaction))
    assert updated_reply(interaction) == ""
    [record] = [r for r in _host_errors(caplog) if "could not update the reply" in r.getMessage()]
    fault = record.exc_info[1]
    assert isinstance(fault, discord.HTTPException)
    assert (fault.status, fault.code) == (400, EMPTY_MESSAGE_CODE)
    assert refused == ["edit_original_response: ''"]


async def test_an_outcome_after_fourteen_minutes_is_left_to_the_log_channel(env):
    """No update is attempted: the outcome stands in the log channel alone."""
    line = "`Admin` (<@4242>) | /dummy | Success"
    _queue(env, _type(steps=[_act("a", [], lines=[line])]))
    interaction = member_interaction(env.bot)

    await _ask(env, interaction=interaction)
    env.clock.advance(minutes=15)
    await run_queue(env.bot)

    assert interaction.edit_original_response.await_count == 0
    assert interaction.followup.send.await_count == 0
    assert "`Admin` (`<@4242>`) | /dummy | Success" in "\n".join(await _lines(env))
    assert await _states(env) == ["DONE"]


def _keeping_for(env) -> Any:
    """An `ACT` step keeping its change's reply for a later change of kind "lapse" whose key is
    the payload's, as an amendment's opening keeps the manager's for its lapse."""
    api = _api()

    async def _run(ctx):
        env.bot.change_queue.keep_reply(ctx.change_id, "lapse", ctx.payload["key"])
        return api.StepResult()

    return api.Step("keep", api.StepKind.ACT, _run)


async def test_a_kept_reply_no_later_change_takes_over_is_let_go_once_it_cannot_be_updated(env):
    """An opening keeps its reply for a lapse that never comes, as an amendment cancelled or
    approved asks none. Fifteen minutes on, when that reply could no longer be updated, a second
    opening keeps its own: the first is let go then, so that kept replies do not gather in memory
    until a restart, and the second, still updatable, stays."""
    _queue(env, _type("opener", steps=[_keeping_for(env)]))

    async def _opened(key: str) -> Any:
        """An opening carried out, and a reference to its reply that does not itself keep it."""
        interaction = member_interaction(env.bot)
        await _ask(env, "opener", {"key": key}, interaction=interaction)
        await run_queue(env.bot)
        return weakref.ref(interaction)

    member_interaction(env.bot)  # the bot's double keeps the first interaction made with it
    first = await _opened("first")
    gc.collect()
    assert first() is not None, "the first reply was not kept to begin with"
    env.clock.advance(minutes=15)
    second = await _opened("second")
    gc.collect()

    assert first() is None
    assert second() is not None


async def test_an_acknowledgement_that_cannot_be_updated_does_not_fail_the_change(env, caplog):
    caplog.set_level(logging.INFO)
    _queue(env, _type(steps=[_act("a", [])]))
    interaction = member_interaction(env.bot)
    interaction.edit_original_response.side_effect = http_error(text="Unknown Webhook")

    await _ask(env, interaction=interaction)
    await run_queue(env.bot)

    assert await _states(env) == ["DONE"]
    assert not any("failed for" in line for line in await _lines(env))
    assert any(r.exc_info for r in caplog.records)


async def test_a_long_outcome_is_sent_in_parts(env):
    links = [f"https://discord.com/channels/12408/300/{n:019d}" for n in range(150)]
    _queue(env, _type(steps=[_act("a", [])], outcome="\n".join(links)))
    interaction = member_interaction(env.bot)

    await _ask(env, interaction=interaction)
    await run_queue(env.bot)

    first = interaction.edit_original_response.await_args_list
    rest = interaction.followup.send.await_args_list
    assert len(first) == 1 and rest
    assert all(call.kwargs.get("ephemeral") is True for call in rest)
    parts = [str(first[0].kwargs.get("content", first[0].args[0] if first[0].args else ""))]
    parts += [str(call.args[0] if call.args else call.kwargs["content"]) for call in rest]
    assert all(len(part) <= 2000 for part in parts)
    assert "\n".join(parts).split() == links


#: The channel a change takes down, as an approval deletes the channel it was pressed in.
TAKEN_DOWN = 707
#: The line a change whose reply's channel it took down tells the interaction channel instead.
TOLD = "✅ The dummy thing is done, and its channel taken down."


def _lost_reply_errors(caplog) -> list[logging.LogRecord]:
    """The host's error records about a reply gone with its channel: an edit of it the queue
    could not make, or a follow-up to it the router could not send."""
    lost = ("could not update the reply", "could not tell the member the log channel failed")
    return [r for r in caplog.records
            if r.levelno >= logging.ERROR and any(words in r.getMessage() for words in lost)]


def _taking_down(change_type: Any, *, raises: bool = False) -> Any:
    """*change_type* with a hook (`ChangeType.reply_taken_down`) saying that the channel
    `TAKEN_DOWN` was taken down once its job "take_down" is done, the interaction channel to be told
    `TOLD`; raising where *raises*. A queue whose change types carry no such hook yet is handed the
    type unchanged."""
    if "reply_taken_down" not in {f.name for f in dataclasses.fields(change_type)}:
        return change_type

    def _hook(ctx):
        from leaguebot.framework.services.queue.change_types import TakenDown

        if raises:
            raise RuntimeError("the hook broke")
        if not any(step.name == "take_down" and step.done for step in ctx.steps):
            return None
        return TakenDown(channel_id=TAKEN_DOWN, told=TOLD)

    return dataclasses.replace(change_type, reply_taken_down=_hook)


@pytest.mark.parametrize("case", [
    "in the deleted channel",
    "none held",
    "elsewhere",
    "hook raises",
])
async def test_a_change_that_takes_down_its_reply_s_channel_tells_the_interaction_channel_instead(
    env, caplog, case,
):
    """A change whose one job takes down channel 707, its type saying so through its hook:
    - pressed in channel 707, where the reply stood and is now gone, the reply is never edited
      and no error is logged; the interaction channel is told the hook's line, mentioning nobody;
    - asked by the bot, with no reply held, the interaction channel is told the line likewise;
    - pressed in the interaction channel, which still stands, the reply is updated with the
      outcome as before and the interaction channel is told nothing more;
    - where the hook itself raises, its fault is logged on the host and the reply is updated with
      the outcome as before, the interaction channel told nothing."""
    from leaguebot.framework.services.posting.channel_tell_change import channel_tell_change

    api = _api()
    _queue(
        env,
        _taking_down(_type(steps=[_act("take_down", [])]), raises=case == "hook raises"),
        channel_tell_change(),
    )
    interaction = member_interaction(env.bot)
    if case == "in the deleted channel":
        interaction.channel_id = TAKEN_DOWN
        reply_lost(interaction)

    with caplog.at_level(logging.INFO):
        if case == "none held":
            await _ask(env, origin=api.ChangeOrigin.BOT)
        else:
            await _ask(env, interaction=interaction)
        await run_queue(env.bot)

    assert set(await _states(env)) == {"DONE"}
    told = env.bot.interaction_channel.sent
    if case in ("in the deleted channel", "none held"):
        assert told == [TOLD]
        allowed = env.bot.interaction_channel.send.await_args.kwargs["allowed_mentions"]
        assert not allowed.everyone and not allowed.roles and not allowed.users
        assert interaction.edit_original_response.await_count == 0
        assert interaction.followup.send.await_count == 0
        assert _host_errors(caplog) == []
    else:
        assert told == []
        assert updated_reply(interaction) == "✅ Done."
        broke = [r for r in _host_errors(caplog) if str(r.exc_info[1]) == "the hook broke"]
        assert bool(broke) == (case == "hook raises")


async def test_a_stop_after_the_reply_s_channel_is_taken_down_leaves_the_reply_alone(env, caplog):
    """A member presses in channel 707 for a change whose first job takes that channel down and
    whose second job then fails: the queue stops at the second job, its stop notice in the log
    channel, but the reply, gone with its channel, is never edited, no follow-up is sent to the
    press, and no error is logged for the lost reply (the failing job's own error is). A league
    manager presses Retry with the fault cleared: the change is done, the interaction channel is
    told the hook's line, and the reply is still never edited."""
    from leaguebot.framework.services.posting.channel_tell_change import channel_tell_change

    holder: dict[str, Any] = {"fail": RuntimeError("boom")}
    _queue(
        env,
        _taking_down(_type(steps=[_act("take_down", []), _fails_while(holder, "close")])),
        channel_tell_change(),
    )
    interaction = member_interaction(env.bot)
    interaction.channel_id = TAKEN_DOWN
    reply_lost(interaction)

    with caplog.at_level(logging.INFO):
        await _ask(env, interaction=interaction)
        await run_queue(env.bot)

        assert (await stopped_job(env.db_path))["name"] == "close"
        assert any("The queue is stopped at job #" in line for line in await _lines(env))
        assert interaction.edit_original_response.await_count == 0
        assert interaction.followup.send.await_count == 0
        assert _lost_reply_errors(caplog) == []
        assert env.bot.interaction_channel.sent == []

        holder["fail"] = None
        await retry_job(env.bot)

    assert await stopped_job(env.db_path) is None
    assert set(await _states(env)) == {"DONE"}
    assert env.bot.interaction_channel.sent == [TOLD]
    assert interaction.edit_original_response.await_count == 0
    assert _lost_reply_errors(caplog) == []


@pytest.mark.parametrize("note", [
    pytest.param("ℹ️ The other thing is done.", id="a note with room"),
    pytest.param("ℹ️ " + "a" * 1980, id="a note with no room"),
])
async def test_a_follow_on_s_note_leaves_a_reply_gone_with_its_channel_alone(env, caplog, note):
    """A member presses in channel 707 for a change that asks for another, stops at its next job,
    and once retried takes channel 707 down, as an appeals approval that frees a waiting round
    does. The reply told of the stop while the channel stood. The other change is then done with a
    note for that reply: the reply, gone with its channel, is not edited, no follow-up is sent to
    the press and no error is logged for it."""
    from leaguebot.framework.services.posting.channel_tell_change import channel_tell_change

    api = _api()
    holder: dict[str, Any] = {"fail": RuntimeError("boom")}

    async def _ask_for_more(db, _ctx):
        return api.StepResult(follow_ons=(api.FollowOn("other", {}, "Doing more"),))

    _queue(
        env,
        _taking_down(_type(steps=[
            api.Step("a", api.StepKind.SAVE, _ask_for_more), _fails_while(holder, "post"),
            _act("take_down", []),
        ])),
        dataclasses.replace(_type("other", steps=[_act("o", [])]), tell_origin=lambda _ctx: note),
        channel_tell_change(),
    )
    interaction = member_interaction(env.bot)
    interaction.channel_id = TAKEN_DOWN
    await _ask(env, interaction=interaction)
    await run_queue(env.bot)
    assert (await stopped_job(env.db_path))["name"] == "post"
    assert "is stopped at job #" in updated_reply(interaction)
    edits = interaction.edit_original_response.await_count
    reply_lost(interaction)

    with caplog.at_level(logging.INFO):
        holder["fail"] = None
        await retry_job(env.bot)

    assert set(await _states(env)) == {"DONE"}
    assert env.bot.interaction_channel.sent == [TOLD]
    assert interaction.edit_original_response.await_count == edits
    assert interaction.followup.send.await_count == 0
    assert _lost_reply_errors(caplog) == []


@pytest.mark.parametrize("refused", ["a line delivered", "the stop notice"])
async def test_a_log_channel_failure_is_not_followed_up_on_a_reply_taken_down(
    env, caplog, refused,
):
    """A member presses in channel 707 for a change whose first job takes that channel down, the
    reply going with it, and the log channel refuses everything it is sent. The second job then
    either carries a log line, which the log channel refuses, or fails, so that the log channel
    refuses its stop notice. The member is not told through a follow-up to the lost reply that
    the log channel failed, and no error is logged for a follow-up that could not be sent; the
    refused line still waits on the retry queue, or the queue stands stopped at the second job."""
    from leaguebot.framework.services.posting.channel_tell_change import channel_tell_change

    line = "`Admin` (<@4242>) | /dummy | Success"
    second = (
        _act("close", [], lines=[line]) if refused == "a line delivered"
        else _fails_while({"fail": RuntimeError("boom")}, "close")
    )
    _queue(env, _taking_down(_type(steps=[_act("take_down", []), second])), channel_tell_change())
    env.bot.log_channel.fails = http_error(discord.Forbidden, status=403, text="Missing Access")
    interaction = member_interaction(env.bot)
    interaction.channel_id = TAKEN_DOWN
    reply_lost(interaction)

    with caplog.at_level(logging.INFO):
        await _ask(env, interaction=interaction)
        await run_queue(env.bot)

    if refused == "a line delivered":
        assert any("`Admin` (`<@4242>`) | /dummy | Success" in queued
                   for queued in await queued_log_lines(env.db_path))
    else:
        assert (await stopped_job(env.db_path))["name"] == "close"
    assert interaction.followup.send.await_count == 0
    assert interaction.edit_original_response.await_count == 0
    assert _lost_reply_errors(caplog) == []


# ---------------------------------------------------------------------------
# Log lines and audit records
# ---------------------------------------------------------------------------


async def test_the_audit_record_and_the_log_line_are_saved_with_the_step(env):
    api = _api()
    _queue(env, _type(steps=[
        _save(
            "a", "written",
            audits=(api.AuditRecord("DUMMY_CHANGED", {"value": 1}, {"value": 2}),),
            lines=("`Admin` (<@4242>) | /dummy | Success",),
        ),
    ]))

    await _ask(env)
    await run_queue(env.bot)

    async with get_connection(env.db_path) as db:
        cursor = await db.execute(
            "SELECT actor_id, actor_name, change_type, old_value, new_value, timestamp "
            "FROM audit_entries"
        )
        [audit] = [dict(row) for row in await cursor.fetchall()]
    assert audit == {
        "actor_id": MEMBER_ID,
        "actor_name": "Admin#0001",
        "change_type": "DUMMY_CHANGED",
        "old_value": json.dumps({"value": 1}),
        "new_value": json.dumps({"value": 2}),
        "timestamp": NOW.isoformat(),
    }
    assert await _scratch(env) == ["written"]
    assert "`Admin` (`<@4242>`) | /dummy | Success" in "\n".join(await _lines(env))


async def test_a_log_line_is_delivered_after_its_save_and_leaves_the_retry_queue(env):
    seen_done: list[bool] = []
    channel = env.bot.log_channel
    send = channel.send.side_effect

    async def _observe(content="", **kwargs):
        with contextlib.closing(sqlite3.connect(env.db_path)) as plain, plain:
            [(done_at,)] = plain.execute("SELECT done_at FROM queued_change_steps").fetchall()
        seen_done.append(done_at is not None)
        return await send(content, **kwargs)

    channel.send.side_effect = _observe
    _queue(env, _type(steps=[_act("a", [], lines=["`Admin` (<@4242>) | /dummy | Success"])]))

    await _ask(env)
    await run_queue(env.bot)

    assert any("/dummy | Success" in sent for sent in channel.sent)
    assert seen_done and all(seen_done)
    assert await queued_log_lines(env.db_path) == []
    assert all(call.kwargs.get("allowed_mentions") is not None for call in channel.send.await_args_list)


async def test_a_log_line_that_cannot_be_delivered_is_left_for_the_retry_loop(env):
    """The line is kept with Discord's reason, stamped as saved and as tried at the queue's
    clock, never the host's."""
    env.bot.log_channel.fails = http_error(discord.Forbidden, status=403, text="Missing Access")
    _queue(env, _type(steps=[_act("a", [], lines=["`Admin` (<@4242>) | /dummy | Success"])]))

    await _ask(env)
    await run_queue(env.bot)

    async with get_connection(env.db_path) as db:
        cursor = await db.execute(
            "SELECT channel_id, content, failure_reason, enqueued_at, last_attempted_at "
            "FROM pending_messages"
        )
        rows = [dict(row) for row in await cursor.fetchall()]
    [row] = [r for r in rows if "/dummy | Success" in r["content"]]
    assert row["channel_id"] == env.bot.log_channel.id
    assert "Missing Access" in row["failure_reason"]
    assert (row["enqueued_at"], row["last_attempted_at"]) == (NOW.isoformat(), NOW.isoformat())
    assert await _states(env) == ["DONE"]


async def test_a_log_line_too_long_for_one_message_is_delivered_in_parts(env):
    """A record too long for one message is divided across as many as it needs, as
    `chunk_message` divides it, and nothing is left waiting on a retry. Named by its job, it is
    linked to by the first of its parts (#550)."""
    links = [f"https://discord.com/channels/12408/300/{n:019d}" for n in range(100)]
    line = "`Admin` (<@4242>) | /dummy | Messages removed\n" + "\n".join(f"  {link}" for link in links)
    seen: dict[str, Any] = {}

    def _outcome(ctx):
        seen["link"] = ctx.steps[0].log_link
        return "✅ Done."

    _queue(env, _type(steps=[_act("a", [], lines=[line], linked=0)], outcome=_outcome))

    await _ask(env)
    await run_queue(env.bot)

    parts = [sent for sent in env.bot.log_channel.sent if "/dummy | Messages removed" in sent
             or "https://discord.com/channels/12408/300/" in sent]
    assert len(parts) > 1
    assert all(len(part) <= 2000 for part in parts)
    assert parts[0].startswith("`Admin` (`<@4242>`) | /dummy | Messages removed")
    assert [word for part in parts for word in part.split() if word.startswith("https://")] == links
    assert await queued_log_lines(env.db_path) == []
    first = env.bot.log_channel.sent.index(parts[0]) + 1
    assert seen["link"] == f"https://discord.test/{first}"


@pytest.mark.parametrize("case", ["delivered", "refused", "none named"])
async def test_an_outcome_links_to_the_line_its_job_named(env, case):
    """A job names the one of its lines its outcome may link to, here the second: delivered, the
    outcome reads the link to the message holding it; refused by the log channel, it reads no link
    and the reply is still updated; with no line named, it reads none.

    The link is held in memory alone, beside the reply it feeds, and is never saved: a restart
    loses it with the acknowledgement it would have gone into, so no schema carries it."""
    first = "`Admin` (<@4242>) | /dummy | first"
    second = "`Admin` (<@4242>) | /dummy | second"
    if case == "refused":
        env.bot.log_channel.fails = http_error(discord.Forbidden, status=403, text="Missing Access")
    seen: dict[str, Any] = {}

    def _outcome(ctx):
        seen["link"] = ctx.steps[0].log_link
        return "✅ The dummy thing is done."

    linked = None if case == "none named" else 1
    _queue(env, _type(steps=[_act("a", [], lines=[first, second], linked=linked)],
                      outcome=_outcome))
    interaction = member_interaction(env.bot)

    await _ask(env, interaction=interaction)
    await run_queue(env.bot)

    assert "✅ The dummy thing is done." in updated_reply(interaction)
    if case == "delivered":
        held = next(n for n, sent in enumerate(env.bot.log_channel.sent, 1) if "| second" in sent)
        assert seen["link"] == f"https://discord.test/{held}"
    else:
        assert seen["link"] is None


@pytest.mark.parametrize("stopped", [
    "refused",
    pytest.param("not recorded"),
])
async def test_an_outcome_gathers_every_picture_s_notices_once_a_stopped_job_kept_each_label(
    env, stopped,
):
    """Two jobs draw pictures with notices. The first, Pro's calendar, hands back one picture and
    names its line. The second draws Pro's drivers' and teams' standings into one line holding
    both notice blocks, and stops when Discord refuses the post, or when the bot cannot record it,
    keeping that line and each picture's label and notices; its Retry draws nothing and hands back what was kept. The outcome
    gathers, in the jobs' order, the calendar's notices linked to its line, then each standings
    picture under its own label, both linked to the one line their job named, every notice once
    (issue #635; [IMG-PST-025], #550)."""
    from leaguebot.framework.models.change import (
        RESULT_DRAWN, RESULT_NOTICES, RESULT_PICTURES, DrawnKept, DrawnNotices, drawn_kept,
    )
    from leaguebot.framework.services.queue.change_types import drawn_notices_in

    api = _api()
    calendar = DrawnNotices("calendar — Pro", ("Text set smaller", "- `round_12_track` — x"))
    drivers = DrawnNotices("standings — Pro drivers", ("Font substituted ×25",))
    teams = DrawnNotices("standings — Pro teams", ("Field left empty", "- `team_name_3` — y"))
    tries: list[Any] = []
    seen: dict[str, Any] = {}

    async def _calendar(_ctx):
        return api.StepResult(
            result={RESULT_NOTICES: list(calendar.notices), RESULT_DRAWN: calendar.label},
            lines=("`Admin` (<@4242>) | /dummy | the calendar's notices",), linked=0,
        )

    async def _standings(ctx):
        tries.append(ctx.kept)
        kept = drawn_kept(ctx.kept)
        said: dict[str, Any] = {}
        if len(tries) == 1:
            kept = DrawnKept(lines=("`Admin` (<@4242>) | /dummy | the standings' notices",),
                             pictures=(drivers, teams), linked=0)
            if stopped == "refused":
                raise kept.carried_by(api.StepFailedOnDiscord("Discord refused"))
            said["drawn"] = kept
        return api.StepResult(
            result={RESULT_PICTURES: [
                {RESULT_DRAWN: each.label, RESULT_NOTICES: list(each.notices)}
                for each in kept.pictures
            ]},
            lines=kept.lines, linked=kept.linked, **said,
        )

    def _outcome(ctx):
        seen["pictures"] = drawn_notices_in(ctx.steps)
        return "✅ Done."

    _queue(env, _type(
        steps=[api.Step("calendar", api.StepKind.ACT, _calendar),
               api.Step("standings", api.StepKind.ACT, _standings)],
        outcome=_outcome,
    ))

    if stopped == "not recorded":
        await refuse_the_job(env.db_path, "dummy", "standings", True)
    await _ask(env)
    await run_queue(env.bot)
    if stopped == "not recorded":
        await refuse_the_job(env.db_path, "dummy", "standings", False)
    await retry_job(env.bot)

    assert await _states(env) == ["DONE"]
    sent = env.bot.log_channel.sent
    assert sum("| the standings" in line for line in sent) == 1
    held = {
        job: next(n for n, line in enumerate(sent, 1) if f"| the {job}" in line)
        for job in ("calendar", "standings")
    }
    assert seen["pictures"] == (
        dataclasses.replace(calendar, link=f"https://discord.test/{held['calendar']}"),
        dataclasses.replace(drivers, link=f"https://discord.test/{held['standings']}"),
        dataclasses.replace(teams, link=f"https://discord.test/{held['standings']}"),
    )


async def test_a_queued_line_the_log_channel_refuses_is_told_to_the_member_alone(env):
    """Through the held interaction, seen by the member alone; the interaction channel is sent
    nothing, and the line still waits on the retry queue."""
    env.bot.log_channel.fails = http_error(discord.Forbidden, status=403, text="Missing Access")
    _queue(env, _type(steps=[_act("a", [], lines=["`Admin` (<@4242>) | /dummy | Success"])]))
    interaction = member_interaction(env.bot)

    await _ask(env, interaction=interaction)
    await run_queue(env.bot)

    warnings = [
        call for call in interaction.followup.send.await_args_list
        if call.args and call.args[0] == LOG_CHANNEL_WARNING
    ]
    assert len(warnings) == 1
    assert warnings[0].kwargs.get("ephemeral") is True
    assert env.bot.interaction_channel.sent == []
    assert any("/dummy | Success" in line for line in await queued_log_lines(env.db_path))


async def test_a_queued_line_refused_once_the_reply_has_lapsed_goes_to_the_host_log_alone(env, caplog):
    caplog.set_level(logging.INFO)
    env.bot.log_channel.fails = http_error(discord.Forbidden, status=403, text="Missing Access")
    _queue(env, _type(steps=[_act("a", [], lines=["`Admin` (<@4242>) | /dummy | Success"])]))
    interaction = member_interaction(env.bot)

    await _ask(env, interaction=interaction)
    env.clock.advance(minutes=15)
    await run_queue(env.bot)

    assert interaction.followup.send.await_count == 0
    assert env.bot.interaction_channel.sent == []
    assert any("Missing Access" in r.getMessage() for r in caplog.records
               if r.levelno >= logging.WARNING)
    assert any("/dummy | Success" in line for line in await queued_log_lines(env.db_path))


async def test_a_queued_log_line_is_delivered_once_with_the_retry_loop_beside_the_worker(env):
    """The retry loop finds the line while the worker is delivering it, and leaves it."""
    from leaguebot.framework.services.posting.retry_service import attempt_delivery, get_all_pending

    channel = env.bot.log_channel
    send = channel.send.side_effect
    beside: dict[str, Any] = {}

    async def _with_the_loop_beside(content="", **kwargs):
        if "loop" not in beside:
            pending = await get_all_pending(env.db_path)
            beside["found"] = len(pending)
            beside["loop"] = asyncio.ensure_future(
                asyncio.gather(*(attempt_delivery(entry, env.bot, router=env.bot.output_router, now=env.clock()) for entry in pending))
            )
            for _ in range(5):
                await asyncio.sleep(0)
        return await send(content, **kwargs)

    channel.send.side_effect = _with_the_loop_beside
    _queue(env, _type(steps=[_act("a", [], lines=["`Admin` (<@4242>) | /dummy | Success"])]))

    await _ask(env)
    await run_queue(env.bot)
    await beside["loop"]

    assert beside["found"] == 1
    assert sum("/dummy | Success" in sent for sent in channel.sent) == 1
    assert await queued_log_lines(env.db_path) == []


# ---------------------------------------------------------------------------
# Steps planning more work
# ---------------------------------------------------------------------------


async def test_a_step_may_plan_the_steps_after_it_in_its_own_save(env):
    api = _api()
    ran: list[str] = []

    async def _plan(db, _ctx):
        ran.append("plan")
        return api.StepResult(then=(api.PlannedStep("each", {"n": 1}),
                                    api.PlannedStep("each", {"n": 2})))

    async def _each(ctx):
        ran.append(f"each {ctx.step_payload['n']}")
        return api.StepResult()

    plan = api.Step("plan", api.StepKind.SAVE, _plan)
    each = api.Step("each", api.StepKind.ACT, _each)
    _queue(env, _type(steps=[plan, each, _act("last", ran)],
                      opening=[api.PlannedStep("plan", {}), api.PlannedStep("last", {})]))

    await _ask(env)
    await run_queue(env.bot)

    assert ran == ["plan", "each 1", "each 2", "last"]
    steps = await step_rows(env.db_path)
    assert [s["name"] for s in steps] == ["plan", "each", "each", "last"]
    assert [json.loads(s["payload"]) for s in steps][1:3] == [{"n": 1}, {"n": 2}]


async def test_a_step_may_ask_for_a_change_of_its_own_in_its_own_save(env):
    api = _api()
    ran: list[str] = []
    what = "Doing the other thing after `/dummy`"

    async def _ask_for_more(db, _ctx):
        return api.StepResult(follow_ons=(api.FollowOn("other", {"x": 1}, what),))

    _queue(env, _type(steps=[api.Step("a", api.StepKind.SAVE, _ask_for_more)]),
           _type("other", steps=[_act("o", ran)]))

    await _ask(env)
    await run_queue(env.bot)

    rows = await change_rows(env.db_path)
    assert [(r["kind"], r["origin"], r["state"]) for r in rows] == [
        ("dummy", "MEMBER", "DONE"), ("other", "BOT", "DONE"),
    ]
    assert rows[1]["actor_id"] == MEMBER_ID
    assert rows[1]["what"] == what
    assert json.loads(rows[1]["payload"]) == {"x": 1}
    assert ran == ["o"]


async def test_a_follow_on_s_note_that_cannot_be_worded_leaves_the_reply_unnoted(env, caplog):
    """A follow-on whose note for the reply of the change that asked for it
    (`ChangeType.tell_origin`) raises is still done, and the reply carries no note: the fault is
    logged on the host."""
    api = _api()
    ran: list[str] = []

    async def _ask_for_more(db, _ctx):
        return api.StepResult(follow_ons=(api.FollowOn("other", {"x": 1}, "Doing more"),))

    def _unwordable(_ctx):
        raise RuntimeError("the note broke")

    _queue(
        env,
        _type(steps=[api.Step("a", api.StepKind.SAVE, _ask_for_more)]),
        dataclasses.replace(_type("other", steps=[_act("o", ran)]), tell_origin=_unwordable),
    )
    interaction = member_interaction(env.bot)

    await _ask(env, interaction=interaction)
    with caplog.at_level(logging.ERROR):
        await run_queue(env.bot)

    assert await _states(env) == ["DONE", "DONE"]
    assert ran == ["o"]
    assert updated_reply(interaction) == "✅ Done."
    assert any(str(r.exc_info[1]) == "the note broke" for r in _host_errors(caplog))


#: The note a dummy change has for the reply that asked for it.
NOTE = "ℹ️ The other thing is done."
#: What a command tells the member of the change it asked for.
ASKED = "✅ It is on the queue."


def _sent_apart(interaction: Any) -> list[str]:
    """Every follow-up the member was sent, in order; each must be for them alone."""
    calls = interaction.followup.send.await_args_list
    assert all(call.kwargs.get("ephemeral") is True for call in calls)
    return [str(call.args[0] if call.args else call.kwargs["content"]) for call in calls]


@pytest.mark.parametrize(("reply", "note_length"), [
    pytest.param("✅ " + "a" * 1900, 200, id="a reply with no room for the note"),
    pytest.param("✅ " + "a" * 1900 + "\n" + "b" * 1900, 200, id="a reply of two messages"),
    pytest.param("✅ " + "a" * 1900, 3000, id="a note longer than a message"),
])
async def test_a_note_that_does_not_fit_the_reply_is_sent_on_its_own(env, reply, note_length):
    """A member's change is done and its reply is long; it asked for two more changes, and each
    has a note for that reply (`ChangeType.tell_origin`) that does not fit the message with it.
    The queue runs them. The reply is left as it was, and each note comes in a private message of
    its own, in more than one where it is itself too long: everything the member is sent is there
    once, nothing repeated, and every follow-up is for them alone ([IMG-PST-040])."""
    api = _api()

    async def _ask_for_more(db, _ctx):
        return api.StepResult(follow_ons=tuple(
            api.FollowOn("other", {"x": x}, f"Doing {x}") for x in ("1", "2")))

    def _note(ctx) -> str:
        line = ctx.payload["x"] * 99
        return "\n" + "\n".join([line] * (note_length // 100))

    _queue(
        env,
        _type(steps=[api.Step("a", api.StepKind.SAVE, _ask_for_more)], outcome=reply),
        dataclasses.replace(_type("other", steps=[_act("o", [])]), tell_origin=_note),
    )
    interaction = member_interaction(env.bot)

    await _ask(env, interaction=interaction)
    await run_queue(env.bot)

    first, *rest = reply.split("\n")
    assert [str(call.kwargs["content"]).strip()
            for call in interaction.edit_original_response.await_args_list] == [first]
    lines = [line for part in _sent_apart(interaction) for line in part.strip().split("\n")]
    assert lines == [*rest, *["1" * 99] * (note_length // 100), *["2" * 99] * (note_length // 100)]


@pytest.mark.parametrize("late", [
    pytest.param(False, id="while the reply can be updated"),
    pytest.param(True, id="fourteen minutes on"),
])
async def test_a_reply_lent_to_a_follow_on_is_passed_to_the_one_it_asks(env, late):
    """A member's change asks for a second, which asks for a third, and the third has a note for
    the member's reply; the second has none. The queue runs all three. The member's reply gains
    the third's note, as it would the second's. Where the third is done fourteen minutes after the
    member was acknowledged, the reply is past updating and keeps its own words."""
    api = _api()

    def _asking(kind: str) -> Any:
        async def _run(db, _ctx):
            return api.StepResult(follow_ons=(api.FollowOn(kind, {}, f"Doing the {kind}"),))

        return api.Step("a", api.StepKind.SAVE, _run)

    async def _last(_ctx):
        if late:
            env.clock.advance(minutes=14)
        return api.StepResult()

    _queue(
        env,
        _type(steps=[_asking("second")]),
        dataclasses.replace(_type("second", steps=[_asking("third")]),
                            tell_origin=lambda _ctx: None),
        dataclasses.replace(_type("third", steps=[api.Step("a", api.StepKind.ACT, _last)]),
                            tell_origin=lambda _ctx: NOTE),
    )
    interaction = member_interaction(env.bot)

    await _ask(env, interaction=interaction)
    await run_queue(env.bot)

    assert await _states(env) == ["DONE", "DONE", "DONE"]
    assert interaction.edit_original_response.await_args.kwargs["content"] == (
        "✅ Done." if late else f"✅ Done.\n{NOTE}")
    assert _sent_apart(interaction) == []


async def _lent(env) -> tuple[Any, Any]:
    """A command deferred its answer and lends its reply to the queue (`ChangeQueue.lend_reply`):
    the member's interaction and the reply lent."""
    interaction = member_interaction(env.bot)
    await interaction.response.defer(ephemeral=True)
    return interaction, env.bot.change_queue.lend_reply(interaction)


async def _ask_lent(env, reply: Any) -> int | None:
    """A change of the bot's asked with *reply* lent to it: its id, None where it was not asked."""
    return await env.bot.change_queue.ask(
        "dummy", {}, what=WHAT, origin=_api().ChangeOrigin.BOT, actor=member(), lent=reply)


@pytest.mark.parametrize(("when", "sent", "edits"), [
    pytest.param("after", [ASKED], [f"{ASKED}\n{NOTE}"], id="after the reply is sent"),
    pytest.param("before", [f"{ASKED}\n{NOTE}"], [], id="before the reply is sent"),
    pytest.param("during", [ASKED], [f"{ASKED}\n{NOTE}"], id="while the reply is being sent"),
    pytest.param("late", [ASKED], [], id="fourteen minutes on"),
])
async def test_a_reply_lent_to_an_ask_is_noted_once_the_change_is_done(env, when, sent, edits):
    """A command defers its answer, asks the queue for a change of the bot's, lending it the reply
    it is about to send, and then sends that reply, as `/test-mode advance` does. The change, once
    done, has a note for the reply. The reply gains it once: by an edit where the change is done
    after the reply was sent, or while Discord was still taking it, and in the reply's own words
    where it was done before. Fourteen minutes after the command deferred, ten of them spent
    before the change was even asked, the reply is past updating and nothing is added
    ([COR-QUE-008])."""
    queue = _queue(env, dataclasses.replace(
        _type(steps=[_act("a", [])]), tell_origin=lambda _ctx: NOTE))
    interaction, reply = await _lent(env)
    if when == "late":
        env.clock.advance(minutes=10)

    assert await _ask_lent(env, reply) is not None
    if when == "before":
        await run_queue(env.bot)
    if when == "during":
        taking = interaction.followup.send.side_effect

        async def _done_meanwhile(*args, **kwargs):
            await run_queue(env.bot)
            return await maybe_await(taking(*args, **kwargs))

        interaction.followup.send.side_effect = _done_meanwhile
    await queue.send_lent(reply, ASKED)
    if when == "late":
        env.clock.advance(minutes=4)
    await run_queue(env.bot)

    assert await _states(env) == ["DONE"]
    assert _sent_apart(interaction) == sent
    assert followup_edits(interaction) == edits
    interaction.edit_original_response.assert_not_awaited()


async def test_a_change_not_asked_leaves_its_lent_reply_alone(env):
    """A command lends the queue its reply as it asks for a change of the bot's, whose check finds
    it no longer due: nothing is asked. The command then sends its reply, and the queue runs: the
    member reads the reply as the command worded it, sent once and never edited."""
    api = _api()

    async def _not_due(_ctx):
        return api.Verdict.not_due("the season has ended")

    queue = _queue(env, dataclasses.replace(
        _type(steps=[_act("a", [])], check=_not_due), tell_origin=lambda _ctx: NOTE))
    interaction, reply = await _lent(env)

    assert await _ask_lent(env, reply) is None
    await queue.send_lent(reply, ASKED)
    await run_queue(env.bot)

    assert await change_rows(env.db_path) == []
    assert _sent_apart(interaction) == [ASKED]
    assert followup_edits(interaction) == []


# ---------------------------------------------------------------------------
# Stops and restarts
# ---------------------------------------------------------------------------


async def test_a_change_cut_off_by_a_stop_carries_on_from_the_first_step_not_done(env):
    ran: list[str] = []
    _queue(env, _type(steps=[_act("a", ran), _act("b", ran), _act("c", ran)]))

    await _ask(env)
    await run_queue(env.bot, steps=1)
    assert await _states(env) == ["RUNNING"]

    await restart_queue(env.bot)
    try:
        await run_queue(env.bot)
    finally:
        await maybe_await(env.bot.change_queue.stop())

    assert ran == ["a", "b", "c"]
    assert await _states(env) == ["DONE"]


@pytest.mark.xfail(strict=True, reason="#1206: the queue has no saves, posts or work on Discord")
@pytest.mark.parametrize("kind", ["save", "post", "work"])
async def test_a_save_a_post_or_work_on_discord_cut_off_by_a_restart_is_finished(env, kind):
    """A member's save, a post or a role is in hand as the bot stops, with another of its kind
    behind it in Pro's queue. After the restart it is finished, and then the one behind it; a save's
    row is written once, and nothing is told as having failed [COR-QUE-004]."""
    world = World()
    _queue(env, save_kind(world), post_kind(world), work_kind(world))
    for name in ("first", "second"):
        await ask_job(env, kind, name, queue="division:1", by_bot=kind != "save")
    in_hand = world.hold("first")
    await restart_queue(env.bot)
    await until(in_hand.entered.is_set)
    assert world.done == []

    await restart_queue(env.bot)
    await run_queue(env.bot)

    assert world.tried == ["first", "first", "second"]
    assert world.done == ["first", "second"]
    assert await _states(env) == ["DONE", "DONE"]
    assert await _scratch(env) == (["first", "second"] if kind == "save" else [])
    assert not any("❌" in line for line in await _lines(env))


async def test_a_step_marked_done_is_not_run_again_after_a_restart(env):
    _queue(env, _type(steps=[_save("a", "once"), _save("b", "after")]))

    await _ask(env)
    await run_queue(env.bot, steps=1)
    await restart_queue(env.bot)
    try:
        await run_queue(env.bot)
    finally:
        await maybe_await(env.bot.change_queue.stop())

    assert await _scratch(env) == ["once", "after"]


async def test_the_worker_starts_once_though_the_bot_is_ready_twice(env):
    ran: list[str] = []
    queue = _queue(env, _type(steps=[_act("a", ran)]))

    await maybe_await(queue.start())
    worker = queue._task
    await maybe_await(queue.start())
    try:
        assert queue._task is worker
        await _ask(env)
        await run_queue(env.bot)
    finally:
        await maybe_await(queue.stop())

    assert ran == ["a"]


async def test_a_step_whose_change_was_removed_under_it_saves_nothing(env, caplog):
    """As a factory reset would remove it while the step runs: the mark updates no row, so the
    step's audits and lines are rolled back with it, and the host's log says so."""
    caplog.set_level(logging.INFO)
    api = _api()

    async def _removed_meanwhile(_ctx):
        async with get_connection(env.db_path) as db:
            await db.execute("DELETE FROM queued_changes")
            await db.commit()
        return api.StepResult(
            audits=(api.AuditRecord("DUMMY_CHANGED", {"value": 1}, {"value": 2}),),
            lines=("`Admin` (<@4242>) | /dummy | Success",),
        )

    _queue(env, _type(steps=[api.Step("a", api.StepKind.ACT, _removed_meanwhile)]))

    await _ask(env)
    await run_queue(env.bot)

    async with get_connection(env.db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) AS n FROM audit_entries")
        assert (await cursor.fetchone())["n"] == 0
    assert not any("/dummy | Success" in line for line in await _lines(env))
    assert await change_rows(env.db_path) == []
    assert await step_rows(env.db_path) == []
    assert any(r.levelno >= logging.WARNING for r in caplog.records
               if r.name.endswith("change_queue"))



async def test_a_change_of_a_kind_the_bot_no_longer_knows_stops_the_queue_until_discarded(env):
    """A change of a kind no longer registered stops the queue, named with its asker, and is
    kept until a league admin discards it."""
    _queue(env)
    async with get_connection(env.db_path) as db:
        await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, actor_id, "
            "actor_name, actor_display, what) "
            "VALUES ('vanished', 'vanished', '{}', 'MEMBER', 'QUEUED', ?, 'Admin#0001', 'Admin', "
            "'`/gone`')",
            (MEMBER_ID,),
        )
        await db.execute(
            "INSERT INTO queued_change_steps (change_id, position, name) VALUES (1, 0, 'a')"
        )
        await db.commit()

    await run_queue(env.bot)

    assert await _states(env) == ["QUEUED"]
    stop = [line for line in await _lines(env) if "The queue is stopped at job #" in line]
    assert len(stop) == 1
    assert f"`/gone` ({NAMED})" in stop[0]

    await discard_job(env.bot)

    assert await _states(env) == ["DISCARDED"]


async def test_the_queue_writes_its_lines_through_the_router_it_was_handed(env):
    """The bot carries no `output_router`: the queue never looks one up on it. Its success line
    and the stop notice of the job that faults both reach the log channel through the router."""
    router = env.bot.output_router
    del env.bot.output_router
    attach_queue(env.bot, env.db_path, now=env.clock, router=router, types=())
    register(env.bot, _type(steps=[
        _act("a", [], lines=["`Admin` (<@4242>) | /dummy | Success"]),
        _act("b", [], fails=RuntimeError("boom")),
    ]))

    await _ask(env)
    await run_queue(env.bot)

    sent = "\n".join(env.bot.log_channel.sent)
    assert "`Admin` (`<@4242>`) | /dummy | Success" in sent
    job = await stopped_job(env.db_path)
    assert STOPPED_AT.format(
        id=job["id"], job=WHAT, request=WHAT, asker=NAMED, fault="the bot hit an internal fault",
    ) in sent


# ---------------------------------------------------------------------------
# What goes wrong around a change: its acknowledgement, its check, its outcome, the worker
# ---------------------------------------------------------------------------


async def _eventually(predicate, *, within: float = 5.0) -> None:
    """Wait, on the event loop, until *predicate()* (awaited) is true, failing after *within* s."""
    async def _poll() -> None:
        while not await predicate():
            await asyncio.sleep(0.01)

    await asyncio.wait_for(_poll(), within)


async def _comes_to_rest(queue) -> None:
    """Start *queue*'s worker, see it stop reading the database, and stop it. One woken again and
    again for a try whose time has passed reads it several times a second, and never rests."""
    statements = {"n": 0}
    execute = aiosqlite.Connection.execute

    def _counted(self, *args):
        statements["n"] += 1
        return execute(self, *args)

    async def _quiet() -> bool:
        before = statements["n"]
        await asyncio.sleep(0.3)
        return statements["n"] == before

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(aiosqlite.Connection, "execute", _counted)
        await maybe_await(queue.start())
        try:
            await _eventually(_quiet)
        finally:
            await maybe_await(queue.stop())
    assert statements["n"], "the worker never looked at the queue"


async def test_a_change_whose_acknowledgement_fails_still_runs_and_holds_nothing(env):
    """The change is saved before the member is answered, so an answer Discord refuses does not
    undo it: it runs, and with no acknowledgement to update its outcome stands in the log channel."""
    line = "`Admin` (<@4242>) | /dummy | Success"
    queue = _queue(env, _type(steps=[_act("a", [], lines=[line])]))
    interaction = member_interaction(env.bot)
    interaction.response.send_message.side_effect = http_error(
        discord.NotFound, status=404, text="Unknown interaction"
    )

    await maybe_await(queue.start())
    try:
        await _ask(env, interaction=interaction)

        async def _done() -> bool:
            return await _states(env) == ["DONE"]

        await _eventually(_done)
    finally:
        await maybe_await(queue.stop())

    [row] = await change_rows(env.db_path)
    assert row["acknowledged_at"] is None
    assert interaction.edit_original_response.await_count == 0
    assert interaction.followup.send.await_count == 0
    assert "`Admin` (`<@4242>`) | /dummy | Success" in "\n".join(await _lines(env))


async def test_a_fault_acknowledging_a_saved_change_still_returns_its_id_and_runs_it(
    env, caplog, monkeypatch
):
    """A database fault while the saved change is acknowledged (here the look-up of a stopped job
    the acknowledgement would name) is not the request's failure: `ask` still returns the change's
    id and wakes the idle worker, which runs it; the member is answered that it is under way and
    told of no failure; and the fault is logged on the host with its traceback."""
    ran: list[str] = []
    queue = _queue(env, _type(steps=[_act("a", ran)]))
    asker = asyncio.current_task()
    saved: list[str] = []

    def _first_read_after_the_save(sql, _values) -> bool:
        # The request's own alone: the worker's reads are left.
        if asyncio.current_task() is not asker:
            return False
        if sql.startswith("INSERT INTO queued_change"):
            saved.append(sql)
        return bool(saved) and sql.startswith("SELECT")

    failed = one_database_fault(monkeypatch, _first_read_after_the_save)
    interaction = member_interaction(env.bot)

    await maybe_await(queue.start())
    try:
        await asyncio.sleep(0.05)  # the worker has found nothing to do and sleeps until woken
        with caplog.at_level(logging.ERROR):
            change_id = await _ask(env, interaction=interaction)
        assert failed

        async def _done() -> bool:
            return await _states(env) == ["DONE"]

        await _eventually(_done)
    finally:
        await maybe_await(queue.stop())

    [row] = await change_rows(env.db_path)
    assert change_id == row["id"]
    assert ran == ["a"]
    assert _acknowledges(acknowledgement(interaction))
    assert "fail" not in (acknowledgement(interaction) + updated_reply(interaction)).lower()
    assert any(
        isinstance(r.exc_info[1], sqlite3.OperationalError) for r in _host_errors(caplog)
    )


async def test_a_request_whose_acknowledgement_cannot_be_worded_still_returns_its_id_and_runs(
    env, caplog
):
    """A change type whose `doing` raises as the saved change is acknowledged fails neither the
    request nor the change: `ask` still returns the change's id, the member is sent no
    acknowledgement, the change runs, and the fault is logged on the host with its traceback."""
    ran: list[str] = []

    def _unwordable(_payload):
        raise RuntimeError("the wording broke")

    _queue(env, dataclasses.replace(_type(steps=[_act("a", ran)]), doing=_unwordable))
    interaction = member_interaction(env.bot)

    with caplog.at_level(logging.ERROR):
        change_id = await _ask(env, interaction=interaction)
    await run_queue(env.bot)

    [row] = await change_rows(env.db_path)
    assert change_id == row["id"]
    assert ran == ["a"]
    assert await _states(env) == ["DONE"]
    assert acknowledgement(interaction) == ""
    assert any(
        str(r.exc_info[1]) == "the wording broke" for r in _host_errors(caplog)
    )


async def test_the_worker_does_not_take_a_change_before_its_acknowledgement_is_recorded(env):
    """The worker, busy with another change, finishes it while the member's answer is still being
    sent: it takes the new change only once that answer is done, and then updates it."""
    api = _api()
    ran: list[str] = []
    first_running, first_may_end = asyncio.Event(), asyncio.Event()

    async def _first(_ctx):
        first_running.set()
        await first_may_end.wait()
        return api.StepResult()

    _queue(
        env,
        _type("first", steps=[api.Step("f", api.StepKind.ACT, _first)]),
        _type("dummy", steps=[_act("a", ran)], outcome="✅ The dummy thing is done."),
    )
    await _ask(env, "first")
    worker = asyncio.create_task(run_queue(env.bot))
    await asyncio.wait_for(first_running.wait(), 5)

    interaction = member_interaction(env.bot)
    answering, may_answer = asyncio.Event(), asyncio.Event()
    answer = interaction.response.send_message.side_effect

    async def _slow_answer(*args, **kwargs):
        answering.set()
        await may_answer.wait()
        return await answer(*args, **kwargs)

    interaction.response.send_message.side_effect = _slow_answer
    asking = asyncio.create_task(_ask(env, "dummy", interaction=interaction))
    try:
        await asyncio.wait_for(answering.wait(), 5)
        first_may_end.set()
        for _ in range(20):
            await asyncio.sleep(0.01)

        assert ran == []
        assert [r["state"] for r in await change_rows(env.db_path)][1] == "QUEUED"
    finally:
        first_may_end.set()
        may_answer.set()
        await asyncio.wait_for(asking, 5)
        await asyncio.wait_for(worker, 5)

    await run_queue(env.bot)
    assert ran == ["a"]
    assert updated_reply(interaction) == "✅ The dummy thing is done."



async def test_a_check_that_raises_stops_the_queue_and_later_changes_run_once_it_is_discarded(env):
    """A check raising as its change starts stops the queue on that change, and the changes
    behind it wait; once a league admin discards it they run. An outcome that cannot be worded,
    and closing lines that cannot be worded, each still leave their change done."""
    holder = {"raise": False}
    ran: list[str] = []

    async def _check(_ctx):
        if holder["raise"]:
            raise RuntimeError("the check broke")
        return _api().Verdict.go()

    def _unwordable(_ctx):
        raise RuntimeError("the outcome broke")

    def _unlined(_ctx):
        raise RuntimeError("the closing lines broke")

    _queue(
        env,
        _type("checked", steps=[_act("c", ran)], check=_check),
        _type("worded", steps=[_act("w", ran)], outcome=_unwordable),
        dataclasses.replace(_type("lined", steps=[_act("l", ran)]), finished_lines=_unlined),
        _type("dummy", steps=[_act("a", ran)]),
    )

    await _ask(env, "checked", what="`/checked`")
    await _ask(env, "worded", what="`/worded`")
    await _ask(env, "lined", what="`/lined`")
    await _ask(env, "dummy")
    holder["raise"] = True
    await run_queue(env.bot)

    assert await _states(env) == ["QUEUED", "QUEUED", "QUEUED", "QUEUED"]
    assert ran == []
    stop = [line for line in await _lines(env) if "The queue is stopped at job #" in line]
    assert len(stop) == 1
    assert "`/checked`" in stop[0] and "(the bot hit an internal fault)" in stop[0]

    await discard_job(env.bot)

    assert await _states(env) == ["DISCARDED", "DONE", "DONE", "DONE"]
    assert ran == ["w", "l", "a"]


async def test_the_worker_carries_on_after_a_fault_outside_any_change(env, monkeypatch):
    """A fault outside any change, such as the database locked while the worker chooses, ends
    neither the worker nor the queue: a change asked for afterwards is carried out."""
    from leaguebot.framework.services.queue import change_queue

    monkeypatch.setattr(change_queue, "WORKER_PAUSE_AFTER_FAULT", 0.01)
    ran: list[str] = []
    queue = _queue(env, _type(steps=[_act("a", ran)]))
    rounds = {"n": 0}
    run_until_idle = queue.run_until_idle

    async def _locked_once(**kwargs):
        rounds["n"] += 1
        if rounds["n"] == 1:
            raise sqlite3.OperationalError("database is locked")
        return await run_until_idle(**kwargs)

    monkeypatch.setattr(queue, "run_until_idle", _locked_once)

    await maybe_await(queue.start())
    try:
        async def _faulted_once() -> bool:
            return rounds["n"] >= 1

        await _eventually(_faulted_once)
        for _ in range(5):
            await asyncio.sleep(0.01)
        assert not queue._task.done()

        await _ask(env)

        async def _done() -> bool:
            return await _states(env) == ["DONE"]

        await _eventually(_done)
        assert not queue._task.done()
    finally:
        await maybe_await(queue.stop())

    assert ran == ["a"]


async def test_the_worker_looks_again_after_a_fault_with_no_signal_to_wake_it(env, monkeypatch):
    """A change saved before a fault outside any change is not left QUEUED until the next ask, wake
    or restart: once it has paused, the worker looks at the queue again of its own accord."""
    from leaguebot.framework.services.queue import change_queue

    monkeypatch.setattr(change_queue, "WORKER_PAUSE_AFTER_FAULT", 0.01)
    ran: list[str] = []
    queue = _queue(env, _type(steps=[_act("a", ran)]))
    rounds = {"n": 0}
    run_until_idle = queue.run_until_idle

    async def _locked_before_it_starts(**kwargs):
        rounds["n"] += 1
        if rounds["n"] == 1:
            raise sqlite3.OperationalError("database is locked")
        return await run_until_idle(**kwargs)

    monkeypatch.setattr(queue, "run_until_idle", _locked_before_it_starts)

    await _ask(env)
    assert await _states(env) == ["QUEUED"]

    await maybe_await(queue.start())
    try:
        async def _done() -> bool:
            return await _states(env) == ["DONE"]

        await _eventually(_done)
    finally:
        await maybe_await(queue.stop())

    assert rounds["n"] >= 2
    assert ran == ["a"]


async def test_an_interaction_already_answered_is_acknowledged_through_a_followup_and_that_message_is_updated(env):
    """A command that deferred, or a form already answered, has no response left to take: the
    acknowledgement is a follow-up, and it is that message the outcome updates, within the same
    14 minutes."""
    _queue(env, _type(steps=[_act("a", [])], outcome="✅ The dummy thing is done."))

    def _deferred() -> tuple[Any, Any]:
        interaction = member_interaction(env.bot)
        message = SimpleNamespace(edit=AsyncMock())
        interaction.followup.send = AsyncMock(return_value=message)
        return interaction, message

    interaction, message = _deferred()
    await interaction.response.defer()
    interaction.response.defer.reset_mock()

    await _ask(env, interaction=interaction)
    await run_queue(env.bot)

    assert interaction.response.send_message.await_count == 0
    [sent] = interaction.followup.send.await_args_list
    assert _acknowledges(sent.args[0] if sent.args else sent.kwargs.get("content"))
    assert sent.kwargs.get("ephemeral") is True and sent.kwargs.get("wait") is True
    assert interaction.edit_original_response.await_count == 0
    [edit] = message.edit.await_args_list
    assert (edit.args[0] if edit.args else edit.kwargs.get("content")) == (
        "✅ The dummy thing is done."
    )

    late, late_message = _deferred()
    await late.response.defer()
    await _ask(env, interaction=late)
    env.clock.advance(minutes=15)
    await run_queue(env.bot)

    assert late.followup.send.await_count == 1
    assert late_message.edit.await_count == 0
    assert late.edit_original_response.await_count == 0


async def test_a_refusal_s_reason_is_written_beneath_the_refusal_line(env):
    """A check may give the log channel a reason beside the member's reply: the line keeps the
    reply's first line as its reason, with the check's beneath it, and the member is told the
    reply alone. So at the first check and at the second alike."""
    detail = "The season ended on 3 October."
    holder = {"refuse": False}

    async def _check(_ctx):
        api = _api()
        return api.Verdict.refuse("⚠️ Not now.", reason=detail)

    async def _later(_ctx):
        api = _api()
        if holder["refuse"]:
            return api.Verdict.refuse("⚠️ Not now.", reason=detail)
        return api.Verdict.go()

    _queue(
        env,
        _type("at_once", steps=[_act("a", [])], check=_check),
        _type("later", steps=[_act("b", [])], check=_later),
    )
    refused_at_once = member_interaction(env.bot)
    refused_later = member_interaction(env.bot)

    await _ask(env, "at_once", interaction=refused_at_once, what="`/at-once`")
    await _ask(env, "later", interaction=refused_later, what="`/later`")
    holder["refuse"] = True
    await run_queue(env.bot)

    assert acknowledgement(refused_at_once) == "⚠️ Not now."
    assert updated_reply(refused_later) == "⚠️ Not now."
    lines = "\n".join(await _lines(env))
    assert f"⛔ `/at-once` refused for {NAMED} — Not now.\n{detail}" in lines
    assert f"⛔ `/later` refused for {NAMED} — Not now.\n{detail}" in lines


# ---------------------------------------------------------------------------
# Jobs, and a queue stopped at one
# ---------------------------------------------------------------------------




def _fails_while(holder: dict, name: str = "post", *, ran: list | None = None, **step) -> Any:
    """An `ACT` job failing with `holder["fail"]` while it is set, and going through once cleared."""
    api = _api()

    async def _run(_ctx):
        if ran is not None:
            ran.append(name)
        if holder.get("fail") is not None:
            raise holder["fail"]
        return api.StepResult()

    return api.Step(name, api.StepKind.ACT, _run, **step)


def _described(text: str) -> Any:
    async def _describe(_ctx):
        return text

    return _describe


async def _try_at(env, minutes: float) -> None:
    """Set the clock to *minutes* after NOW, and run the queue."""
    env.clock.now = NOW + timedelta(minutes=minutes)
    await run_queue(env.bot)


async def test_every_job_has_its_own_id_that_planning_later_jobs_leaves_alone(env):
    """Each job saved gets a number of its own, never shared with another job of any request, and
    a job planning more jobs before the last one renumbers neither itself nor the last."""
    api = _api()

    async def _plan(db, _ctx):
        return api.StepResult(then=(api.PlannedStep("each", {"n": 1}),
                                    api.PlannedStep("each", {"n": 2})))

    async def _each(_ctx):
        return api.StepResult()

    _queue(
        env,
        _type(steps=[api.Step("plan", api.StepKind.SAVE, _plan),
                     api.Step("each", api.StepKind.ACT, _each), _act("last", [])],
              opening=[api.PlannedStep("plan", {}), api.PlannedStep("last", {})]),
        _type("other", steps=[_act("o", [])]),
    )

    await _ask(env)
    await _ask(env, "other")
    before = {s["name"]: s["id"] for s in await step_rows(env.db_path) if s["change_id"] == 1}
    await run_queue(env.bot)

    steps = await step_rows(env.db_path)
    ids = [s["id"] for s in steps]
    assert len(set(ids)) == len(ids) == 5
    assert {s["name"]: s["id"] for s in steps if s["name"] in ("plan", "last")} == before
    assert await _states(env) == ["DONE", "DONE"]


async def _numbered(env, *payloads: int) -> int:
    """Ask for one change per payload and run them; give the highest job number saved."""
    for n in payloads:
        await _ask(env, payload={"n": n})
    await run_queue(env.bot)
    return max(s["id"] for s in await step_rows(env.db_path))


async def test_a_job_after_a_restored_state_is_numbered_above_every_job_before_it(env, tmp_path):
    """A state saved after job #1, then jobs #2 and #3 done, then the state restored: the next job
    asked for is numbered above #3, so no number in the log channel names two jobs.

    The connections kept idle to be lent again are closed before the restore is applied, as they
    are when the bot stops: the restore is applied at the next start, before any is opened, and
    Windows refuses to replace a file one still holds open."""
    from leaguebot.framework.db.database import close_connections
    from leaguebot.core.services.upkeep import backup_service

    _queue(env, _type(steps=[_act("a", [])]))
    jobstore = str(tmp_path / "scheduler.db")
    await _numbered(env, 1)
    backup_service.save(env.db_path, jobstore)
    highest = await _numbered(env, 2, 3)

    backup_service.stage_restore(env.db_path, jobstore)
    await close_connections()
    applied = backup_service.apply_staged_restore(env.db_path, jobstore)
    assert applied is backup_service.StagedRestore.APPLIED
    _queue(env, _type(steps=[_act("a", [])]))
    await _ask(env, payload={"n": 4})

    [job] = await step_rows(env.db_path)
    assert job["id"] > highest


async def test_a_job_after_a_factory_reset_is_numbered_above_every_job_before_it(env):
    """Jobs #1 and #2 done, then a factory reset and the server set up again: the next job asked
    for is numbered above #2, so no number in the log channel names two jobs."""
    from unittest.mock import MagicMock

    from leaguebot.core.services.upkeep import factory_reset_service

    _queue(env, _type(steps=[_act("a", [])]))
    highest = await _numbered(env, 1, 2)

    await factory_reset_service.wipe(env.db_path, MagicMock())
    await seed_server(env.db_path)
    _queue(env, _type(steps=[_act("a", [])]))
    await _ask(env, payload={"n": 3})

    [job] = await step_rows(env.db_path)
    assert job["id"] > highest


async def test_the_acknowledgement_names_the_request_s_first_job(env):
    """The member's acknowledgement names the job number of the request's first job."""
    _queue(env, _type(steps=[_act("a", []), _act("b", [])]))
    interaction = member_interaction(env.bot)

    await _ask(env, interaction=interaction)

    first, _second = await step_rows(env.db_path)
    reply = acknowledgement(interaction)
    assert _acknowledges(reply)
    assert f"job #{first['id']}" in reply


async def test_the_queue_acknowledges_a_change_before_any_server_is_claimed(tmp_path):
    """No server is claimed yet: the bot is fresh, with no configuration and so no log channel. A
    member asks for a change. The queue saves it and acknowledges it as under way, naming its first
    job, as it does on a league's server: nothing it does at the ask reads the configuration, so
    `/bot init` can be asked of it (#283). Nothing is written for a log channel, and the queue is
    not stopped."""
    db_path = str(tmp_path / "queue.db")
    await run_migrations(db_path)
    bot = league_double(db_path)
    bot.config_service.get_server_config = AsyncMock(return_value=None)
    bot.config_service.get_league_server_id = AsyncMock(return_value=None)
    attach_queue(bot, db_path, now=Clock(NOW), types=[_type(steps=[_act("a", [])])])
    interaction = member_interaction(bot)

    change_id = await bot.change_queue.ask("dummy", {}, interaction=interaction, what=WHAT)

    assert change_id is not None
    [job] = await step_rows(db_path)
    reply = acknowledgement(interaction)
    assert _acknowledges(reply)
    assert f"job #{job['id']}" in reply
    assert [row["state"] for row in await change_rows(db_path)] == ["QUEUED"]
    assert await queued_log_lines(db_path) == []
    assert bot.log_channel.sent == []
    assert await stopped_job(db_path) is None


async def test_a_change_asked_while_the_queue_is_stopped_joins_the_back_and_says_so(env):
    """A request made while the queue is stopped is saved and acknowledged as under way, the
    acknowledgement adding that the queue is stopped at job #N; it runs only once that job is
    cleared."""
    api = _api()
    holder = {"fail": api.StepFailedOnDiscord("Missing Access")}
    ran: list[str] = []
    _queue(env, _type("stopping", steps=[_fails_while(holder)]),
           _type("dummy", steps=[_act("a", ran)]))

    await _ask(env, "stopping")
    await run_queue(env.bot)
    job = await stopped_job(env.db_path)
    interaction = member_interaction(env.bot)
    await _ask(env, "dummy", interaction=interaction)
    await run_queue(env.bot)

    reply = acknowledgement(interaction)
    assert _acknowledges(reply)
    assert f"stopped at job #{job['id']}" in reply
    assert [(r["kind"], r["state"]) for r in await change_rows(env.db_path)] == [
        ("stopping", "RUNNING"), ("dummy", "QUEUED"),
    ]
    assert ran == []

    await discard_job(env.bot)

    assert ran == ["a"]
    assert await _states(env) == ["DONE", "DONE"]


@pytest.mark.xfail(strict=True, reason=_OLD_SCHEDULE)
async def test_a_job_stuck_on_a_fault_of_the_bot_is_tried_once_more_and_then_waits(env):
    """A job fails on a bug in the bot. It is tried again a minute later, and fails again: no try
    follows, a day on included, and nothing says so in a line of its own."""
    ran: list[str] = []
    _queue(env, _type(steps=[_fails_while({"fail": RuntimeError("boom")}, ran=ran)]))

    await _ask(env)
    await run_queue(env.bot)
    job = await stopped_job(env.db_path)
    assert datetime.fromisoformat(job["next_try_at"]) == NOW + timedelta(minutes=1)
    lines = await _lines(env)
    await _try_at(env, 1)

    job = await stopped_job(env.db_path)
    assert (job["tries"], job["next_try_at"]) == (2, None)
    assert job["failing_since"] == NOW.isoformat()

    await _try_at(env, 60 * 24)

    assert ran == ["post", "post"]
    assert await _lines(env) == lines


@pytest.mark.xfail(strict=True, reason=_OLD_SCHEDULE)
async def test_a_failed_automatic_try_writes_no_line_of_its_own(env):
    """Only the stop is told: a job Discord refuses is tried a minute after it first failed and then
    every five, past the hour, and each try that fails adds nothing to the log channel and leaves
    the member's reply as the stop left it."""
    _queue(env, _type(steps=[
        _fails_while({"fail": _api().StepFailedOnDiscord("Missing Access")}),
    ]))
    interaction = member_interaction(env.bot)

    await _ask(env, interaction=interaction)
    await run_queue(env.bot)
    lines = await _lines(env)
    edits = interaction.edit_original_response.await_count
    assert any("The queue is stopped at job #" in line for line in lines)

    for at in range(1, 67, 5):
        await _try_at(env, at)

    assert (await stopped_job(env.db_path))["tries"] == 15
    assert await _lines(env) == lines
    assert interaction.edit_original_response.await_count == edits


async def test_a_stopped_job_that_goes_through_says_so_and_the_queue_runs_on(env):
    """A stopped job going through at a try writes one ✅ line naming it, and the jobs and
    changes behind it run."""
    holder = {"fail": RuntimeError("boom")}
    ran: list[str] = []
    _queue(
        env,
        _type(steps=[_fails_while(holder, describe=_described("posting the dummy")),
                     _act("after", ran)]),
        _type("later", steps=[_act("later", ran)]),
    )

    await _ask(env)
    await _ask(env, "later")
    await run_queue(env.bot)
    job = await stopped_job(env.db_path)
    holder["fail"] = None
    await _try_at(env, 1)

    went = WENT_THROUGH.format(id=job["id"], job="posting the dummy")
    assert [line.split("\n")[0] for line in await _lines(env) if "went through" in line] == [went]
    assert ran == ["after", "later"]
    assert await stopped_job(env.db_path) is None
    assert await _states(env) == ["DONE", "DONE"]


@pytest.mark.xfail(strict=True, reason=_NO_TRY_AT_A_RESTART)
async def test_a_restart_tries_a_stopped_job_at_once_and_repeats_nothing(env):
    """A job stuck on a bug in the bot has been tried once more and waits, a change behind it. The
    bot restarts: the job is tried at once, before any press. It fails again: no line is written,
    the notice stands as it was, and the job waits again. The fault is corrected and the bot
    restarts once more: the job goes through by itself, and the change behind it runs."""
    holder = {"fail": RuntimeError("boom")}
    ran: list[str] = []
    _queue(env, _type(steps=[_fails_while(holder, ran=ran)]),
           _type("later", steps=[_act("later", ran)]))

    await _ask(env)
    await _ask(env, "later")
    await run_queue(env.bot)
    await _try_at(env, 1)
    await _try_at(env, 30)
    lines = await _lines(env)

    await restart_queue(env.bot)
    try:
        await run_queue(env.bot)

        assert ran == ["post"] * 3
        assert (await stopped_job(env.db_path))["next_try_at"] is None
        assert await _lines(env) == lines

        holder["fail"] = None
        await restart_queue(env.bot)
        await run_queue(env.bot)
    finally:
        await maybe_await(env.bot.change_queue.stop())

    assert ran == ["post"] * 4 + ["later"]
    assert await _states(env) == ["DONE", "DONE"]


async def test_a_fault_while_recording_a_stop_is_logged_and_the_job_is_tried_again(env, caplog,
                                                                                   monkeypatch):
    """Where the stop's own save raises, the worker's catch-all logs it to the host and looks again
    after its pause: the job, not marked stopped, runs again, and its failure is recorded then."""
    from leaguebot.framework.services.queue import change_queue

    caplog.set_level(logging.INFO)
    monkeypatch.setattr(change_queue, "WORKER_PAUSE_AFTER_FAULT", 0.01)
    ran: list[str] = []
    queue = _queue(env, _type(steps=[_fails_while({"fail": RuntimeError("boom")}, ran=ran)]))
    failed = one_database_fault(
        monkeypatch, lambda sql, _values: sql.startswith("UPDATE") and "failing_since" in sql)

    await _ask(env)
    await maybe_await(queue.start())
    try:
        async def _stopped() -> bool:
            return await stopped_job(env.db_path) is not None

        await _eventually(_stopped)
    finally:
        await maybe_await(queue.stop())

    assert failed
    assert ran == ["post", "post"]
    assert (await stopped_job(env.db_path))["tries"] == 1
    assert any("database is locked" in str(r.exc_info[1]) for r in _host_errors(caplog))


async def test_the_member_s_reply_says_what_a_discard_left_undone(env):
    """Discarding a request's stopped job drops that job alone: it is kept done, with who
    discarded it and when, the request's later jobs run, and its outcome, reading the discard,
    tells the member what was not done."""
    ran: list[str] = []

    def _outcome(ctx):
        undone = [s.name for s in ctx.steps if (s.result or {}).get("discarded")]
        return f"⚠️ Done, but not: {', '.join(undone)}." if undone else "✅ Done."

    _queue(env, _type(steps=[_fails_while({"fail": RuntimeError("boom")}, ran=ran),
                             _act("after", ran)], outcome=_outcome))
    interaction = member_interaction(env.bot)

    await _ask(env, interaction=interaction)
    await run_queue(env.bot)
    await discard_job(env.bot)

    assert ran == ["post", "after"]
    post, after = await step_rows(env.db_path)
    assert post["done_at"] is not None and after["done_at"] is not None
    assert post["result"]["discarded"]["at"] == NOW.isoformat()
    assert "by" in post["result"]["discarded"]
    assert "⚠️ Done, but not: post." in updated_reply(interaction)
    assert await _states(env) == ["DONE"]


async def test_discarding_a_change_whose_check_failed_drops_the_whole_change(env):
    """A bot change stopped at its check before it started is dropped whole by Discard: none of
    its jobs runs, it ends DISCARDED, and the change behind it runs."""
    ran: list[str] = []

    async def _refused(_ctx):
        return _api().Verdict.refuse("The forecast channel is missing.", "it is missing")

    _queue(env, _type(steps=[_act("a", ran), _act("b", ran)], check=_refused),
           _type("later", steps=[_act("later", ran)]))

    await _ask(env, origin=_api().ChangeOrigin.BOT)
    await _ask(env, "later")
    await run_queue(env.bot)
    assert (await stopped_job(env.db_path))["name"] == "a"

    await discard_job(env.bot)

    assert ran == ["later"]
    assert await _states(env) == ["DISCARDED", "DONE"]


async def test_a_change_ended_at_its_check_leaves_no_timer_behind(env):
    """A change stopped at its check that then ends without any of its jobs running leaves the
    worker no try to wake for, once the time its next try was set for has passed: whether a league
    admin discards it, a try finds the bot's change no longer due, or a try refuses a member's."""
    api = _api()
    mode = {"verdict": "go"}
    ran: list[str] = []

    async def _check(_ctx):
        if mode["verdict"] == "raise":
            raise RuntimeError("the check broke")
        if mode["verdict"] == "refuse":
            return api.Verdict.refuse("The forecast channel is missing.", "it is missing")
        if mode["verdict"] == "not_due":
            return api.Verdict.not_due("the season has ended")
        return api.Verdict.go()

    queue = _queue(env, _type(steps=[_act("a", ran)], check=_check))

    async def _stopped_at_check(verdict: str, **ask) -> None:
        mode["verdict"] = "go"
        await _ask(env, **ask)
        mode["verdict"] = verdict
        await run_queue(env.bot)
        assert await stopped_job(env.db_path) is not None, "the change did not stop"

    await _stopped_at_check("refuse", origin=api.ChangeOrigin.BOT)
    await discard_job(env.bot)
    env.clock.advance(minutes=2)

    await _comes_to_rest(queue)

    await _stopped_at_check("raise", payload={"n": 2}, origin=api.ChangeOrigin.BOT)
    mode["verdict"] = "not_due"
    env.clock.advance(minutes=1)
    await run_queue(env.bot)
    env.clock.advance(minutes=2)

    await _comes_to_rest(queue)

    await _stopped_at_check("raise", payload={"n": 3})
    mode["verdict"] = "refuse"
    env.clock.advance(minutes=1)
    await run_queue(env.bot)
    env.clock.advance(minutes=2)

    await _comes_to_rest(queue)
    assert await _states(env) == ["DISCARDED", "DROPPED", "REFUSED"]
    assert ran == []


async def test_a_bot_change_whose_check_passes_at_a_try_clears_its_stop_and_a_later_failure_of_its_job_is_a_first_failure(env):
    """A bot change stopped at its check whose check lets it go at its one-minute try clears that
    stop: one ✅ line says its job went through, and the stop notice loses its buttons. Its job then
    failing is a first failure of its own: a new stop notice naming that fault, the schedule counted
    from that moment, its next try one minute on."""
    api = _api()
    mode = {"refuse": False}
    holder: dict[str, Any] = {"fail": None}

    async def _check(_ctx):
        if mode["refuse"]:
            return api.Verdict.refuse("The forecast channel is missing.", "it is missing")
        return api.Verdict.go()

    _queue(env, _type(steps=[_fails_while(holder, "a")], check=_check))
    await _ask(env, origin=api.ChangeOrigin.BOT)
    mode["refuse"] = True
    await run_queue(env.bot)
    job = await stopped_job(env.db_path)
    assert job is not None, "the change did not stop"
    [first] = [m for m in env.bot.log_channel.posted if m.id == job["notice_message_id"]]

    mode["refuse"] = False
    holder["fail"] = RuntimeError("boom")
    await _try_at(env, 1)

    went = WENT_THROUGH.format(id=job["id"], job=WHAT)
    assert [line.split("\n")[0] for line in await _lines(env) if "went through" in line] == [went]
    assert not getattr(first.view, "children", None)
    again = await stopped_job(env.db_path)
    assert again is not None and again["id"] == job["id"]
    assert again["tries"] == 1
    assert datetime.fromisoformat(again["failing_since"]) == NOW + timedelta(minutes=1)
    assert datetime.fromisoformat(again["next_try_at"]) == NOW + timedelta(minutes=2)
    [second] = [m for m in env.bot.log_channel.posted if "(the bot hit an internal fault)" in m.content]
    assert second.id == again["notice_message_id"] and second.id != first.id
    assert {child.custom_id for child in second.view.children} == {"queue:retry", "queue:discard"}
    assert await _states(env) == ["RUNNING"]

    # The same again, with the log channel refusing the job's own notice: the cleared stop's
    # notice is not kept on the job, so the new notice is posted, with its buttons, at the next
    # pass once the log channel takes posts again.
    await discard_job(env.bot)
    holder["fail"] = None
    await _ask(env, origin=api.ChangeOrigin.BOT)
    mode["refuse"] = True
    await run_queue(env.bot)
    job = await stopped_job(env.db_path)
    assert job is not None and job["notice_message_id"] is not None

    mode["refuse"] = False
    holder["fail"] = RuntimeError("boom")
    env.bot.log_channel.fails = http_error(discord.Forbidden, status=403, text="Missing Access")
    await _try_at(env, 2)
    again = await stopped_job(env.db_path)
    assert again is not None and again["id"] == job["id"] and again["notice_message_id"] is None

    env.bot.log_channel.fails = None
    await _try_at(env, 3)
    again = await stopped_job(env.db_path)
    assert again is not None and again["notice_message_id"] is not None
    [third] = [m for m in env.bot.log_channel.posted if m.id == again["notice_message_id"]]
    assert third.id != job["notice_message_id"]
    assert {child.custom_id for child in third.view.children} == {"queue:retry", "queue:discard"}


async def test_a_change_stopped_at_its_check_and_then_refused_or_dropped_leaves_no_timer(env):
    """A change stopped at its check while the log channel refuses its stop notice, which then ends
    at a try without any of its jobs running, leaves the worker nothing to wake for, neither a try
    nor a notice to post again: whether the bot's change is found no longer due, or a member's is
    refused. Once the log channel takes posts again, no stop notice of either is posted."""
    api = _api()
    mode = {"verdict": "go"}
    ran: list[str] = []

    async def _check(_ctx):
        if mode["verdict"] == "raise":
            raise RuntimeError("the check broke")
        if mode["verdict"] == "refuse":
            return api.Verdict.refuse("The forecast channel is missing.", "it is missing")
        if mode["verdict"] == "not_due":
            return api.Verdict.not_due("the season has ended")
        return api.Verdict.go()

    queue = _queue(env, _type(steps=[_act("a", ran)], check=_check))
    env.bot.log_channel.fails = http_error(discord.Forbidden, status=403, text="Missing Access")

    async def _stopped_at_check(stop: str, ends: str, **ask) -> None:
        mode["verdict"] = "go"
        await _ask(env, **ask)
        mode["verdict"] = stop
        await run_queue(env.bot)
        job = await stopped_job(env.db_path)
        assert job is not None and job["notice_message_id"] is None, "no stop without a notice"
        mode["verdict"] = ends
        env.clock.advance(minutes=1)
        await run_queue(env.bot)
        env.clock.advance(hours=2)

    await _stopped_at_check("refuse", "not_due", origin=api.ChangeOrigin.BOT)

    await _comes_to_rest(queue)

    await _stopped_at_check("raise", "refuse", payload={"n": 2})

    await _comes_to_rest(queue)
    env.bot.log_channel.fails = None
    await run_queue(env.bot)

    assert not [m for m in env.bot.log_channel.posted if "The queue is stopped at job #" in m.content]
    assert await _states(env) == ["DROPPED", "REFUSED"]
    assert ran == []


# ---------------------------------------------------------------------------
# What a review needs of the queue (#439, slice 2): a step's record, what a stopped job kept,
# and the changes still in hand
# ---------------------------------------------------------------------------

def _data(result: Any) -> dict:
    """What a step returned, as its record is handed it: the step's result, or its `StepResult`."""
    return dict(getattr(result, "result", result) or {})


def _recording(*, ran: list | None = None, raising: dict | None = None) -> Any:
    """A record writing the step's `id` into the test's scratch table on the handed connection,
    raising after the write while `raising["fail"]` is set."""

    async def _record(db, _ctx, result):
        if ran is not None:
            ran.append("record")
        await db.execute("INSERT INTO scratch (v) VALUES (?)", (str(_data(result).get("id")),))
        if raising is not None and raising.get("fail") is not None:
            raise raising["fail"]

    return _record


async def test_a_posting_step_saves_what_its_record_writes_with_its_mark(env):
    """A post's message id lands in the same save as the post's done mark: where the save fails
    after the record has written, neither the row nor the mark is kept, and once it goes through
    both are."""
    api = _api()
    holder: dict = {"fail": RuntimeError("the save failed")}

    async def _post(_ctx):
        return api.StepResult(result={"id": 42})

    _queue(env, _type(steps=[
        api.Step("post", api.StepKind.ACT, _post, record=_recording(raising=holder)),
    ]))

    await _ask(env)
    await run_queue(env.bot)

    assert await _scratch(env) == []
    assert [s["done_at"] for s in await step_rows(env.db_path)] == [None]

    holder["fail"] = None
    await retry_job(env.bot)

    assert await _scratch(env) == ["42"]
    assert all(s["done_at"] for s in await step_rows(env.db_path))
    assert await _states(env) == ["DONE"]


async def test_a_record_that_raises_stops_the_queue_and_keeps_the_step_s_result(env):
    """A record that raises stops the queue at its job, the stop notice naming the job; what the
    step returned is kept on the job, and a Retry runs the step again with it in `ctx.kept`, so
    that the next try can remove what the last one sent."""
    api = _api()
    holder: dict = {"fail": RuntimeError("the record broke")}
    kept: list = []

    async def _post(ctx):
        kept.append(ctx.kept)
        return api.StepResult(result={"id": 7, "sent": [7]})

    _queue(env, _type(steps=[
        api.Step("post", api.StepKind.ACT, _post, record=_recording(raising=holder),
                 describe=_described("posting round 3's results")),
    ]))

    await _ask(env)
    await run_queue(env.bot)

    job = await stopped_job(env.db_path)
    assert job is not None and job["name"] == "post"
    stop = STOPPED_AT.format(
        id=job["id"], job="posting round 3's results", request=WHAT, asker=NAMED,
        fault="the bot hit an internal fault",
    )
    assert [m for m in env.bot.log_channel.posted if m.content.startswith(stop)]
    assert job["result"] == {"id": 7, "sent": [7]}
    assert await _scratch(env) == []

    holder["fail"] = None
    await retry_job(env.bot)

    assert kept == [None, {"id": 7, "sent": [7]}]
    assert await _scratch(env) == ["7"]
    assert await _states(env) == ["DONE"]


async def test_a_stopped_job_s_next_try_reads_what_its_last_try_kept(env):
    """A step that fails on Discord part-way keeps what it had sent on the job; its next try reads
    it from `ctx.kept`, where a first try reads None."""
    api = _api()
    kept: list = []

    async def _post(ctx):
        kept.append(ctx.kept)
        if len(kept) == 1:
            raise api.StepFailedOnDiscord("Discord refused", result={"sent": [1, 2]})
        return api.StepResult()

    _queue(env, _type(steps=[api.Step("post", api.StepKind.ACT, _post)]))

    await _ask(env)
    await run_queue(env.bot)
    await _try_at(env, 1)

    assert kept == [None, {"sent": [1, 2]}]
    assert await _states(env) == ["DONE"]


async def test_a_job_is_handed_the_queue_s_clock_as_it_runs(env):
    """A step reads the time from the queue's clock as its job starts (`ctx.now`): its first try at
    NOW, and its next try, a minute on, at that minute, so that a test moving the clock moves what
    the step judges by (the age of a message it deletes)."""
    api = _api()
    seen: list = []

    async def _post(ctx):
        seen.append(ctx.now)
        if len(seen) == 1:
            raise api.StepFailedOnDiscord("Discord refused")
        return api.StepResult()

    _queue(env, _type(steps=[api.Step("post", api.StepKind.ACT, _post)]))

    await _ask(env)
    await run_queue(env.bot)
    await _try_at(env, 1)

    assert seen == [NOW, NOW + timedelta(minutes=1)]
    assert await _states(env) == ["DONE"]


async def test_a_record_is_not_run_for_a_job_not_due_or_discarded(env):
    """A job found no longer due, and a job a league admin discards, sent nothing, so neither's
    record runs and nothing is written for them."""
    api = _api()
    ran: list[str] = []

    async def _not_due(_ctx):
        return False

    async def _post(_ctx):
        return api.StepResult(result={"id": 1})

    async def _fails(_ctx):
        raise RuntimeError("boom")

    _queue(env, _type(steps=[
        api.Step("skipped", api.StepKind.ACT, _post, still_due=_not_due,
                 record=_recording(ran=ran)),
        api.Step("stuck", api.StepKind.ACT, _fails, record=_recording(ran=ran)),
    ]))

    await _ask(env)
    await run_queue(env.bot)
    assert (await stopped_job(env.db_path))["name"] == "stuck"
    await discard_job(env.bot)

    assert ran == []
    assert await _scratch(env) == []
    assert await _states(env) == ["DONE"]


async def test_a_delete_finding_its_message_gone_still_runs_its_record(env):
    """A `DELETE` job whose message is already gone completes, and its record still runs in the
    save that marks it, so that a channel found deleted still has its row removed."""
    api = _api()
    ran: list[str] = []

    async def _delete(_ctx):
        raise http_error(discord.NotFound, status=404, text="Unknown Channel")

    _queue(env, _type(steps=[
        api.Step("delete", api.StepKind.DELETE, _delete, record=_recording(ran=ran)),
    ]))

    await _ask(env)
    await run_queue(env.bot)

    assert ran == ["record"]
    assert len(await _scratch(env)) == 1
    assert all(s["done_at"] for s in await step_rows(env.db_path))
    assert await _states(env) == ["DONE"]


async def test_a_save_step_cannot_carry_a_record(env):
    """A `SAVE` step writes in its own save, so registering one that carries a record is
    refused."""
    api = _api()

    async def _write(db, _ctx):
        return api.StepResult()

    step = api.Step("save", api.StepKind.SAVE, _write, record=_recording())
    queue = _queue(env)

    with pytest.raises((ValueError, TypeError)):
        queue.register(_type(steps=[step]))


async def test_unfinished_finds_the_changes_in_hand_and_not_those_ended(env):
    """`unfinished` gives the payloads of the changes of the kinds asked that are queued or
    running (a running one asking about its own kind finds itself), a stopped one included, and not those done, refused, dropped or discarded, nor
    those of other kinds; the change named in `excluding` is left out."""
    from leaguebot.framework.services.queue.queue_records import unfinished

    api = _api()
    armed = {"on": False}
    seen_running: list = []

    async def _check(ctx):
        n = ctx.payload["n"]
        if not armed["on"]:
            return api.Verdict.go()
        if n == "refused":
            return api.Verdict.refuse("⚠️ Not now.")
        if n == "dropped":
            return api.Verdict.not_due("no longer due")
        if n == "discarded":
            return api.Verdict.refuse("The channel is missing.", "it is missing")
        return api.Verdict.go()

    async def _work(ctx):
        n = ctx.payload["n"]
        if n == "running":
            found = await maybe_await(unfinished(env.db_path, ["solo"]))
            seen_running.extend(p["n"] for p in found)
        if n == "stopped":
            raise RuntimeError("boom")
        return api.StepResult()

    _queue(
        env,
        _type("watched", steps=[api.Step("work", api.StepKind.ACT, _work)], check=_check),
        _type("solo", steps=[api.Step("work", api.StepKind.ACT, _work)]),
        _type("other", steps=[_act("other", [])]),
    )
    bot = api.ChangeOrigin.BOT

    await _ask(env, "solo", {"n": "running"})
    await _ask(env, "watched", {"n": "done"})
    await _ask(env, "watched", {"n": "refused"})
    await _ask(env, "watched", {"n": "dropped"}, origin=bot)
    await _ask(env, "watched", {"n": "discarded"}, origin=bot)
    armed["on"] = True
    await run_queue(env.bot)
    await discard_job(env.bot)
    stopped_id = await _ask(env, "watched", {"n": "stopped"})
    await run_queue(env.bot)
    await _ask(env, "watched", {"n": "queued"})
    await _ask(env, "other", {"n": "other"})

    assert seen_running == ["running"]
    assert await _states(env) == [
        "DONE", "DONE", "REFUSED", "DROPPED", "DISCARDED", "RUNNING", "QUEUED", "QUEUED",
    ]
    found = await maybe_await(unfinished(env.db_path, ["watched"]))
    assert sorted(p["n"] for p in found) == ["queued", "stopped"]
    found = await maybe_await(unfinished(env.db_path, ["watched"], excluding=stopped_id))
    assert [p["n"] for p in found] == ["queued"]
    found = await maybe_await(unfinished(env.db_path, ["watched", "other"]))
    assert sorted(p["n"] for p in found) == ["other", "queued", "stopped"]


async def test_in_hand_leaves_out_the_change_named_in_excluding(env):
    """`in_hand` leaves out the change whose id is *excluding*, as `unfinished` does, so a check
    reading the queue for its own kind does not find itself; with none named it gives every
    change in hand, each with the number of the job it waits on."""
    from leaguebot.framework.services.queue.queue_records import in_hand

    api = _api()

    async def _work(ctx):
        if ctx.payload["n"] == "stopped":
            raise RuntimeError("boom")
        return api.StepResult()

    _queue(env, _type("watched", steps=[api.Step("work", api.StepKind.ACT, _work)]))

    await _ask(env, "watched", {"n": "stopped"})
    await run_queue(env.bot)
    queued_id = await _ask(env, "watched", {"n": "queued"})
    stopped = await stopped_job(env.db_path)
    assert stopped is not None

    found = await maybe_await(in_hand(env.db_path, ["watched"], excluding=queued_id))
    assert found == [({"n": "stopped"}, stopped["id"])]
    found = await maybe_await(in_hand(env.db_path, ["watched"], excluding=None))
    assert [payload["n"] for payload, _job in found] == ["stopped", "queued"]
    assert found[0][1] == stopped["id"]
    found = await maybe_await(in_hand(env.db_path, ["watched"]))
    assert [payload["n"] for payload, _job in found] == ["stopped", "queued"]


async def test_ever_asked_finds_the_changes_of_a_kind_in_any_state(env):
    """`ever_asked` gives the payloads of every change of the kinds asked that the queue saved,
    oldest first, whether done, dropped at its check, discarded or still queued, and none of
    another kind. A request its check refuses as it is asked is not saved, so is not given."""
    from leaguebot.framework.services.queue.queue_records import ever_asked

    api = _api()
    armed = {"on": False}

    async def _check(ctx):
        n = ctx.payload["n"]
        if n == "refused":
            return api.Verdict.refuse("⚠️ Not now.")
        if not armed["on"]:
            return api.Verdict.go()
        if n == "dropped":
            return api.Verdict.not_due("no longer due")
        if n == "discarded":
            return api.Verdict.refuse("The channel is missing.", "it is missing")
        return api.Verdict.go()

    _queue(
        env,
        _type("watched", steps=[_act("work", [])], check=_check),
        _type("other", steps=[_act("other", [])]),
    )
    bot = api.ChangeOrigin.BOT

    await _ask(env, "watched", {"n": "done"})
    await _ask(env, "other", {"n": "other"})
    await _ask(env, "watched", {"n": "dropped"}, origin=bot)
    await _ask(env, "watched", {"n": "discarded"}, origin=bot)
    armed["on"] = True
    await run_queue(env.bot)
    await discard_job(env.bot)
    assert await _ask(env, "watched", {"n": "refused"}) is None
    await _ask(env, "watched", {"n": "queued"})

    assert await _states(env) == ["DONE", "DONE", "DROPPED", "DISCARDED", "QUEUED"]
    found = await maybe_await(ever_asked(env.db_path, ["watched"]))
    assert [p["n"] for p in found] == ["done", "dropped", "discarded", "queued"]
    found = await maybe_await(ever_asked(env.db_path, ["other"]))
    assert [p["n"] for p in found] == ["other"]
    found = await maybe_await(ever_asked(env.db_path, ["watched", "other"]))
    assert [p["n"] for p in found] == ["done", "other", "dropped", "discarded", "queued"]


async def test_done_step_results_before_gives_each_earlier_change_s_done_step_newest_first(env):
    """`done_step_results_before` gives, newest first, the payload of each change of the kind
    asked before the one named whose step of that name is done, with the result that step saved
    (an empty dict where it saved none). Here changes 1 and 2 of "watched" have their redraw done,
    the first saving {"later": true} and the second nothing; change 3, of "other", has a redraw
    done too; change 4's redraw fails, so is not done; change 5 waits behind it. Asked before
    change 5, changes 2 and 1 come back; before change 2, change 1 alone; the "post" step each
    "watched" change also did is never mistaken for the redraw."""
    from leaguebot.framework.services.queue.queue_records import done_step_results_before

    api = _api()

    async def _redraw(ctx):
        n = ctx.payload["n"]
        if n == 4:
            raise RuntimeError("boom")
        return api.StepResult(result={"later": True} if n == 1 else None)

    async def _post(_ctx):
        return api.StepResult(result={"posted": True})

    _queue(
        env,
        _type("watched", steps=[
            api.Step("redraw", api.StepKind.ACT, _redraw),
            api.Step("post", api.StepKind.ACT, _post),
        ]),
        _type("other", steps=[api.Step("redraw", api.StepKind.ACT, _redraw)]),
    )

    first = await _ask(env, "watched", {"n": 1})
    second = await _ask(env, "watched", {"n": 2})
    await _ask(env, "other", {"n": 3})
    await _ask(env, "watched", {"n": 4})
    fifth = await _ask(env, "watched", {"n": 5})
    await run_queue(env.bot)

    assert await _states(env) == ["DONE", "DONE", "DONE", "RUNNING", "QUEUED"]
    assert await done_step_results_before(env.db_path, "watched", "redraw", fifth) == [
        ({"n": 2}, {}), ({"n": 1}, {"later": True}),
    ]
    assert await done_step_results_before(env.db_path, "watched", "redraw", second) == [
        ({"n": 1}, {"later": True}),
    ]
    assert await done_step_results_before(env.db_path, "watched", "redraw", first) == []
    assert await done_step_results_before(env.db_path, "other", "redraw", fifth) == [
        ({"n": 3}, {}),
    ]


async def test_done_step_results_before_gives_only_the_changes_whose_payload_matches(env):
    """Asked with `matching`, `done_step_results_before` gives only the earlier changes whose
    payload holds each of its values, newest first, filtered as it reads rather than after: a
    check-in press asks for the earlier answers to its own call alone. Four "watched" changes have
    their redraw done: round 1 of division 7 (saving {"later": true}), round 2 of division 7,
    round 1 of division 8, and round 1 of division 7 again; a fifth waits. Asked before the fifth
    for round 1 of division 7, the fourth and the first come back; for round 2 of division 7, the
    second alone; for round 3, nothing."""
    from leaguebot.framework.services.queue.queue_records import done_step_results_before

    api = _api()

    async def _redraw(ctx):
        return api.StepResult(result={"later": True} if ctx.payload["n"] == 1 else None)

    _queue(env, _type("watched", steps=[api.Step("redraw", api.StepKind.ACT, _redraw)]))

    for n, round_id, division_id in ((1, 1, 7), (2, 2, 7), (3, 1, 8), (4, 1, 7)):
        await _ask(env, "watched", {"n": n, "round_id": round_id, "division_id": division_id})
    await run_queue(env.bot)
    fifth = await _ask(env, "watched", {"n": 5, "round_id": 1, "division_id": 7})

    def _asked(round_id, division_id):
        return done_step_results_before(
            env.db_path, "watched", "redraw", fifth,
            matching={"round_id": round_id, "division_id": division_id},
        )

    assert await _asked(1, 7) == [
        ({"n": 4, "round_id": 1, "division_id": 7}, {}),
        ({"n": 1, "round_id": 1, "division_id": 7}, {"later": True}),
    ]
    assert await _asked(2, 7) == [({"n": 2, "round_id": 2, "division_id": 7}, {})]
    assert await _asked(3, 7) == []


async def _seed_change(
    db, kind: str, state: str, *, lane: str = "league", done: int = 0, steps: int = 1,
    stopped: bool = False,
) -> list[int]:
    """A change of *kind* in *state* on *lane*, written on *db* and not committed, with *steps*
    jobs of which the first *done* are done, at 12:05 on 1 October 2026; *stopped* marks its first
    job not done as failing since noon. Gives its jobs' numbers in order."""
    cursor = await db.execute(
        "INSERT INTO queued_changes (kind, dedup_key, origin, state, what, lane) "
        "VALUES (?, ?, 'MEMBER', ?, '`/dummy`', ?)",
        (kind, f"{kind}-{state}-{lane}", state, lane),
    )
    change_id = cursor.lastrowid
    jobs = []
    for position in range(steps):
        failing = stopped and position == done
        cursor = await db.execute(
            "INSERT INTO queued_change_steps (change_id, position, name, done_at, tries, "
            "failing_since, last_failure) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (change_id, position, f"step{position}",
             "2026-10-01T12:05:00+00:00" if position < done else None,
             1 if failing else 0,
             "2026-10-01T12:00:00+00:00" if failing else None,
             "Forbidden" if failing else None),
        )
        jobs.append(int(cursor.lastrowid))
    return jobs


async def test_pending_job_on_gives_the_stopped_job_first_else_the_next_not_done(tmp_path):
    """`pending_job_on` reads, on the caller's connection, the job the queue holds as (number,
    stopped, lane). With no change in hand, or only finished ones, it gives None. A league change
    asked first has its first job done and its second waiting: that second job is the next not
    done, not stopped, on the league's lane. Once a change asked after it on channel 8's lane is
    stopped at its one job, that stopped job comes first, though it was asked later. Every row is
    written in the caller's own transaction, not committed, and still read."""
    from leaguebot.framework.services.queue.queue_records import pending_job_on

    db_path = str(tmp_path / "queue.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        assert await pending_job_on(db) is None
        for state in ("DONE", "REFUSED", "DROPPED", "DISCARDED"):
            await _seed_change(db, "dummy", state)
        assert await pending_job_on(db) is None

        league_jobs = await _seed_change(db, "dummy", "RUNNING", done=1, steps=2)
        assert await pending_job_on(db) == (league_jobs[1], False, "league")

        [stopped] = await _seed_change(db, "dummy", "RUNNING", lane="channel:8", stopped=True)
        assert await pending_job_on(db) == (stopped, True, "channel:8")
        await db.rollback()


async def test_pending_job_on_passes_over_only_a_queued_change_it_is_told_to(tmp_path):
    """`pending_job_on(db, passing_over=…)` passes over a change still queued whose key it is
    given, as a pack passes over its own panel's open note, and over nothing else. A panel's open
    note, `confirmation.open` keyed by its token, waits unrun: told to pass over that key, no
    lane holds a job; told nothing, the note's job is the one the queue holds. A second panel's
    note queued beside it, under another key, is not passed over. Nor is the first note once it
    has stopped at its job, whether started or stopped by its check while still queued: a stopped
    job holds its lane whatever the caller passes over, and `drop_queued_on` leaves it queued."""
    from leaguebot.framework.services.queue.queue_records import drop_queued_on, pending_job_on

    async def note(db, token: str, state: str, *, stopped: bool = False) -> int:
        cursor = await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, origin, state, what) "
            "VALUES ('confirmation.open', ?, 'BOT', ?, 'a confirmation')",
            (f"confirmation.open:{token}", state),
        )
        cursor = await db.execute(
            "INSERT INTO queued_change_steps (change_id, position, name, tries, failing_since, "
            "last_failure) VALUES (?, 0, 'note_open', ?, ?, ?)",
            (cursor.lastrowid, 1 if stopped else 0,
             "2026-10-01T12:00:00+00:00" if stopped else None,
             "Forbidden" if stopped else None),
        )
        return int(cursor.lastrowid)

    own = "confirmation.open:own"
    db_path = str(tmp_path / "queue.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        own_job = await note(db, "own", "QUEUED")
        assert await pending_job_on(db) == (own_job, False, "league")
        assert await pending_job_on(db, passing_over=[own]) is None

        other_job = await note(db, "another", "QUEUED")
        assert await pending_job_on(db, passing_over=[own]) == (other_job, False, "league")
        await db.rollback()

        await db.execute("BEGIN IMMEDIATE")
        stopped_job = await note(db, "own", "RUNNING", stopped=True)
        assert await pending_job_on(db, passing_over=[own]) == (stopped_job, True, "league")
        await db.rollback()

        await db.execute("BEGIN IMMEDIATE")
        checked_job = await note(db, "own", "QUEUED", stopped=True)
        assert await pending_job_on(db, passing_over=[own]) == (checked_job, True, "league")
        assert await drop_queued_on(db, [own]) == 0
        await db.rollback()


@pytest.mark.parametrize(
    ("kind", "state", "stopped", "expected"),
    [
        pytest.param("watched", "QUEUED", False, True, id="queued"),
        pytest.param("watched", "RUNNING", False, True, id="running"),
        pytest.param("watched", "RUNNING", True, True, id="stopped on a failure"),
        pytest.param("watched", "DONE", False, False, id="done"),
        pytest.param("watched", "REFUSED", False, False, id="refused"),
        pytest.param("watched", "DROPPED", False, False, id="dropped"),
        pytest.param("watched", "DISCARDED", False, False, id="discarded"),
        pytest.param("other", "QUEUED", False, False, id="another kind queued"),
    ],
)
async def test_in_hand_on_is_true_only_for_a_queued_or_running_change_of_the_kinds(
    tmp_path, kind, state, stopped, expected
):
    """`in_hand_on` says, on the caller's connection, whether a change of the kinds asked is in
    hand. One change is written in the caller's own transaction, not committed: of the kind
    "watched" or "other", in the given state, and, where stopped, its one job failing since noon.
    Asked about "watched" and "also", it is true for a "watched" change queued or running, a
    stopped one included, and false for one done, refused, dropped or discarded, and for a change
    of another kind."""
    from leaguebot.framework.services.queue.queue_records import in_hand_on

    db_path = str(tmp_path / "queue.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        await _seed_change(db, kind, state, stopped=stopped)
        assert await in_hand_on(db, ("watched", "also")) is expected
        await db.rollback()


async def test_unfinished_on_gives_the_payloads_in_hand_as_the_caller_s_transaction_has_them(
    tmp_path,
):
    """`unfinished_on` gives, on the caller's connection, the payloads of the changes of the kinds
    asked that are in hand, oldest first. Five changes are written in the caller's own
    transaction, not committed: a "watched" one queued, an "also" one running and stopped on a
    failure, a "watched" one done, a "watched" one discarded and an "other" one queued. Asked
    about "watched" and "also", it gives the first two alone, in that order. The second alone was
    asked for a member: asked for those only, it gives that one."""
    from leaguebot.framework.services.queue.queue_records import unfinished_on

    db_path = str(tmp_path / "queue.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        for number, (kind, state, stopped) in enumerate((
            ("watched", "QUEUED", False), ("also", "RUNNING", True), ("watched", "DONE", False),
            ("watched", "DISCARDED", False), ("other", "QUEUED", False),
        ), start=1):
            await _seed_change(db, kind, state, stopped=stopped)
            await db.execute(
                "UPDATE queued_changes SET payload = ? WHERE id = (SELECT MAX(id) FROM "
                "queued_changes)", (json.dumps({"number": number}),),
            )
        await db.execute("UPDATE queued_changes SET actor_id = NULL")
        await db.execute("UPDATE queued_changes SET actor_id = 77 WHERE kind = 'also'")
        assert await unfinished_on(db, ("watched", "also")) == [{"number": 1}, {"number": 2}]
        assert await unfinished_on(db, ("watched", "also"), for_a_member=True) == [{"number": 2}]
        await db.rollback()


@pytest.mark.parametrize(
    ("state", "done", "stopped", "name", "expected"),
    [
        pytest.param("QUEUED", 0, False, "step1", True, id="queued"),
        pytest.param("RUNNING", 0, False, "step1", True, id="running"),
        pytest.param("RUNNING", 1, True, "step1", True, id="stopped on a failure"),
        pytest.param("RUNNING", 1, False, "step0", False, id="that job already done"),
        pytest.param("DONE", 2, False, "step1", False, id="done"),
        pytest.param("DISCARDED", 1, False, "step1", False, id="discarded"),
        pytest.param("QUEUED", 0, False, "post_closed", False, id="no job of that name"),
    ],
)
async def test_job_waiting_is_true_only_for_a_job_not_done_of_a_change_in_hand(
    tmp_path, state, done, stopped, name, expected
):
    """`job_waiting` says whether a job of the name asked is still to be done by a change the queue
    holds. One change with two jobs, "step0" and "step1", is saved in the given state with the
    first *done* of them done, and, where stopped, its first job not done failing since noon.
    Asked about a job of its own, it is true while the change is queued or running, a stopped one
    included, and the job is not done; false once that job is done, for a change done or
    discarded, and for a name no job carries."""
    from leaguebot.framework.services.queue.queue_records import job_waiting

    db_path = str(tmp_path / "queue.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await _seed_change(db, "dummy", state, done=done, steps=2, stopped=stopped)
        await db.commit()
    assert await job_waiting(db_path, name) is expected


async def test_step_done_at_on_gives_the_step_s_time_or_none(tmp_path):
    """`step_done_at_on` gives, on the caller's connection, when a change's step of that name was
    done. A change has two jobs, "step0" done at 12:05 on 1 October 2026 and "step1" not yet done;
    another change's "step0" is not done either. Asked for the first change's "step0", it gives
    12:05 UTC that day; for its "step1", None; for a step it has no job of, None; and for the other
    change's "step0", None. The rows are written in the caller's own transaction, not
    committed."""
    from leaguebot.framework.services.queue.queue_records import step_done_at_on

    db_path = str(tmp_path / "queue.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        await _seed_change(db, "dummy", "RUNNING", done=1, steps=2)
        await _seed_change(db, "dummy", "QUEUED", lane="channel:8")
        assert await step_done_at_on(db, 1, "step0") == datetime(
            2026, 10, 1, 12, 5, tzinfo=timezone.utc
        )
        assert await step_done_at_on(db, 1, "step1") is None
        assert await step_done_at_on(db, 1, "absent") is None
        assert await step_done_at_on(db, 2, "step0") is None
        await db.rollback()


async def test_a_check_as_the_change_starts_knows_its_own_id(env):
    """A check asked when the change is asked for has no change id; the same check as the change
    starts is handed the change's id, so that it can leave itself out of `unfinished`."""
    api = _api()
    ids: list = []

    async def _check(ctx):
        ids.append(ctx.change_id)
        return api.Verdict.go()

    _queue(env, _type(steps=[_act("a", [])], check=_check))

    change_id = await _ask(env)
    await run_queue(env.bot)

    assert change_id is not None
    assert ids == [None, change_id]


async def test_the_queue_gives_its_clock_as_now(env):
    """A review's change types take "now" from the queue, so that their writers and the retry
    schedule read one clock, and a test that moves it moves both."""
    queue = _queue(env)

    assert queue.now() == NOW
    env.clock.advance(minutes=90)
    assert queue.now() == NOW + timedelta(minutes=90)


# ---------------------------------------------------------------------------
# Whether a change's reply can still be updated, and a refusal at run that asks a change of its
# own (#439, slice 4a: the season's approval tells the review's channel what its member can no
# longer be told)
# ---------------------------------------------------------------------------



def _hooked(change_type: Any, hook: Any) -> Any:
    """*change_type* with *hook* as its refusal hook (`ChangeType.on_refused`)."""
    return dataclasses.replace(change_type, on_refused=hook)


async def test_a_step_reads_whether_its_change_s_reply_can_still_be_updated(env):
    """A member's change held and acknowledged under fourteen minutes ago can still have its reply
    updated; one fourteen minutes on, a bot's change, and a change carried over a restart cannot."""
    api = _api()
    seen: list[Any] = []

    async def _read(ctx):
        seen.append(getattr(ctx, "reply_updatable", "no such field"))
        return api.StepResult()

    _queue(env, _type(steps=[api.Step("a", api.StepKind.ACT, _read)]))

    await _ask(env, payload={"n": 1})
    await run_queue(env.bot)
    await _ask(env, payload={"n": 2})
    env.clock.advance(minutes=14)
    await run_queue(env.bot)
    await _ask(env, payload={"n": 3}, origin=api.ChangeOrigin.BOT)
    await run_queue(env.bot)
    await _ask(env, payload={"n": 4})
    await restart_queue(env.bot)
    try:
        await run_queue(env.bot)
    finally:
        await maybe_await(env.bot.change_queue.stop())

    assert seen == [True, False, False, False]


async def test_a_refusal_hook_asks_its_follow_ons_in_the_refusal_s_own_save(env):
    """A member's change refused as it starts, whose type's refusal hook returns a follow-on: the
    change is refused with its line, and the follow-on is queued as the bot's for the same member,
    with a job numbered after the refused change's, and runs. Where the refusal's save fails, it
    leaves neither the refusal nor the follow-on."""
    api = _api()
    holder = {"refuse": False}
    told: list[str] = []
    seen: list[Any] = []

    def _hook(ctx):
        seen.append(ctx)
        n = ctx.payload["n"]
        return (api.FollowOn("tell", {"n": n}, f"Telling of refusal {n}"),)

    _queue(
        env,
        _hooked(_type(steps=[_act("a", [])], check=_check_refusing_when(holder)), _hook),
        _type("tell", steps=[_act("tell", told)]),
    )

    await _ask(env, payload={"n": 1})
    holder["refuse"] = True
    await run_queue(env.bot)

    rows = await change_rows(env.db_path)
    assert [(r["kind"], r["origin"], r["state"]) for r in rows] == [
        ("dummy", "MEMBER", "REFUSED"), ("tell", "BOT", "DONE"),
    ]
    assert rows[1]["actor_id"] == MEMBER_ID
    assert rows[1]["what"] == "Telling of refusal 1"
    assert json.loads(rows[1]["payload"]) == {"n": 1}
    refused_jobs = await step_rows(env.db_path, rows[0]["id"])
    told_jobs = await step_rows(env.db_path, rows[1]["id"])
    assert [job["name"] for job in told_jobs] == ["tell"]
    assert told_jobs[0]["id"] > max(job["id"] for job in refused_jobs)
    assert told == ["tell"]
    assert f"⛔ {WHAT} refused for {NAMED} — Not now." in "\n".join(await _lines(env))
    assert len(seen) == 1
    assert (seen[0].payload, seen[0].reply, seen[0].actor_id, seen[0].what) == (
        {"n": 1}, "⚠️ Not now.", MEMBER_ID, WHAT,
    )

    async with get_connection(env.db_path) as db:  # the save fails once the state is written
        await db.execute(
            "CREATE TRIGGER the_save_fails BEFORE INSERT ON queued_changes "
            "WHEN NEW.kind = 'tell' BEGIN SELECT RAISE(ABORT, 'the save fails'); END"
        )
        await db.commit()
    holder["refuse"] = False
    await _ask(env, payload={"n": 2})
    holder["refuse"] = True
    with contextlib.suppress(sqlite3.DatabaseError):
        await run_queue(env.bot)

    assert [(r["kind"], r["state"]) for r in await change_rows(env.db_path)] == [
        ("dummy", "REFUSED"), ("tell", "DONE"), ("dummy", "QUEUED"),
    ]
    assert "\n".join(await _lines(env)).count(f"⛔ {WHAT} refused for {NAMED}") == 1


async def test_the_refusal_hook_is_told_whether_the_reply_can_still_be_updated(env):
    """Refused as it starts: held and fresh, the reply can be updated; fourteen minutes on, or after
    a restart, it cannot."""
    holder = {"refuse": False}
    seen: list[bool] = []

    def _hook(ctx):
        seen.append(ctx.reply_updatable)
        return ()

    _queue(env, _hooked(_type(steps=[_act("a", [])], check=_check_refusing_when(holder)), _hook))

    async def _refused_at_run(n: int, meanwhile=None) -> None:
        holder["refuse"] = False
        await _ask(env, payload={"n": n})
        holder["refuse"] = True
        if meanwhile is not None:
            await meanwhile()
        await run_queue(env.bot)

    async def _fourteen_minutes() -> None:
        env.clock.advance(minutes=14)

    async def _restart() -> None:
        await restart_queue(env.bot)

    await _refused_at_run(1)
    await _refused_at_run(2, _fourteen_minutes)
    try:
        await _refused_at_run(3, _restart)
    finally:
        await maybe_await(env.bot.change_queue.stop())

    assert seen == [True, False, False]
    assert await _states(env) == ["REFUSED", "REFUSED", "REFUSED"]


async def test_the_refusal_hook_is_never_asked_at_the_press_for_a_bot_change_or_for_a_stop(env):
    """Refused when it is asked for, a bot's change refused (stopping the queue) or no longer due
    (dropped), and a member's change whose check raises: the hook is asked for none of them. It is
    asked for a member's change refused as it starts."""
    api = _api()
    mode = {"verdict": "go"}
    asked: list[str] = []

    async def _check(_ctx):
        if mode["verdict"] == "raise":
            raise RuntimeError("the check broke")
        if mode["verdict"] == "refuse":
            return api.Verdict.refuse("⚠️ Not now.", "not now")
        if mode["verdict"] == "not_due":
            return api.Verdict.not_due("the season has ended")
        return api.Verdict.go()

    def _hook(ctx):
        asked.append(ctx.payload["n"])
        return ()

    _queue(env, _hooked(_type(steps=[_act("a", [])], check=_check), _hook))

    async def _checked_at_run(n: int, verdict: str, **ask) -> None:
        mode["verdict"] = "go"
        await _ask(env, payload={"n": n}, **ask)
        mode["verdict"] = verdict
        await run_queue(env.bot)

    mode["verdict"] = "refuse"
    await _ask(env, payload={"n": 1})
    await run_queue(env.bot)
    await _checked_at_run(2, "refuse", origin=api.ChangeOrigin.BOT)
    assert await stopped_job(env.db_path) is not None
    await discard_job(env.bot)
    await _checked_at_run(3, "not_due", origin=api.ChangeOrigin.BOT)
    await _checked_at_run(4, "raise")
    assert await stopped_job(env.db_path) is not None
    await discard_job(env.bot)

    assert asked == []
    assert await _states(env) == ["DISCARDED", "DROPPED", "DISCARDED"]

    await _checked_at_run(5, "refuse")

    assert asked == [5]


async def test_a_change_type_without_a_refusal_hook_is_refused_as_before(env):
    """A change type declares no refusal hook unless it is given one; refused as it starts, its
    member's change is refused as it always was, the acknowledgement updated with the refusal
    where it can be and the line `refusal_line`'s, and asks no change of its own, whether or not
    the reply can still be updated."""
    api = _api()
    hook = next((f for f in dataclasses.fields(api.ChangeType) if f.name == "on_refused"), None)
    assert hook is not None and hook.default is None
    holder = {"refuse": False}
    ran: list[str] = []
    _queue(env, _type(steps=[_act("a", ran)], check=_check_refusing_when(holder)))
    interaction = member_interaction(env.bot)

    await _ask(env, payload={"n": 1}, interaction=interaction)
    holder["refuse"] = True
    await run_queue(env.bot)
    assert _acknowledges(acknowledgement(interaction))
    holder["refuse"] = False
    await _ask(env, payload={"n": 2})
    holder["refuse"] = True
    env.clock.advance(minutes=15)
    await run_queue(env.bot)

    assert updated_reply(interaction) == "⚠️ Not now."
    assert "\n".join(await _lines(env)).count(f"⛔ {WHAT} refused for {NAMED} — Not now.") == 2
    assert await _states(env) == ["REFUSED", "REFUSED"]
    assert ran == []


async def test_a_refusal_hook_that_raises_stops_the_queue_at_the_change_and_a_discard_drops_it_whole(env):
    """A member's change refused as it starts whose hook raises: the queue stops at the change's
    first job, as for a check that raises, its notice naming the change and the kind of fault;
    nothing of the refusal is saved. A Retry runs the check and the hook again; a Discard drops the
    change whole, and the change behind it runs."""
    api = _api()
    holder = {"refuse": False}
    checks: list[str] = []
    hooks: list[str] = []
    ran: list[str] = []

    async def _check(_ctx):
        checks.append("checked")
        return api.Verdict.refuse("⚠️ Not now.") if holder["refuse"] else api.Verdict.go()

    def _hook(ctx):
        hooks.append(ctx.what)
        raise RuntimeError("the hook broke")

    _queue(
        env,
        _hooked(_type(steps=[_act("a", ran), _act("b", ran)], check=_check), _hook),
        _type("later", steps=[_act("later", ran)]),
    )

    await _ask(env)
    await _ask(env, "later")
    holder["refuse"] = True
    await run_queue(env.bot)

    assert await _states(env) == ["QUEUED", "QUEUED"]
    assert (await stopped_job(env.db_path))["name"] == "a"
    lines = await _lines(env)
    stop = [line for line in lines if "The queue is stopped at job #" in line]
    assert len(stop) == 1
    assert WHAT in stop[0] and "(the bot hit an internal fault)" in stop[0]
    assert not any("refused for" in line for line in lines)
    assert len(await change_rows(env.db_path)) == 2
    assert hooks == [WHAT]

    tried = len(checks)
    await retry_job(env.bot)

    assert len(checks) == tried + 1
    assert hooks == [WHAT, WHAT]
    assert await _states(env) == ["QUEUED", "QUEUED"]

    await discard_job(env.bot)

    assert await _states(env) == ["DISCARDED", "DONE"]
    assert ran == ["later"]
    lines = await _lines(env)
    assert any("| Discard job #" in line and "| Discarded" in line for line in lines)
    assert not any("refused for" in line for line in lines)
    assert len(await change_rows(env.db_path)) == 2


# ---------------------------------------------------------------------------
# A discard of a member's change before it started that asks a change of its own (#439, slice
# 4a, the owner's answer r1-2: every outcome of a season approval its member can no longer be told
# of is told in the review's channel, a Discard of the unstarted approval included)
# ---------------------------------------------------------------------------

def _discard_hooked(change_type: Any, hook: Any) -> Any:
    """*change_type* with *hook* as its discard hook, `ChangeType.on_discarded` (named by analogy
    with the refusal hook, `on_refused`)."""
    return dataclasses.replace(change_type, on_discarded=hook)


def _check_raising_when(holder: dict) -> Any:
    async def _check(_ctx):
        if holder["raise"]:
            raise RuntimeError("the check broke")
        return _api().Verdict.go()

    return _check


async def _stopped_at_its_check(env, n: int, holder: dict, meanwhile=None, **ask) -> None:
    """Ask for change *n*, then make its check raise as it starts, so the queue stops at it before
    it starts; *meanwhile* runs between the two."""
    holder["raise"] = False
    await _ask(env, payload={"n": n}, **ask)
    holder["raise"] = True
    if meanwhile is not None:
        await meanwhile()
    await run_queue(env.bot)
    assert await stopped_job(env.db_path) is not None


def _discard_lines(lines: list[str]) -> int:
    return sum("| Discard job #" in line and "| Discarded" in line for line in lines)


async def test_a_discard_hook_asks_its_follow_ons_in_the_discard_s_own_save(env):
    """A member's change stopped at its check before it started, which a league admin discards,
    whose type's discard hook (`on_discarded`, named by analogy with `on_refused`) returns a
    follow-on: the change ends DISCARDED with the Discard's line, and the follow-on is queued as the
    bot's for the same member, with a job numbered after the discarded change's, and runs. Where
    the Discard's save fails, it leaves neither the discard nor the follow-on: the stop stands."""
    api = _api()
    holder = {"raise": False}
    told: list[str] = []
    seen: list[Any] = []

    def _hook(ctx):
        seen.append(ctx)
        n = ctx.payload["n"]
        return (api.FollowOn("tell", {"n": n}, f"Telling of discard {n}"),)

    _queue(
        env,
        _discard_hooked(_type(steps=[_act("a", [])], check=_check_raising_when(holder)), _hook),
        _type("tell", steps=[_act("tell", told)]),
    )

    await _stopped_at_its_check(env, 1, holder)
    await discard_job(env.bot)

    rows = await change_rows(env.db_path)
    assert [(r["kind"], r["origin"], r["state"]) for r in rows] == [
        ("dummy", "MEMBER", "DISCARDED"), ("tell", "BOT", "DONE"),
    ]
    assert rows[1]["actor_id"] == MEMBER_ID
    assert rows[1]["what"] == "Telling of discard 1"
    assert json.loads(rows[1]["payload"]) == {"n": 1}
    discarded_jobs = await step_rows(env.db_path, rows[0]["id"])
    told_jobs = await step_rows(env.db_path, rows[1]["id"])
    assert [job["name"] for job in told_jobs] == ["tell"]
    assert told_jobs[0]["id"] > max(job["id"] for job in discarded_jobs)
    assert told == ["tell"]
    assert _discard_lines(await _lines(env)) == 1
    assert len(seen) == 1
    assert (seen[0].payload, seen[0].actor_id, seen[0].what) == ({"n": 1}, MEMBER_ID, WHAT)

    async with get_connection(env.db_path) as db:  # the save fails once the state is written
        await db.execute(
            "CREATE TRIGGER the_save_fails BEFORE INSERT ON queued_changes "
            "WHEN NEW.kind = 'tell' BEGIN SELECT RAISE(ABORT, 'the save fails'); END"
        )
        await db.commit()
    await _stopped_at_its_check(env, 2, holder)
    with contextlib.suppress(sqlite3.DatabaseError):
        await discard_job(env.bot)

    rows = await change_rows(env.db_path)
    assert [(r["kind"], r["state"]) for r in rows] == [
        ("dummy", "DISCARDED"), ("tell", "DONE"), ("dummy", "QUEUED"),
    ]
    assert (await stopped_job(env.db_path))["change_id"] == rows[2]["id"]
    assert _discard_lines(await _lines(env)) == 1


async def test_the_discard_hook_is_told_whether_the_reply_can_still_be_updated(env):
    """Discarded before it started: held and fresh, the reply can be updated; fourteen minutes
    on, or after a restart, it cannot. The hook is `on_discarded`, named by analogy with
    `on_refused`."""
    holder = {"raise": False}
    seen: list[bool] = []

    def _hook(ctx):
        seen.append(ctx.reply_updatable)
        return ()

    _queue(
        env,
        _discard_hooked(_type(steps=[_act("a", [])], check=_check_raising_when(holder)), _hook),
    )

    async def _restart() -> None:
        await restart_queue(env.bot)

    await _stopped_at_its_check(env, 1, holder)
    await discard_job(env.bot)
    await _stopped_at_its_check(env, 2, holder)
    env.clock.advance(minutes=14)
    await discard_job(env.bot)
    try:
        await _stopped_at_its_check(env, 3, holder, _restart)
        await discard_job(env.bot)
    finally:
        await maybe_await(env.bot.change_queue.stop())

    assert seen == [True, False, False]
    assert await _states(env) == ["DISCARDED", "DISCARDED", "DISCARDED"]


async def test_the_discard_hook_is_never_asked_for_a_bot_change_or_a_change_that_had_started(env):
    """A bot's change stopped at its check, whether its check raised or refused, and a member's
    change that had started and stopped at a job of its own: each discarded, and the hook
    (`on_discarded`, named by analogy with `on_refused`) asked for none of them. It is asked for a
    member's change discarded before it started."""
    api = _api()
    mode = {"check": "go"}
    failing: dict[str, Any] = {"fail": None}
    asked: list[int] = []

    async def _check(_ctx):
        if mode["check"] == "raise":
            raise RuntimeError("the check broke")
        if mode["check"] == "refuse":
            return api.Verdict.refuse("⚠️ Not now.", "not now")
        return api.Verdict.go()

    def _hook(ctx):
        asked.append(ctx.payload["n"])
        return ()

    _queue(env, _discard_hooked(_type(steps=[_fails_while(failing, "a")], check=_check), _hook))

    async def _stopped_then_discarded(n: int, check: str, **ask) -> None:
        mode["check"] = "go"
        await _ask(env, payload={"n": n}, **ask)
        mode["check"] = check
        await run_queue(env.bot)
        assert await stopped_job(env.db_path) is not None
        await discard_job(env.bot)

    await _stopped_then_discarded(1, "raise", origin=api.ChangeOrigin.BOT)
    await _stopped_then_discarded(2, "refuse", origin=api.ChangeOrigin.BOT)
    failing["fail"] = RuntimeError("boom")
    await _stopped_then_discarded(3, "go")
    failing["fail"] = None

    assert asked == []
    assert await _states(env) == ["DISCARDED", "DISCARDED", "DONE"]

    await _stopped_then_discarded(4, "raise")

    assert asked == [4]


async def test_a_change_type_without_a_discard_hook_is_discarded_as_before(env):
    """A change type declares no discard hook (`on_discarded`, named by analogy with
    `on_refused`) unless it is given one; a member's change of it discarded before it started ends
    DISCARDED as it always did, the reply updated where it can be, and asks no change of its own,
    whether or not the reply can still be updated."""
    api = _api()
    hook = next((f for f in dataclasses.fields(api.ChangeType) if f.name == "on_discarded"), None)
    assert hook is not None and hook.default is None
    holder = {"raise": False}
    ran: list[str] = []
    _queue(env, _type(steps=[_act("a", ran)], check=_check_raising_when(holder)))
    interaction = member_interaction(env.bot)

    await _stopped_at_its_check(env, 1, holder, interaction=interaction)
    await discard_job(env.bot)
    await _stopped_at_its_check(env, 2, holder)
    env.clock.advance(minutes=15)
    await discard_job(env.bot)

    assert updated_reply(interaction).endswith(
        f"⛔ {WHAT} was discarded by a league admin: nothing of it was done."
    )
    assert await _states(env) == ["DISCARDED", "DISCARDED"]
    assert _discard_lines(await _lines(env)) == 2
    assert ran == []


async def test_a_discard_hook_that_raises_is_logged_and_the_discard_goes_ahead_without_follow_ons(
    env, caplog,
):
    """A member's change stopped at its check before it started, whose discard hook
    (`on_discarded`, named by analogy with `on_refused`) raises as a league admin discards it.

    Unlike a refusal hook that raises (the test above it: nothing saved, the stop stands, and a
    Discard drops the change whole), the Discard goes ahead: the change ends DISCARDED with the
    Discard's line, no follow-on is asked, the hook's fault is logged on the host, and the change
    behind it runs. Discard is the queue's last way past a stop. A refusal hook that raises can
    leave its stop to it because a Discard does not ask that hook again; a discard hook that
    raised and so refused the Discard would raise again at every press, being pure, and leave the
    queue stopped with no way past."""
    holder = {"raise": False}
    ran: list[str] = []

    def _hook(_ctx):
        raise RuntimeError("the hook broke")

    _queue(
        env,
        _discard_hooked(_type(steps=[_act("a", ran)], check=_check_raising_when(holder)), _hook),
        _type("later", steps=[_act("later", ran)]),
    )

    await _ask(env, payload={"n": 1})
    await _ask(env, "later")
    holder["raise"] = True
    await run_queue(env.bot)
    assert (await stopped_job(env.db_path))["name"] == "a"

    presser = await discard_job(env.bot)

    assert await _states(env) == ["DISCARDED", "DONE"]
    assert ran == ["later"]
    assert len(await change_rows(env.db_path)) == 2
    assert _discard_lines(await _lines(env)) == 1
    assert "is discarded" in acknowledgement(presser)
    assert any(
        "the hook broke" in str(record.exc_info[1]) for record in _host_errors(caplog)
    )


@pytest.mark.parametrize(
    "error, words, kind",
    [
        pytest.param(sqlite3.OperationalError("database is locked"),
                     "the bot could not read or write its database", "OperationalError",
                     id="a database fault"),
        pytest.param(RuntimeError("boom"), "the bot hit an internal fault", "RuntimeError",
                     id="an unexpected fault"),
        pytest.param(aiohttp.ServerDisconnectedError("Server disconnected"),
                     "Discord could not be reached or did not answer", "ServerDisconnectedError",
                     id="a dropped connection"),
    ],
)
async def test_a_stop_notice_names_its_fault_in_plain_words_never_the_exception(
    env, error, words, kind,
):
    """A job faults, once on the database ("database is locked"), once on something nobody foresaw
    ("boom") and once on a connection to Discord that drops. The stop notice in the log channel names the kind of fault in plain words,
    "failed (the bot could not read or write its database)", "failed (the bot hit an internal
    fault)" or "failed (Discord could not be reached or did not answer)", and carries neither the exception's type nor its message; so does the line of a
    Retry that fails again."""
    api = _api()

    async def _boom(_ctx):
        raise error

    _queue(env, _type(steps=[api.Step("a", api.StepKind.ACT, _boom)]))

    await _ask(env)
    await run_queue(env.bot)

    job = await stopped_job(env.db_path)
    assert job is not None
    stop = STOPPED_AT.format(id=job["id"], job=WHAT, request=WHAT, asker=NAMED, fault=words)
    [notice] = [m.content for m in env.bot.log_channel.posted if m.content.startswith(stop)]
    assert kind not in notice and str(error) not in notice

    await retry_job(env.bot)

    retried = [m.content for m in env.bot.log_channel.posted
               if m.content.startswith(f"❌ Retry of job #{job['id']} ")]
    assert retried and f"failed ({words}). The queue stays stopped." in retried[-1]
    assert kind not in retried[-1] and str(error) not in retried[-1]


# ---------------------------------------------------------------------------
# A failure's notice: what a job's failure leaves, on its stop notice (#439, slice 6)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "notice, fault",
    [
        pytest.param("the old one stands", "Discord refused or failed a request from the bot; the old one stands",
                     id="with a notice"),
        pytest.param(None, "Discord refused or failed a request from the bot", id="with none"),
    ],
)
async def test_a_failure_s_notice_is_carried_on_the_stop_notice_and_a_failed_retry_s_line(
    env, notice, fault,
):
    """A job Discord refuses (Forbidden) raises its failure with a notice saying what it leaves,
    "the old one stands": the stop notice in the log channel reads "failed (Discord refused or
    failed a request from the bot; the old one stands)", and so does the line of a Retry that
    fails again. Raised with no notice, both read "(Discord refused or failed a request from the
    bot)", as before."""
    api = _api()
    refused = http_error(discord.Forbidden, status=403, text="Missing Access")

    async def _post(_ctx):
        extra = {} if notice is None else {"notice": notice}
        raise api.StepFailedOnDiscord("x", **extra) from refused

    _queue(env, _type(steps=[api.Step("post", api.StepKind.ACT, _post)]))

    await _ask(env)
    await run_queue(env.bot)

    job = await stopped_job(env.db_path)
    assert job is not None and job["name"] == "post"
    stop = STOPPED_AT.format(id=job["id"], job=WHAT, request=WHAT, asker=NAMED, fault=fault)
    assert [m for m in env.bot.log_channel.posted if m.content.startswith(stop)]

    await retry_job(env.bot)

    assert await stopped_job(env.db_path) is not None
    retried = [m.content for m in env.bot.log_channel.posted
               if m.content.startswith(f"❌ Retry of job #{job['id']} ")]
    assert retried and f"failed ({fault}). The queue stays stopped." in retried[-1]


async def test_a_notice_after_a_reason_that_is_a_sentence_follows_it_as_a_sentence(env):
    """A job fails with a reason of its own that is a whole sentence, "**Pro** has no channel set:
    set one, then press Retry.", and a notice saying what it leaves, "the old one stands". The
    stop notice reads "failed (**Pro** has no channel set: set one, then press Retry. The old one
    stands.)": the notice a sentence of its own, never "Retry.; the old one stands"."""
    api = _api()
    reason = "**Pro** has no channel set: set one, then press Retry."

    async def _post(_ctx):
        raise api.StepFailedOnDiscord(reason, notice="the old one stands")

    _queue(env, _type(steps=[api.Step("post", api.StepKind.ACT, _post)]))

    await _ask(env)
    await run_queue(env.bot)

    job = await stopped_job(env.db_path)
    assert job is not None and job["name"] == "post"
    fault = f"{reason} The old one stands."
    stop = STOPPED_AT.format(id=job["id"], job=WHAT, request=WHAT, asker=NAMED, fault=fault)
    posted = [m.content for m in env.bot.log_channel.posted]
    assert [m for m in posted if m.startswith(stop)], posted
    assert not [m for m in posted if "Retry.; " in m], posted


# ---------------------------------------------------------------------------
# What a failure leaves to be written, in the stop's own save (#439, slice 6b)
# ---------------------------------------------------------------------------


async def _step_marks(env) -> list[tuple[int, str | None]]:
    """The tries and last failure each job of the queue carries."""
    async with get_connection(env.db_path) as db:
        cursor = await db.execute("SELECT tries, last_failure FROM queued_change_steps ORDER BY id")
        return [(row["tries"], row["last_failure"]) for row in await cursor.fetchall()]


async def test_a_failure_s_record_is_written_in_the_save_that_marks_the_job_failed(env):
    """A job's step raises its failure carrying a record that writes a row. The queue stops at
    the job: the row is saved with the failure mark, and a second failed try, which runs the
    record again, leaves the one row (a record is safe to run twice) and marks the second try."""
    api = _api()

    async def _write(db):
        await db.execute(
            "INSERT INTO scratch (v) SELECT 'dropped' "
            "WHERE NOT EXISTS (SELECT 1 FROM scratch WHERE v = 'dropped')"
        )

    async def _post(_ctx):
        raise api.StepFailedOnDiscord("Discord refused", record=_write)

    _queue(env, _type(steps=[api.Step("post", api.StepKind.ACT, _post)]))

    await _ask(env)
    await run_queue(env.bot)

    job = await stopped_job(env.db_path)
    assert job is not None and job["name"] == "post"
    assert await _scratch(env) == ["dropped"]
    assert (await _step_marks(env))[0][0] == 1

    await _try_at(env, 1)

    assert await _scratch(env) == ["dropped"]
    assert (await _step_marks(env))[0][0] == 2
    assert await stopped_job(env.db_path) is not None


async def test_a_failure_s_record_that_raises_leaves_neither_its_row_nor_the_failure_mark(env):
    """As above, but the record writes its row and then raises. The save is rolled back: no row
    is left, and the job carries no failure mark, so the failure is recorded when the job is
    tried again. The worker's catch-all, which logs the fault, is the test runner's raise."""
    api = _api()

    async def _write(db):
        await db.execute("INSERT INTO scratch (v) VALUES ('dropped')")
        raise RuntimeError("the record could not be written")

    async def _post(_ctx):
        raise api.StepFailedOnDiscord("Discord refused", record=_write)

    _queue(env, _type(steps=[api.Step("post", api.StepKind.ACT, _post)]))

    await _ask(env)
    with pytest.raises(RuntimeError, match="could not be written"):
        await run_queue(env.bot)

    assert await _scratch(env) == []
    assert (await _step_marks(env))[0] == (0, None)
    assert await stopped_job(env.db_path) is None


async def test_a_job_whose_description_raises_is_named_by_its_change_s_words(env, caplog):
    """A job whose `describe` raises as the job stops the queue is named in the stop line by its
    change's own words, the stop standing as any other, and the fault is logged on the host."""
    api = _api()

    async def _boom(_ctx):
        raise RuntimeError("boom")

    async def _undescribable(_ctx):
        raise RuntimeError("the description broke")

    _queue(env, _type(steps=[api.Step("a", api.StepKind.ACT, _boom, describe=_undescribable)]))

    await _ask(env)
    with caplog.at_level(logging.ERROR):
        await run_queue(env.bot)

    job = await stopped_job(env.db_path)
    stop = STOPPED_AT.format(id=job["id"], job=WHAT, request=WHAT, asker=NAMED,
                             fault="the bot hit an internal fault")
    assert any(line.startswith(stop) for line in await _lines(env))
    assert any(str(r.exc_info[1]) == "the description broke" for r in _host_errors(caplog))


# ---------------------------------------------------------------------------
# A job that ends on a fault rather than stopping its lane (#439, slice 7)
# ---------------------------------------------------------------------------

def _ended_by(line: str) -> Any:
    """An `on_fault` marking its step failed with *line* as the step's only line."""
    api = _api()

    def _on_fault(_ctx, _error):
        return api.StepResult(result={"failed": True}, lines=(line,))

    return _on_fault


def _failed_or_fine(ctx) -> str:
    """An outcome saying whether any step of the change failed, read from its results."""
    return "❌ It failed." if any((s.result or {}).get("failed") for s in ctx.steps) else "✅ Fine."


async def test_a_step_that_ends_on_a_fault_is_marked_done_and_its_lane_goes_on(env):
    """A step with `on_fault` that raises is marked done with what `on_fault` returns: no stop
    notice, its line written, the change carrying on to its next step and its outcome reading the
    failed step's result, and the change asked behind it running."""
    api = _api()
    ran: list[str] = []

    async def _boom(_ctx):
        ran.append("a")
        raise RuntimeError("boom")

    ending = api.Step("a", api.StepKind.ACT, _boom, on_fault=_ended_by("❌ Step a ended."))
    _queue(
        env,
        _type(steps=[ending, _act("b", ran)], outcome=_failed_or_fine),
        _type("later", steps=[_act("later", ran)]),
    )
    interaction = member_interaction(env.bot)

    await _ask(env, interaction=interaction)
    await _ask(env, "later")
    await run_queue(env.bot)

    assert ran == ["a", "b", "later"]
    assert await _states(env) == ["DONE", "DONE"]
    assert await stopped_job(env.db_path) is None
    assert all(s["done_at"] for s in await step_rows(env.db_path))
    lines = await _lines(env)
    assert lines.count("❌ Step a ended.") == 1
    assert not any("The queue is stopped" in line for line in lines)
    assert not any(getattr(m, "view", None) for m in env.bot.log_channel.posted)
    assert updated_reply(interaction) == "❌ It failed."


async def test_a_step_whose_fault_hook_raises_stops_its_lane_on_its_own_fault(env, caplog):
    """A step with `on_fault` whose hook itself raises stops the queue at the job, as a step without
    one does: the stop line names the step's own fault (a refusal from Discord), not the hook's,
    the change asked behind it waits, and the hook's fault is logged on the host."""
    api = _api()
    ran: list[str] = []

    async def _refused(_ctx):
        ran.append("a")
        raise http_error(discord.Forbidden, status=403, text="Missing Access")

    def _hook_breaks(_ctx, _error):
        raise RuntimeError("the fault hook broke")

    _queue(
        env,
        _type(steps=[api.Step("a", api.StepKind.ACT, _refused, on_fault=_hook_breaks)]),
        _type("later", steps=[_act("later", ran)]),
    )

    await _ask(env)
    await _ask(env, "later")
    with caplog.at_level(logging.DEBUG):
        await run_queue(env.bot)

    assert ran == ["a"]
    assert (await stopped_job(env.db_path))["name"] == "a"
    assert (await _states(env))[1] == "QUEUED"
    [stop] = [line for line in await _lines(env) if "The queue is stopped at job #" in line]
    assert "(Discord refused or failed a request from the bot)" in stop
    assert any(
        r.exc_info and str(r.exc_info[1]) == "the fault hook broke" for r in caplog.records
    )


@pytest.mark.parametrize("fault_in", ["its run", "its audit entry"])
async def test_a_save_that_ends_on_a_fault_has_its_writes_rolled_back(env, monkeypatch, fault_in):
    """A `SAVE` step with `on_fault` that faults, in its own run or in the queue's write of its
    audit entry, keeps none of its writes, its audit entry or its own line: only its mark and
    `on_fault`'s line are saved."""
    from leaguebot.framework.services.queue import change_queue

    api = _api()

    async def _run(db, _ctx):
        await db.execute("INSERT INTO scratch (v) VALUES ('written')")
        if fault_in == "its run":
            raise RuntimeError("boom")
        return api.StepResult(
            audits=(api.AuditRecord("DUMMY_SET", {"v": None}, {"v": "written"}),),
            lines=("✅ Written.",),
        )

    if fault_in == "its audit entry":
        async def _no_audit(*_args, **_kwargs):
            raise sqlite3.OperationalError("disk I/O error")

        monkeypatch.setattr(change_queue, "record_change_on", _no_audit)

    ending = api.Step("a", api.StepKind.SAVE, _run, on_fault=_ended_by("❌ Nothing was written."))
    _queue(env, _type(steps=[ending], outcome=_failed_or_fine))

    await _ask(env)
    await run_queue(env.bot)

    assert await _scratch(env) == []
    async with get_connection(env.db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM audit_entries")
        assert (await cursor.fetchone())[0] == 0
    assert [bool(s["done_at"]) for s in await step_rows(env.db_path)] == [True]
    assert await _states(env) == ["DONE"]
    lines = await _lines(env)
    assert "❌ Nothing was written." in lines
    assert "✅ Written." not in lines
    assert await stopped_job(env.db_path) is None


async def test_a_check_fault_as_a_member_s_change_starts_ends_it_as_a_failure_where_its_type_says_so(
    env,
):
    """A check that raises as a member's change starts, where its type has `on_check_fault`, ends
    the change: the acknowledgement is updated with what `on_check_fault` returns, one failure line
    is written and no refusal line, and the lane goes on. A bot's change of the same type, a
    member's change of a type without it, and a member's change whose `on_check_fault` itself
    raises, still stop the lane."""
    api = _api()
    holder = {"raise": False}
    ran: list[str] = []
    told: list[tuple[str, str]] = []

    def _on_check_fault(what: str, payload: dict, error: BaseException) -> str:
        told.append((what, type(error).__name__))
        return f"❌ {what} could not be checked."

    def _hook_raising(what: str, payload: dict, error: BaseException) -> str:
        raise RuntimeError("the check-fault hook broke")

    checked = dataclasses.replace(
        _type("checked", steps=[_act("c", ran)], check=_check_raising_when(holder)),
        on_check_fault=_on_check_fault,
    )
    _queue(
        env,
        checked,
        _type("unhooked", steps=[_act("u", ran)], check=_check_raising_when(holder)),
        dataclasses.replace(
            _type("breaking", steps=[_act("b", ran)], check=_check_raising_when(holder)),
            on_check_fault=_hook_raising,
        ),
        _type("dummy", steps=[_act("a", ran)]),
    )
    interaction = member_interaction(env.bot)

    await _ask(env, "checked", interaction=interaction, what="`/checked`")
    await _ask(env, "dummy")
    holder["raise"] = True
    await run_queue(env.bot)

    assert await _states(env) == ["REFUSED", "DONE"]
    assert ran == ["a"]
    assert told == [("`/checked`", "RuntimeError")]
    assert updated_reply(interaction) == "❌ `/checked` could not be checked."
    lines = await _lines(env)
    assert [line for line in lines if line.startswith("❌ `/checked` failed for ")] == [
        f"❌ `/checked` failed for {NAMED} — the bot hit an internal fault. The details are in the host's log."
    ]
    assert not any(line.startswith("⛔") for line in lines)
    assert await stopped_job(env.db_path) is None

    holder["raise"] = False
    await _ask(env, "checked", payload={"n": 2}, origin=api.ChangeOrigin.BOT, what="`/checked`")
    holder["raise"] = True
    await run_queue(env.bot)

    assert (await stopped_job(env.db_path))["name"] == "c"
    await discard_job(env.bot)

    holder["raise"] = False
    await _ask(env, "unhooked", what="`/unhooked`")
    holder["raise"] = True
    await run_queue(env.bot)

    assert (await stopped_job(env.db_path))["name"] == "u"
    await discard_job(env.bot)

    holder["raise"] = False
    await _ask(env, "breaking", what="`/breaking`")
    holder["raise"] = True
    await run_queue(env.bot)

    assert (await stopped_job(env.db_path))["name"] == "b"
    assert ran == ["a"]


async def test_a_step_cannot_both_end_on_a_fault_and_be_undiscardable(env):
    """A job that ends on a fault never stops its lane, so it can never be offered for a discard:
    a step carrying both is refused when its type is registered."""
    api = _api()

    async def _never(_ctx):
        return "a round would never run"

    step = api.Step(
        "a", api.StepKind.ACT, _act("a", []).run,
        on_fault=_ended_by("❌ Ended."), undiscardable=_never,
    )
    queue = _queue(env)

    with pytest.raises(ValueError):
        queue.register(_type(steps=[step]))


# ---------------------------------------------------------------------------
# The catch-up after a restart: what is asked meanwhile waits (#440)
# ---------------------------------------------------------------------------

async def _yield_to_the_loop(times: int = 20) -> None:
    for _ in range(times):
        await asyncio.sleep(0)


@pytest.mark.parametrize(
    "asked_by", ["member", "event", "member, another ahead"],
    ids=["a member's request", "a Discord event", "a member's request with another ahead of it"],
)
async def test_a_request_during_the_sweep_waits_until_the_sweep_has_asked_its_own(env, asked_by):
    """The bot has restarted and holds its queue. The catch-up asks a first change, then, while it
    is mid-way, a member presses a button (or Discord reports a member leaving, the bot's own
    change, or a league admin approves a season's placements, which asks the review's take-down
    ahead of the approval in one save) from outside the catch-up; the catch-up then asks a second
    change. Nothing of the member's (or the event's) is saved while the catch-up runs, the
    take-down included; once it ends, it is saved after both the catch-up's changes on the lane,
    and its call returns its id."""
    import contextvars

    from leaguebot.framework.services.queue.change_types import Ahead

    queue = _queue(
        env, _type(steps=[_act("a", [])]), _type("dummy.ahead", steps=[_act("b", [])]),
    )
    queue.hold()
    outside = contextvars.copy_context()

    async with queue.sweeping():
        first = await _ask(env, payload={"asked": "catch-up 1"}, origin=_api().ChangeOrigin.BOT)
        if asked_by == "member":
            pressed = _ask(env, payload={"asked": "press"})
        elif asked_by == "event":
            pressed = _ask(env, payload={"asked": "press"}, origin=_api().ChangeOrigin.BOT)
        else:
            pressed = queue.ask_after(
                Ahead("dummy.ahead", {"asked": "take-down"}, "the take-down"),
                "dummy", {"asked": "press"},
                interaction=member_interaction(env.bot), what=WHAT, refusal_what=WHAT,
            )
        waiting = asyncio.create_task(pressed, context=outside)
        await _yield_to_the_loop()
        assert not waiting.done()
        second = await _ask(env, payload={"asked": "catch-up 2"}, origin=_api().ChangeOrigin.BOT)
        await _yield_to_the_loop()
        assert not waiting.done()
        assert [row["id"] for row in await change_rows(env.db_path)] == [first, second]

    asked = await asyncio.wait_for(waiting, timeout=5)

    rows = await change_rows(env.db_path)
    assert rows[-1]["id"] == asked
    expected = ["catch-up 1", "catch-up 2", "press"]
    if asked_by == "member, another ahead":
        expected.insert(2, "take-down")
    assert [json.loads(row["payload"])["asked"] for row in rows] == expected
    assert [row["id"] for row in rows][:2] == [first, second]


async def test_a_held_member_s_interaction_is_deferred_while_it_waits(env):
    """The bot has restarted and holds its queue; a member presses a button before the catch-up
    ends, then presses it again. Before each press waits, it is deferred, privately and thinking,
    so Discord shows them "thinking…" (a button or a form too, not a slash command alone) and its
    three seconds do not lapse; nothing else is sent. Once the
    catch-up ends, one press is acknowledged as under way and the other refused as a repeat, each
    through a follow-up seen by them alone, never a first response, and only one change is saved."""
    queue = _queue(env, _type(steps=[_act("a", [])]))
    queue.hold()
    presses = [member_interaction(env.bot), member_interaction(env.bot)]

    waiting = [asyncio.create_task(_ask(env, interaction=press)) for press in presses]
    await _yield_to_the_loop()

    assert not any(task.done() for task in waiting)
    for press in presses:
        [deferred] = press.response.defer.await_args_list
        assert deferred.kwargs.get("ephemeral") is True
        assert deferred.kwargs.get("thinking") is True
        assert press.response.send_message.await_count == 0
        assert press.followup.send.await_count == 0

    async with queue.sweeping():
        pass
    await asyncio.wait_for(asyncio.gather(*waiting), timeout=5)

    replies = []
    for press in presses:
        assert press.response.send_message.await_count == 0
        [sent] = press.followup.send.await_args_list
        assert sent.kwargs.get("ephemeral") is True
        replies.append(sent.args[0] if sent.args else sent.kwargs.get("content"))
    refusal = (
        f"⚠️ {DOING} has already been asked for and has not started yet, "
        "so it was not asked for again."
    )
    assert sorted(_acknowledges(reply) for reply in replies) == [False, True]
    assert refusal in replies
    assert len(await change_rows(env.db_path)) == 1


@pytest.mark.parametrize(
    ("state", "waits", "defers"),
    [
        ("held", True, True),
        ("held, answered", True, False),
        ("never held", False, False),
        ("released", False, False),
        ("inside the sweep", False, False),
    ],
    ids=[
        "held, not yet answered", "held, already answered", "never held", "released already",
        "asked inside the sweep",
    ],
)
async def test_a_command_answered_off_the_queue_waits_out_the_hold(env, state, waits, defers):
    """A command answered off the queue (`/bot pack`, say) asks the queue whether to wait. While
    the bot holds its queue for the catch-up after a restart, the call does not return until the
    catch-up ends, then says it waited; an interaction not yet answered is deferred first, privately
    and thinking, and one already answered is left as it is. On a queue never held, one released
    already, or a call made by the catch-up itself, it says at once that it did not wait, and
    defers nothing."""
    queue = _queue(env)
    press = member_interaction(env.bot)
    if state == "held, answered":
        await press.response.send_message("a form")
        press.response.send_message.reset_mock()
    if state != "never held":
        queue.hold()
    if state == "released":
        queue.release()

    if state == "inside the sweep":
        async with queue.sweeping():
            waited = await asyncio.wait_for(queue.wait_out_the_hold(press), timeout=5)
    else:
        waiting = asyncio.create_task(queue.wait_out_the_hold(press))
        await _yield_to_the_loop()
        assert waiting.done() is not waits
        if waits:
            async with queue.sweeping():
                pass
        waited = await asyncio.wait_for(waiting, timeout=5)

    assert waited is waits
    if defers:
        [deferred] = press.response.defer.await_args_list
        assert deferred.kwargs.get("ephemeral") is True
        assert deferred.kwargs.get("thinking") is True
    else:
        assert press.response.defer.await_count == 0
    assert press.response.send_message.await_count == 0
    assert press.followup.send.await_count == 0


# ---------------------------------------------------------------------------
# Standing still while a restore is staged (#826)
# ---------------------------------------------------------------------------

#: The reason the queue is stood still with, as restore staging gives it.
STOOD = "⛔ A restore is waiting: the bot takes nothing until it is restarted."
#: The reason restore staging stands the queue still with while it waits and copies, before it
#: restates it as `STOOD` (owner, 2026-12-14).
PREPARING = "⛔ A restore is being prepared: try again in a minute."


def _job_in_hand(api, ran: list) -> tuple[Any, asyncio.Event, asyncio.Event]:
    """A change type "first" whose one job says it is running, then waits to be let end, then
    records "first" in *ran*; with the two events: running, and may end."""
    running, may_end = asyncio.Event(), asyncio.Event()

    async def _slow(_ctx):
        running.set()
        await may_end.wait()
        ran.append("first")
        return api.StepResult()

    return _type("first", steps=[api.Step("f", api.StepKind.ACT, _slow)]), running, may_end


async def test_standing_still_waits_for_the_job_in_hand_and_runs_no_other(env):
    """A restore is being staged while the worker runs a job of one change, a second change
    waiting behind it on the lane. Standing still does not return until that job ends, then says
    the queue is still; the second change is never started."""
    api = _api()
    ran: list[str] = []
    first, running, may_end = _job_in_hand(api, ran)
    queue = _queue(env, first, _type(steps=[_act("a", ran)]))
    await _ask(env, "first", origin=api.ChangeOrigin.BOT)
    await _ask(env, origin=api.ChangeOrigin.BOT)

    await maybe_await(queue.start())
    try:
        await asyncio.wait_for(running.wait(), 5)
        standing = asyncio.create_task(queue.stand_still(STOOD, limit=5))
        await _yield_to_the_loop()
        assert not standing.done()

        may_end.set()
        assert await asyncio.wait_for(standing, 5) is True
        await _yield_to_the_loop()
        await asyncio.sleep(0.05)

        assert ran == ["first"]
        assert (await _states(env))[1] == "QUEUED"
    finally:
        may_end.set()
        queue.resume()
        await maybe_await(queue.stop())


async def test_standing_still_gives_up_after_its_limit(env):
    """The job in hand does not end within the limit: standing still gives up and says the queue
    is not still, and the job is not cut off. Once the queue is resumed the job ends and its change
    is done."""
    api = _api()
    ran: list[str] = []
    first, running, may_end = _job_in_hand(api, ran)
    queue = _queue(env, first)
    await _ask(env, "first", origin=api.ChangeOrigin.BOT)

    await maybe_await(queue.start())
    try:
        await asyncio.wait_for(running.wait(), 5)
        assert await asyncio.wait_for(queue.stand_still(STOOD, limit=0.01), 5) is False
        assert ran == []

        queue.resume()
        may_end.set()

        async def _done() -> bool:
            return await _states(env) == ["DONE"]

        await _eventually(_done)
    finally:
        may_end.set()
        await maybe_await(queue.stop())
    assert ran == ["first"]


async def test_an_event_s_ask_while_standing_still_is_held_and_acted_on_at_resume(env):
    """While the queue stands still, Discord reports an event and the bot asks its change, with no
    member's interaction. Nothing is saved and the call waits; once the queue is resumed the change
    is saved, the call returns its id, and it runs."""
    api = _api()
    ran: list[str] = []
    queue = _queue(env, _type(steps=[_act("a", ran)]))
    assert await asyncio.wait_for(queue.stand_still(STOOD, limit=5), 5) is True

    asking = asyncio.create_task(_ask(env, origin=api.ChangeOrigin.BOT))
    await _yield_to_the_loop()
    assert not asking.done()
    assert await change_rows(env.db_path) == []

    queue.resume()
    asked = await asyncio.wait_for(asking, 5)
    await run_queue(env.bot)

    assert [row["id"] for row in await change_rows(env.db_path)] == [asked]
    assert ran == ["a"]


async def test_a_typed_message_s_ask_while_standing_still_is_dropped_and_logged_on_the_host(
    env, caplog
):
    """While the queue stands still, a member's typed message (a change declaring the channel it
    answers in) is asked for. It is dropped at once: nothing is saved, even once the queue is
    resumed, the channel is not left waiting, the log channel says nothing, and the host log
    names what was dropped."""
    caplog.set_level(logging.INFO, logger="leaguebot.framework.services.queue")
    ran: list[str] = []
    typed = dataclasses.replace(
        _type(steps=[_act("a", ran)]), turn_channel=lambda payload: payload["channel_id"]
    )
    queue = _queue(env, typed)
    assert await asyncio.wait_for(queue.stand_still(STOOD, limit=5), 5) is True

    asked = await asyncio.wait_for(
        queue.ask("dummy", {"channel_id": 31}, actor=member(), what=WHAT), 5
    )

    assert asked is None
    assert 31 not in queue.held_turn_channels()
    queue.resume()
    await run_queue(env.bot)
    assert await change_rows(env.db_path) == []
    assert ran == []
    assert await _lines(env) == []
    assert any(
        WHAT in r.getMessage() for r in caplog.records
        if r.name.startswith("leaguebot.framework.services.queue")
    )


async def test_a_member_s_ask_while_standing_still_is_refused_with_the_reason_and_recorded(env):
    """While the queue stands still, saying a restore is being prepared, a member's request
    admitted just before reaches the queue with its interaction. It is refused at once with that
    reason, seen by the member alone, and one refusal line gives it in the log channel. The reason
    is then restated as a restore waiting, and the next member's request is refused with the new
    reason, its line giving it too. Nothing is saved, even once the queue is resumed."""
    ran: list[str] = []
    queue = _queue(env, _type(steps=[_act("a", ran)]))
    assert await asyncio.wait_for(queue.stand_still(PREPARING, limit=5), 5) is True
    interaction = member_interaction(env.bot)

    asked = await asyncio.wait_for(_ask(env, interaction=interaction), 5)

    assert asked is None
    assert acknowledgement(interaction) == PREPARING
    queue.restate(STOOD)
    later = member_interaction(env.bot)
    assert await asyncio.wait_for(_ask(env, interaction=later), 5) is None
    assert acknowledgement(later) == STOOD
    queue.resume()
    await run_queue(env.bot)
    assert await change_rows(env.db_path) == []
    assert ran == []
    first, second = await _lines(env)
    assert first.startswith(f"⛔ {WHAT} refused for {NAMED} — ")
    assert "restore is being prepared" in first
    assert second.startswith(f"⛔ {WHAT} refused for {NAMED} — ")
    assert "restore is waiting" in second


@pytest.mark.parametrize("asked_by", ["member", "event"])
async def test_an_ask_past_the_hold_meets_the_flag_under_the_asking_lock(env, asked_by):
    """A request is past the hold and its check is running when the queue stands still; the check
    then passes. A member's request is refused with the standstill's reason and nothing is saved;
    an event's waits, is saved only once the queue is resumed, its check run again, and runs."""
    api = _api()
    ran: list[str] = []
    checks: list[str] = []
    checking, may_answer = asyncio.Event(), asyncio.Event()

    async def _check(_ctx):
        checks.append("checked")
        checking.set()
        await may_answer.wait()
        return api.Verdict.go()

    queue = _queue(env, _type(steps=[_act("a", ran)], check=_check))
    interaction = member_interaction(env.bot)
    if asked_by == "member":
        asking = asyncio.create_task(_ask(env, interaction=interaction))
    else:
        asking = asyncio.create_task(_ask(env, origin=api.ChangeOrigin.BOT))
    await asyncio.wait_for(checking.wait(), 5)

    assert await asyncio.wait_for(queue.stand_still(STOOD, limit=5), 5) is True
    may_answer.set()
    await _yield_to_the_loop()
    assert await change_rows(env.db_path) == []

    if asked_by == "member":
        assert await asyncio.wait_for(asking, 5) is None
        assert acknowledgement(interaction) == STOOD
        queue.resume()
        await run_queue(env.bot)
        assert await change_rows(env.db_path) == []
        assert ran == []
    else:
        assert not asking.done()
        queue.resume()
        assert await asyncio.wait_for(asking, 5) is not None
        assert checks == ["checked", "checked"]
        await run_queue(env.bot)
        assert ran == ["a"]


async def test_a_queue_resumed_runs_what_waited(env):
    """A change is saved, then the queue stands still before the worker starts: the worker starts
    nothing. Once the queue is resumed the worker runs the change."""
    api = _api()
    ran: list[str] = []
    queue = _queue(env, _type(steps=[_act("a", ran)]))
    await _ask(env, origin=api.ChangeOrigin.BOT)
    assert await asyncio.wait_for(queue.stand_still(STOOD, limit=5), 5) is True

    await maybe_await(queue.start())
    try:
        await _yield_to_the_loop()
        await asyncio.sleep(0.05)
        assert ran == []
        assert await _states(env) == ["QUEUED"]

        queue.resume()

        async def _done() -> bool:
            return await _states(env) == ["DONE"]

        await _eventually(_done)
    finally:
        await maybe_await(queue.stop())
    assert ran == ["a"]


async def test_resuming_leaves_the_start_up_hold_in_place(env):
    """The queue is held for the start-up sweep, then stood still and resumed before the sweep
    ends. An event's request still waits for the sweep, and is saved once it ends."""
    api = _api()
    queue = _queue(env, _type(steps=[_act("a", [])]))
    queue.hold()
    assert await asyncio.wait_for(queue.stand_still(STOOD, limit=5), 5) is True
    queue.resume()

    asking = asyncio.create_task(_ask(env, origin=api.ChangeOrigin.BOT))
    await _yield_to_the_loop()
    assert not asking.done()
    assert await change_rows(env.db_path) == []

    async with queue.sweeping():
        pass
    asked = await asyncio.wait_for(asking, 5)
    assert [row["id"] for row in await change_rows(env.db_path)] == [asked]


@pytest.mark.parametrize(("outcome", "final", "apart"), [
    pytest.param("✅ Done.", f"✅ Done.\n{NOTE}", [], id="a reply with room for the note"),
    pytest.param("✅ " + "a" * 1975, "✅ " + "a" * 1975, [NOTE], id="a reply with no room"),
])
async def test_a_note_added_to_a_reply_is_kept_when_its_change_updates_it_again(
    env, outcome, final, apart,
):
    """A member's change on a channel's lane asks for a second change and is then stopped at its
    next job; the second, on the league's lane, is done while it is stopped and has a note for the
    member's reply. The stopped job is retried and goes through. The reply's final update holds
    the outcome and the note, once; where the two no longer fit one message, the note comes in a
    private message of its own, once ([IMG-PST-040])."""
    api = _api()
    held = {"fail": api.StepFailedOnDiscord("Missing Access")}

    async def _ask_for_more(db, _ctx):
        return api.StepResult(follow_ons=(api.FollowOn("other", {}, "Doing more"),))

    async def _post(_ctx):
        if held["fail"] is not None:
            raise held["fail"]
        return api.StepResult()

    _queue(
        env,
        dataclasses.replace(
            _type(steps=[api.Step("a", api.StepKind.SAVE, _ask_for_more),
                         api.Step("post", api.StepKind.ACT, _post)], outcome=outcome),
            lane=lambda _payload: "channel:7"),
        dataclasses.replace(_type("other", steps=[_act("o", [])]),
                            tell_origin=lambda _ctx: NOTE),
    )
    interaction = member_interaction(env.bot)
    await _ask(env, interaction=interaction)
    await run_queue(env.bot)
    assert await _states(env) == ["RUNNING", "DONE"]

    held["fail"] = None
    await retry_job(env.bot)

    assert await _states(env) == ["DONE", "DONE"]
    edits = [call.kwargs["content"] for call in interaction.edit_original_response.await_args_list]
    stopped = edits[0]
    assert "is stopped at job #" in stopped
    assert edits == [stopped, f"{stopped}\n{NOTE}", final]
    assert _sent_apart(interaction) == apart
