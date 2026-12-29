"""What a restart does to a submission channel that was left open.

Issue #208. `recover_orphaned_submission_channels` was uncovered. It runs on every start-up
and decides the fate of every round whose submission channel is still open — which, after a
crash, is every round that was mid-submission or mid-review. It is the difference between a
league carrying on and a division's race being silently abandoned.

**There are three kinds of orphan and they are treated in opposite ways.** A round
*mid-submission* has its partial results deleted and its channel destroyed, because a
half-submitted race is not a result and the wizard has to start again. A round *in penalty
review* keeps its channel and has the prompt re-posted, because the results are complete and
the stewards' work is the part that was interrupted. A round *awaiting appeals* keeps its
channel too and gets the appeals prompt back. Deleting a review channel would take a completed
race's results with it, so `test_a_round_in_review_keeps_its_channel_and_its_results` is the
one to read before simplifying the branches.

**A review is put back through the change queue** (#439, slice 2). Recovery no longer posts a
prompt itself: it asks, as the bot, for `results.review.open` (a round in its report stage) or
`results.appeals.open` (a round awaiting appeals), and the queue does the rest. What the change then
does is pinned in `test_review_open_change.py`; this file pins what recovery asks for. The queue
here is a stand-in that records each request.

**Interim results are not posted twice.** `results_posted` records whether the provisional
table reached the division before the crash, and the request carries `publish = not
results_posted` — otherwise every restart adds another copy of the same table to the channel a
league is reading.

**The old prompt is replaced, once the new one stands.** Two live prompts over one round mean two
staged lists, and whichever is approved second overwrites the first; the request carries the old
prompt's id for the change to delete after posting the new one.

**A mid-submission orphan is put to the queue** (#439, slice 6b). Recovery asks, as the bot, for
`results.submission.restart` of the round and does nothing of it itself; the change clears the
sessions and the row, deletes the channel, announces that the sessions submitted before the crash
are gone and must be re-entered, and opens the submission afresh. What the change does is pinned in
`test_submission_restart_change.py`; this file pins that recovery asks for it.

**A restart mid-resubmission keeps the round's results** (issue #210). The pastes collected so
far lived in memory and are gone, but nothing was written until the last session was in, so the
round is an ordinary review whose `resubmitting` flag has to come down. Treating it as
mid-submission would delete the results the resubmission was meant to supersede. The restart
asks for the review back returning from a restart, and the abandon is that opening's own jobs
(#439, slice 6b, C53), so these cases alone run on a real queue.

**A channel deleted while the bot was stopped is replaced** (#1023). Recovery asks, as the bot, for
`results.submission.replace_channel` of the round, whatever stage it is in, and leaves a
replacement in hand to the queue. What the replacement does is pinned in
`test_submission_channel_deleted.py`.

**One unrecoverable round stops nothing else, and is reported.** This runs inside start-up, so a
round that cannot be recovered must not stop the rest being recovered — nor stop the bot finishing
its start-up at all. A guild missing from the cache is ordinary on a large bot and a deleted
channel is ordinary on any, and neither is a failure. A round whose recovery does fail is recorded
and the others carried on with; once all are done the recovery raises one error of results' own
naming each round that failed, which the start-up sweep reports to the log channel in one line
[ARC-TIM-022].
"""
from __future__ import annotations

import json
import os
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.start_up_sweep import round_failures, run_results_start_up_step


SERVER_ID = 11708
SEASON_ID = 1
DIVISION_ID = 11
ROUND_ID = 21
CHANNEL_ID = 700
PROMPT_MESSAGE_ID = 8800


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


async def _make_db(
    tmp_path,
    *,
    name: str = "recover_submission",
    closed: int = 0,
    in_penalty_review: int = 0,
    results_posted: int = 0,
    prompt_message_id: int | None = None,
    round_status: str = "AWAITING_RESULTS",
    with_results: bool = True,
    resubmitting: int = 0,
    resubmit_prompt_message_id: int | None = None,
) -> str:
    db_path = os.path.join(str(tmp_path), f"{name}.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, 900, 100, 101)",
            (SERVER_ID,),
        )
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status) "
            "VALUES (?, 1, '2026-01-01', 'ACTIVE')",
            (SEASON_ID,),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (?, ?, 'Pro', 1, 555)",
            (DIVISION_ID, SEASON_ID),
        )
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, "
            "status) VALUES (?, ?, 3, '2026-02-01T18:00:00+00:00', 'NORMAL', ?)",
            (ROUND_ID, DIVISION_ID, round_status),
        )
        await db.execute(
            "INSERT INTO round_submission_channels (round_id, channel_id, created_at, "
            "closed, in_penalty_review, results_posted, prompt_message_id, "
            "resubmitting, resubmit_prompt_message_id) "
            "VALUES (?, ?, '2026-02-01T00:00:00+00:00', ?, ?, ?, ?, ?, ?)",
            (
                ROUND_ID,
                CHANNEL_ID,
                closed,
                in_penalty_review,
                results_posted,
                prompt_message_id,
                resubmitting,
                resubmit_prompt_message_id,
            ),
        )
        if with_results:
            await db.execute(
                "INSERT INTO session_results (round_id, division_id, session_type, status) "
                "VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE')",
                (ROUND_ID, DIVISION_ID),
            )
        await db.commit()
    return db_path


