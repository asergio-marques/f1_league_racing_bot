"""`/test-mode advance` — firing a season's next scheduled event by hand.

Issue #208. Advance is how a maintainer rehearses a whole season in an afternoon: it asks the
scheduler what would fire next and fires it now, one event at a time.

**It fires what a live season would fire, and nothing else.** The candidate comes from the
scheduler's own queued jobs, so a module that is switched off contributes nothing and advance
cannot post output a real season would not have posted. That is the module-output rule reached
from the test-mode side.

**Each phase cancels the job it just fired by hand.** Otherwise the real job stays queued and
fires again later — posting the same forecast, or opening a second submission channel for a
round already submitted. It is taken down by its round and kind, before the kind's own step runs,
whether the step came from the job store or from database state.
`test_advance_runs_the_kinds_own_step` holds it.

**Each kind's step is its module's.** Advance runs the step its module signed up for the entry's
kind on the bot's `advance_steps`, which the builder makes, as the scheduler runs the handler signed
up for a job's kind; the reply, the log line and the change asked are the module's.

**An unhandled error in a phase is reported, not raised.** The maintainer is stepping through a
season and needs to know which round failed; an exception escaping into the interaction handler
would tell them only that the command failed, with the season half-advanced and no indication
where. The report is the standard failure reply and one failure line in the log channel, each
naming the phase, the division and the round (#482).

**Result submission refuses while one is already open**, and names *which* review is standing.
A round awaiting appeal verdicts has had its report verdicts settled already, so always saying
"penalty review" would send a maintainer to a review that is finished — the message reads the
round's actual status instead.

**Nothing left to advance is an answer, not a failure**, and it names the command that ends the
season — which is the thing a maintainer reaching the end of the queue actually wants next.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from contextlib import ExitStack, contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# Aliased on import: pytest tries to collect any module-level name starting with `Test`
# as a test class, and warns that it cannot because the cog has an `__init__`.
from leaguebot.core.cogs.test_mode_cog import TestModeCog as _Cog
from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.framework.models.change import ChangeOrigin
from leaguebot.core.models.round import Round, RoundFormat
from tests.support.undecorate import undecorate

SERVER_ID = 12308
SEASON_ID = 1
DIVISION_ID = 11
ROUND_ID = 5

#: The kinds of a forecast's change and of the clean-up a day after the round.
FORECAST = "weather.forecast"
FORECAST_CLEAN_UP = "weather.forecast.clean_up"

#: The kinds of the four check-in steps, asked of the change queue by name as a forecast's is.
CHECK_IN_CALL = "attendance.check_in.call"
CHECK_IN_LAST_NOTICE = "attendance.check_in.last_notice"
CHECK_IN_DEADLINE = "attendance.check_in.deadline"
CHECK_IN_CLEAN_UP = "attendance.check_in.clean_up"

#: The check-in runners advance called before #439, stubbed while they exist.
_CHECK_IN_RUNNERS = ("run_rsvp_notice", "run_rsvp_last_notice", "run_rsvp_deadline", "run_rsvp_cleanup")


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------



async def _make_db(tmp_path, *, round_format: str = "NORMAL", results: bool = False) -> str:
    """The league's database: Division 1's round 3 at Silverstone, of *round_format*, the results
    module on where *results* is, and off otherwise."""
    db_path = os.path.join(str(tmp_path), "advance.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id, test_mode_active) "
            "VALUES (?, 900, 100, 101, 1)",
            (SERVER_ID,),
        )
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status) "
            "VALUES (?, 1, '2026-01-01', 'ACTIVE')",
            (SEASON_ID,),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (?, ?, 'Division 1', 1, 555)",
            (DIVISION_ID, SEASON_ID),
        )
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at) VALUES (?, ?, 3, ?, 'Silverstone Circuit', '2026-06-01T00:00:00+00:00')",
            (ROUND_ID, DIVISION_ID, round_format),
        )
        if results:
            await db.execute(
                "INSERT INTO results_module_config (id, module_enabled) VALUES (1, 1)"
            )
        await db.commit()
    return db_path


#: The kind of the job each step of a round is armed under, by its phase number, as each module
#: maps its own: a mystery round's notice is armed as `weather_p1`, as its Phase 1 would be.
KIND_OF_PHASE = {
    0: "weather_p1", 1: "weather_p1", 2: "weather_p2", 3: "weather_p3", 4: "results",
    5: "rsvp_notice", 6: "rsvp_last_notice", 7: "rsvp_deadline", 8: "cleanup", 9: "rsvp_cleanup",
}


def _entry(phase_number: int, *, job_id: str | None = "weather_p1_r5"):
    return {
        "phase_number": phase_number,
        "kind": KIND_OF_PHASE[phase_number],
        "round_id": ROUND_ID,
        "round_number": 3,
        "division_name": "Division 1",
        "track_name": "Silverstone Circuit",
        "job_id": job_id,
    }


def _make_cog(db_path: str, *, test_mode: bool = True) -> _Cog:
    bot = MagicMock()
    bot.db_path = db_path
    bot.config_service = MagicMock()
    bot.config_service.get_league_server_id = AsyncMock(return_value=SERVER_ID)
    bot.config_service.get_server_config = AsyncMock(
        return_value=SimpleNamespace(test_mode_active=test_mode)
    )
    bot.scheduler_service = MagicMock()
    bot.round_jobs = MagicMock()
    bot.output_router = MagicMock()
    bot.output_router.post_log = AsyncMock(return_value=None)
    bot.change_queue = MagicMock()
    bot.change_queue.ask = AsyncMock(return_value=1)
    # A reply lent to the queue is sent through it, as the queue sends it: a private follow-up.
    bot.change_queue.lend_reply = MagicMock(
        side_effect=lambda interaction: SimpleNamespace(interaction=interaction))

    async def _send_lent(reply, text):
        await reply.interaction.followup.send(text, ephemeral=True)

    bot.change_queue.send_lent = AsyncMock(side_effect=_send_lent)
    # The bot's own advance steps, made as the builder makes them, for `_advancing` to sign each
    # kind's step up on.
    from leaguebot.core.services.test_mode import test_mode_service

    bot.advance_steps = test_mode_service.AdvanceSteps()

    cog = _Cog.__new__(_Cog)
    cog.bot = bot
    return cog


def _interaction():
    interaction = MagicMock()
    interaction.command.qualified_name = "test-mode advance"
    interaction.guild_id = SERVER_ID
    interaction.user = MagicMock()
    interaction.user.id = 77
    interaction.user.display_name = "Maintainer"
    interaction.response = MagicMock()
    interaction.response.send_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock()
    return interaction


def _failure_lines(cog) -> list[str]:
    """Every failure line written to the log channel."""
    return [
        str(call.args[0])
        for call in cog.bot.output_router.post_log.await_args_list
        if str(call.args[0]).startswith("❌")
    ]


def _assert_failure_recorded(cog, interaction, phase: str) -> None:
    """The maintainer got the standard failure reply and the log channel one failure line,
    each naming *phase*, the division and the round, the line the kind of fault too (#482).

    The step is named exactly as advance names it, "at <step> for Division 1, Round 3", so a
    module's step that words its name differently fails here. *phase* may carry the division and
    the round already (a weather phase adds its track after them)."""
    named = phase if " for Division 1, Round 3" in phase else f"{phase} for Division 1, Round 3"
    replied = _replied(interaction)
    assert "stopped on a fault in the bot" in replied
    assert "internal error" not in replied
    assert "Check the bot logs" not in replied
    assert f"at {named}" in replied
    lines = _failure_lines(cog)
    assert len(lines) == 1
    line = lines[0]
    assert "`/test-mode advance`" in line
    assert "failed for `Maintainer` (<@77>) — the bot hit an internal fault." in line
    assert "RuntimeError" not in line
    assert f"at {named}" in line


def _replied(interaction) -> str:
    return "\n".join(
        str(call.args[0])
        for call in interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
        if call.args
    )


def _log_lines(cog) -> list[str]:
    """Every line written to the log channel."""
    return [str(call.args[0]) for call in cog.bot.output_router.post_log.await_args_list]


def _asked(cog) -> list[tuple[str, dict, str | None, ChangeOrigin]]:
    """Each change advance asked of the change queue: its kind, its payload, its `what` (the
    text of the queue's lines about it in the log channel) and its origin, the member's where
    none is given, as `ChangeQueue.ask` takes it."""
    return [
        (
            call.args[0],
            call.args[1] if len(call.args) > 1 else call.kwargs["payload"],
            call.kwargs.get("what"),
            call.kwargs.get("origin", ChangeOrigin.MEMBER),
        )
        for call in cog.bot.change_queue.ask.await_args_list
    ]


def _forecast_asked(phase: int, what: str) -> tuple[str, dict, str, ChangeOrigin]:
    """The `weather.forecast` of *phase* of round 3 of Division 1 (0 its mystery notice), asked
    as the bot's under *what*, as advance asks it today."""
    payload = {"round_id": ROUND_ID, "phase": phase, "division_name": "Division 1",
               "round_number": 3}
    return FORECAST, payload, what, ChangeOrigin.BOT


@contextmanager
def _advancing(bot, entry, *, passed=None, sign_up: bool = True):
    """Advance's next step is *entry* and the steps it passes over *passed* (none by default),
    wherever advance reads them: the cog while it picks the step, `test_mode_service` once the
    one service function does. With *sign_up*, every kind's step is signed up for *bot* as the
    builder signs them up (`register_scheduler_callbacks`), each module's step then answering."""
    from leaguebot.__main__ import register_scheduler_callbacks
    from leaguebot.core.cogs import test_mode_cog
    from leaguebot.core.services.test_mode import test_mode_service

    reads = {
        "get_next_pending_phase": AsyncMock(return_value=entry),
        "get_passed_over_steps": AsyncMock(return_value=list(passed or [])),
    }
    with ExitStack() as stack:
        if sign_up:
            register_scheduler_callbacks(bot)
        for module in (test_mode_cog, test_mode_service):
            for name, read in reads.items():
                if hasattr(module, name):
                    stack.enter_context(patch.object(module, name, new=read))
        yield reads


async def _advance(cog, interaction, entry, *, passed=None, sign_up: bool = True, **patches):
    """Run advance with *entry* next and every phase service stubbed, each kind's step signed up
    as the builder signs it up (`_advancing`). A weather step has no runner to stub: advance asks
    the change queue for it (#439). Nor, once the check-in steps are asked of the queue too, has
    a check-in step: the check-in runners are stubbed only while the attendance module still has
    them, so that a test asserting an ask fails on the runner's call rather than on a post."""
    from leaguebot.attendance.services.check_in import rsvp_service

    defaults = {
        f"leaguebot.attendance.services.check_in.rsvp_service.{name}": AsyncMock(return_value=None)
        for name in _CHECK_IN_RUNNERS
        if hasattr(rsvp_service, name)
    }
    defaults.update(patches)

    with ExitStack() as stack:
        mocks = {}
        for target, mock in defaults.items():
            stack.enter_context(patch(target, new=mock))
            mocks[target.rsplit(".", 1)[1]] = mock
        stack.enter_context(_advancing(cog.bot, entry, passed=passed, sign_up=sign_up))
        await undecorate(_Cog.advance)(cog, interaction)
    return mocks


# ---------------------------------------------------------------------------
# The gate and the empty queue
# ---------------------------------------------------------------------------


async def test_advance_is_refused_outside_test_mode(tmp_path):
    """It fires a season's events by hand, which is not something to do to a live league."""
    cog = _make_cog(await _make_db(tmp_path), test_mode=False)
    interaction = _interaction()

    await _advance(cog, interaction, _entry(1))

    assert "Test mode is not active" in _replied(interaction)
    assert "/test-mode toggle" in _replied(interaction)


async def test_a_refused_advance_does_no_heavy_work(tmp_path):
    """The check runs before the defer, so it costs nothing at all."""
    cog = _make_cog(await _make_db(tmp_path), test_mode=False)
    interaction = _interaction()

    await _advance(cog, interaction, _entry(1))

    interaction.response.defer.assert_not_awaited()


async def test_an_empty_queue_says_so_and_names_what_comes_next(tmp_path):
    """Reaching the end of the queue is the point of the exercise, and the maintainer's
    next step is ending the season."""
    cog = _make_cog(await _make_db(tmp_path))
    interaction = _interaction()

    await _advance(cog, interaction, None)

    replied = _replied(interaction)
    assert "nothing left to advance" in replied
    assert "/season complete" in replied


# ---------------------------------------------------------------------------
# Each kind's own step
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("job_id", ["queued_job", None], ids=["from-the-job-store", "from-state"])
@pytest.mark.parametrize(
    "phase_number",
    sorted(KIND_OF_PHASE),
    ids=lambda n: "mystery-notice-weather_p1" if n == 0 else f"{n}-{KIND_OF_PHASE[n]}",
)
async def test_advance_runs_the_kinds_own_step(tmp_path, monkeypatch, phase_number, job_id):
    """Round 3 of Division 1's step of each kind is next (its job queued, or found from database
    state), a mystery round's notice among them under the `weather_p1` it is armed as, and a
    stand-in step is signed up for that kind alone, on the bot's own advance steps. Advance takes
    the round's job of that kind
    down, then runs that step once, handed the entry and the command's reply as lent to the change
    queue, for the change the step asks to add its picture's notices to; it sends the step's reply to the
    maintainer and writes the step's fields to the log channel under the success line, and asks
    nothing of the change queue itself. A notice found from database state whose job is still
    queued is taken down so, and cannot post a second time (#426)."""
    from leaguebot.core.services.test_mode.test_mode_service import AdvanceOutcome, AdvanceSteps

    kind = KIND_OF_PHASE[phase_number]
    cog = _make_cog(await _make_db(tmp_path))
    interaction = _interaction()
    order: list[str] = []
    handed: list[tuple] = []
    cog.bot.round_jobs.cancel_round = MagicMock(
        side_effect=lambda *_a, **_k: order.append("cancel")
    )

    async def step(entry, lent):
        handed.append((entry, lent.interaction))
        order.append("step")
        return AdvanceOutcome.asked(f"⏩ {kind} is on the change queue.", f"  phase: {kind}")

    stand_in = AsyncMock(side_effect=step)
    cog.bot.advance_steps = AdvanceSteps()
    cog.bot.advance_steps.register_step(kind, stand_in)
    entry = _entry(phase_number, job_id=job_id)

    await _advance(cog, interaction, entry, sign_up=False)

    stand_in.assert_awaited_once()
    assert handed == [(entry, interaction)]
    cog.bot.round_jobs.cancel_round.assert_called_once_with(
        ROUND_ID, only=frozenset({kind})
    )
    cog.bot.scheduler_service.cancel_job.assert_not_called()
    assert order == ["cancel", "step"]
    assert _asked(cog) == []
    assert _replied(interaction) == f"⏩ {kind} is on the change queue."
    assert _log_lines(cog) == [
        f"`Maintainer` (<@77>) | /test-mode advance | Success\n  phase: {kind}"
    ]


async def test_advance_reports_a_kind_with_no_step_signed_up(tmp_path, monkeypatch):
    """Round 3 of Division 1's Phase 2 is next, and the bot's advance steps hold none for
    `weather_p2`.
    Advance raises nothing: the maintainer gets the standard failure reply and the log channel
    one failure line, each naming the kind, the division and the round, and nothing is asked of
    the change queue."""
    from leaguebot.core.services.test_mode.test_mode_service import AdvanceSteps

    cog = _make_cog(await _make_db(tmp_path))
    interaction = _interaction()
    interaction.client = cog.bot
    cog.bot.advance_steps = AdvanceSteps()

    await _advance(cog, interaction, _entry(2), sign_up=False)

    assert _asked(cog) == []
    replied = _replied(interaction)
    assert "stopped on a fault in the bot" in replied
    [line] = _failure_lines(cog)
    for text in ("weather_p2", "Division 1", "Round 3"):
        assert text in replied and text in line


# ---------------------------------------------------------------------------
# The mystery notice
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("phase_number", [
    pytest.param(0, id="as the notice"),
    pytest.param(1, id="as its weather_p1"),
])
async def test_a_mystery_notice_is_posted(tmp_path, phase_number):
    """Round 3 of Division 1 is a mystery round whose notice is next, its entry the notice (0)
    or its `weather_p1` job (1). Advance asks the change queue for its notice (a
    `weather.forecast` of phase 0 for the round) and says it is on the queue; the cog itself
    posts nothing. Weather's `weather_p1` step decides the notice by the round's format, as its
    timer does."""
    cog = _make_cog(await _make_db(tmp_path, round_format="MYSTERY"))
    interaction = _interaction()

    await _advance(cog, interaction, _entry(phase_number))

    assert _asked(cog) == [
        _forecast_asked(0, "posting the mystery round notice of round 3 in **Division 1**")
    ]
    assert _replied(interaction) == (
        "🔮 The **Mystery Round notice** for **Division 1** — **Round 3** is on the change "
        "queue: it goes to the division forecast channel as soon as the queue reaches it."
    )


async def test_a_posted_mystery_notice_is_recorded(tmp_path):
    """The notice is posted to the league, so the rehearsal records it as every other phase is
    recorded: one success line naming the maintainer and what was posted, for which round, the
    round given by its number alone as every other advance line gives it (#482, #593)."""
    cog = _make_cog(await _make_db(tmp_path, round_format="MYSTERY"))

    await _advance(cog, _interaction(), _entry(0))

    assert _log_lines(cog) == [
        "`Maintainer` (<@77>) | /test-mode advance | Success\n"
        "  phase: Mystery Round notice\n"
        "  division: Division 1\n"
        "  round: 3"
    ]


async def test_a_failing_mystery_notice_is_reported_not_raised(tmp_path):
    """The change queue cannot save the notice's ask. The maintainer is stepping through a season and needs to know which round failed: the
    standard failure reply and one failure line name the notice, the division and the round
    (#482)."""
    db_path = await _make_db(tmp_path, round_format="MYSTERY")
    cog = _make_cog(db_path)
    interaction = _interaction()
    interaction.client = cog.bot

    cog.bot.change_queue.ask = AsyncMock(side_effect=RuntimeError("API down"))

    await _advance(cog, interaction, _entry(0))

    _assert_failure_recorded(cog, interaction, "the Mystery Round notice")


async def test_a_failing_notice_is_not_marked_done(tmp_path):
    """The change queue cannot save the notice's ask: it did not happen, and marking it would
    skip the round on the next advance. The cog marks nothing; the notice's draw does."""
    db_path = await _make_db(tmp_path, round_format="MYSTERY")
    cog = _make_cog(db_path)
    cog.bot.change_queue.ask = AsyncMock(side_effect=RuntimeError("API down"))

    await _advance(cog, _interaction(), _entry(0))

    cog.bot.change_queue.ask.assert_awaited_once()
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT phase1_done FROM rounds WHERE id = ?", (ROUND_ID,)
        )
        assert (await cursor.fetchone())["phase1_done"] == 0


# ---------------------------------------------------------------------------
# Result submission
# ---------------------------------------------------------------------------



async def test_advancing_a_round_start_replies_on_the_change_queue(tmp_path):
    """Round 3 of Division 1's result submission (4) is next, none open. Advance asks the change
    queue for `results.submission.open` of the round and replies that it is on the change queue,
    naming the division and the round, as a weather step's reply does; it starts no submission
    job of its own. The results module is on, so the round's start opens its submission."""
    cog = _make_cog(await _make_db(tmp_path, results=True))
    interaction = _interaction()

    await _advance(cog, interaction, _entry(4))

    assert _asked(cog) == [(
        "results.submission.open", {"round_id": ROUND_ID},
        "opening round 3's results submission in Division 1", ChangeOrigin.BOT,
    )]
    assert _replied(interaction) == (
        "⏩ The result submission of **Division 1** — **Round 3** (**Silverstone Circuit**) is "
        "on the change queue: its submission channel appears as soon as the queue reaches it."
    )


async def test_an_opened_submission_is_recorded_as_asked_of_the_queue(tmp_path):
    """Advance's line names the division and the round, and never says the results were
    submitted: the submission is opened, not done (#482). Nor does it say the submission has
    started: it is asked of the change queue, as the reply says, and names its phase so. The round
    is given by its number alone, as every other advance line gives it (#593). The results module
    is on, so the round's start opens its submission."""
    cog = _make_cog(await _make_db(tmp_path, results=True))

    await _advance(cog, _interaction(), _entry(4))

    assert _log_lines(cog) == [
        "`Maintainer` (<@77>) | /test-mode advance | Success\n"
        "  phase: result submission (on the change queue)\n"
        "  division: Division 1\n"
        "  round: 3"
    ]


async def test_a_failing_round_start_is_reported_not_raised(tmp_path):
    """Round 3 of Division 1's result submission (4) is next, none open, and the change queue
    cannot save its ask. The standard failure reply and one failure line name the round start,
    the division and the round (#482)."""
    cog = _make_cog(await _make_db(tmp_path))
    interaction = _interaction()
    interaction.client = cog.bot
    cog.bot.change_queue.ask = AsyncMock(side_effect=RuntimeError("x"))

    await _advance(cog, interaction, _entry(4))

    _assert_failure_recorded(cog, interaction, "the round start")


async def _open_submission(db_path: str, status: str) -> None:
    """Round 3's submission channel stands open, the round in *status*."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO round_submission_channels (round_id, channel_id, created_at, closed) "
            "VALUES (?, 700, '2026-06-01T12:00:00', 0)",
            (ROUND_ID,),
        )
        await db.execute("UPDATE rounds SET status = ? WHERE id = ?", (status, ROUND_ID))
        await db.commit()


def _assert_refused(cog, interaction, reply: str) -> None:
    """The maintainer got *reply* alone, and the log channel holds one refusal line naming them,
    `/test-mode advance` and the reply's reason, and no success line."""
    assert _replied(interaction) == reply
    reason = reply.removeprefix("⏸️").strip()
    assert _log_lines(cog) == [
        f"⛔ `/test-mode advance` refused for `Maintainer` (<@77>) — {reason}"
    ]


async def _noop(kind: str, key: int) -> None:
    return None


async def test_the_round_s_real_results_job_is_cancelled_before_the_wizard_opens(tmp_path):
    """A weather-enabled season carries a real future-dated results job; left armed it
    would open a second submission channel after advance had already opened one.

    Against core's round jobs over a real scheduler, with the job armed by the production path:
    advance once cancelled `results_r{round_id}`, an ID no job has ever had, and a double on
    `cancel_job` held that as correct (issue #139). Only this round's results job goes —
    another round's, and this round's forecasts, stay queued.
    """
    from tests.support.round_jobs import round_jobs_over
    from leaguebot.framework.services.jobs.scheduler import SchedulerService

    db_path = await _make_db(tmp_path)
    cog = _make_cog(db_path)
    service = SchedulerService(str(tmp_path / "jobs.db"), report=AsyncMock())
    try:
        round_jobs = round_jobs_over(service, db_path)
        service.start()
        later = datetime.now(timezone.utc) + timedelta(days=3)
        rounds = [
            Round(
                id=round_id, division_id=DIVISION_ID, round_number=number,
                format=RoundFormat.NORMAL, track_name="Silverstone Circuit",
                scheduled_at=later,
            )
            for round_id, number in ((ROUND_ID, 3), (ROUND_ID + 1, 4))
        ]
        from leaguebot.core.models.round import RoundLead

        submission = RoundLead(kind="results", offset=timedelta(0), label="Result submission",
                               run_at_once=True, left_to_advance=True)
        for rnd in rounds:
            round_jobs.arm_leads(rnd, (submission,), 1, 1, datetime.now(timezone.utc))
        weather_job = f"weather_p3_s1_d1_r3_id{ROUND_ID}"
        service._scheduler.add_job(
            _noop, "date", run_date=later, id=weather_job,
            kwargs={"kind": "weather_p3", "key": ROUND_ID},
        )
        cog.bot.round_jobs = round_jobs

        await _advance(cog, _interaction(), _entry(4, job_id=None))

        assert sorted(job.id for job in service._scheduler.get_jobs()) == sorted(
            [f"results_s1_d1_r4_id{ROUND_ID + 1}", weather_job]
        )
    finally:
        try:
            service._scheduler.shutdown(wait=False)
        except Exception:
            pass
        service._scheduler._jobstores["default"].engine.dispose()


@pytest.mark.parametrize("status", ["AWAITING_RESULTS", "FINAL"])
async def test_an_open_submission_blocks_the_next_advance(tmp_path, status):
    """The maintainer has to finish the round in front of them before stepping past it. Round
    3's submission channel stands open with no review under way: advance asks nothing, refuses
    saying the results are still to be submitted, and records the refusal in the log channel.
    Awaiting its results is the case met in practice (#587); a finalised round is the defensive
    one. The results module is on, as it is wherever a submission channel stands."""
    db_path = await _make_db(tmp_path, results=True)
    await _open_submission(db_path, status)
    cog = _make_cog(db_path)
    interaction = _interaction()
    interaction.client = cog.bot

    await _advance(cog, interaction, _entry(4))

    assert _asked(cog) == []
    _assert_refused(
        cog, interaction,
        "⏸️ Result submission for **Division 1** — **Round 3** is already in progress. Please "
        "submit results in the submission channel before advancing.",
    )


async def test_a_round_awaiting_penalty_review_names_that_review(tmp_path):
    """The results module is on, as it is wherever a submission channel stands."""
    db_path = await _make_db(tmp_path, results=True)
    await _open_submission(db_path, "AWAITING_REPORT_VERDICTS")
    cog = _make_cog(db_path)
    interaction = _interaction()
    interaction.client = cog.bot

    await _advance(cog, interaction, _entry(4))

    _assert_refused(
        cog, interaction,
        "⏸️ **Division 1** — **Round 3** is awaiting penalty review approval. Please complete "
        "the penalty review in the submission channel before advancing.",
    )


async def test_a_round_awaiting_appeals_names_the_appeals_review(tmp_path):
    """Its report verdicts are settled already, so always saying "penalty review" would
    send a maintainer to a review that is finished. The results module is on, as it is wherever
    a submission channel stands."""
    db_path = await _make_db(tmp_path, results=True)
    await _open_submission(db_path, "AWAITING_APPEAL_VERDICTS")
    cog = _make_cog(db_path)
    interaction = _interaction()
    interaction.client = cog.bot

    await _advance(cog, interaction, _entry(4))

    _assert_refused(
        cog, interaction,
        "⏸️ **Division 1** — **Round 3** is awaiting appeals review approval. Please complete "
        "the appeals review in the submission channel before advancing.",
    )


# ---------------------------------------------------------------------------
# The check-in phases
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "phase,phrase",
    [(5, "the RSVP notice"), (6, "the RSVP last-notice"), (7, "the RSVP deadline")],
)
async def test_a_failing_check_in_phase_is_reported_not_raised(tmp_path, phase, phrase):
    """The change queue cannot save the step's ask. The standard failure reply and one failure
    line name the phase, the division and the round (#482)."""
    cog = _make_cog(await _make_db(tmp_path))
    interaction = _interaction()
    interaction.client = cog.bot
    cog.bot.change_queue.ask = AsyncMock(side_effect=RuntimeError("x"))

    await _advance(cog, interaction, _entry(phase))

    _assert_failure_recorded(cog, interaction, phrase)


