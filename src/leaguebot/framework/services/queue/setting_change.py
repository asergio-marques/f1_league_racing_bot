"""One settings change, built from a `Setting`: the value, its audit entry and its line, saved together (bar a step that carries the line).

Every settings command, core's own and those of results, weather, attendance, images and signup,
declares a `Setting`, and `setting_change` turns it into a `ChangeType` for the change queue
(`change_queue`), so that the line, the audit entry's being written, the answer for a value already
held and the answer for a fault are decided in one place (each setting's save builds the audit
record itself). `docs/design/architecture.md`, "How a change is carried out", designs the queue; the
core specification's section of that name holds the rules a league sees. This module holds the
engineering decisions, each pinned by a test in `tests/framework/test_setting_change.py`.

**"Nothing changed" is judged in the save,** on the connection that writes, never at the ask: a
change waiting ahead may set the value or move it away. A request for a value already held is
acknowledged and then answered "Nothing changed", with a line saying so and no audit entry; it is
never refused.

**The check as the change starts is the last judgement of the state against queued writers.**
Settings are written only on the league lane, one change at a time, and conversation lanes may not
write these tables. No other setting ever runs beside it: an overtaking setting (below) runs ahead
of its lane's stopped head, never beside it, and the queue keeps that overtaking change running to
the end before the head is tried again, so no second writer can land between a check and its save.
The save judges only held or not. For a setting with steps before its save their readings are its
last judgement too (a switch-on's reading of what holds each channel it kept), and the invariant
behind it is that the steps before the save and the save end on a fault: a switch-on is never a
stopped head, so no channel setting overtaking a stop can run ahead of it between a step and its
save. The save is handed what the steps found (`FOUND`), read from the steps the queue keeps.

**A setting a league repairs itself with overtakes a stop on the league lane.**
`Setting.repairs_the_bot` is read once, here, to set the change type's `overtakes_a_stop` — never a
list of kinds kept in the queue itself. It marks two kinds of setting. One is the settings that
are a league's way back into the bot, which the core specification calls out as such when one is
wrong or gone: a league locked out by a stopped job on the league lane would have no way to clear
it. The other is every setting that points the bot at a channel, whichever module owns it: a stop
notice for a channel gone tells the league to set the channel and press Retry, and a setting
waiting behind the stop it is meant to clear could never do it, a stopped post not being one a
league can always discard. A setting of either kind sets the flag itself, and a channel setting
added later must. The queue (`QueueOrder.heads`, `_choose`) lets such a change run ahead of its
lane's stopped head, which stays stopped, while every ordinary change still waits behind it: the
lane still runs one change at a time, never two of its jobs interleaved — a repair simply jumps the
queue behind a stop, runs to its own end, and only then is the stopped head tried again. *Rejected:*
a lane of the repair settings' own, beside the league's, which would let two lanes write the
league's configuration at once, each save re-judging the other's.

**The line is formed here and nowhere else:** `{member} | {command} | {outcome}`, the values beneath
it, saved in the same save as the value and its audit entry. A save is handed only the connection
and the payload, never the actor or the clock: the queue stamps the audit entry. No settings code
reads the wall clock. (A penalty's change that recalculates, below, wraps the save and is handed the
step's context, to apply sanctions as the bot.)

**A setting never holds up the queue, bar one that recalculates and posts as `/attendance sync`
does.** Such a change follows the sync's rule whatever starts it, a setting included: its cards,
lineups and sheets stop the lane where Discord refuses them, for a league manager to Retry or a
league admin to Discard, since a sanction card lost is worse than a lane held
(`penalty_recalculation`). Its check, its Reserve capacity read, its save and the roles' job, which
the sync also ends on a fault, end on a fault as below, and it declares the tables it writes as
every setting does. Otherwise a setting never holds up the queue: its save, its check as it comes up
to run and the steps after it end on a fault instead of stopping the lane (`Step.on_fault`,
`ChangeType.on_check_fault`): a settings change is one atomic save, so a fault is cured one of two
ways and nothing behind it on the lane ever waits on it. A save that faults has been rolled back
whole, so nothing is saved, the member is told so and to run it again (`NOTHING_SAVED`, or the
setting's own words), and the log channel gets the failure line — the cure is asking again. A step
after the save, which the setting does not need (checking it against the templates, arming or
removing a timed job, granting a role to every driver), leaves the setting saved: asking again with
the same value now saves nothing and repeats no step, so the cure is instead whatever the reply
names — what was not done, or what to do by hand (`After.fault_reply`). *Rejected:* a bespoke change
type per command, which forms the line, the audit and the fault answer a score of ways; and a step
catching its own fault, which could not undo its partial writes nor catch what fails after it
returns (see `change_queue`).

**A setting may run steps before its save** (`Setting.before`), which the save waits on: a module's
kept channels checked before it is switched on. The change opens with the first and each plans the
next, the save after the last, so the queue carries the order and a restart resumes it. A fault in
one ends the setting as a fault in the save does: nothing is saved, no `SAVE` is planned, the
member is told so and to run it again (`NOTHING_SAVED`), one failure line is written and the lane
goes on. A step may instead end the setting refused (`HALTED`): its result gives the reply and the
reason, no `SAVE` is planned, and the one line, a ⛔ refusal, is formed here from the reason, the
step writing none. Either way nothing is saved and nothing is audited. **A step that changes
something on Discord declares an undo** (`Before.undo`), planned as a job of the change where a
later step before the save halts or faults, or the save does, last step first, so that nothing is
half-set [ARC-MOD-024] and a restart finishes it; a step that ends on a fault part-way
takes back its own partial work before it raises, and the undo is for work it finished. Where
Discord refuses the take-back, the step raises `StepFailedOnDiscord` with a notice of what was left
and how to put it right: the reply to the member and the failure line carry it. *Rejected:* an
`After` step that undoes the switch-on, which would leave the module on for a moment and whose undo
is a second save that can itself fail; and the check in `check()`, which carries no findings and
runs at the ask as well.

**Recorded twice, in one save, but for a step that carries the line.** The value, its audit entry
and its line share one save, save where a step after it `carries_line` (the arming of the daily
portrait job, and a role's grant to every driver where the one it replaces is gone from the
server): the value and the audit entry share the save, the line is kept in its result, and the
carrying step writes it once it has succeeded, so that a failed arming, or a failed grant,
records no success. A restart between the two reaches the carrying step as the change carries
on. The steps after the save are planned only where the save changed something.

**A setting is confined to the tables it declares** (`Setting.writes`, the queue's authoriser): a
save writing another table raises, is rolled back and ends as any fault in the save.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import aiosqlite

from leaguebot.framework.models.change import (
    AuditRecord,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.framework.utils.interaction_errors import failure_line, failure_reply
from leaguebot.framework.utils.log_lines import refusal_line

#: What a fault in a setting's save, or in its check as it comes up to run, says became of it.
#: `{command}` is the command to run again.
NOTHING_SAVED = "Nothing was saved. Run `{command}` again to retry."

#: The name of the step that saves the setting.
SAVE = "save"

#: The key, in the payload the save is handed, of what the steps before it found: each step's
#: result, by the step's name. Read from the steps the queue keeps, so that a restart between a step
#: and the save hands the save the same findings; the change's own payload is not rewritten.
FOUND = "found"

#: The key, in a step before the save's result, of a halt: the step found the setting cannot go
#: ahead, and the value is `{"reply": the member's answer, "reason": what the ⛔ line says}`.
HALTED = "halted"

#: The key, in the result of a step that ended on a fault, of the notice it left: what it left on
#: Discord and how to put it right (`StepFailedOnDiscord.notice`), added to the reply.
LEFT = "left"

#: The key, in the save's result, of the line kept back for a step that carries it.
_KEPT_LINE = "setting_line"


@dataclass(frozen=True)
class Saved:
    """What a setting's save did on the connection it was handed (never committing).

    *changed* is whether the value moved; *audits* are its audit entries, empty where nothing
    changed; *details* are the values beneath the line; *outcome* is the line's outcome where it
    is neither `Success` nor `Nothing changed`; *also* are the outcomes of further lines the save
    writes under the same member and command, each a line of its own beneath the first, and written
    only where *changed*; *result* is what the setting's `reply` reads; *then* are the steps of
    `Setting.after` to run, planned only where *changed*.
    """

    changed: bool
    audits: tuple[AuditRecord, ...] = ()
    details: tuple[str, ...] = ()
    outcome: str | None = None
    also: tuple[str, ...] = ()
    result: dict[str, Any] = field(default_factory=dict)
    then: tuple[PlannedStep, ...] = ()


#: The key, in a carrying step's own result, of the outcome word it reports in place of
#: "Success" — "Success, with faults" where the step has something Discord refused to report
#: without raising (the hub's permissions): the step still succeeded, so the line is
#: still written, but not as a plain success.
RENAMED_OUTCOME = "renamed_outcome"


@dataclass(frozen=True)
class After:
    """A step after the save that the setting does not need: it may fail without holding the lane.

    *step* is an `ACT` step, or a `DELETE` step where a `NotFound` should complete it (the old
    message is gone already); *fault_reply* takes the payload and the reply so far and returns the
    reply that says what was not done; *carries_line* makes the success line wait for the step
    and be written by it once it succeeds. A carrying step may rename the outcome word itself
    (`"Success, with faults"`) by putting it under `RENAMED_OUTCOME` in its own result, for a
    fault it reports rather than raises.
    """

    step: Step
    fault_reply: Callable[[dict[str, Any], str], str]
    carries_line: bool = False


@dataclass(frozen=True)
class Before:
    """A step before the save that the save waits on: a fault in it ends the setting, nothing saved.

    *step* is an `ACT` step. It runs ahead of the save, in the order the setting lists them, and
    the save is planned only once the last has returned.

    *undo*, where a step changes something on Discord, is an `ACT` step that takes back what
    *step* did once it has returned. It is planned, as a job of the change, where a later step
    before the save halts or faults, or the save does; it reads what *step* found from the steps
    the queue keeps (`StepContext.steps`), never from memory, so that a restart finishes it. Where
    *step* itself ends on a fault part-way it takes back its own partial work before it raises
    again: an undo is for finished work only. The undos of the steps that returned run last first.
    Where Discord refuses what an undo takes back, it raises `StepFailedOnDiscord` with a notice.
    """

    step: Step
    undo: Step | None = None


@dataclass(frozen=True)
class Setting:
    """One settings command's change, as `setting_change` builds it.

    *kind* names the change type; *command* is the command as the line names it
    ("/weather config phase-1-deadline"); *doing* says what the change does, for the
    acknowledgement; *check* judges a request at the ask and as it starts; *save* writes on the
    connection it is handed and returns what it did; *reply* forms the member's answer from the
    payload and every step's result, by step name; *writes* are the tables the save may write;
    *not_saved* is what a fault's reply says became of the change, or a function of the payload
    that returns it, for a setting whose command is a paste as well as a single value (the reply
    to a check that raises as the change starts is formed from the payload, as the outcome is);
    *after* are the steps that may follow the save, by name; *before* are the steps that run ahead
    of it and that it waits on. *repairs_the_bot* marks a league's
    repair settings, the four that let it back into the bot and every channel setting, and makes
    the change type `overtakes_a_stop`, so that it can still be asked for, and run, while the
    league's lane is stopped on something else — see the module docstring.
    """

    kind: str
    command: Callable[[dict[str, Any]], str]
    doing: Callable[[dict[str, Any]], str]
    check: Callable[[CheckContext], Awaitable[Verdict]]
    save: Callable[[aiosqlite.Connection, dict[str, Any]], Awaitable[Saved]]
    reply: Callable[[dict[str, Any], Mapping[str, dict[str, Any]]], str]
    writes: tuple[str, ...]
    not_saved: str | Callable[[dict[str, Any]], str] = NOTHING_SAVED
    after: Mapping[str, After] = field(default_factory=dict)
    before: tuple[Before, ...] = ()
    repairs_the_bot: bool = False


def _line(named: str, command: str, saved: Saved) -> str:
    """The log line of a save: member, command and outcome, the values beneath."""
    outcome = saved.outcome or ("Success" if saved.changed else "Nothing changed")
    return "\n".join(
        [f"{named} | {command} | {outcome}", *(f"  {detail}" for detail in saved.details)]
    )


def _failed(
    ctx: StepContext, error: BaseException, then: tuple[PlannedStep, ...] = ()
) -> StepResult:
    """A step ended on a fault: its mark, and the failure line; *then* are the undos to run.

    A step that leaves something on Discord raises `StepFailedOnDiscord` with a *notice* saying
    what and how to put it right. The line names the kind of fault from the cause the step chained
    it from, or from its reason where it chained none, never `StepFailedOnDiscord`, and carries the
    notice beneath it; the notice is kept in the result as `left`, for the reply to add
    (`outcome`).
    """
    marks: dict[str, Any] = {"failed": True}
    cause = error
    while isinstance(cause, StepFailedOnDiscord) and cause.__cause__ is not None:
        cause = cause.__cause__
    line = failure_line(
        ctx.what, ctx.named, cause,
        kind=cause.reason if isinstance(cause, StepFailedOnDiscord) else None,
    )
    if isinstance(error, StepFailedOnDiscord) and error.notice:
        marks[LEFT] = error.notice
        line = f"{line}\n{error.notice}"
    return StepResult(result=marks, lines=(line,), then=then)


def _undos(befores: Sequence[Before]) -> tuple[PlannedStep, ...]:
    """The undos of *befores*, which have returned, as the jobs that run them: last step first."""
    return tuple(PlannedStep(before.undo.name) for before in reversed(befores) if before.undo)


def _lowered(text: str) -> str:
    return text[:1].lower() + text[1:]


def _not_saved(setting: Setting, payload: dict[str, Any]) -> str:
    """What a fault in *setting*'s change says became of it, for the change of *payload*."""
    words = setting.not_saved
    return words(payload) if callable(words) else words


