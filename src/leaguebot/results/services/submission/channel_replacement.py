"""`results.submission.replace_channel`: a round's submission channel deleted by hand, replaced on
the change queue (#1023).

A league that deletes a round's submission channel loses the only place its submission or its
review can be worked. This change, the bot's, on the league lane, gives the round a fresh one
[RES-SUB-013, RES-REV-011, RES-REV-013]. Its payload is ``round_id``, ``channel_id`` (the deleted
one), ``round_number`` and ``division_name`` (`channel_replacement_request`).

**It is due only while the round's submission row, not closed, names the deleted channel and the
round is neither final nor cancelled.** That drops the bot's own deletions, each of which closes
or deletes the row, or ends the round, first, and a second request for one deletion.

**The stage is decided as the change runs, not as it is asked**, since an approval, a swap or a
last paste may be ahead of it on the queue. Its first job, ``settle``, is one save:

- sessions still to be entered and no review up: a first submission. It is cleared as a restart
  clears it (`clear_submission_on`), the log channel is told, and `results.submission.open` is
  asked as a follow-on. No channel is deleted.
- every session entered as not held: nothing. `results.submission.all_cancelled` is in hand and
  ends the round; where its resubmission's swap is still queued behind this change, it closes the
  channel the row names by then.
- otherwise the round is in, or owed, a review, and two jobs are planned. ``create_channel``
  creates the channel as the opening does and, in its record, points the round's row at it, clears
  every prompt's and approval question's message id and drops the round's pickers. It names, as it
  runs, who started a resubmission under way, a save not waiting on Discord. ``ask_review`` tells
  the log channel and asks the review back: `results.appeals.open` where the round awaits appeal
  verdicts, else `results.review.open`, ending a resubmission under way as a restart does. Where
  an opening of the round is already in hand it asks none: that one finds the new channel itself.

**What a prompt left stopped on the deleted channel's lane still owed is carried over.** Such a
`results.review.prompt` is dropped once the row names another channel, so ``ask_review`` reads it
first: tables it says stand are not posted again; where one was discarded, or held back by another
round's amendment, the review is asked to post all afresh and its lines naming them are written
here; a cancel's or a failure's line and record are carried, with the name of the member who
cancelled, or who pressed Resubmit. A prompt asked without publishing says nothing of the tables:
the round's row does.

**A round still waiting for an earlier one is owed no review** (`review_wait`): ``ask_review``
tells the log channel that its results are kept and which rounds it goes on waiting for, and asks
`results.review.wait` in the new channel in its place [RES-REV-011].

**A review is asked back with its tables as they are owed**, whether or not another round of the
division is being amended: the opening's save holds them back while it is (`review_open_change`).
``ask_review`` reads the amendment only to word its lines, and **the log channel is told once that
the tables are held back**. The lines carried over from a prompt left stopped on the deleted
channel say what posts a table held back, and its own line adds that the round's tables are held
back and that approving the reports posts them all, whether or not the prompt had stood. It adds
nothing where a stopped prompt's held-back line is carried over, where the opening that follows
records it as Incomplete, or for an appeals review, the reports' approval having posted the tables.
Only an opening asked for a member and returning from no resubmission records it, whether
``ask_review`` asks for it or finds it already in hand: the bot's writes no line, and a cancel's or
a failure's its own alone.

**None of the three jobs can be discarded**: the round would have no submission channel, or take no
results, until the bot restarts. Each does nothing, or is dropped, where the row is gone or closed,
no longer names the channel concerned, or the round is over, so a Retry always clears it.
"""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

import aiosqlite

from leaguebot.core.models.round import RoundStatus
from leaguebot.core.services.seasons import season_service
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    ChangeOrigin,
    FollowOn,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    Step,
    StepContext,
)
from leaguebot.framework.services.queue.queue_records import unfinished_on
from leaguebot.framework.utils.log_lines import name_of_member
from leaguebot.results.services.review import review_open_change, review_wait
from leaguebot.results.services.round_amendment.amendment_writes import another_round_amended_on
from leaguebot.results.services.submission import resubmission_failure, submission_changes
from leaguebot.results.services.submission.result_submission_service import expected_session_on
from leaguebot.results.services.submission.submission_steps import (
    CREATE_CHANNEL,
    REPLACE_CHANNEL_KIND,
    channel_replacement_request,
    create_channel_step,
)
from leaguebot.results.stores import submission_store

if TYPE_CHECKING:
    from leaguebot.core.services.settings.config_service import ConfigService

__all__ = [
    "KIND", "ask_channel_replacement", "channel_replacement_change", "round_of_open_submission",
]

KIND = REPLACE_CHANNEL_KIND
SETTLE = "settle"
ASK_REVIEW = "ask_review"

