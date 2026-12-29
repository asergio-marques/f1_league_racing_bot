"""What a posting job's pictures said, where its post stops the queue (#1178).

A picture can come back with notices, such as a substituted font, or not be drawn at all. The job
hands the queue what each said (`StepResult.drawn`, or its stop's `carried_by`), and the queue
tells the log channel, once, whatever then becomes of the post: refused, sent but not recorded,
discarded, or no longer due. `docs/design/architecture.md`, "How a change is carried out", designs
it. The change types are dummies on a database built by the migrations, with "now" pinned, and a
real `OutputRouter` whose log channel records what it is sent.
"""
from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import aiohttp
import discord
import pytest

from leaguebot.framework.db.database import run_migrations
from leaguebot.framework.models.change import (
    LEAGUE_LANE,
    RESULT_DRAWN,
    RESULT_NOTICES,
    RESULT_PICTURES,
    DrawnKept,
    DrawnNotices,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.framework.services.queue.change_types import ChangeType, Step, drawn_notices_in
from tests.support.change_queue import (
    MEMBER_ID,
    Clock,
    acknowledgement,
    attach_queue,
    change_rows,
    discard_job,
    http_error,
    league_double,
    maybe_await,
    member_interaction,
    queued_log_lines,
    refuse_the_job,
    restart_queue,
    retry_job,
    run_queue,
    seed_server,
    stopped_job,
    tier_member,
    updated_reply,
)
from tests.support.drawn_notices import GROUPED_NOTICE, NOTICE, logged_block, not_posted

NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)
WHAT = "`/dummy`"
#: What opens every line of the job.
OPENING = f"`Admin` (<@{MEMBER_ID}>) | {WHAT} | "

DRIVERS = "standings — Pro drivers"
TEAMS = "standings — Pro teams"
#: Why the teams' picture could not be drawn, and why the drivers' could not, in finished words.
WHY = "the template has no rows; correct the standings template"
OTHER_WHY = "the template has no title; correct the title of the template"
#: What the log says of a picture drawn without its flags, and of one posted as text.
FLAGLESS = f"{OPENING}The drivers' standings were drawn without their flags"
AS_TEXT = f"{OPENING}The teams' standings were posted as text: {WHY}"

#: The kinds of fault the tests stop a job with, as a stop names them.
REFUSED = "Discord refused or failed a request from the bot"
NOT_RECORDED = "the bot could not read or write its database"
UNREACHED = "Discord could not be reached or did not answer"

NOT_DRAWN = f"the picture could not be drawn ({WHY})"
TEXT_REFUSED = "and the text sent in its place was refused too"
TEXT_NOT_RECORDED = "and the text sent in its place could not be recorded"
TEXT_UNCONFIRMED = "and Discord did not confirm the text sent in its place"
NOT_TAKEN = "Discord did not take the picture"
TEXT_NEXT = "it was posting the picture, and a further try posts the text instead"
DRAWN_AGAIN = "it was posting the picture, and a further try draws it again"


# ---------------------------------------------------------------------------
# The league, and a job that posts pictures
# ---------------------------------------------------------------------------


@pytest.fixture
async def env(tmp_path):
    db_path = str(tmp_path / "queue.db")
    await run_migrations(db_path)
    await seed_server(db_path)
    return SimpleNamespace(db_path=db_path, bot=league_double(db_path), clock=Clock(NOW),
                           listed=None)


def _type(env, *steps: Any, kind: str = "dummy", lane: str = LEAGUE_LANE,
          overtakes: bool = False) -> Any:
    """A change type running *steps* in order on *lane*. The pictures its outcome lists in the
    reply are noted as `env.listed`, for the "dummy" kind."""

    async def _go(_ctx):
        return Verdict.go()

    def _outcome(ctx):
        if kind == "dummy":
            env.listed = drawn_notices_in(ctx.steps)
        return "✅ Done."

    return ChangeType(
        kind=kind,
        opening=tuple(PlannedStep(step.name) for step in steps),
        steps={step.name: step for step in steps},
        check=_go,
        key=lambda _payload: kind,
        doing=lambda _payload: "Doing the dummy thing",
        outcome=_outcome,
        lane=lambda _payload: lane,
        overtakes_a_stop=overtakes,
    )