def _check_fault_reply(setting: Setting, what: str, payload: dict[str, Any]) -> str:
    """The reply for a check that raised as the change started, formed as the outcome path forms
    the reply to a fault in the save: the setting's own words for its payload, the command filled
    in."""
    return failure_reply(
        what, _not_saved(setting, payload).format(command=setting.command(payload))
    )


def _after_step(after: After) -> Step:
    """*after*'s step as the change runs it: ending on a fault, and writing the line it carries.

    A step's own lines are joined beneath the kept line as one post, word for word, rather than
    posted apart from it: a carrying step may add its own detail (the given/not-given lines of
    a role's grant to every driver) to what the save already has to say, never only stand in
    for it.
    """
    inner = after.step

    async def run(ctx: StepContext) -> StepResult:
        result = await inner.run(ctx)
        if not after.carries_line:
            return result
        kept = next(
            ((view.result or {}).get(_KEPT_LINE) for view in ctx.steps if view.name == SAVE), None
        )
        if kept is None:
            return result
        renamed = result.result.get(RENAMED_OUTCOME)
        if renamed is not None:
            first, _sep, rest = kept.partition("\n")
            before, _sep, _old_outcome = first.rpartition(" | ")
            kept = "\n".join((f"{before} | {renamed}", rest)) if rest else f"{before} | {renamed}"
        return dataclasses.replace(result, lines=("\n".join((kept, *result.lines)),))

    return dataclasses.replace(inner, run=run, on_fault=_failed)