def _channel(*, fetch_fails: bool = False, delete_fails: bool = False):
    channel = MagicMock()
    channel.id = CHANNEL_ID
    message = MagicMock()
    message.id = 9900
    message.delete = AsyncMock()
    channel.send = AsyncMock(return_value=message)
    if fetch_fails:
        channel.fetch_message = AsyncMock(
            side_effect=discord.NotFound(MagicMock(status=404), "gone")
        )
    else:
        old = MagicMock()
        old.delete = AsyncMock()
        channel.fetch_message = AsyncMock(return_value=old)
        channel._old = old
    channel.delete = AsyncMock(
        side_effect=discord.HTTPException(MagicMock(status=403), "no")
        if delete_fails
        else None
    )
    channel._message = message
    return channel


def _bot(db_path: str, *, guild_missing: bool = False, channel=None):
    stub = MagicMock()
    stub.config_service.get_league_server_id = AsyncMock(return_value=SERVER_ID)
    stub.league_settings = stub.config_service
    stub.db_path = db_path
    stub.add_view = MagicMock()
    stub.output_router = MagicMock()
    stub.output_router.post_log = AsyncMock(return_value=None)

    guild = MagicMock()
    guild.get_channel = MagicMock(return_value=channel)
    stub.get_guild = MagicMock(return_value=None if guild_missing else guild)
    stub._guild = guild
    stub._channel = channel
    stub.change_queue = MagicMock()
    stub.change_queue.ask = AsyncMock(return_value=1)
    return stub


async def _recover(stub):
    """Run recovery; the queue's requests are recorded on the bot's stand-in queue."""
    from leaguebot.results.services.submission.submission_recovery import (
        recover_orphaned_submission_channels,
    )

    await recover_orphaned_submission_channels(stub, queue=stub.change_queue)


def _asked(stub) -> list[tuple[str, dict]]:
    """Each request recovery put to the queue: its kind and its payload."""
    asked = []
    for call in stub.change_queue.ask.await_args_list:
        kind = call.args[0] if call.args else call.kwargs["kind"]
        payload = call.args[1] if len(call.args) > 1 else call.kwargs["payload"]
        asked.append((kind, payload))
    return asked


def _asked_once(stub, kind: str) -> dict:
    """The payload of the one request of *kind*, which is for round 3."""
    payloads = [payload for asked, payload in _asked(stub) if asked == kind]
    assert len(payloads) == 1, _asked(stub)
    assert payloads[0]["round_id"] == ROUND_ID
    return payloads[0]


async def _rows(db_path, table) -> int:
    async with get_connection(db_path) as db:
        cursor = await db.execute(f"SELECT COUNT(*) AS n FROM {table}")
        return (await cursor.fetchone())["n"]


def _logged(stub) -> str:
    return "\n".join(
        str(call.args[0]) for call in stub.output_router.post_log.await_args_list
    )


# ---------------------------------------------------------------------------
# A channel that is already closed
# ---------------------------------------------------------------------------


async def test_a_closed_channel_is_left_alone(tmp_path):
    """It was closed in an orderly way by the run that opened it — there is nothing
    interrupted about it, and recovering it would destroy a completed round's results."""
    db_path = await _make_db(tmp_path, name="recover_closed", closed=1)
    stub = _bot(db_path, channel=_channel())

    await _recover(stub)

    assert await _rows(db_path, "round_submission_channels") == 1
    assert await _rows(db_path, "session_results") == 1
    stub._channel.send.assert_not_awaited()
    assert _asked(stub) == []


# ---------------------------------------------------------------------------
# A round that was mid-submission
# ---------------------------------------------------------------------------


def _asked_restart(stub) -> dict:
    """The one `results.submission.restart` recovery asked, for round 3 in channel 700."""
    payload = _asked_once(stub, "results.submission.restart")
    assert payload["channel_id"] == CHANNEL_ID
    return payload


async def test_the_submission_wizard_is_reopened(tmp_path):
    """Production has no `/test-mode advance` to fall back on, so without this the round is
    silently abandoned and nobody submits its results at all. Recovery asks the queue, as the
    bot, for round 3's restart, naming its channel, and does the rest of it on no account itself:
    it asks nothing else, deletes no channel and posts nothing, and the half-submitted results and
    the submission row stand until the queue's jobs clear them
    (`test_submission_restart_change.py`)."""
    db_path = await _make_db(tmp_path, name="recover_rerun")
    channel = _channel()
    stub = _bot(db_path, channel=channel)

    await _recover(stub)

    _asked_restart(stub)
    assert [kind for kind, _ in _asked(stub)] == ["results.submission.restart"]
    channel.send.assert_not_awaited()
    channel.delete.assert_not_awaited()
    stub.output_router.post_log.assert_not_awaited()
    assert await _rows(db_path, "session_results") == 1
    assert await _rows(db_path, "round_submission_channels") == 1