def _queue(env, *types: Any) -> Any:
    return attach_queue(env.bot, env.db_path, now=env.clock, types=types)


async def _ask(env, kind: str = "dummy", *, interaction: Any = None) -> Any:
    return await env.bot.change_queue.ask(
        kind, {}, interaction=interaction or member_interaction(env.bot),
        what=WHAT, refusal_what=WHAT,
    )


def _refusal(reason: str = "the post was refused", notice: str | None = None) -> StepFailedOnDiscord:
    """The stop a job raises where Discord refuses its post, with *notice*, a clause of its own."""
    stop = StepFailedOnDiscord(reason, notice=notice)
    stop.__cause__ = http_error(discord.Forbidden, status=403, text="Missing Access")
    return stop


def _posting(*tries: tuple[Any, Any], **step: Any) -> Any:
    """A job that posts pictures: each try, the last one repeated, is what its pictures said (a
    `DrawnKept`, or None where the try stops before it has anything to say) and what it raises,
    None where the post reaches Discord."""
    left = list(tries)

    async def _run(_ctx):
        said, error = left.pop(0) if len(left) > 1 else left[0]
        if error is not None:
            raise error if said is None else said.carried_by(error)
        return StepResult(
            result={RESULT_PICTURES: [
                {RESULT_DRAWN: each.label, RESULT_NOTICES: list(each.notices)}
                for each in said.pictures
            ]},
            lines=said.lines, linked=said.linked, drawn=said,
        )

    return Step("post", step.pop("kind", StepKind.ACT), _run, **step)


def _said(text: str) -> DrawnKept:
    """The drivers' standings drawn with a notice and without their flags, and the teams' that
    could not be drawn, *text* being what became of the text sent in their place."""
    return DrawnKept(
        lines=(OPENING + logged_block(DRIVERS), FLAGLESS, AS_TEXT),
        pictures=(DrawnNotices(DRIVERS, GROUPED_NOTICE),),
        linked=0,
        missed=(not_posted(TEAMS, why=WHY, text=text, line=2),),
    )


def _missing(why: str | None, text: str) -> DrawnKept:
    """One picture, the teams' standings, never posted, for the reason *why*."""
    return DrawnKept(missed=(not_posted(TEAMS, why=why, text=text),))


async def _times_told(env, words: str) -> int:
    """How many messages of the log channel, sent or still waiting to be, hold *words*."""
    told = list(env.bot.log_channel.sent) + await queued_log_lines(env.db_path)
    return sum(words in line for line in told)


async def _assert_told_once(env, *, why: str = WHY) -> None:
    """The notice, the flags left out and the reason *why* are in the log channel once each,
    nothing there says that a picture was posted as text, and the reply lists the notice once,
    linked to the message holding it."""
    assert await _times_told(env, NOTICE) == 1
    assert await _times_told(env, FLAGLESS.removeprefix(OPENING)) == 1
    assert await _times_told(env, why) == 1
    assert await _times_told(env, "posted as text") == 0
    held = next(n for n, line in enumerate(env.bot.log_channel.sent, 1) if NOTICE in line)
    assert env.listed == (
        DrawnNotices(DRIVERS, GROUPED_NOTICE, link=f"https://discord.test/{held}"),
    )


async def _stop_told(env, job_id: int) -> str:
    """The stop notice of job *job_id*."""
    [notice] = [line for line in env.bot.log_channel.sent
                if line.startswith(f"❌ The queue is stopped at job #{job_id}:")]
    return notice


async def _eventually(predicate: Any) -> None:
    """Wait, on the event loop, until *predicate()* (awaited) is true, failing after five seconds."""
    async def _poll() -> None:
        while not await predicate():
            await asyncio.sleep(0.01)

    await asyncio.wait_for(_poll(), 5)