def _before_step(before: Before, following: str, earlier: Sequence[Before] = ()) -> Step:
    """*before*'s step as the change runs it: ending on a fault, and planning the step *following*.

    A step's own `then` stays, and the next step of the setting follows it. A step that returns
    `HALTED` ends the setting refused: no step follows, and the one line, a refusal, is formed here
    from its reason, the step returning no lines of its own. Where the step halts or faults, the
    undos of the *earlier* steps, which have returned, are planned in its place.
    """
    inner = before.step

    async def run(ctx: StepContext) -> StepResult:
        result = await inner.run(ctx)
        halted = result.result.get(HALTED)
        if halted is not None:
            return StepResult(
                result={HALTED: halted},
                lines=(refusal_line(ctx.named, ctx.what, halted["reason"]),),
                then=_undos(earlier),
            )
        return dataclasses.replace(result, then=(*result.then, PlannedStep(following)))

    return dataclasses.replace(
        inner, run=run, on_fault=lambda ctx, error: _failed(ctx, error, _undos(earlier))
    )


def setting_change(setting: Setting) -> ChangeType:
    """The change type of *setting*: its steps before the save, one `SAVE` step, then whatever
    steps after it its save plans.

    See the module for what the change does with a value already held, a fault and the line.
    """
    carriers = {name for name, after in setting.after.items() if after.carries_line}
    before_names = [before.step.name for before in setting.before]
    order = [*before_names, SAVE]

    async def save(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        found = {
            view.name: dict(view.result)
            for view in ctx.steps
            if view.name in before_names and view.result is not None
        }
        payload = {**ctx.payload, FOUND: found} if found else ctx.payload
        saved = await setting.save(db, payload)
        planned = saved.then if saved.changed else ()
        line = _line(ctx.named, setting.command(ctx.payload), saved)
        result: dict[str, Any] = {"changed": saved.changed, **saved.result}
        lines: tuple[str, ...] = (line,)
        if any(step.name in carriers for step in planned):
            result[_KEPT_LINE] = line
            lines = ()
        if saved.changed:
            command = setting.command(ctx.payload)
            lines = (*lines, *(f"{ctx.named} | {command} | {outcome}" for outcome in saved.also))
        return StepResult(
            result=result,
            audits=saved.audits if saved.changed else (),
            lines=lines,
            then=planned,
        )

    async def describe(ctx: StepContext) -> str:
        return _lowered(setting.doing(ctx.payload))

    def outcome(ctx: OutcomeContext) -> str:
        results = {view.name: dict(view.result) for view in ctx.steps if view.result is not None}
        left = [str(each[LEFT]) for each in results.values() if each.get(LEFT)]
        if any(results.get(name, {}).get("failed") for name in (*before_names, SAVE)):
            not_saved = _not_saved(setting, ctx.payload).format(
                command=setting.command(ctx.payload)
            )
            return failure_reply(ctx.what, " ".join((not_saved, *left)))
        for name in before_names:
            halted = results.get(name, {}).get(HALTED)
            if halted is not None:
                return "\n".join((str(halted["reply"]), *left))
        reply = setting.reply(ctx.payload, results)
        for view in ctx.steps:
            after = setting.after.get(view.name)
            if after is not None and (view.result or {}).get("failed"):
                reply = after.fault_reply(ctx.payload, reply)
        return reply

    steps: dict[str, Step] = {
        **{
            before.step.name: _before_step(before, order[index + 1], setting.before[:index])
            for index, before in enumerate(setting.before)
        },
        **{
            before.undo.name: dataclasses.replace(before.undo, on_fault=_failed)
            for before in setting.before
            if before.undo is not None
        },
        SAVE: Step(
            SAVE, StepKind.SAVE, save, describe=describe,
            on_fault=lambda ctx, error: _failed(ctx, error, _undos(setting.before)),
        ),
        **{name: _after_step(after) for name, after in setting.after.items()},
    }
    return ChangeType(
        kind=setting.kind,
        opening=(PlannedStep(order[0]),),
        steps=steps,
        check=setting.check,
        key=lambda payload: f"{setting.kind}|{json.dumps(payload, sort_keys=True)}",
        doing=setting.doing,
        outcome=outcome,
        writes=setting.writes,
        on_check_fault=lambda what, payload, _error: _check_fault_reply(setting, what, payload),
        overtakes_a_stop=setting.repairs_the_bot,
    )


__all__ = [
    "After", "Before", "FOUND", "HALTED", "LEFT", "NOTHING_SAVED", "RENAMED_OUTCOME", "SAVE", "Saved",
    "Setting", "setting_change",
]