async def test_a_guild_missing_from_the_cache_still_clears_the_row(tmp_path):
    """The database half can be put right without Discord, and leaving the row would have
    the round recovered again on every later restart. With the league's server missing from the
    cache, recovery still asks the queue for round 3's restart, and asks nothing else."""
    db_path = await _make_db(tmp_path, name="recover_noguild")
    stub = _bot(db_path, guild_missing=True, channel=None)

    await _recover(stub)

    _asked_restart(stub)
    assert [kind for kind, _ in _asked(stub)] == ["results.submission.restart"]


#: The change that gives a round a fresh submission channel in place of a deleted one.
REPLACE_KIND = "results.submission.replace_channel"


def _asked_replacement(stub) -> None:
    """Recovery asked one thing alone: the replacement of round 3's channel 700, naming the
    round and its division."""
    payload = _asked_once(stub, REPLACE_KIND)
    assert payload["channel_id"] == CHANNEL_ID
    assert (payload["round_number"], payload["division_name"]) == (3, "Pro")
    assert [kind for kind, _ in _asked(stub)] == [REPLACE_KIND]


async def test_a_channel_already_gone_still_reopens_the_wizard(tmp_path):
    """Someone deleted it by hand between the crash and the restart, which changes nothing
    about the round needing its results: recovery asks the queue to replace round 3's channel,
    which opens the submission again, and asks nothing else [RES-SUB-014]."""
    db_path = await _make_db(tmp_path, name="recover_nochannel")
    stub = _bot(db_path, channel=None)

    await _recover(stub)

    _asked_replacement(stub)


# ---------------------------------------------------------------------------
# A round that was in penalty review
# ---------------------------------------------------------------------------


async def test_a_round_in_review_keeps_its_channel_and_its_results(tmp_path):
    """The results are complete; the stewards' work is what was interrupted. Deleting the
    channel here would take a completed race's results with it."""
    db_path = await _make_db(tmp_path, name="recover_review", in_penalty_review=1)
    channel = _channel()
    stub = _bot(db_path, channel=channel)

    await _recover(stub)

    assert await _rows(db_path, "session_results") == 1
    assert await _rows(db_path, "round_submission_channels") == 1
    channel.delete.assert_not_awaited()


async def test_the_penalty_review_prompt_is_re_posted(tmp_path):
    """Recovery asks the queue, as the bot, to open the review again; it posts nothing itself."""
    db_path = await _make_db(tmp_path, name="recover_reprompt", in_penalty_review=1)
    channel = _channel()
    stub = _bot(db_path, channel=channel)

    await _recover(stub)

    _asked_once(stub, "results.review.open")
    assert [kind for kind, _ in _asked(stub)] == ["results.review.open"]
    channel.send.assert_not_awaited()


async def test_interim_results_already_posted_are_not_posted_again(tmp_path):
    """Otherwise every restart adds another copy of the same provisional table to the
    channel a league is reading."""
    db_path = await _make_db(
        tmp_path, name="recover_skip", in_penalty_review=1, results_posted=1
    )
    stub = _bot(db_path, channel=_channel())

    await _recover(stub)

    assert _asked_once(stub, "results.review.open")["publish"] is False


async def test_interim_results_never_posted_are_posted_now(tmp_path):
    """The crash came before they went out, so the division has seen nothing."""
    db_path = await _make_db(
        tmp_path, name="recover_noskip", in_penalty_review=1, results_posted=0
    )
    stub = _bot(db_path, channel=_channel())

    await _recover(stub)

    assert _asked_once(stub, "results.review.open")["publish"] is True


async def test_the_old_prompt_is_deleted_once_the_new_one_stands(tmp_path):
    """Two live prompts over one round mean two staged lists, and whichever is approved
    second overwrites the first. Recovery hands the old prompt's id to the change, which deletes
    it once the new prompt is posted (`test_review_open_change.py` pins the order); recovery
    itself deletes nothing."""
    db_path = await _make_db(
        tmp_path,
        name="recover_oldprompt",
        in_penalty_review=1,
        prompt_message_id=PROMPT_MESSAGE_ID,
    )
    channel = _channel()
    stub = _bot(db_path, channel=channel)

    await _recover(stub)

    assert _asked_once(stub, "results.review.open")["old_prompt_id"] == PROMPT_MESSAGE_ID
    channel._old.delete.assert_not_awaited()


#: The approval message a staged list of penalties posted before the restart.
APPROVAL_MESSAGE_ID = 8801