# ---------------------------------------------------------------------------
# A post discarded, or no longer due
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("stopped", ["refused", "not recorded"])
@pytest.mark.xfail(strict=True, reason="#1178: a discarded post's notices are never told")
async def test_a_discarded_post_s_notices_reach_the_log_and_the_reply_once(env, stopped):
    """A job draws the drivers' standings with a notice and without their flags, and cannot draw
    the teams', whose text it sends. Discord refuses the post, or the bot cannot record it, and
    a league admin discards the job."""
    unrecorded = stopped == "not recorded"
    said = (_said("sent"), None) if unrecorded else (_said("refused"), _refusal())
    _queue(env, _type(env, _posting(said)))
    if unrecorded:
        await refuse_the_job(env.db_path, "dummy", "post", True)

    await _ask(env)
    await run_queue(env.bot)
    job = await stopped_job(env.db_path)
    assert job is not None
    await discard_job(env.bot)

    assert await _times_told(env, f"| Discard job #{job['id']} | Discarded") == 1
    # The stop notice gave the reason, so the Discard does not.
    assert WHY in await _stop_told(env, job["id"])
    await _assert_told_once(env)


@pytest.mark.parametrize("case", [
    "at the retry", "while being recorded", "its stop notice never landed", "its message gone",
])
@pytest.mark.xfail(strict=True, reason="#1178: the notices of a post no longer due are never told")
async def test_a_stopped_post_no_longer_due_still_tells_its_picture_s_notices(env, case):
    """A job draws one picture with a notice and cannot draw another. It ends without its post:
    refused, and no longer due at the bot's next try; sent on its first try, and no longer due as
    it is being recorded; refused while the log channel takes no stop notice, and no longer due at
    the next try; or refused as it edits a message, which is gone by the next try."""
    asked: list[bool] = []
    recording = case == "while being recorded"

    async def _still_due(_ctx):
        asked.append(True)
        return case == "its message gone" or len(asked) == 1

    async def _record(_db, _ctx, _result):
        raise AssertionError("a post no longer due is not recorded")

    gone = http_error(discord.NotFound, status=404, text="Unknown Message")
    tries = [(_said("sent"), None)] if recording else [(_said("refused"), _refusal()), (None, gone)]
    _queue(env, _type(env, _posting(
        *tries, still_due=_still_due, record=_record if recording else None,
        kind=StepKind.EDIT if case == "its message gone" else StepKind.ACT,
    )))
    if case == "its stop notice never landed":
        env.bot.log_channel.fails = http_error(discord.Forbidden, status=403, text="Missing Access")

    await _ask(env)
    await run_queue(env.bot)
    if not recording:
        assert await stopped_job(env.db_path) is not None
        env.bot.log_channel.fails = None
        env.clock.advance(minutes=1)
        await run_queue(env.bot)

    assert [row["state"] for row in await change_rows(env.db_path)] == ["DONE"]
    await _assert_told_once(env)


@pytest.mark.parametrize("told_by", ["the Discard", "a Retry", "the Discard, once it changed"])
@pytest.mark.xfail(
    strict=True, reason="#1178: a reason no stop notice gave is not told by the Discard")
async def test_a_discard_tells_a_reason_that_first_arose_on_a_silent_try(env, told_by):
    """A job draws its picture on every try. Discord does not take the first; the picture cannot
    be drawn on a later try, the bot's own, which writes nothing, and the job is discarded. The
    second time that later try is a Retry, whose own line gives the reason; the third time a try
    of the bot's own after that Retry fails for another reason."""
    tries = [(_missing(None, "redrawn"), _refusal()), (_missing(WHY, "refused"), _refusal())]
    if told_by == "the Discard, once it changed":
        tries.append((_missing(OTHER_WHY, "refused"), _refusal()))
    _queue(env, _type(env, _posting(*tries)))
    await _ask(env)
    await run_queue(env.bot)

    if told_by != "the Discard":
        await retry_job(env.bot)
        assert await _times_told(env, WHY) == 1
    if told_by != "a Retry":
        env.clock.advance(minutes=1)
        await run_queue(env.bot)
    latest = OTHER_WHY if told_by == "the Discard, once it changed" else WHY
    assert await _times_told(env, latest) == (1 if told_by == "a Retry" else 0)
    await discard_job(env.bot)

    assert await _times_told(env, latest) == 1
    assert await _times_told(env, WHY) == 1
    assert await _times_told(env, "posted as text") == 0


