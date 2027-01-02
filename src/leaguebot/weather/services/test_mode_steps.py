"""Weather's steps for `/test-mode advance`: what of each round it still has to give or take down,
what advance passes over, and the save that gives one before its time.

Core's `pending_steps_read` hook asks each module which of the rounds it hands over have steps
still pending [ARC-MOD-003]. Weather answers from its own switch, what it has drawn, its records of
the steps reached and of its posts, and the advances asked of the change queue and not yet run; core
hands it the rounds as it reads them, their format, race time and status, and orders what comes
back. Weather reads a round's format itself, from the round it is handed, to tell a mystery round's
notice from Phase 1.

Weather's steps of a round are a mystery round's notice (0), or each of Phases 1 to 3 (1, 2, 3), and
the taking down of its posts a day after it (8). A phase drawn is not offered, nor one whose draw's
moment has been reached, be it waiting, discarded or blocked, nor a notice that is up, waiting or
given up (`RoundPosts.given`), nor one whose moment has been marked as reached, as a note given and
waiting behind a stuck post has no record yet [WTH-TST-005], nor one whose division has no forecast
channel, as giving it would do nothing. A notice taken down for a change to the round is offered, as it is owed again. The taking down is offered while a forecast, a notice or a cancelled round's note
is up. A step of a round whose race has been run is passed over, and advance names it; the taking
down is never passed over. A round called off has its first forecast's step (0 or 1), standing for
the note of its cancellation, while its race is ahead and no note has been given, whatever was
drawn before, and the taking down once the note is up. Nothing is offered while weather is off.

**An advance marks the moment as reached** (`advance_job`), and what follows is what the clock
would have done: the draw's own save, or the comparing that puts a post up or takes it down. So a
step given early is not given again at its own moment [WTH-TST-002]. A taking down given early has
a mark of its own (`TAKEN_DOWN_EARLY`). *Rejected:* marking each post's moments up to it, as the
mark of a notice given early, its round then brought forward, read as the taking down.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import aiosqlite

from leaguebot.core.models.division import DivisionStatus
from leaguebot.core.models.queues import division_queue
from leaguebot.core.models.round import RoundFormat
from leaguebot.core.services.rounds.active_rounds import ActiveRound
from leaguebot.core.services.rounds.round_moments import clean_up_moment
from leaguebot.core.services.seasons.season_service import round_facts_on
from leaguebot.core.services.test_mode.test_mode_service import (
    AdvanceOutcome,
    AdvanceStep,
    AdvanceStepFailed,
    ModuleSteps,
    PendingStep,
    PhaseEntry,
)
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import ChangeOrigin, StepResult, Verdict
from leaguebot.framework.models.posts import PostState
from leaguebot.framework.services.posting.poster import held, issued
from leaguebot.framework.services.posting.wake_up import WakeUp, mark_done, marked_times
from leaguebot.framework.services.queue.change_queue import ChangeQueue, LentReply
from leaguebot.framework.services.queue.change_types import CheckContext, StepContext
from leaguebot.framework.services.queue.job_kinds import SaveJob
from leaguebot.framework.services.queue.queue_records import unfinished
from leaguebot.weather.models.forecast_kinds import (
    ADVANCE,
    CANCELLATION_NOTE_POST,
    FORECAST_POST,
    INVALIDATION_NOTICE,
    MYSTERY_NOTICE_POST,
    POST_KINDS,
    TAKEN_DOWN_EARLY,
    WITHDRAWN_NOTICE_POST,
    forecasts_named,
)
from leaguebot.weather.services.draw_guard import called_off, weather_enabled_on, weather_round_on
from leaguebot.weather.services.draw_step import DRAW_STEP, PHASES, phase_subject
from leaguebot.weather.services.forecast_channel import forecast_channels_on
from leaguebot.weather.services.round_phases import phases_drawn_on
from leaguebot.weather.services.weather_rounds import round_subject, taken_down_early_of

#: The step that takes a round's forecasts, notices and note down, a day after it.
CLEAN_UP_PHASE = 8

#: The kind of round lead each of weather's advance phases goes by, the one map weather's wiring
#: signs its kinds up from, inverted, so the register and these steps cannot drift.
ADVANCE_KINDS = {1: "weather_p1", 2: "weather_p2", 3: "weather_p3", CLEAN_UP_PHASE: "cleanup"}

#: The kind each of weather's steps goes by: its advance phases, and a mystery round's notice (0),
#: which goes by `weather_p1`, its step telling it from Phase 1 by the round's format.
_STEP_KINDS = {0: "weather_p1", **ADVANCE_KINDS}

#: The steps an advance gives, as its save is asked for them; a phase's is `_phase_step(n)`.
_NOTICE, _NOTE, _CLEAN_UP = "notice", "note", "cleanup"


def _phase_step(phase: int) -> str:
    return f"phase_{phase}"


@dataclass(frozen=True)
class RoundPosts:
    """What is recorded of a round's posts, each field the kinds of which it holds: ever up or
    given up; still so (`poster.held`); waiting to go up; up; and coming down."""

    issued: frozenset[str] = frozenset()
    held: frozenset[str] = frozenset()
    waiting: frozenset[str] = frozenset()
    up: frozenset[str] = frozenset()
    coming_down: frozenset[str] = frozenset()

    def given(self, kind: str, *, over: bool) -> bool:
        """Whether the post of *kind* was given and is not owed again: it is up, or was discarded,
        deleted or left; or it was ever so and *over* (the race is run, or the advance command
        took the round's posts down). One taken down for a change to the round is owed again
        [WTH-MYS-015]."""
        return kind in self.held or (over and kind in self.issued)


async def round_posts_on(
    db: aiosqlite.Connection, round_ids: Collection[int]
) -> dict[int, RoundPosts]:
    """The posts recorded of each of *round_ids*, read on *db*."""
    records = {kind: await issued(db, kind) for kind in POST_KINDS}
    standing = {kind: await held(db, kind) for kind in POST_KINDS}
    found: dict[int, RoundPosts] = {}
    for round_id in round_ids:
        of_round = {
            kind: by_subject.get(round_subject(round_id), ())
            for kind, by_subject in records.items()
        }
        found[round_id] = RoundPosts(
            frozenset(
                kind for kind, each in of_round.items()
                if any(record.state is not PostState.WAITING for record in each)),
            frozenset(
                kind for kind in POST_KINDS if round_subject(round_id) in standing[kind]),
            frozenset(
                kind for kind, each in of_round.items()
                if any(record.state is PostState.WAITING for record in each)),
            frozenset(
                kind for kind, each in of_round.items()
                if any(record.state is PostState.UP for record in each)),
            frozenset(
                kind for kind, each in of_round.items()
                if any(record.state is PostState.COMING_DOWN for record in each)),
        )
    return found


async def asked_steps(db_path: str) -> set[tuple[int, str]]:
    """The advances asked of the change queue and not yet run, each as (round, step)."""
    return {
        (int(payload["round_id"]), str(payload["step"]))
        for payload in await unfinished(db_path, (ADVANCE,))
    }


async def pending_steps(
    db_path: str, rounds: Sequence[ActiveRound], *, now: datetime
) -> ModuleSteps:
    """Weather's pending steps of *rounds* as *now* stands, and those advance passes over (see the
    module). Nothing is handed back while weather is off."""
    asked = await asked_steps(db_path)
    async with get_connection(db_path) as db:
        if not await weather_enabled_on(db):
            return ModuleSteps(pending=[], passed_over=[])
        ids = [rnd.round_id for rnd in rounds]
        done = await phases_drawn_on(db, ids)
        # Reached, whatever became of it: one discarded or blocked would not be drawn again by
        # an advance, which would then offer it for good.
        called = await marked_times(db, DRAW_STEP)
        posts = await round_posts_on(db, ids)
        reached = await marked_times(db, MYSTERY_NOTICE_POST)
        noted = await marked_times(db, CANCELLATION_NOTE_POST)
        early = await taken_down_early_of(db, {r.round_id: r.scheduled_at for r in rounds})
        channels = await forecast_channels_on(db, sorted({rnd.division_id for rnd in rounds}))

    pending: list[PendingStep] = []
    passed_over: list[PendingStep] = []
    for rnd in rounds:
        rid = rnd.round_id
        raced = rnd.scheduled_at <= now
        mystery = rnd.format.upper() == "MYSTERY"
        of_round = posts[rid]
        has_channel = bool(channels.get(rnd.division_id))
        off = rnd.status == "CANCELLED" and not rnd.not_held

        def add(phase: int, to: list[PendingStep] = pending) -> None:
            # Of a round called off, the step that stands for a forecast is its note.
            to.append(PendingStep(
                rid, phase, _STEP_KINDS[phase],
                owed_when_called_off=off and phase != CLEAN_UP_PHASE,
            ))

        if off:
            # Owed whatever was drawn or posted before: with nothing up, at the moment the first
            # forecast was due.
            if (
                not raced and has_channel
                and CANCELLATION_NOTE_POST not in of_round.issued | of_round.waiting
                and round_subject(rid) not in noted and (rid, _NOTE) not in asked
            ):
                add(0 if mystery else 1)
        elif mystery:
            given = (
                of_round.given(MYSTERY_NOTICE_POST, over=raced or rid in early)
                or MYSTERY_NOTICE_POST in of_round.waiting or round_subject(rid) in reached
                or (rid, _NOTICE) in asked
            )
            if not given and has_channel:
                add(0, passed_over if raced else pending)
        else:
            for phase in PHASES:
                if (
                    done[rid][phase] or phase_subject(rid, phase) in called
                    or (rid, _phase_step(phase)) in asked
                ):
                    continue
                add(phase, passed_over if raced else pending)
        if of_round.up and rid not in early and (rid, _CLEAN_UP) not in asked:
            add(CLEAN_UP_PHASE)
    return ModuleSteps(pending=pending, passed_over=passed_over)


def _doing(payload: dict[str, Any]) -> str:
    step = str(payload["step"])
    of = f"of round {payload['round_number']} in **{payload['division_name']}**"
    if step == _CLEAN_UP:
        return f"Taking down the forecasts {of}"
    if step == _NOTE:
        return f"Giving the cancellation note {of}"
    if step == _NOTICE:
        return f"Giving the mystery round notice {of}"
    return f"Calling the Phase {step.removeprefix('phase_')} draw {of}"


def advance_job(wake_up: WakeUp, *, now: Callable[[], datetime]) -> SaveJob:
    """The save that gives one of weather's steps before its time, marking its moment as reached
    through *wake_up*. Its check drops it as not due while weather is off, where the round is gone
    or its race has been run, and, for the taking down, where nothing is up."""

    async def check(db: aiosqlite.Connection, ctx: CheckContext) -> Verdict:
        if not await weather_enabled_on(db):
            return Verdict.not_due("the weather module is off")
        round_id, step = int(ctx.payload["round_id"]), str(ctx.payload["step"])
        rnd = await weather_round_on(db, round_id)
        if rnd is None:
            return Verdict.not_due("the round is gone")
        if step == _CLEAN_UP:
            if not (await round_posts_on(db, [round_id]))[round_id].up:
                return Verdict.not_due("no forecast stands")
        elif rnd.facts.scheduled_at <= now():
            return Verdict.not_due("its race has been run")
        elif step == _NOTE and rnd.facts.division_status == DivisionStatus.CANCELLED:
            return Verdict.not_due("its division is cancelled")
        return Verdict.go()

    async def run(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        round_id, step = int(ctx.payload["round_id"]), str(ctx.payload["step"])
        subject = round_subject(round_id)
        if step == _CLEAN_UP:
            rnd = await weather_round_on(db, round_id)
            assert rnd is not None  # the check found it, on this save's own connection
            await mark_done(
                db, TAKEN_DOWN_EARLY, subject, clean_up_moment(rnd.facts.scheduled_at))
        elif step == _NOTE:
            await wake_up.reach(db, CANCELLATION_NOTE_POST, subject)
        elif step == _NOTICE:
            await wake_up.reach(db, MYSTERY_NOTICE_POST, subject)
        else:
            phase = int(step.removeprefix("phase_"))
            await wake_up.reach(db, DRAW_STEP, phase_subject(round_id, phase))
        return StepResult(touches=(division_queue(int(ctx.payload["division_id"])),))

    return SaveJob(
        kind=ADVANCE, check=check, run=run, doing=_doing,
        queue=lambda payload: division_queue(int(payload["division_id"])),
        name=lambda payload: f"{ADVANCE}:{payload['round_id']}:{payload['step']}",
    )


async def _named_up_on(db: aiosqlite.Connection, round_id: int) -> str:
    """What a taking down of *round_id* deletes, as advance's reply names it, read on *db*."""
    subject = round_subject(round_id)
    up = {
        kind: [
            record for record in (await issued(db, kind)).get(subject, ())
            if record.state is PostState.UP
        ]
        for kind in POST_KINDS
    }
    phases = [int(record.facts["phase"]) for record in up[FORECAST_POST]]
    phases += [0] if up[MYSTERY_NOTICE_POST] else []
    phases += [INVALIDATION_NOTICE] if up[WITHDRAWN_NOTICE_POST] else []
    if not up[CANCELLATION_NOTE_POST]:
        return forecasts_named(phases)
    if not phases:
        return "the cancellation note"
    return f"{forecasts_named(phases)} and the cancellation note"