@pytest.mark.parametrize(
    "phase,name", [(5, "rsvp_notice"), (6, "rsvp_last_notice"), (7, "rsvp_deadline")]
)
async def test_a_fired_check_in_phase_is_logged_by_name(tmp_path, phase, name):
    """Test mode still writes to the league's log, so a maintainer can reconstruct what
    the rehearsal did: one success line naming the maintainer, the step, the division and the
    round, the round by its number alone."""
    cog = _make_cog(await _make_db(tmp_path))

    await _advance(cog, _interaction(), _entry(phase))

    assert _log_lines(cog) == [
        "`Maintainer` (<@77>) | /test-mode advance | Success\n"
        f"  phase: {name}\n"
        "  division: Division 1\n"
        "  round: 3"
    ]


async def test_a_deadline_whose_announcement_was_refused_is_not_offered_again(tmp_path):
    """Test mode on, attendance and results on. Round 3's check-in deadline has run, its
    distribution saved and marked (`deadline_run_at`), but Discord refused its announcement, so
    none is recorded (`distribution_msg_ids` NULL). The scheduler holds nothing more. The next
    advance moves on to the round's results phase (4), not the deadline (7) again, which would
    do nothing and hold every later step behind it (#439)."""
    from leaguebot.core.services.test_mode.test_mode_service import get_next_pending_phase
    from tests.support.pending_steps_hook import pending_steps_read

    db_path = await _make_db(tmp_path)
    async with get_connection(db_path) as db:
        await db.execute("INSERT INTO attendance_config (id, module_enabled) VALUES (1, 1)")
        await db.execute("INSERT INTO results_module_config (id, module_enabled) VALUES (1, 1)")
        await db.execute(
            "INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id, "
            "posted_at, last_notice_msg_ids, distribution_msg_ids, deadline_run_at) "
            "VALUES (?, ?, 'call', 'ch1', '2026-05-27T00:00:00', '[\"last\"]', NULL, "
            "'2026-05-31T22:00:00')",
            (ROUND_ID, DIVISION_ID),
        )
        await db.commit()
    round_jobs = MagicMock()
    round_jobs.get_pending_advance_jobs = MagicMock(return_value=[])

    entry = await get_next_pending_phase(
        db_path, round_jobs, now=datetime(2026, 6, 2, tzinfo=timezone.utc),
        pending_steps_read=pending_steps_read(),
    )

    assert entry is not None
    assert (entry["round_id"], entry["phase_number"]) == (ROUND_ID, 4)