# ---------------------------------------------------------------------------
# What a stop says of a picture that was not posted
# ---------------------------------------------------------------------------

#: Each case's tries, the first told by the stop notice and the second by the line of the Retry
#: that fails: why the picture could not be drawn (None where Discord did not take it), what became
#: of its text, the kind of fault that stops the try, and the words added after it. "posted" is a
#: picture that went out, and "early" a try that stops before it has sent anything.
_STOPS: dict[str, list[tuple[str | None, str, str, str]]] = {
    "not drawn, text refused": [
        (WHY, "refused", REFUSED, f"; {NOT_DRAWN}, {TEXT_REFUSED}"),
        (WHY, "sent", NOT_RECORDED, f"; {NOT_DRAWN}, {TEXT_NOT_RECORDED}"),
    ],
    "not drawn, text not recorded": [
        (WHY, "sent", NOT_RECORDED, f"; {NOT_DRAWN}, {TEXT_NOT_RECORDED}"),
        (WHY, "refused", REFUSED, f"; {NOT_DRAWN}, {TEXT_REFUSED}"),
    ],
    "text not confirmed": [
        (WHY, "unconfirmed", UNREACHED, f"; {NOT_DRAWN}, {TEXT_UNCONFIRMED}"),
        (None, "unconfirmed", UNREACHED, f"; {NOT_TAKEN}, {TEXT_UNCONFIRMED}"),
    ],
    "not taken, text on the next try": [
        (None, "next", REFUSED, f"; {TEXT_NEXT}"),
        (None, "refused", REFUSED, f"; {NOT_TAKEN}, {TEXT_REFUSED}"),
    ],
    "not taken, text in the same try": [
        (None, "refused", REFUSED, f"; {NOT_TAKEN}, {TEXT_REFUSED}"),
        (None, "sent", NOT_RECORDED, f"; {NOT_TAKEN}, {TEXT_NOT_RECORDED}"),
    ],
    "not taken, drawn again on every try": [
        (None, "redrawn", REFUSED, f"; {DRAWN_AGAIN}"),
        (None, "redrawn", REFUSED, f"; {DRAWN_AGAIN}"),
    ],
    "not drawn, no text ever stands for it": [
        (WHY, "none", NOT_RECORDED, f"; {NOT_DRAWN}"),
        (WHY, "none", NOT_RECORDED, f"; {NOT_DRAWN}"),
    ],
    "posted, not recorded": [
        ("posted", "", NOT_RECORDED, ""),
        ("posted", "", NOT_RECORDED, ""),
    ],
    "a retry stopped before the text": [
        (WHY, "sent", NOT_RECORDED, f"; {NOT_DRAWN}, {TEXT_NOT_RECORDED}"),
        ("early", "", REFUSED, f"; {NOT_DRAWN}, {TEXT_NOT_RECORDED}"),
    ],
}


_UNWORDED = pytest.mark.xfail(
    strict=True, reason="#1178: a stop does not say why the picture failed or what its text became")