async def test_a_report_round_s_approval_message_goes_with_its_old_prompt(tmp_path):
    """Round 3 of Pro was in its penalty review when the bot stopped, its prompt (8800) and the
    approval message of a staged list (8801) standing. Recovery asks `results.review.open` with
    both ids, the old prompt's as ``old_prompt_id`` and the approval message's as
    ``old_approval_id``, so that the change deletes both once the new prompt stands; recovery
    itself deletes nothing."""
    db_path = await _make_db(
        tmp_path, name="recover_oldapproval", in_penalty_review=1,
        prompt_message_id=PROMPT_MESSAGE_ID,
    )
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE round_submission_channels SET approval_message_id = ? WHERE round_id = ?",
            (APPROVAL_MESSAGE_ID, ROUND_ID),
        )
        await db.commit()
    channel = _channel()
    stub = _bot(db_path, channel=channel)

    await _recover(stub)

    asked = _asked_once(stub, "results.review.open")
    assert asked["old_prompt_id"] == PROMPT_MESSAGE_ID
    assert asked["old_approval_id"] == APPROVAL_MESSAGE_ID
    channel._old.delete.assert_not_awaited()


async def test_a_prompt_already_gone_does_not_stop_the_re_post(tmp_path):
    """Deleted by hand, or by a previous partial recovery — either way the new prompt is
    what matters."""
    db_path = await _make_db(
        tmp_path,
        name="recover_promptgone",
        in_penalty_review=1,
        prompt_message_id=PROMPT_MESSAGE_ID,
    )
    stub = _bot(db_path, channel=_channel(fetch_fails=True))

    await _recover(stub)

    _asked_once(stub, "results.review.open")


async def test_a_round_with_no_recorded_prompt_fetches_nothing(tmp_path):
    """A crash before the id was stored; asking Discord for message `None` would raise."""
    db_path = await _make_db(
        tmp_path, name="recover_noprompt", in_penalty_review=1, prompt_message_id=None
    )
    channel = _channel()
    stub = _bot(db_path, channel=channel)

    await _recover(stub)

    channel.fetch_message.assert_not_awaited()


async def test_a_review_put_back_asks_the_queue_it_was_handed(tmp_path):
    """A service is handed the change queue rather than looking it up on the bot (#439 slice 6b,
    fold-in 6). A round left in its penalty review at a restart is put back by asking the queue
    the recovery was handed, and nothing is asked of the bot's own."""
    from leaguebot.results.services.submission.review_recovery import recover_review

    db_path = await _make_db(tmp_path, name="recover_handed", in_penalty_review=1)
    stub = _bot(db_path, channel=_channel())
    handed = MagicMock()
    handed.ask = AsyncMock(return_value=1)
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT rsc.round_id, rsc.channel_id, rsc.in_penalty_review, rsc.results_posted, "
            "rsc.prompt_message_id, rsc.appeals_prompt_message_id, rsc.approval_message_id, "
            "rsc.resubmitting, rsc.resubmit_prompt_message_id, rsc.resubmit_started_by, "
            "r.division_id, r.status, "
            "r.round_number, d.name AS division_name FROM round_submission_channels rsc "
            "JOIN rounds r ON r.id = rsc.round_id JOIN divisions d ON d.id = r.division_id"
        )
        row = await cursor.fetchone()

    assert await recover_review(stub, row, stub._guild, queue=handed) is True

    handed.ask.assert_awaited_once()
    assert handed.ask.await_args.args[0] == "results.review.open"
    assert handed.ask.await_args.args[1]["round_id"] == ROUND_ID
    stub.change_queue.ask.assert_not_awaited()


@pytest.mark.parametrize(
    "round_status",
    ["AWAITING_RESULTS", "AWAITING_APPEAL_VERDICTS"],
    ids=["penalty review", "appeals"],
)
async def test_a_review_whose_guild_is_missing_is_left_intact(tmp_path, round_status: str):
    """Nothing can be posted without the guild, and clearing the row would lose the round's
    place in the review or in its appeals — so it is left for the next restart to find."""
    db_path = await _make_db(
        tmp_path,
        name="recover_review_noguild",
        in_penalty_review=1,
        round_status=round_status,
    )
    stub = _bot(db_path, guild_missing=True, channel=None)

    await _recover(stub)

    assert await _rows(db_path, "round_submission_channels") == 1
    assert await _rows(db_path, "session_results") == 1


@pytest.mark.parametrize(
    "round_status",
    ["AWAITING_REPORT_VERDICTS", "AWAITING_APPEAL_VERDICTS"],
    ids=["penalty review", "appeals"],
)
async def test_a_review_whose_channel_is_missing_has_it_replaced_and_keeps_its_results(
    tmp_path, round_status: str,
):
    """Round 3's submission channel was deleted while the bot was stopped, the round in its
    penalty review or in its appeals review. Recovery asks the queue to replace the channel, and
    nothing else; the round's results and its submission stand [RES-REV-012]."""
    db_path = await _make_db(tmp_path, name="recover_review_nochannel", in_penalty_review=1,
                             round_status=round_status)
    stub = _bot(db_path, channel=None)

    await _recover(stub)

    _asked_replacement(stub)
    assert await _rows(db_path, "round_submission_channels") == 1
    assert await _rows(db_path, "session_results") == 1