# ---------------------------------------------------------------------------
# The cleanups a day after the round (#425)
# ---------------------------------------------------------------------------

CLEANUPS = [
    (8, "run_post_race_cleanup", "forecast cleanup", "cleanup"),
    (9, "run_rsvp_cleanup", "check-in cleanup", "rsvp_cleanup"),
]


#: The cleanups, each asked of the change queue: the check-in cleanup's once advance asks it.
CLEANUPS_ASKED = [
    pytest.param(*CLEANUPS[0]),
    pytest.param(*CLEANUPS[1]),
]


async def test_an_advanced_forecast_cleanup_is_asked_of_the_change_queue(tmp_path):
    """The forecast cleanup (8) of round 3 of Division 1 is next, no forecast row standing. It
    is asked of the change queue as a `weather.forecast.clean_up` of the round, replying
    '🧹 The **forecast cleanup** for **Division 1** — **Round 3** is on the change queue: …',
    the forecast it deletes named "the forecast". It asks for the mystery round notice, Phases 1
    to 3 and the invalidation notice (kind 4) alike. The check-in cleanup (9) is pinned by
    `test_advancing_a_check_in_step_replies_on_the_change_queue`."""
    cog = _make_cog(await _make_db(tmp_path))
    interaction = _interaction()

    await _advance(cog, interaction, _entry(8))

    assert _asked(cog) == [(
        FORECAST_CLEAN_UP,
        {"round_id": ROUND_ID, "phases": [0, 1, 2, 3, 4], "clean_up": True, "standing": [],
         "division_name": "Division 1", "round_number": 3},
        "deleting the forecast of round 3 in **Division 1** a day after it",
        ChangeOrigin.BOT,
    )]
    assert _replied(interaction) == (
        "🧹 The **forecast cleanup** for **Division 1** — **Round 3** is on the change "
        "queue: it deletes the forecast as soon as the queue reaches it."
    )