@pytest.mark.parametrize("case", [
    case if case == "posted, not recorded" else pytest.param(case, marks=_UNWORDED, id=case)
    for case in _STOPS
])
async def test_a_stop_says_why_the_picture_failed_and_what_became_of_its_text(env, case):
    """A job posting one picture stops the queue, and a Retry of it fails too."""
    tries = _STOPS[case]

    def _try(why: str | None, text: str, fault: str) -> tuple[Any, Any]:
        error = None if fault == NOT_RECORDED else _refusal()
        if error is not None and fault == UNREACHED:
            error.__cause__ = aiohttp.ServerDisconnectedError()
        if why == "early":
            return None, error
        if why == "posted":
            return DrawnKept(lines=(OPENING + logged_block(TEAMS),), linked=0,
                             pictures=(DrawnNotices(TEAMS, GROUPED_NOTICE),)), error
        return _missing(why, text), error

    _queue(env, _type(env, _posting(*(_try(*each[:3]) for each in tries))))
    # Only a try whose post reaches Discord has anything to save, and none can be saved here.
    await refuse_the_job(env.db_path, "dummy", "post", True)

    await _ask(env)
    await run_queue(env.bot)
    job = await stopped_job(env.db_path)
    assert job is not None
    _why, _text, fault, added = tries[0]
    assert f" failed ({fault}{added}). The bot tries again" in await _stop_told(env, job["id"])

    await retry_job(env.bot)
    [retried] = [line for line in env.bot.log_channel.sent
                 if line.startswith(f"❌ Retry of job #{job['id']} ")]
    _why, _text, fault, added = tries[1]
    assert f" failed ({fault}{added}). The queue stays stopped." in retried


@pytest.mark.parametrize("cause, stop", [
    pytest.param(
        True, f"({REFUSED}; {NOT_DRAWN}, {TEXT_REFUSED}; the old one stands)", id="after a kind of fault"),
    pytest.param(
        False,
        f"(**Pro** has no channel set. The picture could not be drawn ({WHY}), {TEXT_REFUSED}. "
        "The old one stands.)",
        id="after a sentence"),
])
@pytest.mark.xfail(strict=True, reason="#1178: a stop does not say why the picture failed")
async def test_a_stop_s_words_on_its_picture_come_before_the_job_s_own_clause(env, cause, stop):
    """A picture cannot be drawn and its text is refused, by a job that adds a clause of its own,
    "the old one stands", after a kind of fault or after a reason that is a sentence."""
    error = _refusal("**Pro** has no channel set.", notice="the old one stands")
    if not cause:
        error.__cause__ = None
    _queue(env, _type(env, _posting((_missing(WHY, "refused"), error))))

    await _ask(env)
    await run_queue(env.bot)

    job = await stopped_job(env.db_path)
    assert job is not None
    assert stop in await _stop_told(env, job["id"])


@pytest.mark.xfail(strict=True, reason="#1178: a stop does not say why the pictures failed")
async def test_a_stop_names_each_of_two_pictures_that_could_not_be_drawn(env):
    """One job can draw neither the drivers' standings nor the teams', each for its own reason.
    Discord does not confirm the drivers' text, and refuses the teams'. The stop notice names each
    picture by its championship, with why it could not be drawn and what became of its own text."""
    said = DrawnKept(missed=(not_posted(DRIVERS, why=OTHER_WHY, text="unconfirmed"),
                             not_posted(TEAMS, why=WHY, text="refused")))
    _queue(env, _type(env, _posting((said, _refusal()))))

    await _ask(env)
    await run_queue(env.bot)

    job = await stopped_job(env.db_path)
    assert job is not None
    notice = await _stop_told(env, job["id"])
    assert (notice.index(DRIVERS) < notice.index(OTHER_WHY) < notice.index(TEXT_UNCONFIRMED)
            < notice.index(TEAMS) < notice.index(WHY) < notice.index(TEXT_REFUSED))


@pytest.mark.parametrize("posted_at, added", [
    pytest.param("the next try", f"{NOT_TAKEN}, {TEXT_REFUSED}", id="at a later try"),
    pytest.param("a restart", TEXT_NEXT, id="as the bot starts again"),
])
@pytest.mark.xfail(strict=True, reason="#1178: a stop does not say what became of the text")
async def test_a_stop_notice_posted_late_says_what_is_true_by_then(env, posted_at, added):
    """Discord takes neither a job's picture nor its stop notice. The notice is posted at the bot's
    next try, on which the text is refused too, or as the bot starts again, the text untried."""
    _queue(env, _type(env, _posting(
        (_missing(None, "next"), _refusal()), (_missing(None, "refused"), _refusal()))))
    env.bot.log_channel.fails = http_error(discord.Forbidden, status=403, text="Missing Access")
    await _ask(env)
    await run_queue(env.bot)
    env.bot.log_channel.fails = None

    if posted_at == "a restart":
        await restart_queue(env.bot)
        await maybe_await(env.bot.change_queue.stop())
    else:
        env.clock.now = NOW + timedelta(minutes=1)
        await run_queue(env.bot)

    job = await stopped_job(env.db_path)
    assert job is not None
    assert f" failed ({REFUSED}; {added}). " in await _stop_told(env, job["id"])