def advance_steps(queue: ChangeQueue, db_path: str) -> dict[str, AdvanceStep]:
    """The step `/test-mode advance` runs for each of weather's kinds: the three phases and the
    taking down, each asking *queue* to give it (`advance_job`).

    A round's `weather_p1` step is its notice where its format is mystery and Phase 1 otherwise,
    and a called-off round's is the note of its cancellation, in the forecast's place. A fault is
    named as the entry names its step: the notice (phase number 0), or the phase and its track.
    """

    async def ask(
        entry: PhaseEntry, step: str, facts: Any, lent: LentReply | None = None
    ) -> int | None:
        payload = {
            "round_id": entry["round_id"], "step": step, "division_id": facts.division_id,
            "division_name": facts.division_name, "round_number": facts.round_number,
        }
        what = _doing(payload)
        return await queue.ask(
            ADVANCE, payload, what=what[:1].lower() + what[1:], origin=ChangeOrigin.BOT,
            lent=lent)

    async def read_facts(round_id: int) -> Any:
        async with get_connection(db_path) as db:
            return await round_facts_on(db, round_id)

    def phase_step(phase: int) -> AdvanceStep:
        async def run(entry: PhaseEntry, lent: LentReply) -> AdvanceOutcome:
            division, number = entry["division_name"], entry["round_number"]
            notice = entry["phase_number"] == 0
            off = False
            try:
                facts = await read_facts(entry["round_id"])
                if facts is not None:
                    off = phase == 1 and called_off(facts)
                    notice = phase == 1 and (notice or facts.format == RoundFormat.MYSTERY)
                step = _NOTE if off else _NOTICE if notice else _phase_step(phase)
                asked = None if facts is None else await ask(entry, step, facts, lent)
            except Exception as exc:  # noqa: BLE001 — named by the command, which reports it
                if entry["phase_number"] == 0:
                    raise AdvanceStepFailed("the Mystery Round notice") from exc
                raise AdvanceStepFailed(f"Phase {phase}", track=entry["track_name"]) from exc
            if off:
                if asked is None:
                    return AdvanceOutcome.not_due(
                        f"📢 The **cancellation note** for **{division}** — "
                        f"**Round {number}** was not due."
                    )
                return AdvanceOutcome.asked(
                    f"📢 The **cancellation note** for **{division}** — **Round {number}** is on "
                    f"the change queue: it goes to the forecast channel as soon as the queue "
                    f"reaches it.",
                    f"  phase: cancellation note\n  division: {division}\n  round: {number}",
                )
            if notice:
                if asked is None:
                    return AdvanceOutcome.not_due(
                        f"🔮 The **Mystery Round notice** for **{division}** — "
                        f"**Round {number}** was not due: its race has been run."
                    )
                return AdvanceOutcome.asked(
                    f"🔮 The **Mystery Round notice** for **{division}** — **Round {number}** "
                    f"is on the change queue: it goes to the division forecast channel as soon "
                    f"as the queue reaches it.",
                    f"  phase: Mystery Round notice\n  division: {division}\n"
                    f"  round: {number}",
                )
            if asked is None:
                return AdvanceOutcome.not_due(
                    f"⏩ **Phase {phase}** for **{division}** — **Round {number}** was not due: "
                    f"its race has been run."
                )
            return AdvanceOutcome.asked(
                f"⏩ **Phase {phase}** for **{division}** — **{entry['track_name']}** is on the "
                f"change queue: its forecast goes to the forecast channel and its calculation "
                f"to the log channel as soon as the queue reaches it.",
                f"  phase: {phase}\n  division: {division}\n  track: {entry['track_name']}\n"
                f"  round: {number}",
            )

        return run

    async def clean_up(entry: PhaseEntry, _lent: LentReply) -> AdvanceOutcome:
        division, number = entry["division_name"], entry["round_number"]
        try:
            facts = await read_facts(entry["round_id"])
            async with get_connection(db_path) as db:
                named = await _named_up_on(db, entry["round_id"])
            asked = None if facts is None else await ask(entry, _CLEAN_UP, facts)
        except Exception as exc:  # noqa: BLE001 — named by the command, which reports it
            raise AdvanceStepFailed("the forecast cleanup") from exc
        if asked is None:
            return AdvanceOutcome.not_due(
                f"🧹 The **forecast cleanup** for **{division}** — **Round {number}** was not "
                f"due: no forecast stands."
            )
        return AdvanceOutcome.asked(
            f"🧹 The **forecast cleanup** for **{division}** — **Round {number}** is on the "
            f"change queue: it deletes {named} as soon as the queue reaches it.",
            f"  phase: cleanup\n  division: {division}\n  round: {number}",
        )

    return {
        "weather_p1": phase_step(1), "weather_p2": phase_step(2), "weather_p3": phase_step(3),
        "cleanup": clean_up,
    }