@pytest.mark.parametrize("phase,runner,label,prefix", CLEANUPS_ASKED)
async def test_a_failing_cleanup_is_reported_not_raised(tmp_path, phase, runner, label, prefix):
    """The change queue cannot save the cleanup's ask. The standard failure reply and one
    failure line name the cleanup, the division and the round (#482)."""
    cog = _make_cog(await _make_db(tmp_path))
    interaction = _interaction()
    interaction.client = cog.bot
    cog.bot.change_queue.ask = AsyncMock(side_effect=RuntimeError("x"))

    await _advance(cog, interaction, _entry(phase))

    _assert_failure_recorded(cog, interaction, f"the {label}")


@pytest.mark.parametrize("phase,runner,label,prefix", CLEANUPS)
async def test_a_fired_cleanup_is_logged_by_name(tmp_path, phase, runner, label, prefix):
    cog = _make_cog(await _make_db(tmp_path))

    await _advance(cog, _interaction(), _entry(phase))

    assert _log_lines(cog) == [
        "`Maintainer` (<@77>) | /test-mode advance | Success\n"
        f"  phase: {prefix}\n"
        "  division: Division 1\n"
        "  round: 3"
    ]


#: Each check-in step advance asks of the change queue: its phase, its kind, and the name its
#: reply gives it.
CHECK_IN_STEPS = [
    pytest.param(5, CHECK_IN_CALL, "RSVP notice", id="call"),
    pytest.param(6, CHECK_IN_LAST_NOTICE, "RSVP last-notice", id="last notice"),
    pytest.param(7, CHECK_IN_DEADLINE, "RSVP deadline", id="deadline"),
    pytest.param(9, CHECK_IN_CLEAN_UP, "check-in cleanup", id="clean-up"),
]

#: `CHECK_IN_STEPS` for the payload each step is asked with: the deadline's carries the committed
#: seats alone.
CHECK_IN_ASKS = [
    *CHECK_IN_STEPS[:2],
    pytest.param(7, CHECK_IN_DEADLINE, "RSVP deadline", id="deadline"),
    CHECK_IN_STEPS[3],
]


#: Each check-in step's reply once it is on the change queue, by its phase.
CHECK_IN_ASKED = {
    **{
        phase: f"{emoji} The **{name}** for **Division 1** — **Round 3** "
               "(**Silverstone Circuit**) is on the change queue: it goes to the RSVP channel as "
               "soon as the queue reaches it."
        for phase, emoji, name in (
            (5, "📨", "RSVP notice"), (6, "⏰", "RSVP last-notice"), (7, "🏁", "RSVP deadline"),
        )
    },
    9: "🧹 The **check-in cleanup** for **Division 1** — **Round 3** is on the change queue: it "
       "takes down the check-in call, last notice and reserve announcement as soon as the queue "
       "reaches it.",
}

#: The `what` each check-in step is asked under, by its phase: the text of the change queue's
#: lines about it in the log channel, the same as where its timer asks for it (#546).
CHECK_IN_WHAT = {
    5: "posting the check-in call of round 3 in **Division 1**",
    6: "posting the last check-in notice of round 3 in **Division 1**",
    7: "running the check-in deadline of round 3 in **Division 1**",
    9: "taking down the check-in of round 3 in **Division 1** a day after it",
}

#: Each step advance asks of the change queue and can find dropped as not due: its phase, its
#: kind, and the name its reply gives it. A round's start (4) opens its results submission (#555)
#: with the results module on; with it off, the start closes the round as final, and its reply
#: names the round's start (#717).
NOT_DUE_STEPS = [
    pytest.param(4, "results.submission.open", "result submission", id="round start"),
    pytest.param(
        4, "results.submission.open", "round start", id="round start, results off",
    ),
    *CHECK_IN_STEPS,
]

#: Each step's reply where the change queue drops it as not due, by the name its reply gives it.
NOT_DUE_REPLY = {
    "result submission": "⏩ The result submission of **Division 1** — **Round 3** was not due.",
    "round start": "⏩ The start of **Division 1** — **Round 3** was not due.",
    "RSVP notice": "📨 The **RSVP notice** for **Division 1** — **Round 3** was not due.",
    "RSVP last-notice": "⏰ The **RSVP last-notice** for **Division 1** — **Round 3** was not due.",
    "RSVP deadline": "🏁 The **RSVP deadline** for **Division 1** — **Round 3** was not due.",
    "check-in cleanup": "🧹 The **check-in cleanup** for **Division 1** — **Round 3** was not due.",
}


@pytest.mark.parametrize("phase,kind,label", CHECK_IN_ASKS)
async def test_advancing_a_check_in_step_replies_on_the_change_queue(
    tmp_path, phase, kind, label
):
    """Round 3 of Division 1's check-in call (5), last notice (6), deadline (7) or clean-up (9)
    is next. Advance asks the change queue for that step by its kind, for the round, and replies
    that it is on the change queue, naming the step, the division and the round, as a weather
    step's reply does; it runs no check-in runner of its own. The step is asked as advance's
    (`advanced`), judged by no clock. The deadline's reply says only that it is on the change
    queue, never that its reserves were distributed: they are distributed only once the queue
    reaches it."""
    db_path = await _make_db(tmp_path)
    cog = _make_cog(db_path)
    interaction = _interaction()

    mocks = await _advance(cog, interaction, _entry(phase))

    payload = {"round_id": ROUND_ID, "division_name": "Division 1", "round_number": 3,
               "advanced": True}
    if phase == 5:
        payload |= {"replaces": None, "late": False}
    if phase == 7:
        # The deadline carries its division and what the deadline's own reader gives of its seats
        # when it is asked (none seated here).
        from leaguebot.attendance.services.check_in.check_in_deadline import seats_at_deadline_of

        seats = await seats_at_deadline_of(db_path, DIVISION_ID)
        assert seats["committed"] == []
        payload |= {"division_id": DIVISION_ID, "seats_at_deadline": seats}
    assert _asked(cog) == [(kind, payload, CHECK_IN_WHAT[phase], ChangeOrigin.BOT)]
    assert _replied(interaction) == CHECK_IN_ASKED[phase]
    for name in _CHECK_IN_RUNNERS:
        if name in mocks:
            mocks[name].assert_not_awaited()


@pytest.mark.parametrize("phase,kind,label", NOT_DUE_STEPS)
async def test_a_step_the_queue_drops_says_it_was_not_due(tmp_path, phase, kind, label):
    """Round 3 of Division 1's start (4), check-in call (5), last notice (6), deadline (7) or
    clean-up (9) is next, and the change queue drops the step's ask as not due: for a round's
    start, the round was cancelled or deleted, or its submission opened, after advance chose the
    step. Advance asks for it once and replies that it was not due, naming the step, the division
    and the round, and not that it is on the change queue; it writes nothing to the log channel,
    as the step did nothing (core specification [COR-TST-029]). A round's start is named the result
    submission with the results module on, and the round's start with it off (#717)."""
    cog = _make_cog(await _make_db(tmp_path, results=label == "result submission"))
    cog.bot.change_queue.ask = AsyncMock(return_value=None)
    interaction = _interaction()

    await _advance(cog, interaction, _entry(phase))

    [(asked_kind, payload, _what, _origin)] = _asked(cog)
    assert (asked_kind, payload["round_id"]) == (kind, ROUND_ID)
    assert _replied(interaction) == NOT_DUE_REPLY[label]
    assert _log_lines(cog) == []


# ---------------------------------------------------------------------------
# The weather phases
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("phase", [1, 2, 3])
async def test_each_weather_phase_asks_the_queue_for_its_phase(tmp_path, phase):
    """Phase *phase* of round 3 of Division 1 (Silverstone Circuit) is next. Advance asks the
    change queue for that phase (a `weather.forecast` of the round and phase) and replies
    '⏩ **Phase n** for **Division 1** — **Silverstone Circuit** is on the change queue: …'."""
    cog = _make_cog(await _make_db(tmp_path))
    interaction = _interaction()

    await _advance(cog, interaction, _entry(phase))

    assert _asked(cog) == [
        _forecast_asked(phase, f"drawing the Phase {phase} forecast of round 3 in **Division 1**")
    ]
    assert _replied(interaction) == (
        f"⏩ **Phase {phase}** for **Division 1** — **Silverstone Circuit** is on the change "
        "queue: its forecast goes to the forecast channel and its calculation to the log "
        "channel as soon as the queue reaches it."
    )


async def test_a_failing_weather_phase_names_the_round_and_track(tmp_path):
    """The change queue cannot save Phase 1's ask. The standard failure reply names the phase,
    the division, the round and the track, and one failure line the phase, the division and
    the round (#482)."""
    cog = _make_cog(await _make_db(tmp_path))
    interaction = _interaction()
    interaction.client = cog.bot
    cog.bot.change_queue.ask = AsyncMock(side_effect=RuntimeError("boom"))

    await _advance(cog, interaction, _entry(1))

    _assert_failure_recorded(
        cog, interaction, "Phase 1 for Division 1, Round 3 (Silverstone Circuit)"
    )


async def test_a_fired_weather_phase_is_logged_with_its_track(tmp_path):
    cog = _make_cog(await _make_db(tmp_path))

    await _advance(cog, _interaction(), _entry(3))

    assert _log_lines(cog) == [
        "`Maintainer` (<@77>) | /test-mode advance | Success\n"
        "  phase: 3\n"
        "  division: Division 1\n"
        "  track: Silverstone Circuit\n"
        "  round: 3"
    ]