_OVER = (RoundStatus.FINAL, RoundStatus.CANCELLED)


async def _standing_on(
    db: aiosqlite.Connection, round_id: int, channel_id: int,
) -> tuple[aiosqlite.Row, season_service.RoundFacts] | None:
    """The round's submission row and its facts, where the row, not closed, names *channel_id* and
    the round is neither final nor cancelled; else None."""
    row = await (
        await db.execute(
            "SELECT channel_id, closed, in_penalty_review, results_posted, resubmitting, "
            "resubmit_started_by, prompt_message_id, appeals_prompt_message_id "
            "FROM round_submission_channels WHERE round_id = ?",
            (round_id,),
        )
    ).fetchone()
    facts = await season_service.round_facts_on(db, round_id)
    if (
        row is None or facts is None or row["closed"] or int(row["channel_id"]) != channel_id
        or facts.status in _OVER
    ):
        return None
    return row, facts


async def _standing(ctx: StepContext | CheckContext) -> bool:
    """Whether the round still names the deleted channel and is not over."""
    async with get_connection(ctx.db_path) as db:
        return await _standing_on(
            db, int(ctx.payload["round_id"]), int(ctx.payload["channel_id"])
        ) is not None


def channel_replacement_change(*, config: ConfigService) -> ChangeType:
    """The `results.submission.replace_channel` change type, for the builder to register; see the
    module. *config* reads the league's roles and interaction channel on the save's connection."""

    async def check(ctx: CheckContext) -> Verdict:
        if not await _standing(ctx):
            return Verdict.not_due("the round no longer names that channel, or is over")
        return Verdict.go()

    async def settle(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.payload
        round_id = int(payload["round_id"])
        deleted = int(payload["channel_id"])
        standing = await _standing_on(db, round_id, deleted)
        if standing is None:
            return StepResult(result={"settled": False})
        row, facts = standing
        statuses = [
            found["status"]
            for found in await (
                await db.execute(
                    "SELECT status FROM session_results WHERE round_id = ?", (round_id,)
                )
            ).fetchall()
        ]
        expected = await expected_session_on(db, round_id)
        if expected is not None and not row["in_penalty_review"]:
            await submission_changes.clear_submission_on(db, round_id)
            cleared = "The sessions entered so far were cleared. " if statuses else ""
            return StepResult(
                result={"settled": True},
                lines=(
                    f"⚠️ The submission channel of round {facts.round_number} "
                    f"({facts.division_name}) was deleted before its last session was entered.\n"
                    f"  {cleared}The submission is being opened again in a new channel: give "
                    "every session again.",
                ),
                follow_ons=(FollowOn(
                    submission_changes.KIND, {"round_id": round_id},
                    f"Opening round {facts.round_number}'s results submission afresh",
                ),),
            )
        if expected is None and statuses and all(status == "CANCELLED" for status in statuses):
            return StepResult(result={"settled": True})
        create: dict[str, Any] = {
            **submission_changes.submission_channel_request(
                await config.get_server_config_on(db), facts
            ),
            **payload,
        }
        # Read before the record clears the ids. Nothing was staged unless the review the round is
        # in had its own prompt standing: the reports' stays named after their approval, and a
        # resubmission's swap or Cancel leaves it named until the review's next prompt is up, or
        # is found to have no channel to stand in (`review_open_change`).
        own_prompt = (
            "appeals_prompt_message_id" if facts.status is RoundStatus.AWAITING_APPEAL_VERDICTS
            else "prompt_message_id"
        )
        opening = await unfinished_on(
            db, (review_open_change.KIND, review_open_change.APPEALS_OPEN_KIND)
        )
        # A prompt left in an earlier deleted channel says nothing of the one this one had.
        prompting = [
            asked for asked in await unfinished_on(db, (review_open_change.PROMPT_KIND,))
            if asked.get("channel_id") == deleted
        ]
        opened = (
            bool(row["in_penalty_review"]) and row[own_prompt] is not None
            and not row["resubmitting"]
            and not any(asked.get("round_id") == round_id for asked in (*opening, *prompting))
        )
        return StepResult(
            result={"settled": True, "opened": opened},
            then=(PlannedStep(CREATE_CHANNEL, create), PlannedStep(ASK_REVIEW)),
        )

    async def record_channel(
        db: aiosqlite.Connection, ctx: StepContext, result: StepResult,
    ) -> None:
        """Point the round's row at the channel just made, with no message of the deleted one left
        named on it, and drop its pickers, in the save that marks the job done."""
        round_id = int(ctx.step_payload["round_id"])
        made = result.result or {}
        await submission_store.move_to_channel(
            db, round_id, int(ctx.step_payload["channel_id"]), int(made["channel_id"])
        )

    shared_create = create_channel_step(record_channel)

    async def create(ctx: StepContext) -> StepResult:
        async with get_connection(ctx.db_path) as db:
            row = await (
                await db.execute(
                    "SELECT resubmitting, resubmit_started_by FROM round_submission_channels "
                    "WHERE round_id = ?",
                    (int(ctx.payload["round_id"]),),
                )
            ).fetchone()
        named = (
            await name_of_member(ctx.bot, row["resubmit_started_by"])
            if row is not None and row["resubmitting"] else None
        )
        made = await shared_create.run(ctx)
        if named is None:
            return made
        return replace(made, result={**(made.result or {}), "started_by_named": named})

    async def ask_review(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.payload
        round_id = int(payload["round_id"])
        deleted = int(payload["channel_id"])
        done = {view.name: view.result or {} for view in ctx.steps}
        made = done.get(CREATE_CHANNEL, {})
        standing = (
            await _standing_on(db, round_id, int(made["channel_id"]))
            if "channel_id" in made else None
        )
        if standing is None:
            return StepResult(result={"asked": False})
        row, facts = standing
        channel_id = int(row["channel_id"])
        number, division = facts.round_number, facts.division_name

        if await review_wait.review_waits_on(db, round_id):
            waited = await review_wait.rounds_waited_for_on(db, round_id)
            return StepResult(
                result={"asked": True},
                lines=(
                    f"⚠️ The submission channel of round {number} ({division}) was deleted.\n"
                    f"  A new one was created: <#{channel_id}>. The round's results are kept, and "
                    f"it goes on waiting for {review_wait.named_rounds(waited)} to be final or "
                    "cancelled.",
                ),
                follow_ons=(review_wait.wait_request(
                    round_id, channel_id, round_number=number, division_name=division,
                ),),
            )

        owed = [
            prompt
            for prompt in await unfinished_on(db, (review_open_change.PROMPT_KIND,))
            if prompt.get("round_id") == round_id and prompt.get("channel_id") == deleted
        ]
        # A prompt stopped with tables discarded, or held back by an amendment: its line would
        # go with the deleted channel. A job saved before the update carries no
        # `tables_withheld`.
        unposted = next(
            (
                prompt for prompt in owed
                if prompt.get("tables_discarded") or prompt.get("tables_withheld")
            ),
            None,
        )
        said_to_stand = any(prompt.get("results_posted") for prompt in owed)
        publish = unposted is not None or not (said_to_stand or row["results_posted"])
        if not publish and not row["results_posted"]:
            await submission_store.mark_results_posted(db, round_id)
        # Another round's amendment holds the tables back. The opening's save judges that for
        # itself; it is read here only to word this entry's lines.
        amendment = (
            await another_round_amended_on(db, round_id, facts.division_id) if publish else None
        )

        staged = (
            " Anything staged was lost: stage it again." if done.get(SETTLE, {}).get("opened")
            else ""
        )
        # The lines naming a table not posted: as posted again with the review, or, where the
        # review posts none or holds them back, with what posts it.
        posted_again = publish and amendment is None
        left = [] if unposted is None else unposted["left_reposted" if posted_again else "left"]
        line = (
            f"⚠️ The submission channel of round {number} ({division}) was deleted.\n"
            f"  A new one was created: <#{channel_id}>. The round's results are kept, and its "
            f"review is being posted there.{staged}"
            + "".join(f"\n  {text}" for text in left)
        )

        # Said once: a stopped prompt's own line says it where it is carried over, an opening that
        # records it as Incomplete says it itself, and the appeals review's tables are posted.
        held_back = "" if (
            amendment is None or (unposted or {}).get("tables_withheld")
            or facts.status is RoundStatus.AWAITING_APPEAL_VERDICTS
        ) else (
            f"\n  ⚠️ Not all of round {number}'s results and standings were posted, and "
            f"they are held back while round {int(amendment['round_number'])} is being "
            f"amended. Approving round {number}'s reports posts them all."
        )

        # A failure's request left behind by an ended resubmission opens nothing.
        openings = await resubmission_failure.review_openings_on(db, round_id)
        appeals = await unfinished_on(db, (review_open_change.APPEALS_OPEN_KIND,))
        if openings or any(opening.get("round_id") == round_id for opening in appeals):
            recorded = any(
                opening.get("round_id") == round_id and not opening.get("returning")
                for opening in await unfinished_on(
                    db, (review_open_change.KIND,), for_a_member=True
                )
            )
            return StepResult(
                result={"asked": False}, lines=(line if recorded else line + held_back,)
            )
        if facts.status is RoundStatus.AWAITING_APPEAL_VERDICTS:
            follow_on = FollowOn(
                review_open_change.APPEALS_OPEN_KIND,
                {
                    "round_id": round_id, "division_id": facts.division_id,
                    "round_number": number, "division_name": division,
                },
                f"posting the appeals review of round {number} ({division}) again",
            )
        else:
            asked: dict[str, Any] = {
                "round_id": round_id, "label": "Provisional Results", "publish": publish,
                "round_number": number, "division_name": division,
            }
            # A cancel or a failure whose line a stopped prompt still owes.
            ended = next(
                (prompt for prompt in owed if prompt.get("returning") in ("cancelled", "failed")),
                None,
            )
            if row["resubmitting"]:
                # The resubmission's collection is in the deleted channel: it ends, as at a
                # restart, the earlier results standing.
                asked.update(
                    channel_id=channel_id, returning="restart",
                    while_resubmitting=True, channel_deleted=True,
                    started_by_named=made.get("started_by_named"),
                    round_label=f"round {number} ({division})",
                )
            elif ended is not None:
                asked["returning"] = ended["returning"]
                for key in ("cancelled_by_named", "started_by_named", "round_label"):
                    if ended.get(key) is not None:
                        asked[key] = ended[key]
            if ctx.actor_id is None or asked.get("returning"):
                line += held_back
            follow_on = FollowOn(
                review_open_change.KIND, asked,
                f"opening the penalty review of round {number} ({division}) again",
            )
        return StepResult(result={"asked": True}, lines=(line,), follow_ons=(follow_on,))

    async def would_be_stuck(ctx: StepContext) -> str:
        round_id = int(ctx.payload["round_id"])
        called = await season_service.round_called(ctx.db_path, round_id)
        async with get_connection(ctx.db_path) as db:
            row = await (
                await db.execute(
                    "SELECT in_penalty_review FROM round_submission_channels WHERE round_id = ?",
                    (round_id,),
                )
            ).fetchone()
            expected = await expected_session_on(db, round_id)
        if row is not None and not row["in_penalty_review"] and expected is not None:
            return f"{called} would take no results until the bot restarts"
        return (
            f"{called} would have no submission channel, and could never be finished, until the "
            "bot restarts"
        )

    def named(payload: dict[str, Any]) -> str:
        return f"round {payload['round_number']} in **{payload['division_name']}**"

    async def describe_settle(ctx: StepContext) -> str:
        return f"judging what {named(ctx.payload)} is owed after its channel was deleted"

    async def describe_create(ctx: StepContext) -> str:
        return f"creating a new submission channel for {named(ctx.payload)}"

    async def describe_ask(ctx: StepContext) -> str:
        return f"asking for the review of {named(ctx.payload)} in its new channel"

    return ChangeType(
        kind=KIND,
        opening=(PlannedStep(SETTLE),),
        steps={
            SETTLE: Step(
                SETTLE, StepKind.SAVE, settle, describe=describe_settle,
                undiscardable=would_be_stuck,
            ),
            CREATE_CHANNEL: replace(
                shared_create, run=create, still_due=_standing, describe=describe_create,
                undiscardable=would_be_stuck,
            ),
            ASK_REVIEW: Step(
                ASK_REVIEW, StepKind.SAVE, ask_review, describe=describe_ask,
                undiscardable=would_be_stuck,
            ),
        },
        check=check,
        key=lambda payload: f"{KIND}:{payload['round_id']}:{payload['channel_id']}",
        doing=lambda payload: f"Replacing round {payload['round_number']}'s submission channel",
        outcome=lambda _ctx: "",
    )


async def round_of_open_submission(db_path: str, channel_id: int) -> int | None:
    """The round whose submission stands open in *channel_id*, or None where no round's does."""
    async with get_connection(db_path) as db:
        row = await (
            await db.execute(
                "SELECT round_id FROM round_submission_channels "
                "WHERE channel_id = ? AND closed = 0",
                (channel_id,),
            )
        ).fetchone()
    return None if row is None else int(row["round_id"])


async def ask_channel_replacement(
    queue: ChangeQueue, db_path: str, round_id: int, channel_id: int,
) -> None:
    """Ask the queue, as the bot, to replace *channel_id*, the deleted submission channel of
    *round_id*. The round's number and division are read here to name the change."""
    async with get_connection(db_path) as db:
        facts = await season_service.round_facts_on(db, round_id)
    if facts is None:
        return
    asked = channel_replacement_request(
        round_id, channel_id,
        round_number=facts.round_number, division_name=facts.division_name,
    )
    await queue.ask(asked.kind, asked.payload, what=asked.what, origin=ChangeOrigin.BOT)