async def test_a_failing_re_prompt_does_not_stop_the_start_up(tmp_path):
    """This runs inside start-up: one unrecoverable round must not stop the rest being
    recovered, nor stop the bot finishing its start-up at all, and the league is told. Round 21,
    in penalty review, cannot be put back because the queue refuses the request: once done, the
    recovery raises one error of results' own naming round 21 and the queue's error, for the
    start-up sweep to report."""
    db_path = await _make_db(tmp_path, name="recover_review_fails", in_penalty_review=1)
    stub = _bot(db_path, channel=_channel())
    refused = RuntimeError("the database is locked")
    stub.change_queue.ask = AsyncMock(side_effect=refused)

    with pytest.raises(Exception) as raised:
        await _recover(stub)

    assert round_failures(raised.value) == {ROUND_ID: refused}


async def test_a_round_that_cannot_be_recovered_is_reported_and_the_others_still_are(tmp_path):
    """Rounds 3 (id 21) and 4 (id 22) of Pro were each mid-submission when the bot stopped. At the
    restart the queue refuses round 21's request for its submission restart. Run through the
    start-up sweep, results' "orphaned submission channels" step still asks round 22's restart,
    and the sweep posts one line to the log channel, its failure line for that step, naming round
    21 in core's form, "round 3 in **Pro**" (#287, B11); the error the step raised is results' own
    and names round 21 alone, with the queue's error."""
    db_path = await _make_db(tmp_path, name="recover_one_fails")
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, status) "
            "VALUES (22, ?, 4, '2026-02-08T18:00:00+00:00', 'NORMAL', 'AWAITING_RESULTS')",
            (DIVISION_ID,),
        )
        await db.execute(
            "INSERT INTO round_submission_channels (round_id, channel_id, created_at, closed) "
            "VALUES (22, 701, '2026-02-08T00:00:00+00:00', 0)"
        )
        await db.commit()
    stub = _bot(db_path, channel=_channel())
    refused = RuntimeError("the database is locked")

    async def ask(kind, payload, **_):
        if payload["round_id"] == ROUND_ID:
            raise refused
        return 1

    stub.change_queue.ask = AsyncMock(side_effect=ask)

    lines, error = await run_results_start_up_step(stub, "orphaned submission channels")

    restarted = sorted(payload["round_id"] for kind, payload in _asked(stub)
                       if kind == "results.submission.restart")
    assert restarted == [ROUND_ID, 22]
    assert round_failures(error) == {ROUND_ID: refused}
    assert lines == [
        "❌ The bot's start-up step `orphaned submission channels` failed for round 3 in "
        "**Pro** — the bot hit an internal fault. The details are in the host's log."
    ]


# ---------------------------------------------------------------------------
# A round that was awaiting appeals
# ---------------------------------------------------------------------------


async def test_a_round_awaiting_appeals_gets_the_appeals_prompt_back(tmp_path):
    """A different prompt from the penalty one: the penalties are settled and what is
    outstanding is the appeals against them. Recovery asks the queue for it, as the bot, and
    posts nothing itself."""
    db_path = await _make_db(
        tmp_path,
        name="recover_appeals",
        in_penalty_review=1,
        round_status="AWAITING_APPEAL_VERDICTS",
    )
    channel = _channel()
    stub = _bot(db_path, channel=channel)

    await _recover(stub)

    _asked_once(stub, "results.appeals.open")
    assert [kind for kind, _ in _asked(stub)] == ["results.appeals.open"]
    channel.send.assert_not_awaited()


async def test_an_appeals_round_keeps_its_results(tmp_path):
    """They are final but for the appeals, and deleting them would destroy a raced round."""
    db_path = await _make_db(
        tmp_path,
        name="recover_appeals_results",
        in_penalty_review=1,
        round_status="AWAITING_APPEAL_VERDICTS",
    )
    stub = _bot(db_path, channel=_channel())

    await _recover(stub)

    assert await _rows(db_path, "session_results") == 1


async def test_a_failing_appeals_re_post_does_not_stop_the_start_up(tmp_path):
    """As a failing re-prompt: round 21, awaiting appeals, cannot be put back because the queue
    refuses the request, and the recovery raises one error of results' own naming round 21 and the
    queue's error."""
    db_path = await _make_db(
        tmp_path,
        name="recover_appeals_fails",
        in_penalty_review=1,
        round_status="AWAITING_APPEAL_VERDICTS",
    )
    stub = _bot(db_path, channel=_channel())
    refused = RuntimeError("the database is locked")
    stub.change_queue.ask = AsyncMock(side_effect=refused)

    with pytest.raises(Exception) as raised:
        await _recover(stub)

    assert round_failures(raised.value) == {ROUND_ID: refused}