# ---------------------------------------------------------------------------
# A weather step advanced, then run by the change queue
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("phase", [
    pytest.param(0, id="mystery notice"),
    pytest.param(1, id="phase 1"),
])
async def test_an_advanced_phase_is_drawn_and_posted_by_the_queue(tmp_path, phase):
    """Season 3 is being raced in test mode, with weather on; Pro's round 3 (Silverstone
    Circuit, a mystery round for the notice) has its notice, or Phase 1, next. The maintainer
    advances: nothing is posted and the round is not marked done until the change queue runs.
    Once it has, the notice, or the Phase 1 forecast, stands in Pro's forecast channel and the
    round's Phase 1 is marked done by the draw's save (for Phase 1, one draw recorded)."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.season_league import DIVISIONS, PRO, ongoing_league, round_id

    league = await ongoing_league(tmp_path, weather=True)
    await league.set_test_mode(True)
    round_ = round_id(PRO, 3)
    forecast = DIVISIONS[PRO][3].forecast
    await league.write("UPDATE rounds SET track_name = 'Silverstone Circuit' WHERE id = ?",
                       round_)
    if phase == 0:
        await league.write("UPDATE rounds SET format = 'MYSTERY' WHERE id = ?", round_)
    for session in ("SHORT_QUALIFYING", "LONG_RACE"):
        await league.write("INSERT INTO sessions (round_id, session_type) VALUES (?, ?)",
                           round_, session)
    # The notice takes its timer's job down by round and kind; the league's double records a
    # round's jobs taken down by round alone.
    league.bot.round_jobs.cancel_round = MagicMock()
    cog = _Cog.__new__(_Cog)
    cog.bot = league.bot
    entry = {"phase_number": phase, "kind": KIND_OF_PHASE[phase],
             "round_id": round_, "round_number": 3,
             "division_name": "Pro", "track_name": "Silverstone Circuit", "job_id": None}

    async def _phase1_done() -> int:
        """The round's Phase 1 flag, or its notice's own flag for the mystery round."""
        flag = "mystery_notice_given" if phase == 0 else "phase1_done"
        [row] = await league.rows(f"SELECT {flag} FROM rounds WHERE id = ?", round_)
        return row[flag]

    def _sent() -> list[int]:
        return [mid for kind, cid, mid in league.events if cid == forecast and kind == "send"]

    with _advancing(league.bot, entry):
        await undecorate(_Cog.advance)(cog, _interaction())

    assert _sent() == []
    assert await _phase1_done() == 0

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len(_sent()) == 1
    assert await _phase1_done() == 1
    if phase == 1:
        [row] = await league.rows(
            "SELECT COUNT(*) AS n FROM phase_results WHERE round_id = ? AND phase_number = 1 "
            "AND status = 'ACTIVE'", round_)
        assert row["n"] == 1


async def test_an_advanced_phase_of_a_raced_round_says_it_was_not_due(tmp_path):
    """Season 3 is being raced in test mode, with weather on; Pro's round 3 (Silverstone
    Circuit) was raced an hour ago with its Phase 1 not done (weather switched on after it).
    The maintainer advances its Phase 1: the change queue drops it as not due (A25), so the reply
    says it was not due and why, and not that it is on the change queue; nothing is asked of the
    queue, nothing posted, nothing written to the log channel, and the phase stays undone."""
    from tests.support.change_queue import change_rows, run_queue, stopped_job
    from tests.support.season_league import DIVISIONS, PRO, ongoing_league, round_id

    league = await ongoing_league(tmp_path, weather=True)
    await league.set_test_mode(True)
    round_ = round_id(PRO, 3)
    forecast = DIVISIONS[PRO][3].forecast
    raced = (league.clock.now - timedelta(hours=1)).astimezone(timezone.utc).isoformat()
    await league.write("UPDATE rounds SET track_name = 'Silverstone Circuit', scheduled_at = ? "
                       "WHERE id = ?", raced, round_)
    for session in ("SHORT_QUALIFYING", "LONG_RACE"):
        await league.write("INSERT INTO sessions (round_id, session_type) VALUES (?, ?)",
                           round_, session)
    cog = _Cog.__new__(_Cog)
    cog.bot = league.bot
    interaction = _interaction()
    entry = {"phase_number": 1, "kind": KIND_OF_PHASE[1],
             "round_id": round_, "round_number": 3,
             "division_name": "Pro", "track_name": "Silverstone Circuit", "job_id": None}

    with _advancing(league.bot, entry):
        await undecorate(_Cog.advance)(cog, interaction)
    await run_queue(league.bot)

    replied = _replied(interaction)
    assert "is on the change queue" not in replied
    assert ("⏩ **Phase 1** for **Pro** — **Round 3** was not due: its race has been run."
            in replied)
    assert [row for row in await change_rows(league.db_path) if row["kind"] == FORECAST] == []
    assert await stopped_job(league.db_path) is None
    assert [mid for kind, cid, mid in league.events if cid == forecast] == []
    assert league.log() == ""
    [row] = await league.rows("SELECT phase1_done FROM rounds WHERE id = ?", round_)
    assert row["phase1_done"] == 0


async def test_an_advanced_forecast_cleanup_deletes_an_earlier_phase_still_standing(tmp_path):
    """Season 3 is being raced in test mode, with weather on; Pro's round 3 was raced a day and
    an hour ago, and its Phase 3 never posted, so its Phase 2 forecast (message 8002) stands.
    The maintainer advances its forecast cleanup (8). The clean-up deletes whichever of Phases 1
    to 3 is still recorded (owner, 2026-10-12): once the change queue has run, the Phase 2
    forecast is gone from Pro's forecast channel, its record with it."""
    from tests.support.change_queue import run_queue, stopped_job
    from tests.support.season_league import (
        DIVISIONS, PRO, ongoing_league, posted_forecast, round_id,
    )

    league = await ongoing_league(tmp_path, weather=True)
    await league.set_test_mode(True)
    round_ = round_id(PRO, 3)
    forecast = league.channel(DIVISIONS[PRO][3].forecast)
    raced = (league.clock.now - timedelta(days=1, hours=1)).astimezone(timezone.utc).isoformat()
    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?", raced, round_)
    await posted_forecast(league, round_, 2, 8002)
    league.bot.round_jobs.cancel_round = MagicMock()
    cog = _Cog.__new__(_Cog)
    cog.bot = league.bot
    entry = {"phase_number": 8, "kind": KIND_OF_PHASE[8],
             "round_id": round_, "round_number": 3,
             "division_name": "Pro", "track_name": "Silverstone", "job_id": None}

    with _advancing(league.bot, entry):
        await undecorate(_Cog.advance)(cog, _interaction())
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert 8002 not in forecast.messages
    assert await league.rows("SELECT * FROM forecast_messages WHERE round_id = ?", round_) == []


@pytest.mark.parametrize("phase, named", [
    pytest.param(2, "the Phase 2 forecast", id="phase 2"),
    pytest.param(0, "the mystery round notice", id="a mystery round's notice"),
])
async def test_an_advanced_forecast_cleanup_names_the_phase_it_deletes(tmp_path, phase, named):
    """Season 3 is being raced in test mode, with weather on; Pro's round 3 was raced a day and
    an hour ago, and its Phase 3 never posted, so its Phase 2 forecast (message 8002) stands; or
    round 3 is a mystery round, its notice (message 8000) standing. The maintainer advances its
    forecast cleanup (8): the reply names what it deletes, "🧹 The **forecast cleanup** for
    **Pro** — **Round 3** is on the change queue: it deletes the Phase 2 forecast (or the
    mystery round notice) as soon as the queue reaches it.", and so does the change asked of the
    queue, "deleting the Phase 2 forecast (or the mystery round notice) of round 3 in **Pro** a
    day after it"."""
    from tests.support.change_queue import change_rows
    from tests.support.season_league import PRO, ongoing_league, posted_forecast, round_id

    league = await ongoing_league(tmp_path, weather=True)
    await league.set_test_mode(True)
    round_ = round_id(PRO, 3)
    raced = (league.clock.now - timedelta(days=1, hours=1)).astimezone(timezone.utc).isoformat()
    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?", raced, round_)
    await posted_forecast(league, round_, phase, 8000 + phase)
    league.bot.round_jobs.cancel_round = MagicMock()
    cog = _Cog.__new__(_Cog)
    cog.bot = league.bot
    interaction = _interaction()
    entry = {"phase_number": 8, "kind": KIND_OF_PHASE[8],
             "round_id": round_, "round_number": 3,
             "division_name": "Pro", "track_name": "Silverstone", "job_id": None}

    with _advancing(league.bot, entry):
        await undecorate(_Cog.advance)(cog, interaction)

    assert ("🧹 The **forecast cleanup** for **Pro** — **Round 3** is on the change queue: it "
            f"deletes {named} as soon as the queue reaches it.") in _replied(interaction)
    [row] = [row for row in await change_rows(league.db_path) if row["kind"] == FORECAST_CLEAN_UP]
    assert row["what"] == f"deleting {named} of round 3 in **Pro** a day after it"


async def test_an_advanced_mystery_notice_of_a_raced_round_says_it_was_not_due(tmp_path):
    """Season 3 is being raced in test mode, with weather on; Pro's round 3 is a mystery round
    raced an hour ago whose notice never went out. The maintainer advances its notice (0): the
    change queue drops it as not due (A25), so the reply says it was not due and why, and not
    that it is on the change queue; nothing is asked of the queue, nothing posted, and nothing
    written to the log channel."""
    from tests.support.change_queue import change_rows, run_queue, stopped_job
    from tests.support.season_league import DIVISIONS, PRO, ongoing_league, round_id

    league = await ongoing_league(tmp_path, weather=True)
    await league.set_test_mode(True)
    round_ = round_id(PRO, 3)
    forecast = DIVISIONS[PRO][3].forecast
    raced = (league.clock.now - timedelta(hours=1)).astimezone(timezone.utc).isoformat()
    await league.write("UPDATE rounds SET format = 'MYSTERY', scheduled_at = ? WHERE id = ?",
                       raced, round_)
    league.bot.round_jobs.cancel_round = MagicMock()
    cog = _Cog.__new__(_Cog)
    cog.bot = league.bot
    interaction = _interaction()
    entry = {"phase_number": 0, "kind": KIND_OF_PHASE[0],
             "round_id": round_, "round_number": 3,
             "division_name": "Pro", "track_name": "Mystery", "job_id": None}

    with _advancing(league.bot, entry):
        await undecorate(_Cog.advance)(cog, interaction)
    await run_queue(league.bot)

    replied = _replied(interaction)
    assert "is on the change queue" not in replied
    assert ("🔮 The **Mystery Round notice** for **Pro** — **Round 3** was not due: its race "
            "has been run.") in replied
    assert [row for row in await change_rows(league.db_path) if row["kind"] == FORECAST] == []
    assert await stopped_job(league.db_path) is None
    assert [mid for kind, cid, mid in league.events if cid == forecast] == []
    assert league.log() == ""