# ---------------------------------------------------------------------------
# A Discard while something else goes on
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason="#1178: a discarded post's notices are never told")
async def test_a_discard_does_not_hold_up_another_lane_while_it_tells_the_log(env):
    """A stopped post with a notice is discarded while the bot runs, and the log channel is slow
    to take the notice. A request on a conversation's lane is made meanwhile: it is acknowledged
    and saved at once. The discarded job's reply waits for the notice and links to it."""
    held, release = asyncio.Event(), asyncio.Event()
    send = env.bot.log_channel.send.side_effect

    async def _slow(content: str = "", **kwargs: Any) -> Any:
        if NOTICE in content:
            held.set()
            await release.wait()
        return await send(content, **kwargs)

    env.bot.log_channel.send.side_effect = _slow

    async def _nothing(_ctx):
        return StepResult()

    _queue(env, _type(env, _posting((_said("refused"), _refusal()))),
           _type(env, Step("turn", StepKind.ACT, _nothing), kind="turn", lane="channel:7"))
    await restart_queue(env.bot)
    asked, elsewhere = member_interaction(env.bot), member_interaction(env.bot)
    await _ask(env, interaction=asked)

    async def _notice_landed() -> bool:
        job = await stopped_job(env.db_path)
        return job is not None and job["notice_message_id"] is not None

    async def _done() -> bool:
        return "✅ Done." in updated_reply(asked)

    await _eventually(_notice_landed)
    pressing = asyncio.create_task(discard_job(env.bot, run=False))
    try:
        await asyncio.wait_for(held.wait(), 5)
        assert await asyncio.wait_for(_ask(env, "turn", interaction=elsewhere), 5) is not None
        assert acknowledgement(elsewhere).startswith("⏳")
        assert not await _done()
    finally:
        release.set()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(pressing, 5)
    await _eventually(_done)

    await _assert_told_once(env)


async def test_a_discard_pressed_while_a_repair_runs_past_the_stop_is_answered_at_once(env):
    """The queue is stopped at a job, and a setting that repairs the bot is in the middle of its
    own job, past the stop, when a league admin discards the stopped job: the press is answered
    before the repair is done, and both changes end."""
    entered, release = asyncio.Event(), asyncio.Event()

    async def _repairing(_ctx):
        entered.set()
        await release.wait()
        return StepResult()

    async def _refused(_ctx):
        raise _refusal()

    _queue(env, _type(env, Step("post", StepKind.ACT, _refused)),
           _type(env, Step("repair", StepKind.ACT, _repairing), kind="repair", overtakes=True))
    await _ask(env)
    await run_queue(env.bot)
    job = await stopped_job(env.db_path)
    assert job is not None
    await _ask(env, "repair")
    repairing = asyncio.create_task(run_queue(env.bot))
    await asyncio.wait_for(entered.wait(), 5)
    admin = member_interaction(env.bot, user=tier_member("admin"))
    admin.message.id = job["notice_message_id"]

    async def _answered() -> bool:
        return admin.response.is_done()

    pressing = asyncio.create_task(
        env.bot.change_queue.discard(job["notice_message_id"], admin))
    try:
        await _eventually(_answered)
        assert not repairing.done()
    finally:
        release.set()
        await asyncio.wait_for(asyncio.gather(pressing, repairing), 5)
    await run_queue(env.bot)

    assert [row["state"] for row in await change_rows(env.db_path)] == ["DONE", "DONE"]
    assert await _times_told(env, f"| Discard job #{job['id']} | Discarded") == 1