# ---------------------------------------------------------------------------
# A restart in the middle of a resubmission
# ---------------------------------------------------------------------------


# These cases run on a real queue (`test_review_open_change.py`'s league: round 3 of Pro, a
# Normal round, its Feature Race won by Liam ahead of Marco, its review open in submission
# channel 702 and resubmitting), because the abandon is the review opening's own jobs: the
# restart asks one change, `results.review.open` returning from a restart, whose jobs take the
# flag down and the drafts away (`abandon_resubmission`), take the Cancel button down
# (`take_down_cancel`) and post the restart notice (`post_restart_notice`) — [RES-RST-008].

STARTER = 4242
ANNOUNCEMENT = 6100


async def _resubmitting_league(tmp_path, *, started_by: int | None = None,
                               announcement: bool = False):
    """Round 3 of the review league resubmitting, its review prompt standing. Where *started_by*,
    that member pressed Resubmit, and the server knows them as Alex. Where *announcement*, the
    resubmission's announcement (6100) stands in channel 702 with its Cancel button."""
    from types import SimpleNamespace

    from tests.results.test_review_open_change import SUBMISSION_CHANNEL, _league
    from tests.support.review_league import PROMPT

    league = await _league(tmp_path, in_review=True, results_posted=True, resubmitting=True,
                           prompt=PROMPT, round_status="AWAITING_REPORT_VERDICTS")
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE round_submission_channels SET resubmit_started_by = ?, "
            "resubmit_prompt_message_id = ? WHERE round_id = ?",
            (started_by, ANNOUNCEMENT, ROUND_ID),
        )
        await db.commit()
    if announcement:
        submission = league.channel(SUBMISSION_CHANNEL)
        submission.seed(ANNOUNCEMENT, "⚠️ **Results resubmission started.**")
        submission.messages[ANNOUNCEMENT].view = MagicMock()
    if started_by is not None:
        known = league.guild.get_member.side_effect
        league.guild.get_member.side_effect = lambda member_id: (
            SimpleNamespace(display_name="Alex", id=member_id, mention=f"<@{member_id}>")
            if member_id == started_by else known(member_id)
        )
    return league


async def _restart(league) -> list[str]:
    """The bot restarts and recovery runs, then the queue. Gives the names of the steps done by
    the one change the restart asked of round 3, which must be its review's opening."""
    from tests.results.test_review_open_change import _recover
    from tests.support.change_queue import change_rows, step_rows

    before = {change["id"] for change in await change_rows(league.db_path)}
    await _recover(league)
    asked = [change for change in await change_rows(league.db_path)
             if change["id"] not in before]
    assert [change["kind"] for change in asked] == ["results.review.open"], asked
    return [step["name"] for step in await step_rows(league.db_path, asked[0]["id"])
            if step["done_at"] is not None]


async def _resubmitting_flag(db_path) -> int:
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT resubmitting FROM round_submission_channels WHERE round_id = ?", (ROUND_ID,)
        )
        return (await cursor.fetchone())[0]


def _plain(line: str) -> str:
    """A log channel's line as written: the mentions the router wraps in backticks unwrapped,
    and the rule it closes each entry with dropped."""
    kept = [part for part in line.splitlines() if part.strip("―")]
    return "\n".join(kept).replace("`<@", "<@").replace(">`", ">")


def _lapse_lines(league) -> list[str]:
    return [_plain(line) for line in league.bot.log_channel.sent if line.startswith("⌛")]


async def test_a_restart_mid_resubmission_keeps_the_results_and_restores_the_review(tmp_path):
    """The bot restarts while round 3 is resubmitting. The round's results stay, its channel is
    not deleted, and its review is asked back without publishing, returning from a restart; once
    the queue has run, the resubmission was abandoned by that opening's own job, its flag is down
    and one review prompt stands. Left set, the review channel's guard would stay down and let
    messages through; the flag comes down in the save of that `abandon_resubmission` job."""
    from tests.results.test_review_open_change import SUBMISSION_CHANNEL, _prompts
    from tests.support.change_queue import change_rows

    league = await _resubmitting_league(tmp_path)

    done = await _restart(league)

    assert "abandon_resubmission" in done
    assert await _resubmitting_flag(league.db_path) == 0
    assert await _rows(league.db_path, "session_results") == 1
    assert SUBMISSION_CHANNEL in league.channels
    [opening] = [change for change in await change_rows(league.db_path)
                 if change["kind"] == "results.review.open"][-1:]
    payload = json.loads(opening["payload"])
    assert payload["publish"] is False
    assert payload["returning"] == "restart"
    assert len(_prompts(league)) == 1