async def test_an_advanced_forecast_cleanup_with_no_forecast_standing_says_it_was_not_due(
    tmp_path,
):
    """Season 3 is being raced in test mode, with weather on; Pro's round 3 was raced a day and
    an hour ago and no forecast of it is recorded. The maintainer advances its forecast cleanup
    (8): the change queue drops it as not due, so the reply says it was not due as no forecast
    stands, and not that it is on the change queue; nothing is asked of the queue, and nothing
    written to the log channel."""
    from tests.support.change_queue import change_rows, stopped_job
    from tests.support.season_league import PRO, ongoing_league, round_id

    league = await ongoing_league(tmp_path, weather=True)
    await league.set_test_mode(True)
    round_ = round_id(PRO, 3)
    raced = (league.clock.now - timedelta(days=1, hours=1)).astimezone(timezone.utc).isoformat()
    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?", raced, round_)
    await league.write("DELETE FROM forecast_messages WHERE round_id = ?", round_)
    league.bot.round_jobs.cancel_round = MagicMock()
    cog = _Cog.__new__(_Cog)
    cog.bot = league.bot
    interaction = _interaction()
    entry = {"phase_number": 8, "kind": KIND_OF_PHASE[8],
             "round_id": round_, "round_number": 3,
             "division_name": "Pro", "track_name": "Silverstone", "job_id": None}

    with _advancing(league.bot, entry):
        await undecorate(_Cog.advance)(cog, interaction)

    replied = _replied(interaction)
    assert "is on the change queue" not in replied
    assert ("🧹 The **forecast cleanup** for **Pro** — **Round 3** was not due: no forecast "
            "stands.") in replied
    assert [row for row in await change_rows(league.db_path)
            if row["kind"] == FORECAST_CLEAN_UP] == []
    assert await stopped_job(league.db_path) is None
    assert league.log() == ""


# ---------------------------------------------------------------------------
# The weather steps advance passed over, named in its reply (#439)
# ---------------------------------------------------------------------------


def _passed_over(phase_number: int, round_number: int) -> dict:
    """A raced round's weather step advance passes over, as `get_passed_over_steps` gives it."""
    return {"phase_number": phase_number, "round_id": 100 + round_number,
            "round_number": round_number, "division_name": "Division 1",
            "track_name": "Bahrain", "job_id": None}


PHASE_2_PASSED = ("⏭️ **Phase 2** for **Division 1** — **Round 2** was not due: its race has "
                  "been run.")
NOTICE_PASSED = ("⏭️ The **Mystery Round notice** for **Division 1** — **Round 1** was not due: "
                 "its race has been run.")
ADVANCED = "⏩ **Phase 1** for **Division 1** — **Silverstone Circuit** is on the change queue"


@pytest.mark.parametrize("passed, named", [
    pytest.param([], [], id="none passed over"),
    pytest.param([(2, 2)], [PHASE_2_PASSED], id="one passed over"),
    pytest.param([(0, 1), (2, 2)], [NOTICE_PASSED, PHASE_2_PASSED], id="two passed over"),
])
async def test_advance_names_the_raced_steps_it_passed_over_before_the_step_it_advanced(
    tmp_path, passed, named,
):
    """Advance passes over the weather steps of a round whose race has been run (owner,
    2026-10-12, "Advance names what it skipped"). Advancing round 3's Phase 1, the reply first
    names each step passed over, "⏭️ **Phase 2** for **Division 1** — **Round 2** was not due:
    its race has been run.", a mystery round's notice as advance names it, in order, then the
    step advanced. With nothing passed over the reply is as before, naming nothing."""
    cog = _make_cog(await _make_db(tmp_path))
    interaction = _interaction()
    steps = [_passed_over(phase, number) for phase, number in passed]

    await _advance(cog, interaction, _entry(1, job_id=None), passed=steps)

    replied = _replied(interaction)
    assert ADVANCED in replied
    places = [replied.index(line) for line in named]
    assert places == sorted(places)
    assert all(place < replied.index(ADVANCED) for place in places)
    assert replied.count("⏭️") == len(named)
    [(kind, payload, _what, _origin)] = _asked(cog)
    assert (kind, payload["phase"]) == (FORECAST, 1)


async def test_advance_with_only_raced_steps_left_names_them_and_says_nothing_else_is_due(
    tmp_path,
):
    """Nothing is pending but round 2's Phase 2, whose race has been run: advance names it as
    passed over and says nothing else is due, as it says when nothing is pending; nothing is
    asked of the change queue. The log channel's refusal line stands on its own, naming no step
    "above", since nothing sits above it there."""
    cog = _make_cog(await _make_db(tmp_path))
    interaction = _interaction()
    interaction.client = cog.bot

    await _advance(cog, interaction, None, passed=[_passed_over(2, 2)])

    replied = _replied(interaction)
    assert PHASE_2_PASSED in replied
    assert "There is nothing left to advance." in replied
    assert replied.index(PHASE_2_PASSED) < replied.index("There is nothing left to advance.")
    assert _asked(cog) == []
    logged = [str(call.args[0]) for call in cog.bot.output_router.post_log.await_args_list]
    refusals = [line for line in logged if "refused" in line]
    assert len(refusals) == 1, logged
    assert ("Nothing is due but the weather steps of rounds whose races have been run, which "
            "were passed over. There is nothing left to advance.") in refusals[0]
    assert "above" not in refusals[0]


async def test_advance_reads_the_clock_once_for_the_step_it_offers_and_those_it_passes_over(
    tmp_path,
):
    """The step advance offers and the steps it names as passed over are judged at one moment,
    so that a race time falling between two readings of the clock cannot leave a step both
    offered and named as passed over, or neither. That moment is the change queue's clock, never
    the host's."""
    cog = _make_cog(await _make_db(tmp_path))
    queue_now = datetime(2031, 3, 4, 5, 6, tzinfo=timezone.utc)
    cog.bot.change_queue.now = MagicMock(return_value=queue_now)
    with _advancing(cog.bot, None) as reads:
        await undecorate(_Cog.advance)(cog, _interaction())
    offered, passed = reads["get_next_pending_phase"], reads["get_passed_over_steps"]

    moment = offered.await_args.kwargs["now"]
    assert moment == queue_now
    assert passed.await_args.kwargs["now"] == moment



async def test_advance_asks_the_step_it_offers_and_those_it_passes_over_of_the_bot_s_hook(
    tmp_path,
):
    """Test mode on, nothing left to advance. Advance reads the step it offers and the steps it
    passes over through the hook the bot carries, which the builder signs each module up to, so
    that each module answers for its own steps."""
    cog = _make_cog(await _make_db(tmp_path))
    with _advancing(cog.bot, None) as reads:
        await undecorate(_Cog.advance)(cog, _interaction())

    for read in ("get_next_pending_phase", "get_passed_over_steps"):
        assert reads[read].await_args.kwargs["pending_steps_read"] is cog.bot.pending_steps_read


# ---------------------------------------------------------------------------
# A past-dated round's check-in, advanced by hand on a real queue [ATT-TST-022, ATT-TST-028]
# ---------------------------------------------------------------------------
# Under test mode a restored save's rounds are dated in the past, and a restart posts no late
# call for them. Advance posts each step in its turn instead, however late the round is: the
# step carries `advanced` and is judged by no clock (test-mode.md,
# "Advancing the schedule").


async def _ask_as_advance(
    league, phase_number: int, round_id: int, round_number: int, interaction=None,
) -> None:
    """Run `/test-mode advance`, with test mode on, while Pro's check-in step *phase_number* of
    *round_id* is next (found from database state), each kind's step signed up as the builder
    signs it up (`_advancing`), with the league's real queue; the queue is not run. The command is
    given through *interaction*, one of its own where none is handed."""
    await league.set_test_mode(True)
    # The step's job is taken down by round and kind; the league's double records a round's jobs
    # taken down by round alone.
    league.bot.round_jobs.cancel_round = MagicMock()
    cog = _Cog.__new__(_Cog)
    cog.bot = league.bot
    entry = {"phase_number": phase_number, "kind": KIND_OF_PHASE[phase_number],
             "round_id": round_id, "round_number": round_number,
             "division_name": "Pro", "track_name": "Silverstone Circuit", "job_id": None}
    with _advancing(league.bot, entry):
        await undecorate(_Cog.advance)(cog, interaction or _interaction())


@pytest.mark.parametrize("phase", [
    pytest.param(1, id="phase 1"),
    pytest.param(0, id="mystery notice"),
    pytest.param(5, id="check-in call"),
])
async def test_advance_s_reply_gains_the_notices_of_the_picture_its_step_drew(
    tmp_path, monkeypatch, phase,
):
    """Season 3 is being raced in test mode; the next step of Pro's round 4 (Silverstone Circuit)
    is its Phase 1 forecast, its mystery round notice, or its check-in call, whose picture is
    drawn with a notice, the track's name set smaller. The maintainer runs `/test-mode advance`,
    is told that the step is on the change queue, and the queue then runs and posts it. The reply
    keeps its words and gains, after a blank line, the "Image notices" section naming the picture,
    linked to the log message holding its notice and with it beneath. Everything told is for the
    maintainer alone ([IMG-PST-025], [COR-TST-029])."""
    from tests.attendance.test_check_in_call_change import ROUND_4, _call_league
    from tests.support.change_queue import (
        followup_edits,
        member_interaction,
        run_queue,
        stopped_job,
    )
    from tests.support.drawn_notices import (
        TRACK_NOTICE,
        call_picture,
        drawn_with_a_notice,
        forecast_picture,
        linked_section,
    )
    from tests.support.season_league import ongoing_league

    league = await (_call_league(tmp_path) if phase == 5
                    else ongoing_league(tmp_path, weather=True))
    drawn_with_a_notice(league, monkeypatch)
    await league.write("UPDATE rounds SET track_name = 'Silverstone Circuit' WHERE id = ?", ROUND_4)
    if phase == 0:
        await league.write("UPDATE rounds SET format = 'MYSTERY' WHERE id = ?", ROUND_4)
    interaction = member_interaction(league.bot)

    await _ask_as_advance(league, phase, ROUND_4, 4, interaction)
    words = _replied(interaction)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert "is on the change queue" in words
    picture = call_picture(4) if phase == 5 else forecast_picture(4, phase)
    section = linked_section(league.bot.log_channel, {picture: TRACK_NOTICE})
    assert _replied(interaction) == words
    assert followup_edits(interaction) == [f"{words}\n\n{section}"]
    assert all(call.kwargs["ephemeral"] is True
               for call in interaction.followup.send.await_args_list)