async def test_a_restart_mid_resubmission_says_the_earlier_results_stand(tmp_path):
    """The manager was part-way through pasting; the prompt coming back unexplained would
    look as though the pastes had been accepted. The review opening's `post_restart_notice` job
    tells channel 702 that the sessions entered so far were lost and that the earlier results
    still stand [RES-RST-008]."""
    from tests.results.test_review_open_change import SUBMISSION_CHANNEL, _contents

    league = await _resubmitting_league(tmp_path)

    done = await _restart(league)

    assert "post_restart_notice" in done
    [notice] = [text for text in _contents(league, SUBMISSION_CHANNEL)
                if "The earlier results still stand" in text]
    assert "the sessions entered so far were lost" in notice


async def test_a_restart_mid_resubmission_is_recorded_as_a_lapse(tmp_path):
    """Alex (id 4242) pressed 🔄 Resubmit Initial Results on round 3 (Pro) and was part-way
    through pasting when the bot restarted. Once the queue has run the review's opening, one
    line in the log channel records the resubmission as lapsed, naming Alex as its starter, with
    what became of it and what to do next beneath it."""
    league = await _resubmitting_league(tmp_path, started_by=STARTER)

    done = await _restart(league)

    assert "abandon_resubmission" in done
    records = _lapse_lines(league)
    assert len(records) == 1, records
    head, *detail = records[0].splitlines()
    assert head == (
        "⌛ the “Resubmit Initial Results” button of round 3 (Pro) lapsed unconfirmed "
        f"(started by `Alex` (<@{STARTER}>))"
    )
    assert detail == [
        "  The sessions entered were lost. The earlier results stand. "
        "Press Resubmit again to re-enter them."
    ]


async def test_a_restart_mid_resubmission_takes_down_the_cancel_button(tmp_path):
    """The view was not persistent, so after a restart pressing it would only fail. The review
    opening's `take_down_cancel` job edits the announcement (6100) without its button."""
    from tests.results.test_review_open_change import SUBMISSION_CHANNEL

    league = await _resubmitting_league(tmp_path, announcement=True)

    done = await _restart(league)

    assert "take_down_cancel" in done
    assert league.channel(SUBMISSION_CHANNEL).messages[ANNOUNCEMENT].view is None


async def test_a_resubmission_announcement_already_gone_does_not_stop_the_recovery(tmp_path):
    """The announcement (6100) was deleted by hand before the restart. Its take-down completes,
    the queue does not stop, the flag comes down and the review is asked back once."""
    from tests.support.change_queue import stopped_job

    league = await _resubmitting_league(tmp_path)

    done = await _restart(league)

    assert "take_down_cancel" in done
    assert await stopped_job(league.db_path) is None
    assert await _resubmitting_flag(league.db_path) == 0


async def test_a_restart_mid_resubmission_with_its_channel_gone_is_still_closed_out(tmp_path):
    """Alex (id 4242) pressed 🔄 Resubmit Initial Results on round 3 (Pro), and the bot
    restarted part-way through; meanwhile the submission channel was deleted. The resubmission is
    ended as it would be with the channel there: the flag comes down, the round's results stay and
    one lapse line names Alex. The penalty review's prompt stands in a fresh channel, which the
    round's submission now names [RES-RST-010]."""
    from tests.results.test_review_open_change import SUBMISSION_CHANNEL, _channel_row
    from tests.results.test_review_open_change import _recover as _recover_and_run
    from tests.support.change_queue import stopped_job

    league = await _resubmitting_league(tmp_path, started_by=STARTER)
    league.channels.pop(SUBMISSION_CHANNEL)

    await _recover_and_run(league)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    assert (await _channel_row(league.db_path))["channel_id"] == made
    assert _standing_prompts(league, made) != []
    assert await _resubmitting_flag(league.db_path) == 0
    assert await _rows(league.db_path, "session_results") == 1
    records = _lapse_lines(league)
    assert len(records) == 1, records
    head, *detail = records[0].splitlines()
    assert head == (
        "⌛ the “Resubmit Initial Results” button of round 3 (Pro) lapsed unconfirmed "
        f"(started by `Alex` (<@{STARTER}>))"
    )
    assert detail == [
        "  The sessions entered were lost. The earlier results stand. "
        "Press Resubmit again to re-enter them."
    ]