@pytest.mark.parametrize("refused_first", [False, True])
async def test_advance_posts_a_past_dated_rounds_call_instead_of_giving_it_up(
    tmp_path, refused_first,
):
    """Round 4 was raced an hour ago, so its check-in deadline passed three hours ago and no call
    was ever posted for it. With test mode on, the maintainer advances its call (5) and the queue
    runs: the call is posted in
    Pro's check-in channel and recorded, the round's check-in is left open, and no line says the
    call was given up. With *refused_first*, Discord refuses its first try, the queue stops, and
    the retry posts it all the same: no try of an advanced call is judged by the clock."""
    from datetime import timedelta as delta

    from tests.attendance.test_check_in_call_change import (
        CHECK_IN,
        ROUND_4,
        _answers,
        _call_league,
        _call_record,
        _round_4_in,
        _sent,
    )
    from tests.support.change_queue import http_error, retry_job, run_queue, stopped_job

    league = await _call_league(tmp_path)
    await _round_4_in(league, delta(hours=-1))

    if refused_first:
        league.channel(CHECK_IN).send_fails = http_error(status=500, text="Internal Server Error")
    await _ask_as_advance(league, 5, ROUND_4, 4)
    await run_queue(league.bot)
    if refused_first:
        assert await stopped_job(league.db_path) is not None
        league.channel(CHECK_IN).send_fails = None
        await retry_job(league.bot)

    assert len(_sent(league)) == 1
    assert len(await _call_record(league)) == 1
    [round_] = await league.rows("SELECT checkin_cleared FROM rounds WHERE id = ?", ROUND_4)
    assert round_["checkin_cleared"] == 0
    assert "deadline passed before its call could be posted" not in league.log()
    assert "counts nothing against anyone" not in league.log()
    assert await stopped_job(league.db_path) is None
    assert set((await _answers(league)).values()) == {"NO_RSVP"}


@pytest.mark.parametrize("refused_first", [False, True])
async def test_advance_posts_a_called_off_rounds_notice_past_its_deadline(tmp_path, refused_first):
    """Round 4 was called off with no call posted for it, and its start passed an hour ago, so its
    check-in deadline passed three hours ago. With test mode on, the maintainer advances its call
    (5) and the queue runs: the round's cancellation notice is posted in Pro's check-in channel, no
    call is, and the round's check-in is closed. With *refused_first*, Discord refuses its first
    try, the queue stops, and the retry posts it all the same: no try of an advanced notice is
    judged by the clock [ATT-TST-022]."""
    from datetime import timedelta as delta

    from tests.attendance.test_check_in_call_change import (
        CHECK_IN,
        ROUND_4,
        ROUND_4_NOTICE,
        _call_league,
        _call_record,
        _called_off,
        _checkin_cleared,
        _round_4_in,
    )
    from tests.support.change_queue import http_error, retry_job, run_queue, stopped_job

    league = await _call_league(tmp_path)
    await _round_4_in(league, delta(hours=-1))
    await _called_off(league)

    if refused_first:
        league.channel(CHECK_IN).send_fails = http_error(status=500, text="Internal Server Error")
    await _ask_as_advance(league, 5, ROUND_4, 4)
    await run_queue(league.bot)
    if refused_first:
        assert await stopped_job(league.db_path) is not None
        league.channel(CHECK_IN).send_fails = None
        await retry_job(league.bot)

    assert league.texts(CHECK_IN) == [ROUND_4_NOTICE]
    assert await _call_record(league) == []
    assert await _checkin_cleared(league) == 1
    assert await stopped_job(league.db_path) is None


async def test_an_advanced_last_notice_is_posted_after_the_real_deadline(tmp_path):
    """Round 3 is an hour off, so its two-hour deadline passed an hour ago, and its call stands
    with no last notice. With test mode on, the maintainer advances the last notice (6) and the
    queue runs: it is posted in Pro's
    check-in channel, not dropped for the real clock."""
    from datetime import timedelta as delta

    from tests.attendance.test_last_notice_change import ROUND_3, _call_row, _league, _sent
    from tests.support.change_queue import run_queue, stopped_job

    league = await _league(tmp_path)
    when = league.clock.now + delta(hours=1)
    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?",
                       when.astimezone(timezone.utc).isoformat(), ROUND_3)

    await _ask_as_advance(league, 6, ROUND_3, 3)
    await run_queue(league.bot)

    [posted] = _sent(league)
    assert (await _call_row(league))["last_notice_msg_ids"] == json.dumps([posted])
    assert await stopped_job(league.db_path) is None


async def test_advance_posts_the_call_then_the_last_notice_after_their_timers_fired_late(tmp_path):
    """Test mode is on. Round 4 is three hours off and no call was ever posted for it: its call
    and its last notice both fell due while the bot was down, its check-in deadline an hour
    ahead. As the bot starts again the call's timer and then the last notice's fire, handed round
    4, and the queue runs. Then the maintainer advances round 4's call (5) and the queue runs,
    then its last notice (6) and the queue runs. Pro's check-in channel holds the call and then
    the last notice, one each, the notice recorded against the call, and the queue does not
    stop."""
    from datetime import timedelta as delta

    from tests.attendance.test_check_in_call_change import (
        ROUND_4,
        _call_league,
        _round_4_in,
        _sent,
        timer_of,
    )
    from tests.support.change_queue import run_queue, stopped_job

    league = await _call_league(tmp_path)
    await _round_4_in(league, delta(hours=3))
    await league.set_test_mode(True)
    await timer_of(league, "rsvp_notice")(ROUND_4)
    await timer_of(league, "rsvp_last_notice")(ROUND_4)
    await run_queue(league.bot)

    await _ask_as_advance(league, 5, ROUND_4, 4)
    await run_queue(league.bot)
    await _ask_as_advance(league, 6, ROUND_4, 4)
    await run_queue(league.bot)

    call, notice = _sent(league)
    [row] = await league.rows(
        "SELECT message_id, last_notice_msg_ids FROM rsvp_embed_messages WHERE round_id = ?",
        ROUND_4,
    )
    assert row["message_id"] == str(call)
    assert row["last_notice_msg_ids"] == json.dumps([notice])
    assert await stopped_job(league.db_path) is None


async def test_an_advanced_deadline_places_the_reserves_on_every_answer_held(tmp_path):
    """Round 3's deadline passed an hour ago. Rhea accepted half an hour before it and Sam ten
    minutes after it. A timer's deadline places Rhea alone; with test mode on, the deadline the
    maintainer advances (7) places both, Sam at least
    on standby, whatever the real clock says."""
    from datetime import timedelta as delta

    from tests.attendance.test_deadline_change import (
        ECHO,
        RHEA,
        ROUND_3,
        SAM,
        _deadline,
        _league,
        _placement,
        _reserves,
    )
    from tests.support.change_queue import run_queue

    league = await _league(tmp_path)
    deadline = _deadline(league)
    await _reserves(league, rhea=deadline - delta(minutes=30), sam=deadline + delta(minutes=10))

    await _ask_as_advance(league, 7, ROUND_3, 3)
    await run_queue(league.bot)

    assert await _placement(league, RHEA) == (ECHO, 0)
    assert await _placement(league, SAM) != (None, 0)


# ---------------------------------------------------------------------------
# A round whose every session was entered as not held (#439, slice 8, Part E)
# ---------------------------------------------------------------------------

async def test_advance_offers_only_the_clean_ups_of_a_round_whose_every_session_was_not_held(
    tmp_path,
):
    """Test mode on, weather, attendance and results on. Round 3 of Division 1 raced on 1 June and
    ended cancelled because every session of it was entered as not held. Its Phase 3 forecast and
    its check-in call still stand, the call's deadline never run, and the scheduler still holds
    its deadline and both clean-ups. Advanced on 3 June, advance offers the forecast clean-up (8);
    once the forecast is down, the check-in clean-up (9); once the call is down, nothing. Never
    the deadline (7) nor the round's results submission (4): the round has ended (core specification
    [COR-RND-021])."""
    from leaguebot.core.services.test_mode.test_mode_service import get_next_pending_phase
    from tests.support.pending_steps_hook import pending_steps_read

    db_path = await _make_db(tmp_path)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE server_configs SET weather_module_enabled = 1")
        await db.execute("INSERT INTO attendance_config (id, module_enabled) VALUES (1, 1)")
        await db.execute("INSERT INTO results_module_config (id, module_enabled) VALUES (1, 1)")
        await db.execute(
            "UPDATE rounds SET format = 'NORMAL', status = 'CANCELLED', not_held = 1 WHERE id = ?",
            (ROUND_ID,),
        )
        await db.execute(
            "INSERT INTO forecast_messages "
            "(round_id, division_id, phase_number, message_id, posted_at) "
            "VALUES (?, ?, 3, 800, '2026-05-31T12:00:00')",
            (ROUND_ID, DIVISION_ID),
        )
        await db.execute(
            "INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id, "
            "posted_at) VALUES (?, ?, 'call', 'ch1', '2026-05-27T00:00:00')",
            (ROUND_ID, DIVISION_ID),
        )
        await db.commit()
    round_jobs = MagicMock()
    round_jobs.get_pending_advance_jobs = MagicMock(return_value=[
        {"job_id": f"{prefix}_r{ROUND_ID}", "round_id": ROUND_ID, "phase_number": phase,
         "kind": prefix, "next_run_time": datetime(2026, 6, day, tzinfo=timezone.utc)}
        for prefix, phase, day in (("rsvp_deadline", 7, 1), ("cleanup", 8, 2),
                                   ("rsvp_cleanup", 9, 2))
    ])
    now = datetime(2026, 6, 3, tzinfo=timezone.utc)

    entry = await get_next_pending_phase(
        db_path, round_jobs, now=now, pending_steps_read=pending_steps_read(),
    )
    assert entry is not None
    assert (entry["round_id"], entry["phase_number"]) == (ROUND_ID, 8)

    async with get_connection(db_path) as db:
        await db.execute("DELETE FROM forecast_messages WHERE round_id = ?", (ROUND_ID,))
        await db.commit()
    entry = await get_next_pending_phase(
        db_path, round_jobs, now=now, pending_steps_read=pending_steps_read(),
    )
    assert entry is not None
    assert (entry["round_id"], entry["phase_number"]) == (ROUND_ID, 9)

    async with get_connection(db_path) as db:
        await db.execute("DELETE FROM rsvp_embed_messages WHERE round_id = ?", (ROUND_ID,))
        await db.commit()
    assert await get_next_pending_phase(
        db_path, round_jobs, now=now, pending_steps_read=pending_steps_read(),
    ) is None


# ---------------------------------------------------------------------------
# A called-off round's kept events, in their turn (#757)
# ---------------------------------------------------------------------------

_NO_RECORD = pytest.mark.xfail(
    strict=True, reason="#1206: no record of weather's posts is kept yet")