@pytest.mark.parametrize("deleted", [
    pytest.param(False, id="channel-standing"), pytest.param(True, id="channel-deleted"),
])
@pytest.mark.xfail(strict=True, reason="#1104: a resubmission a restart ends posts no unposted table")
async def test_a_restart_that_ends_a_resubmission_posts_the_tables_a_discard_left_unposted(
    tmp_path, deleted,
):
    """Round 3's race table was posted (8800), and its standings, which Discord refused, were
    discarded by a league admin. Alex (id 4242) was resubmitting the round when the bot restarted,
    its submission channel standing or deleted while the bot was stopped. The resubmission ends,
    its lapse recorded once, and one review prompt stands, in that channel or in a fresh one. The
    race table and the standings are each posted once with it, the earlier race table replaced,
    and count as posted, as the prompt says [RES-RST-008, RES-RST-010]."""
    from tests.results.test_review_open_change import (
        OLD_RESULTS,
        RESULTS_CHANNEL,
        STANDINGS_CHANNEL,
        SUBMISSION_CHANNEL,
        TABLES_POSTED,
        _channel_row,
    )
    from tests.results.test_review_open_change import _recover as _recover_and_run
    from tests.support.change_queue import stopped_job

    league = await _resubmitting_league(tmp_path, started_by=STARTER)
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE round_submission_channels SET results_posted = 0")
        await db.commit()
    if deleted:
        league.channels.pop(SUBMISSION_CHANNEL)

    await _recover_and_run(league)

    assert await stopped_job(league.db_path) is None
    assert await _resubmitting_flag(league.db_path) == 0
    assert len(_lapse_lines(league)) == 1
    [channel_id] = league.created if deleted else [SUBMISSION_CHANNEL]
    [prompt] = _standing_prompts(league, channel_id)
    assert TABLES_POSTED in league.channel(channel_id).messages[prompt].content
    assert len(league.sent_to(RESULTS_CHANNEL)) == 1
    assert len(league.sent_to(STANDINGS_CHANNEL)) == 1
    assert OLD_RESULTS not in league.channel(RESULTS_CHANNEL).messages
    assert (await _channel_row(league.db_path))["results_posted"] == 1


# ---------------------------------------------------------------------------
# A channel deleted, with jobs of the round left on the queue (#1023)
# ---------------------------------------------------------------------------


def _standing_prompts(league, channel_id: int) -> list[int]:
    """The penalty review prompts standing in the channel."""
    return [mid for mid, message in league.channel(channel_id).messages.items()
            if type(message.view).__name__ == "PenaltyReviewView"]


async def test_a_job_left_stopped_in_a_deleted_channel_never_keeps_the_review_from_coming_back(
    tmp_path,
):
    """Discord refused round 3's review prompt in channel 702 after its last paste, stopping the
    round's lane, and the channel was deleted while the bot was stopped. At the restart a fresh
    channel is created with one prompt in it, the tables not posted again, though the old prompt's
    job is still in hand. The bot restarts again, that job still stopped if nobody has cleared it:
    the review is put back in the same fresh channel, a new prompt replacing the one there."""
    from tests.results.test_review_open_change import (
        RESULTS_CHANNEL,
        SUBMISSION_CHANNEL,
        _league,
        _open,
    )
    from tests.results.test_review_open_change import _recover as _recover_and_run
    from tests.support.change_queue import stopped_job

    league = await _league(tmp_path)
    league.channel(SUBMISSION_CHANNEL).fail_when = (
        lambda _content, kwargs: type(kwargs.get("view")).__name__ == "PenaltyReviewView"
    )
    await _open(league)
    lane = f"channel:{SUBMISSION_CHANNEL}"
    assert (await stopped_job(league.db_path, lane))["name"] == "post_review_prompt"
    league.channels.pop(SUBMISSION_CHANNEL)

    await _recover_and_run(league)

    [made] = league.created
    [first] = _standing_prompts(league, made)
    assert len(league.sent_to(RESULTS_CHANNEL)) == 1

    await _recover_and_run(league)

    assert league.created == [made]
    [second] = _standing_prompts(league, made)
    assert second != first
    assert await stopped_job(league.db_path, "league") is None


async def test_a_restart_with_a_replacement_in_hand_asks_no_second_one(tmp_path):
    """Round 3 is in its penalty review and its channel 702 was deleted by hand; the replacement
    is stopped, Discord refusing to create a channel, when the bot restarts. Recovery leaves the
    round to it, asking neither a second replacement nor the review. Once Discord allows it, a
    Retry creates one channel, with one prompt in it."""
    from leaguebot.results.cogs.results_cog import ResultsCog
    from tests.results.test_review_open_change import SUBMISSION_CHANNEL, _league
    from tests.results.test_review_open_change import _recover as _recover_and_run
    from tests.support.change_queue import http_error, retry_job, run_queue, stopped_job
    from tests.support.review_league import PROMPT, changes_of

    league = await _league(tmp_path, in_review=True, results_posted=True, prompt=PROMPT,
                           round_status="AWAITING_REPORT_VERDICTS")
    league.create_fails = http_error(discord.Forbidden, status=403, text="Missing Permissions")
    gone = league.channels.pop(SUBMISSION_CHANNEL)
    await ResultsCog(league.bot).on_guild_channel_delete(gone)
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path, "league"))["name"] == "create_channel"

    await _recover_and_run(league)

    assert len(await changes_of(league.db_path, REPLACE_KIND)) == 1
    assert await changes_of(league.db_path, "results.review.open") == []

    league.create_fails = None
    await retry_job(league.bot)

    [made] = league.created
    assert len(_standing_prompts(league, made)) == 1