async def _note(db_path: str, state: str) -> None:
    """The record of weather's note of round 3 called off stands in *state*, from now on."""
    from tests.support.weather_posts import CANCELLATION_NOTE, division_queue, round_subject

    async with get_connection(db_path) as db:
        await db.execute("DELETE FROM posts")
        await db.execute(
            "INSERT INTO posts (kind, subject, queue, channel_id, message_ids, facts, state) "
            "VALUES (?, ?, ?, 21, '[801]', '{}', ?)",
            (CANCELLATION_NOTE, round_subject(ROUND_ID), division_queue(DIVISION_ID), state),
        )
        await db.commit()


async def _called_off_db(tmp_path) -> str:
    """`_make_db`'s league with test mode, weather, attendance and results on, Division 1's results
    and standings channels set, and its round 3 (1 June) called off on its own: recorded
    cancelled, not as not held, with nothing posted for it."""
    db_path = await _make_db(tmp_path)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE server_configs SET weather_module_enabled = 1")
        await db.execute("INSERT INTO attendance_config (id, module_enabled) VALUES (1, 1)")
        await db.execute("INSERT INTO results_module_config (id, module_enabled) VALUES (1, 1)")
        await db.execute(
            "INSERT INTO division_results_config (division_id, results_channel_id, "
            "standings_channel_id) VALUES (?, 606, 602)",
            (DIVISION_ID,),
        )
        await db.execute("UPDATE rounds SET status = 'CANCELLED', not_held = 0 WHERE id = ?",
                         (ROUND_ID,))
        await db.commit()
    return db_path


def _kept_round_jobs() -> MagicMock:
    """Core's round jobs, with the kinds the modules sign up and those they mark as kept, holding
    round 3's check-in call on 25 May. Its start is held too, but is never handed to advance."""
    from tests.support.round_jobs import KEPT_WHEN_CALLED_OFF, ROUND_KINDS

    round_jobs = MagicMock()
    round_jobs.kinds = ROUND_KINDS
    round_jobs.kept_kinds = KEPT_WHEN_CALLED_OFF
    round_jobs.get_pending_advance_jobs = MagicMock(return_value=[
        {"job_id": f"rsvp_notice_r{ROUND_ID}", "round_id": ROUND_ID, "phase_number": 5,
         "kind": "rsvp_notice", "next_run_time": datetime(2026, 5, 25, tzinfo=timezone.utc)}
    ])
    return round_jobs


@_NO_RECORD
async def test_advance_offers_a_called_off_round_s_notices_in_their_turn(tmp_path):
    """Test mode, weather, attendance and results on. Division 1's round 3 (1 June) was called off
    with nothing posted for it, and the scheduler holds its check-in call (25 May). Read on 20 May,
    advance offers the check-in call (5); once its notice is given and its job gone, Phase 1 (1), in
    whose place weather's note goes, though it has no timer; once the note is up, the round's start
    (4); once the results and standings notes are recorded, the taking down of weather's note (8);
    once that is down, nothing."""
    from leaguebot.core.services.test_mode.test_mode_service import get_next_pending_phase
    from tests.support.pending_steps_hook import pending_steps_read

    db_path = await _called_off_db(tmp_path)
    round_jobs = _kept_round_jobs()
    now = datetime(2026, 5, 20, tzinfo=timezone.utc)

    async def _next() -> int | None:
        entry = await get_next_pending_phase(
            db_path, round_jobs, now=now, pending_steps_read=pending_steps_read(),
        )
        return None if entry is None else entry["phase_number"]

    async def _write(sql: str, *values: object) -> None:
        async with get_connection(db_path) as db:
            await db.execute(sql, values)
            await db.commit()

    offered = [await _next()]
    await _write("UPDATE rounds SET checkin_cleared = 1 WHERE id = ?", ROUND_ID)
    round_jobs.get_pending_advance_jobs.return_value = []
    offered.append(await _next())
    await _note(db_path, "UP")
    offered.append(await _next())
    await _write(
        "INSERT INTO called_off_notes (division_id, round_id, channel_id, message_id, "
        "channel_kind) VALUES (?, ?, '606', '1', 'results'), (?, ?, '602', '2', 'standings')",
        DIVISION_ID, ROUND_ID, DIVISION_ID, ROUND_ID)
    offered.append(await _next())
    await _note(db_path, "CLOSED")
    offered.append(await _next())

    assert offered == [5, 1, 4, 8, None]


@_NO_RECORD
async def test_advance_offers_nothing_of_a_called_off_round_once_its_notices_are_given(tmp_path):
    """Test mode, weather, attendance and results on. Division 1's round 3 was called off after
    its check-in call and its Phase 1 forecast were out, and after its start had passed: each
    module's notice was given at once, the call and forecast taken down, and the results and
    standings notes recorded; weather's note has come down since. The scheduler still holds the
    check-in call, which drops itself when it fires. Read on 20 May, advance offers nothing."""
    from leaguebot.core.services.test_mode.test_mode_service import get_next_pending_phase
    from tests.support.pending_steps_hook import pending_steps_read

    db_path = await _called_off_db(tmp_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE rounds SET checkin_cleared = 1 WHERE id = ?",
            (ROUND_ID,),
        )
        await db.execute(
            "INSERT INTO called_off_notes (division_id, round_id, channel_id, message_id, "
            "channel_kind) VALUES (?, ?, '606', '1', 'results'), (?, ?, '602', '2', 'standings')",
            (DIVISION_ID, ROUND_ID, DIVISION_ID, ROUND_ID),
        )
        await db.commit()
    await _note(db_path, "CLOSED")
    round_jobs = _kept_round_jobs()

    assert await get_next_pending_phase(
        db_path, round_jobs, now=datetime(2026, 5, 20, tzinfo=timezone.utc),
        pending_steps_read=pending_steps_read(),
    ) is None


async def test_advance_offers_nothing_of_a_called_off_round_of_a_cancelled_division(tmp_path):
    """Test mode, weather, attendance and results on. Division 1's round 3 was called off with
    nothing posted for it, and Division 1 was then cancelled, before the job that takes down its
    kept events ran: the scheduler still holds its check-in call. Read on 20 May, advance offers nothing, the
    division's own cancellation having carried its notes."""
    from leaguebot.core.services.test_mode.test_mode_service import get_next_pending_phase
    from tests.support.pending_steps_hook import pending_steps_read

    db_path = await _called_off_db(tmp_path)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE divisions SET status = 'CANCELLED' WHERE id = ?", (DIVISION_ID,))
        await db.commit()
    round_jobs = _kept_round_jobs()

    assert await get_next_pending_phase(
        db_path, round_jobs, now=datetime(2026, 5, 20, tzinfo=timezone.utc),
        pending_steps_read=pending_steps_read(),
    ) is None


#: Each kept step of a called-off round advance runs: its phase, the round's format, the change
#: it asks, its reply once that is on the change queue and the phase its log line names.
_KEPT_STEPS_ASKED = [
    pytest.param(
        5, "NORMAL", CHECK_IN_CALL,
        "📢 The **cancellation notice** for **Division 1** — **Round 3** is on the change queue: "
        "it goes to the check-in channel as soon as the queue reaches it.",
        "cancellation notice",
        id="check-in call",
    ),
    *(
        pytest.param(
            phase, round_format, FORECAST,
            "📢 The **cancellation note** for **Division 1** — **Round 3** is on the change "
            "queue: it goes to the forecast channel as soon as the queue reaches it.",
            "cancellation note",
            id=name,
        )
        for phase, round_format, name in ((1, "NORMAL", "phase 1"),
                                          (0, "MYSTERY", "mystery notice"))
    ),
    pytest.param(
        4, "NORMAL", "results.round.cancelled_notice",
        "📢 The **cancellation notes** for **Division 1** — **Round 3** are on the change queue: "
        "they go to the results and standings channels as soon as the queue reaches them.",
        "cancellation notes",
        id="round start",
    ),
]


async def test_a_called_off_round_s_check_in_step_the_queue_drops_says_its_notice_was_not_due(
    tmp_path,
):
    """Test mode, weather, attendance and results on. Division 1's round 3 was called off and its
    check-in notice already given (`checkin_cleared` = 1), and its check-in call (5) is next. The
    change queue drops the ask as not due. Advance replies that the round's cancellation notice,
    not the check-in call, was not due, as weather's and results' steps of a called-off round
    do, and writes nothing to the log channel, as the step did nothing."""
    db_path = await _called_off_db(tmp_path)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET checkin_cleared = 1 WHERE id = ?", (ROUND_ID,))
        await db.commit()
    cog = _make_cog(db_path)
    cog.bot.change_queue.ask = AsyncMock(return_value=None)
    interaction = _interaction()

    await _advance(cog, interaction, _entry(5))

    [(asked_kind, payload, _what, _origin)] = _asked(cog)
    assert (asked_kind, payload["round_id"]) == (CHECK_IN_CALL, ROUND_ID)
    assert _replied(interaction) == (
        "📢 The **cancellation notice** for **Division 1** — **Round 3** was not due."
    )
    assert _log_lines(cog) == []


@pytest.mark.parametrize("phase,round_format,kind,reply,logged", _KEPT_STEPS_ASKED)
async def test_an_advanced_kept_step_says_its_cancellation_notice_is_on_the_queue(
    tmp_path, phase, round_format, kind, reply, logged
):
    """Test mode, weather, attendance and results on. Division 1's round 3 at Silverstone (a
    normal round, or a mystery one for its notice) was called off with nothing posted for it, and
    its check-in call (5), its Phase 1 (1) or mystery notice (0), or its start (4) is next.
    Advance asks the change queue, as the bot, for that step's change of the round: the check-in
    call, the forecast, or results' cancellation notice in place of the submission. It replies
    that the round's cancellation notice, note or notes are on the change queue, naming the
    channel each goes to, and logs each alike: the notice, note or notes as its phase, and the
    round as "3", as every other advance line names it."""
    db_path = await _called_off_db(tmp_path)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET format = ? WHERE id = ?", (round_format, ROUND_ID))
        await db.commit()
    cog = _make_cog(db_path)
    interaction = _interaction()

    await _advance(cog, interaction, _entry(phase))

    assert [(asked_kind, payload["round_id"], origin)
            for asked_kind, payload, _what, origin in _asked(cog)] == [
        (kind, ROUND_ID, ChangeOrigin.BOT)
    ]
    assert _replied(interaction) == reply
    assert _log_lines(cog) == [
        "`Maintainer` (<@77>) | /test-mode advance | Success\n"
        f"  phase: {logged}\n"
        "  division: Division 1\n"
        "  round: 3"
    ]
