"""A round's submission channel deleted by hand (#1023): the bot replaces it.

`ResultsCog.on_guild_channel_delete` hears the deletion and asks the change queue, as the bot, for
`results.submission.replace_channel` of the round, on the league lane. Its jobs are `settle`, which
decides by the round's state then what is owed, `create_channel`, which creates the fresh channel
and points the round's row at it, and `ask_review`, which tells the log channel and asks the review
back. In either review the round's results are kept and its prompt stands in the fresh channel; a
resubmission ends, as at a restart; a first submission is cleared and opened again from its first
session [RES-SUB-013, RES-REV-011, RES-REV-013]. A round over, or ending with every session entered
as not held, is given no channel. An opening that finds its channel gone, no deletion having been
heard, asks the replacement itself [RES-REV-024].

Most tests run on `test_review_open_change.py`'s league (`_league`): round 3 of Pro, a Normal
round, its Feature Race won by Liam ahead of Marco, its submission channel 702. Those needing the
division's verdicts channel run on `tests.support.review_league`'s, whose round 3 is in its review.
A first submission runs on `test_submission_restart_change.py`'s, Pro's round 3 open in channel 690.
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.framework.db.database import get_connection
from tests.results.test_review_open_change import (
    ALEX,
    CANCEL_MESSAGE,
    CANCELLED_LINE,
    FAILED_LINE,
    FAILED_PRESS,
    HELD_BACK,
    NOT_ALL_POSTED,
    OLD_APPEALS_PROMPT,
    TABLES_POSTED,
    _amend_round_two,
    _channel_row,
    _in_tables_channels,
    _fail_the_open_save,
    _league,
    _open,
    _refuse_the_job,
)
from tests.support.change_queue import (
    ADMIN_ROLE_ID,
    MANAGER_ROLE_ID,
    MEMBER_ID,
    acknowledgement,
    discard_job,
    http_error,
    retry_job,
    run_queue,
    stopped_job,
)
from tests.support.review_league import (
    APPROVAL,
    DIVISION_ID,
    OLD_RESULTS,
    PROMPT,
    RESULTS_CHANNEL,
    ROUND_ID,
    STANDINGS_CHANNEL,
    SUBMISSION_CHANNEL,
    VERDICTS_CHANNEL,
    ReviewLeague,
    block_queue,
    changes_of,
    is_appeals_prompt,
    penalty_records,
    review_league,
    round_status,
    run_until_done,
)

KIND = "results.submission.replace_channel"
REVIEW_OPEN = "results.review.open"
APPEALS_OPEN = "results.appeals.open"
PROMPT_KIND = "results.review.prompt"
LANE = f"channel:{SUBMISSION_CHANNEL}"
PENALTY_VIEW, APPEALS_VIEW = "PenaltyReviewView", "AppealsReviewView"

#: The head of the replacement's log line, in a review and in a first submission.
DELETED = "⚠️ The submission channel of round 3 (Pro) was deleted"
STAGED_LOST = "Anything staged was lost: stage it again."
CLEARED = "The sessions entered so far were cleared."
#: What the replacement's log line adds where round 2's amendment holds round 3's tables back.
STILL_HELD_BACK = (
    "⚠️ Not all of round 3's results and standings were posted, and they are held back while "
    "round 2 is being amended. Approving round 3's reports posts them all."
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _hear(league: Any, channel: Any) -> None:
    """Discord reports *channel* deleted, and the results cog hears it."""
    from leaguebot.results.cogs.results_cog import ResultsCog

    await ResultsCog(league.bot).on_guild_channel_delete(channel)


def _gone(league: Any, channel_id: int = SUBMISSION_CHANNEL) -> Any:
    """The channel is deleted on Discord, no event of it heard. Gives the channel that stood. A
    message in it, reached by id alone, is then not found, as on Discord."""
    message = MagicMock()
    message.remove_reaction = AsyncMock(
        side_effect=http_error(discord.NotFound, status=404, text="Unknown Channel")
    )
    league.bot.get_partial_messageable = MagicMock(
        return_value=MagicMock(get_partial_message=MagicMock(return_value=message))
    )
    return league.channels.pop(channel_id)


async def _delete_by_hand(league: Any, channel_id: int = SUBMISSION_CHANNEL, *,
                          run: bool = True) -> Any:
    """Someone deletes the channel by hand and the bot hears it; then, where *run*, the queue is
    run. Gives the channel that stood."""
    gone = _gone(league, channel_id)
    await _hear(league, gone)
    if run:
        await run_queue(league.bot)
    return gone


async def _in_review(tmp_path: Any, *, appeals: bool = False) -> ReviewLeague:
    """Round 3 in its penalty review, or in its appeals review, its results posted (8800), its
    prompt and an approval question standing in channel 702 and named by its row."""
    league = await _league(
        tmp_path, in_review=True, results_posted=True, prompt=PROMPT,
        appeals_prompt=OLD_APPEALS_PROMPT if appeals else None,
        round_status="AWAITING_APPEAL_VERDICTS" if appeals else "AWAITING_REPORT_VERDICTS",
    )
    await _write(
        league, "UPDATE round_submission_channels SET approval_message_id = ?, "
        "approval_message_ids = ?", APPROVAL, f"[{APPROVAL}]",
    )
    return league


async def _write(league: Any, sql: str, *args: Any) -> None:
    async with get_connection(league.db_path) as db:
        await db.execute(sql, args)
        await db.commit()


def _prompts_in(league: Any, channel_id: int, view: str = PENALTY_VIEW) -> list[int]:
    return [mid for mid, message in league.channel(channel_id).messages.items()
            if type(message.view).__name__ == view]


def _texts_in(league: Any, channel_id: int) -> list[str]:
    return [str(message.content) for message in league.channel(channel_id).messages.values()]


def _prompt_text_in(league: Any, channel_id: int) -> str:
    """The text of the one penalty review prompt standing in the channel."""
    [prompt] = _prompts_in(league, channel_id)
    return str(league.channel(channel_id).messages[prompt].content)


def _replacement_entry(league: Any) -> str:
    """The one entry of the log channel telling that round 3's submission channel was deleted."""
    [entry] = [line for line in league.bot.log_channel.sent if f"{DELETED}." in line]
    return str(entry)


def _refuses_prompts(_content: str, kwargs: dict[str, Any]) -> bool:
    return type(kwargs.get("view")).__name__ == PENALTY_VIEW


def _knows_alex(league: ReviewLeague) -> None:
    """The server knows member 4242, who presses in these tests, as Alex."""
    known = league.guild.get_member.side_effect
    league.guild.get_member.side_effect = lambda member_id: (
        SimpleNamespace(display_name="Alex", id=member_id, mention=f"<@{member_id}>")
        if member_id == MEMBER_ID else known(member_id)
    )


async def _resubmitting(tmp_path: Any, monkeypatch: Any) -> ReviewLeague:
    """Round 3 in its penalty review, its results posted; Alex has pressed Resubmit and entered
    Qualifying as CANCELLED, so that the Feature Race is asked for next."""
    from tests.results.test_resubmission_changes import _press_resubmit, _reviewing, _type

    league = await _reviewing(tmp_path, monkeypatch)
    _knows_alex(league)
    await _press_resubmit(league)
    await _type(league, "CANCELLED")
    return league


async def _release(league: Any, holder: dict[str, Any], lane: str = "league") -> None:
    """The job stopping *lane* is put right and retried, and the queue run."""
    holder["fail"] = False
    await retry_job(league.bot, lane=lane)


# ---------------------------------------------------------------------------
# In a review
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("appeals, view", [
    pytest.param(False, PENALTY_VIEW, id="penalty-review"),
    pytest.param(True, APPEALS_VIEW, id="appeals-review"),
])
async def test_a_channel_deleted_in_a_review_is_replaced_with_the_review_in_it(
    tmp_path, appeals, view,
):
    """Round 3 is in its penalty review, or its appeals review, its results posted and an approval
    question standing, when someone deletes its submission channel 702. With no restart, one fresh
    channel is created, named "S1-pro-R3-results" in the interaction channel's category, hidden
    from everyone but the bot and the league manager and league admin roles, who may write in it.
    The round's row names it, open, and the review's own prompt, and no longer the dead approval
    question. That one prompt stands in it. The round keeps its status and its session, its
    results and standings are not posted again, and the log channel is told once, with the new
    channel's link and that anything staged was lost [RES-REV-011, RES-SUB-003 to 005]."""
    league = await _in_review(tmp_path, appeals=appeals)
    before = await round_status(league.db_path)

    await _delete_by_hand(league)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    fresh = league.channel(made)
    assert fresh.name == "S1-pro-R3-results"
    assert fresh.category is league.bot.interaction_channel.category
    access = {getattr(who, "id", None): (allowed.read_messages, allowed.send_messages)
              for who, allowed in fresh.overwrites.items()}
    assert access[MANAGER_ROLE_ID] == access[ADMIN_ROLE_ID] == (True, True)
    bot_access = fresh.overwrites[league.guild.me]
    assert (bot_access.read_messages, bot_access.send_messages) == (True, True)
    assert fresh.overwrites[league.guild.default_role].read_messages is False
    [prompt] = _prompts_in(league, made, view)
    other = PENALTY_VIEW if appeals else APPEALS_VIEW
    assert _prompts_in(league, made, other) == []
    row = await _channel_row(league.db_path)
    assert (row["channel_id"], row["closed"], row["in_penalty_review"]) == (made, 0, 1)
    assert row["appeals_prompt_message_id" if appeals else "prompt_message_id"] == prompt
    assert row["prompt_message_id" if appeals else "appeals_prompt_message_id"] is None
    assert row["approval_message_id"] is None
    assert await round_status(league.db_path) == before
    async with get_connection(league.db_path) as db:
        [sessions] = await (await db.execute("SELECT COUNT(*) FROM session_results")).fetchone()
    assert sessions == 1
    assert not [event for event in league.events
                if event[1] in (RESULTS_CHANNEL, STANDINGS_CHANNEL)]
    assert OLD_RESULTS in league.channel(RESULTS_CHANNEL).messages
    assert league.log().count(f"{DELETED}.") == 1
    assert (
        f"  A new one was created: <#{made}>. The round's results are kept, and its review is "
        f"being posted there. {STAGED_LOST}"
    ) in league.log()


async def test_a_channel_deleted_during_a_resubmission_ends_it_and_brings_the_review_back(
    tmp_path, monkeypatch,
):
    """Alex has pressed Resubmit on round 3 and entered Qualifying when the submission channel is
    deleted by hand. The resubmission ends: the round is no longer resubmitting, the session held
    is dropped, the earlier Feature Race stands and its table is not posted again. The log channel
    records one lapse, naming Alex as who started it. The penalty review's prompt stands in the
    fresh channel, with one notice that the channel was deleted, that the sessions entered so far
    were lost and that the earlier results still stand; it never says that the bot restarted
    [RES-REV-013, RES-RST-008]."""
    from tests.results.test_recover_submission_channels import _lapse_lines
    from tests.results.test_resubmission_changes import _drafts, _row, _sessions

    league = await _resubmitting(tmp_path, monkeypatch)
    tables = league.sent_to(RESULTS_CHANNEL)

    await _delete_by_hand(league)

    assert await stopped_job(league.db_path) is None
    assert (await _row(league))["resubmitting"] == 0
    assert await _drafts(league) == []
    assert await _sessions(league) == [("FEATURE_RACE", "ACTIVE")]
    assert league.sent_to(RESULTS_CHANNEL) == tables
    [lapse] = _lapse_lines(league)
    assert lapse.splitlines()[0] == (
        "⌛ the “Resubmit Initial Results” button of round 3 (Pro) lapsed unconfirmed "
        f"(started by `Alex` (<@{MEMBER_ID}>))"
    )
    assert league.log().count(f"{DELETED}.") == 1
    [made] = league.created
    assert len(_prompts_in(league, made)) == 1
    [notice] = [text for text in _texts_in(league, made) if "earlier results still stand" in text]
    assert "channel was deleted" in notice
    assert "the sessions entered so far were lost" in notice
    assert "restarted" not in notice


@pytest.mark.parametrize("amended", [
    pytest.param(False, id="no-amendment"),
    pytest.param(True, id="another-round-amended"),
])
async def test_a_channel_deleted_during_a_resubmission_brings_back_the_tables_left_unposted(
    tmp_path, amended,
):
    """Round 3's race table was posted (8800), and its standings, which Discord refused, were
    discarded by a league admin. The round is being resubmitted when its submission channel is
    deleted by hand, the bot running, round 2 of Pro being amended in the second case. The
    resubmission ends and one prompt stands in the fresh channel. With no amendment the race table
    and the standings are each posted once with it, the earlier race table replaced, and count as
    posted, as the prompt says. With one, nothing is posted, the earlier race table stands, the
    prompt says that not all were posted, and the log channel's entry of the deletion says once
    that they are held back and what posts them [RES-REV-013, RES-REV-133, RES-REV-134]."""
    league = await _cancelled_resubmission(tmp_path)
    await _write(league, "UPDATE round_submission_channels SET results_posted = 0")
    if amended:
        await _amend_round_two(league)

    await _delete_by_hand(league)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    row = await _channel_row(league.db_path)
    assert (row["resubmitting"], row["results_posted"]) == (0, 0 if amended else 1)
    assert (NOT_ALL_POSTED if amended else TABLES_POSTED) in _prompt_text_in(league, made)
    if amended:
        assert _in_tables_channels(league) == []
        assert _replacement_entry(league).count(STILL_HELD_BACK) == 1
    else:
        assert len(league.sent_to(RESULTS_CHANNEL)) == 1
        assert len(league.sent_to(STANDINGS_CHANNEL)) == 1
        assert OLD_RESULTS not in league.channel(RESULTS_CHANNEL).messages
    assert league.log().count(STILL_HELD_BACK) == (1 if amended else 0)


@pytest.mark.parametrize("job", ["open", "post_review_prompt"])
async def test_a_discard_after_a_deletion_mid_resubmission_never_says_the_bot_restarted(
    tmp_path, monkeypatch, job,
):
    """The channel was deleted during Alex's resubmission of round 3, and the review being posted
    in the fresh channel stops: at its opening save, or at its prompt, which Discord refuses. A
    league admin discards the job, and the review is asked for again. One prompt then stands in
    the fresh channel with one notice, that the channel was deleted and never that the bot
    restarted, and the log channel records the lapse once."""
    from tests.results.test_recover_submission_channels import _lapse_lines

    league = await _resubmitting(tmp_path, monkeypatch)
    if job == "post_review_prompt":
        league.created_fail_when = _refuses_prompts
    await _delete_by_hand(league, run=False)
    if job == "open":
        await run_until_done(league, "ask_review")
        await _fail_the_open_save(league.db_path, True)
    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path, "league")
    assert stopped is not None and stopped["name"] == job
    [made] = league.created

    await discard_job(league.bot, run=False)
    if job == "open":
        await _fail_the_open_save(league.db_path, False)
    league.channel(made).fail_when = None
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert league.created == [made]
    assert len(_prompts_in(league, made)) == 1
    [notice] = [text for text in _texts_in(league, made) if "earlier results still stand" in text]
    assert "channel was deleted" in notice
    assert not any("restarted" in text for text in _texts_in(league, made))
    assert len(_lapse_lines(league)) == 1


# ---------------------------------------------------------------------------
# In the first submission
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("entered", [
    pytest.param(True, id="one-session-entered"), pytest.param(False, id="none-entered"),
])
async def test_a_channel_deleted_in_the_first_submission_opens_it_again_in_a_fresh_one(
    tmp_path, entered,
):
    """Round 3's submission is open in channel 690, its race entered or no session at all, and a
    choice of points configuration standing in it, when the channel is deleted by hand. With no
    restart, the session entered and the choice are cleared, and a fresh channel is created and
    recorded open, its opening posted, for every session to be given again. The log channel is
    told once that the channel was deleted before the last session was entered; it says that the
    sessions entered were cleared only where one had been, and never that the bot restarted
    [RES-SUB-013]."""
    from tests.results.test_submission_restart_change import ROUND_3, _sessions, _submission
    from tests.results.test_submission_restart_change import _league as _submitting
    from tests.support.season_league import SUBMISSION_CHANNEL as FIRST_CHANNEL
    from tests.support.season_league import picker_rows, plant_picker

    league = await _submitting(tmp_path)
    await plant_picker(league.db_path, ROUND_3, FIRST_CHANNEL)
    if not entered:
        await league.write("DELETE FROM session_results WHERE round_id = ?", ROUND_3)

    await _delete_by_hand(league, FIRST_CHANNEL)

    assert await stopped_job(league.db_path) is None
    assert await _sessions(league) == 0
    assert await picker_rows(league.db_path) == []
    [made] = league.created
    assert await _submission(league) == [{"channel_id": made, "closed": 0}]
    assert "Results submission open for **Round 3** (Pro)" in league.texts(made)[0]
    log = league.log()
    assert log.count(f"{DELETED} before its last session was entered.") == 1
    assert (
        "The submission is being opened again in a new channel: give every session again."
    ) in log
    assert (CLEARED in log) is entered
    assert "restarted" not in log


async def test_an_opening_stopped_in_a_channel_since_deleted_is_passed_over_for_the_fresh_one(
    tmp_path,
):
    """Round 3's submission is opened: its channel is created, but Discord refuses the opening
    message in it, stopping the league's lane. The channel is then deleted by hand, and the stop
    retried. The two messages still owed to the deleted channel are passed over, and the
    submission is opened in a fresh channel, its opening message and its first session's prompt
    posted there; the queue is not left stopped [RES-SUB-013]."""
    from leaguebot.framework.models.change import ChangeOrigin
    from tests.results.test_submission_restart_change import OPEN_KIND, ROUND_3, _submission
    from tests.results.test_submission_restart_change import _league as _submitting

    league = await _submitting(tmp_path)
    await league.write("DELETE FROM session_results WHERE round_id = ?", ROUND_3)
    await league.write("DELETE FROM round_submission_channels WHERE round_id = ?", ROUND_3)
    making = league.guild.create_text_channel.side_effect

    async def refusing(name: str, **kwargs: Any) -> Any:
        made = await making(name, **kwargs)
        made.send_fails = http_error(status=403, text="Missing Access")
        return made

    league.guild.create_text_channel.side_effect = refusing
    await league.bot.change_queue.ask(
        OPEN_KIND, {"round_id": ROUND_3}, origin=ChangeOrigin.BOT,
        what="opening round 3's results submission",
    )
    await run_queue(league.bot)
    [first] = league.created
    assert (await stopped_job(league.db_path, "league"))["name"] == "post_opening"
    league.guild.create_text_channel.side_effect = making

    await _delete_by_hand(league, first)
    await retry_job(league.bot, lane="league")

    assert await stopped_job(league.db_path) is None
    [fresh] = [made for made in league.created if made != first]
    assert await _submission(league) == [{"channel_id": fresh, "closed": 0}]
    opening, prompt = league.texts(fresh)
    assert "Results submission open for **Round 3** (Pro)" in opening
    assert "📋 Submit" in prompt


@pytest.mark.parametrize("opening_first", [
    pytest.param(True, id="opening-asked-before-the-deletion"),
    pytest.param(False, id="opening-asked-after-it"),
])
async def test_a_channel_deleted_before_its_review_opens_keeps_the_results_and_opens_one_review(
    tmp_path, opening_first,
):
    """Every session of round 3 is in (Qualifying not held, the Feature Race run) and the league's
    lane is stopped at another job, so the review's opening waits; the channel is deleted by hand,
    after the opening was asked or just before. Once the stop is cleared, the round keeps both
    sessions and is in its penalty review, its race table and its standings each posted once, and
    one prompt stands in the one fresh channel. Where the opening came after the deletion it is
    the only one asked, and the log does not say that anything staged was lost, the review never
    having opened."""
    league = await _league(
        tmp_path, sessions=(("FEATURE_QUALIFYING", "CANCELLED"), ("FEATURE_RACE", "ACTIVE")),
    )
    holder = await block_queue(league)
    if opening_first:
        await _open(league)
        await _delete_by_hand(league)
    else:
        await _delete_by_hand(league)
        await _open(league)

    await _release(league, holder)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    assert len(_prompts_in(league, made)) == 1
    race = [text for text in _texts_in(league, RESULTS_CHANNEL)
            if "Provisional Results" in text and "<@101>" in text]
    assert len(race) == 1
    assert len(league.sent_to(STANDINGS_CHANNEL)) == 1
    async with get_connection(league.db_path) as db:
        [sessions] = await (await db.execute("SELECT COUNT(*) FROM session_results")).fetchone()
    assert sessions == 2
    row = await _channel_row(league.db_path)
    assert (row["in_penalty_review"], row["results_posted"]) == (1, 1)
    assert await round_status(league.db_path) == "AWAITING_REPORT_VERDICTS"
    assert league.log().count(f"{DELETED}.") == 1
    if not opening_first:
        assert len(await changes_of(league.db_path, REVIEW_OPEN)) == 1
        assert STAGED_LOST not in league.log()


# ---------------------------------------------------------------------------
# A round over, or ending
# ---------------------------------------------------------------------------


async def test_a_channel_deleted_once_every_session_is_cancelled_is_not_replaced(tmp_path):
    """Round 3's race was entered as CANCELLED and the admin types CANCELLED for its qualifying,
    the last session; the round's ending waits on the league's lane, stopped at another job, when
    the submission channel is deleted by hand. Once the stop is cleared the round ends cancelled
    and its submission is closed, no lane stopping on the deleted channel; no channel is created,
    and the log channel is not told of one deleted [RES-SUB-055]."""
    from leaguebot.results.cogs.results_cog import ResultsCog
    from tests.results.test_submission_restart_change import ROUND_3, _submission
    from tests.results.test_submission_restart_change import _league as _submitting
    from tests.support.change_queue import typed_message
    from tests.support.season_league import ADMIN_ID
    from tests.support.season_league import SUBMISSION_CHANNEL as FIRST_CHANNEL

    league: Any = await _submitting(tmp_path)
    await league.write(
        "UPDATE session_results SET status = 'CANCELLED' WHERE round_id = ?", ROUND_3
    )
    holder = await block_queue(league, lane="league")
    await ResultsCog(league.bot).on_message(typed_message(
        league.channel(FIRST_CHANNEL), league._member(ADMIN_ID), "CANCELLED",
        created_at=league.clock.now,
    ))
    await run_queue(league.bot)
    assert await changes_of(league.db_path, "results.submission.all_cancelled") != []

    await _delete_by_hand(league, FIRST_CHANNEL)
    await _release(league, holder)

    assert await stopped_job(league.db_path) is None
    [row] = await league.rows("SELECT status, not_held FROM rounds WHERE id = ?", ROUND_3)
    assert (row["status"], row["not_held"]) == ("CANCELLED", 1)
    assert league.created == []
    assert await _submission(league) == [{"channel_id": FIRST_CHANNEL, "closed": 1}]
    assert DELETED not in league.log()


@pytest.mark.parametrize("swapped", [
    pytest.param(True, id="results-replaced-first"),
    pytest.param(False, id="replacement-first"),
])
async def test_a_resubmission_cancelling_every_session_leaves_no_channel_standing(
    tmp_path, monkeypatch, swapped,
):
    """Alex resubmits round 3 and enters both sessions as CANCELLED; the league's lane is stopped
    at another job, so the replacement of the round's results waits, and the submission channel is
    deleted by hand, after that replacement was asked or before it. Once the stop is cleared the
    round ends cancelled and its submission is closed, no lane stopping. Where the results were
    replaced first no channel is created; otherwise the fresh channel created meanwhile is deleted
    as the round ends. No review is left standing [RES-SUB-055]."""
    from tests.results.test_resubmission_changes import SWAP_KIND, _type

    league = await _resubmitting(tmp_path, monkeypatch)
    holder = await block_queue(league, lane="league")
    await _type(league, "CANCELLED", run=swapped)
    if swapped:
        await _delete_by_hand(league)
    else:
        # The deletion is heard as the last paste's turn ends: its own posts are out already.
        await _hear(league, league.channel(SUBMISSION_CHANNEL))
        await run_queue(league.bot)
        _gone(league)
    assert len(await changes_of(league.db_path, SWAP_KIND)) == 1

    await _release(league, holder)

    assert await stopped_job(league.db_path) is None
    assert await round_status(league.db_path) == "CANCELLED"
    assert len(league.created) == (0 if swapped else 1)
    for made in league.created:
        assert ("delete_channel", made, made) in league.events
    assert (await _channel_row(league.db_path))["closed"] == 1


# ---------------------------------------------------------------------------
# An approval waiting ahead of the replacement
# ---------------------------------------------------------------------------


async def test_a_reports_approval_waiting_ahead_finishes_and_its_appeals_stand_in_the_fresh_channel(
    tmp_path,
):
    """Alex approves round 3's penalties, two of them, while the league's lane is stopped at
    another job, and the submission channel is deleted by hand before the approval runs. Once the
    stop is cleared the approval finishes: both penalties are recorded, the round awaits its
    appeal verdicts and no lane stops. One fresh channel is created, one appeals review prompt
    standing in it and no penalty one [RES-REV-011]."""
    from tests.results.test_report_approval_change import _approve

    league = await review_league(tmp_path, other_division=False)
    holder = await block_queue(league)
    await _approve(league)
    await _delete_by_hand(league)

    await _release(league, holder)

    assert await stopped_job(league.db_path) is None
    assert len(await penalty_records(league.db_path)) == 2
    assert await round_status(league.db_path) == "AWAITING_APPEAL_VERDICTS"
    [made] = league.created
    assert len(_prompts_in(league, made, APPEALS_VIEW)) == 1
    assert _prompts_in(league, made) == []


async def test_an_appeals_approval_waiting_ahead_ends_the_round_and_no_channel_is_created(
    tmp_path,
):
    """Alex approves round 3's appeals while the league's lane is stopped at another job, and the
    submission channel is deleted by hand before the approval runs. Once the stop is cleared the
    round becomes final, no lane stops, no channel is created and the log channel is not told of
    one deleted."""
    from tests.results.test_appeals_approval_change import _approve
    from tests.results.test_appeals_approval_change import _league as _in_appeals

    league = await _in_appeals(tmp_path)
    holder = await block_queue(league)
    await _approve(league)
    await _delete_by_hand(league)

    await _release(league, holder)

    assert await stopped_job(league.db_path) is None
    assert await round_status(league.db_path) == "FINAL"
    assert league.created == []
    assert DELETED not in league.log()


# ---------------------------------------------------------------------------
# What asks nothing, and a deletion heard twice
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", [
    "another-server", "a-channel-no-round-names", "a-closed-submission", "the-bots-own-deletion",
])
async def test_a_deletion_that_is_no_open_submission_s_asks_nothing(tmp_path, case):
    """Round 3 is in its appeals review in channel 702. Discord reports deleted: a channel of
    another server, numbered 702 as well; Pro's verdicts channel, which no submission names;
    channel 702 itself, its submission already closed; or channel 702 as the bot deletes it once
    an approval of the appeals has ended the round. Each time nothing is asked of the queue, no
    channel is created and the log channel is told of no deletion [RES-SUB-012]."""
    from tests.results.test_appeals_approval_change import _approve
    from tests.results.test_appeals_approval_change import _league as _in_appeals

    league = await _in_appeals(tmp_path)
    channel = league.channel(SUBMISSION_CHANNEL)
    if case == "another-server":
        channel = SimpleNamespace(id=SUBMISSION_CHANNEL, guild=SimpleNamespace(id=999))
    elif case == "a-channel-no-round-names":
        channel = _gone(league, VERDICTS_CHANNEL)
    elif case == "a-closed-submission":
        await _write(league, "UPDATE round_submission_channels SET closed = 1")
        channel = _gone(league)
    else:
        await _approve(league)
        await run_queue(league.bot)
        assert ("delete_channel", SUBMISSION_CHANNEL, SUBMISSION_CHANNEL) in league.events
        league.channels.pop(SUBMISSION_CHANNEL)

    await _hear(league, channel)
    await run_queue(league.bot)

    assert await changes_of(league.db_path, KIND) == []
    assert league.created == []
    assert DELETED not in league.log()


async def test_a_deletion_heard_twice_creates_one_channel(tmp_path):
    """Round 3 is in its penalty review when its submission channel is deleted by hand. The
    deletion is heard twice before the queue runs and once more after: one channel is created,
    one prompt stands in it, and the log channel is told once."""
    league = await _in_review(tmp_path)
    gone = await _delete_by_hand(league, run=False)
    await _hear(league, gone)
    await run_queue(league.bot)
    await _hear(league, gone)
    await run_queue(league.bot)

    [made] = league.created
    assert len(_prompts_in(league, made)) == 1
    assert league.log().count(f"{DELETED}.") == 1


# ---------------------------------------------------------------------------
# A stop of the replacement
# ---------------------------------------------------------------------------


async def test_a_creation_discord_refuses_stops_the_league_s_lane_until_retry(tmp_path):
    """Round 3 is in its penalty review when its submission channel is deleted by hand, and
    Discord refuses to create another. The league's lane stops at the creation, the round's row
    still naming the deleted channel and the log saying nothing of a new one. Once Discord allows
    it, a Retry creates the channel and the review's prompt stands in it."""
    league = await _in_review(tmp_path)
    league.create_fails = http_error(discord.Forbidden, status=403, text="Missing Permissions")

    await _delete_by_hand(league)

    stopped = await stopped_job(league.db_path, "league")
    assert stopped is not None and stopped["name"] == "create_channel"
    assert (await _channel_row(league.db_path))["channel_id"] == SUBMISSION_CHANNEL
    assert "A new one was created" not in league.log()

    league.create_fails = None
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    assert (await _channel_row(league.db_path))["channel_id"] == made
    assert len(_prompts_in(league, made)) == 1


async def _stop_the_replacement_at(league: ReviewLeague, job: str) -> dict[str, Any]:
    """The submission channel is deleted by hand and the replacement stops at *job*: Discord
    refuses the creation, or the database refuses the save. Gives the stopped job."""
    if job == "create_channel":
        league.create_fails = http_error(
            discord.Forbidden, status=403, text="Missing Permissions"
        )
    else:
        await _refuse_the_job(league.db_path, KIND, True, job=job)
    await _delete_by_hand(league)
    stopped = await stopped_job(league.db_path, "league")
    assert stopped is not None and stopped["name"] == job
    return stopped


NO_CHANNEL = (
    "would have no submission channel, and could never be finished, until the bot restarts"
)
NO_RESULTS = "would take no results until the bot restarts"


@pytest.mark.parametrize("job, first_submission, left", [
    pytest.param("settle", False, NO_CHANNEL, id="settle"),
    pytest.param("create_channel", False, NO_CHANNEL, id="create_channel"),
    pytest.param("ask_review", False, NO_CHANNEL, id="ask_review"),
    pytest.param("settle", True, NO_RESULTS, id="settle-in-the-first-submission"),
])
async def test_the_replacement_s_jobs_cannot_be_discarded(tmp_path, job, first_submission, left):
    """Round 3's submission channel is deleted by hand, in its penalty review or before its last
    session is entered, and the replacement stops at the job given. A league admin's Discard is
    refused, saying in what state round 3 in Pro would be left: with no submission channel and
    never to be finished until the bot restarts or, in the first submission, taking no results
    until then. The job stays stopped [RES-REV-022]."""
    league = await (_league(tmp_path) if first_submission else _in_review(tmp_path))
    stopped = await _stop_the_replacement_at(league, job)

    refused = await discard_job(league.bot)

    assert acknowledgement(refused) == (
        f"⛔ This job can't be discarded: without it round 3 in **Pro** {left}. "
        "Fix what stopped it and press **Retry**."
    )
    assert (await stopped_job(league.db_path, "league"))["id"] == stopped["id"]


@pytest.mark.parametrize("job", ["settle", "create_channel", "ask_review"])
async def test_a_retry_after_the_submission_is_closed_clears_the_replacement_s_job(tmp_path, job):
    """The replacement of round 3's submission channel, deleted by hand in its penalty review, is
    stopped at the job given when the round's submission is closed. Discord still refusing to
    create a channel, a Retry clears the job all the same: the queue runs on, no channel is
    created where none had been, and no review is asked for or posted."""
    league = await _in_review(tmp_path)
    await _stop_the_replacement_at(league, job)
    created = list(league.created)
    await _write(league, "UPDATE round_submission_channels SET closed = 1")
    if job != "create_channel":
        await _refuse_the_job(league.db_path, KIND, False, job=job)

    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert league.created == created
    assert len(created) == (1 if job == "ask_review" else 0)
    assert await changes_of(league.db_path, REVIEW_OPEN) == []
    assert all(_prompts_in(league, made) == [] for made in created)


# ---------------------------------------------------------------------------
# A channel found gone, no deletion heard
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case, view", [
    pytest.param("penalty-prompt", PENALTY_VIEW, id="penalty-prompt"),
    pytest.param("appeals-prompt", APPEALS_VIEW, id="appeals-prompt"),
    pytest.param("appeals-reopening", APPEALS_VIEW, id="appeals-reopening"),
])
async def test_a_prompt_that_finds_its_channel_gone_has_it_replaced(tmp_path, case, view):
    """Channel 702 is gone, the bot having heard no deletion, when a prompt of round 3 comes to be
    posted in it: the penalty review's after a paste, its tables already out; the appeals
    review's after an approval of the penalties; or the appeals review's put back by the bot. No
    lane stops: the channel is replaced, one prompt of that review stands in the fresh one, and
    the log channel is told once that the channel was deleted. After the paste, the tables are
    not posted a second time [RES-REV-024]."""
    from leaguebot.framework.models.change import ChangeOrigin
    from tests.results.test_report_approval_change import _approve

    if case == "appeals-reopening":
        league = await _in_review(tmp_path, appeals=True)
        _gone(league)
        await league.bot.change_queue.ask(
            APPEALS_OPEN,
            {"round_id": ROUND_ID, "division_id": DIVISION_ID, "round_number": 3,
             "division_name": "Pro"},
            origin=ChangeOrigin.BOT, what="posting the appeals review of round 3 (Pro) again",
        )
        await run_queue(league.bot)
    else:
        league = await (
            _league(tmp_path) if case == "penalty-prompt"
            else review_league(tmp_path, other_division=False)
        )
        holder = await block_queue(league, lane=LANE)
        if case == "penalty-prompt":
            await _open(league)
        else:
            await _approve(league)
            await run_queue(league.bot)
        assert len(await changes_of(league.db_path, PROMPT_KIND)) == 1
        _gone(league)
        await _release(league, holder, LANE)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    assert len(_prompts_in(league, made, view)) == 1
    assert (await _channel_row(league.db_path))["channel_id"] == made
    assert league.log().count(f"{DELETED}.") == 1
    if case == "penalty-prompt":
        assert len(league.sent_to(RESULTS_CHANNEL)) == len(league.sent_to(STANDINGS_CHANNEL)) == 1
        assert (await _channel_row(league.db_path))["results_posted"] == 1


async def _cancelled_resubmission(tmp_path: Any) -> ReviewLeague:
    """Round 3 being resubmitted, its results posted, the announcement's Cancel button (8960)
    standing in channel 702."""
    league = await _league(
        tmp_path, in_review=True, results_posted=True, resubmitting=True,
        round_status="AWAITING_REPORT_VERDICTS",
    )
    _knows_alex(league)
    submission = league.channel(SUBMISSION_CHANNEL)
    submission.seed(CANCEL_MESSAGE, "🔄 Resubmission under way")
    submission.messages[CANCEL_MESSAGE].view = MagicMock()
    return league


def _cancelled_by(league: ReviewLeague) -> list[str]:
    return [line for line in league.bot.log_channel.sent if "cancelled by" in line]


async def test_a_resubmission_s_cancel_that_finds_its_channel_gone_has_it_replaced(tmp_path):
    """Alex cancels the resubmission of round 3, and channel 702 is gone, the bot having heard no
    deletion, before the review's prompt and the cancel's line are posted in it. No lane stops:
    the channel is replaced, one penalty prompt stands in the fresh one, the round is no longer
    resubmitting, its tables are not posted again, and the log channel records the cancel once,
    as Alex's."""
    league = await _cancelled_resubmission(tmp_path)
    holder = await block_queue(league, lane=LANE)
    await _open(league, publish=False, returning="cancelled", cancel_message_id=CANCEL_MESSAGE)
    _gone(league)

    await _release(league, holder, LANE)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    assert len(_prompts_in(league, made)) == 1
    assert (await _channel_row(league.db_path))["resubmitting"] == 0
    assert league.sent_to(RESULTS_CHANNEL) == []
    [cancel] = _cancelled_by(league)
    assert "Alex" in cancel.split("\n", 1)[0]


async def test_nothing_was_staged_where_the_prompt_after_a_cancel_finds_its_channel_gone(
    tmp_path,
):
    """Alex cancels the resubmission of round 3, whose press discarded what was staged and left
    the deleted prompt named on the row, and channel 702 is gone, the bot having heard no
    deletion, before the review's new prompt is posted in it. The log channel is told of the
    deletion, and not to stage anything again."""
    league = await _cancelled_resubmission(tmp_path)
    await _write(league, "UPDATE round_submission_channels SET prompt_message_id = ?", PROMPT)
    holder = await block_queue(league, lane=LANE)
    await _open(league, publish=False, returning="cancelled", cancel_message_id=CANCEL_MESSAGE)
    _gone(league)

    await _release(league, holder, LANE)

    assert await stopped_job(league.db_path) is None
    assert league.log().count(f"{DELETED}.") == 1
    assert STAGED_LOST not in league.log()


# ---------------------------------------------------------------------------
# Jobs left stopped in the deleted channel
# ---------------------------------------------------------------------------


async def test_a_staging_stopped_in_the_deleted_channel_does_not_refuse_approve_in_the_fresh_one(
    tmp_path,
):
    """Alex pressed No Penalties / Confirm in round 3's penalty review and Discord refused its
    approval question, stopping the round's lane; the channel is then deleted by hand and
    replaced, that job still stopped. Alex presses Approve on the prompt in the fresh channel: it
    is not refused, the penalties are approved, and the appeals review's prompt stands in the
    fresh channel [RES-REV-011]."""
    from leaguebot.results.services.review.penalty_review_views import PenaltyReviewView
    from tests.results.test_report_approval_change import _approve
    from tests.results.test_review_stage_change import _alex, _press, _state

    league = await review_league(tmp_path, other_division=False)
    league.channel(SUBMISSION_CHANNEL).send_fails = http_error(status=403, text="Missing Access")
    await _press(PenaltyReviewView(_state(league)), "No Penalties / Confirm", _alex(league))
    await run_queue(league.bot)
    left = await stopped_job(league.db_path, LANE)
    assert left is not None
    await _delete_by_hand(league)
    [made] = league.created
    [prompt] = _prompts_in(league, made)

    await _approve(league, staged=[], prompt=prompt)
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path, LANE))["id"] == left["id"]
    assert await stopped_job(league.db_path, "league") is None
    assert await round_status(league.db_path) == "AWAITING_APPEAL_VERDICTS"
    assert len(_prompts_in(league, made, APPEALS_VIEW)) == 1


@pytest.mark.parametrize("discarded", [
    pytest.param(False, id="both-tables-posted"), pytest.param(True, id="one-table-discarded"),
])
async def test_a_prompt_stopped_in_the_deleted_channel_is_carried_to_the_fresh_one(
    tmp_path, discarded,
):
    """After round 3's last paste, Discord refuses the review's prompt in channel 702 and the
    round's lane stops; in the second case Discord refused the race's table too, and a league admin
    discarded it. The channel is then deleted by hand. One prompt stands in the fresh channel.
    Where both tables had been posted, neither is posted again. Where the race's was discarded, it
    is posted now and the standings are drawn again in place, and the log channel names the
    discarded one, once. A Retry of the old prompt then clears it, posting nothing and telling the
    log nothing more."""
    league = await _league(tmp_path)
    league.channel(SUBMISSION_CHANNEL).fail_when = _refuses_prompts
    results = league.channel(RESULTS_CHANNEL)
    if discarded:
        results.send_fails = http_error(status=403, text="Missing Access")
    await _open(league)
    if discarded:
        await discard_job(league.bot, lane="league")
        results.send_fails = None
    assert (await stopped_job(league.db_path, LANE))["name"] == "post_review_prompt"
    [asked] = await changes_of(league.db_path, PROMPT_KIND)
    left = json.loads(asked["payload"])["left_reposted"]
    assert bool(left) is discarded

    await _delete_by_hand(league)

    [made] = league.created
    assert len(_prompts_in(league, made)) == 1
    assert len(league.sent_to(RESULTS_CHANNEL)) == 1
    [standings] = league.sent_to(STANDINGS_CHANNEL)
    redrawn = league.events.count(("edit", STANDINGS_CHANNEL, standings))
    assert redrawn == (1 if discarded else 0)
    assert (await _channel_row(league.db_path))["results_posted"] == 1
    assert all(league.log().count(line) == 1 for line in left)

    sent = [event for event in league.events if event[0] == "send"]
    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    assert [event for event in league.events if event[0] == "send"] == sent
    assert all(league.log().count(line) == 1 for line in left)


@pytest.mark.parametrize("returning, said, recorded", [
    pytest.param("cancelled", CANCELLED_LINE, f"cancelled by {ALEX}", id="cancelled"),
    pytest.param("failed", FAILED_LINE, FAILED_PRESS, id="failed"),
])
async def test_an_ended_resubmission_s_stopped_prompt_is_carried_to_the_fresh_channel(
    tmp_path, returning, said, recorded,
):
    """Alex cancels the resubmission of round 3, or it failed as its first session was asked for,
    and Discord refuses the review's prompt in channel 702, stopping the round's lane, so that
    neither the ending's line nor its record is written. The channel is then deleted by hand. One
    prompt stands in the fresh channel, followed by the line telling of the cancel, or of the
    failure, the tables are not posted again, and the log channel records the ending once, naming
    Alex, who cancelled or who pressed Resubmit, and not the bot. A Retry of the old prompt records
    it no second time."""
    league = await _cancelled_resubmission(tmp_path)
    league.channel(SUBMISSION_CHANNEL).fail_when = _refuses_prompts
    failed = returning == "failed"
    await _open(
        league, for_alex=failed, publish=False, returning=returning,
        cancel_message_id=CANCEL_MESSAGE, started_by_named=ALEX if failed else None,
        round_label="round 3 (Pro)" if failed else None,
    )
    assert (await stopped_job(league.db_path, LANE))["name"] == "post_review_prompt"
    assert not any(recorded in line for line in league.bot.log_channel.sent)

    await _delete_by_hand(league)

    [made] = league.created
    [prompt] = _prompts_in(league, made)
    [line] = [mid for mid, message in league.channel(made).messages.items()
              if "**Resubmission " in str(message.content)]
    assert league.channel(made).messages[line].content == said
    assert league.sent_to(made).index(prompt) < league.sent_to(made).index(line)
    assert league.sent_to(RESULTS_CHANNEL) == []

    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    [entry] = [line for line in league.bot.log_channel.sent if recorded in line]
    assert recorded in entry.split("\n", 1)[0]
    assert "failed before the earlier results" not in league.log()


async def test_a_cancelled_resubmission_s_prompt_never_marks_a_discarded_table_as_posted(tmp_path):
    """Round 3's race table was posted (8800), and its standings, which Discord refused, were
    discarded by a league admin. Alex then resubmits the round and cancels, and Discord refuses the
    review's prompt in channel 702, stopping the round's lane. The channel is deleted by hand. The
    race table and the standings are each posted once with the review in the fresh channel, the
    earlier race table replaced, and count as posted; the one prompt there says that they have
    been, and the log channel records the cancel once [RES-REV-011]."""
    league = await _cancelled_resubmission(tmp_path)
    await _write(league, "UPDATE round_submission_channels SET results_posted = 0")
    league.channel(SUBMISSION_CHANNEL).fail_when = _refuses_prompts
    await _open(league, publish=False, returning="cancelled", cancel_message_id=CANCEL_MESSAGE)
    assert (await stopped_job(league.db_path, LANE))["name"] == "post_review_prompt"

    await _delete_by_hand(league)

    assert await stopped_job(league.db_path, "league") is None
    [made] = league.created
    assert len(league.sent_to(RESULTS_CHANNEL)) == 1
    assert len(league.sent_to(STANDINGS_CHANNEL)) == 1
    assert OLD_RESULTS not in league.channel(RESULTS_CHANNEL).messages
    assert (await _channel_row(league.db_path))["results_posted"] == 1
    assert TABLES_POSTED in _prompt_text_in(league, made)
    assert len(_cancelled_by(league)) == 1


async def test_an_appeals_prompt_stopped_in_the_deleted_channel_stands_once_in_the_fresh_one(
    tmp_path,
):
    """Alex approves round 3's penalties and Discord refuses the appeals review's prompt in
    channel 702, stopping the round's lane. The channel is then deleted by hand: one appeals
    prompt stands in the fresh channel. A Retry of the old one then clears it, and one still
    stands."""
    from tests.results.test_report_approval_change import _approve

    league = await review_league(tmp_path, other_division=False)
    league.channel(SUBMISSION_CHANNEL).fail_when = is_appeals_prompt
    await _approve(league)
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path, LANE))["name"] == "post_appeals_prompt"

    await _delete_by_hand(league)

    [made] = league.created
    [prompt] = _prompts_in(league, made, APPEALS_VIEW)

    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    assert _prompts_in(league, made, APPEALS_VIEW) == [prompt]


# ---------------------------------------------------------------------------
# A channel only absent from the cache
# ---------------------------------------------------------------------------


async def test_a_server_marked_unavailable_has_no_channel_read_as_deleted(tmp_path):
    """Round 3 is in its appeals review when Discord marks the server unavailable, its cache
    holding none of the channels. The bot's restart sweep asks for no replacement, and the appeals
    review put back then stops the queue rather than asking for one: no channel is created and the
    log channel is told of no deletion."""
    from leaguebot.framework.models.change import ChangeOrigin
    from leaguebot.results.services.submission.submission_recovery import (
        recover_orphaned_submission_channels,
    )

    league = await _in_review(tmp_path, appeals=True)
    _gone(league)
    league.guild.unavailable = True

    await recover_orphaned_submission_channels(league.bot, queue=league.bot.change_queue)
    await run_queue(league.bot)
    assert await changes_of(league.db_path, APPEALS_OPEN) == []

    await league.bot.change_queue.ask(
        APPEALS_OPEN,
        {"round_id": ROUND_ID, "division_id": DIVISION_ID, "round_number": 3,
         "division_name": "Pro"},
        origin=ChangeOrigin.BOT, what="posting the appeals review of round 3 (Pro) again",
    )
    await run_queue(league.bot)

    assert await stopped_job(league.db_path, "league") is not None
    assert await changes_of(league.db_path, KIND) == []
    assert league.created == []
    assert DELETED not in league.log()


async def test_a_restart_notice_waits_out_a_server_marked_unavailable(tmp_path):
    """A restart cut short the resubmission of round 3, and Discord marks the server unavailable,
    its cache holding none of the channels, once the review's prompt is posted and before the
    notice. The queue stops rather than passing the notice over, and a Retry once the server is
    back tells channel 702 that the sessions entered were lost [RES-RST-008]."""
    league = await _league(
        tmp_path, in_review=True, results_posted=True, resubmitting=True,
        round_status="AWAITING_REPORT_VERDICTS",
    )
    submission = league.channel(SUBMISSION_CHANNEL)

    def _outage(_content: str, kwargs: dict[str, Any]) -> bool:
        if type(kwargs.get("view")).__name__ == PENALTY_VIEW:
            league.guild.unavailable = True
            league.channels.pop(SUBMISSION_CHANNEL)
        return False

    submission.fail_when = _outage
    await _open(
        league, by_bot=True, publish=False, returning="restart", while_resubmitting=True,
        started_by_named="Alex", round_label="round 3 (Pro)",
    )

    assert await stopped_job(league.db_path, "league") is not None

    league.guild.unavailable = False
    league.channels[SUBMISSION_CHANNEL] = submission
    submission.fail_when = None
    await retry_job(league.bot, lane="league")

    assert await stopped_job(league.db_path) is None
    assert any("sessions entered so far" in text for text in _texts_in(league, SUBMISSION_CHANNEL))


# ---------------------------------------------------------------------------
# A prompt that finds its channel gone, a table discarded
# ---------------------------------------------------------------------------


async def test_a_prompt_finding_its_channel_gone_names_a_discarded_table_as_posted_again(
    tmp_path,
):
    """After round 3's last paste Discord refuses the race's table, and a league admin discards
    it. The channel is gone, no deletion heard, when the review's prompt comes to be posted. The
    log channel names the discarded table once, as posted again with the review and with no
    command to post it, in a line that does not say the review opened: that is said once, when the
    review stands in the fresh channel, its tables posted with it [RES-REV-023]."""
    league = await _league(tmp_path)
    results = league.channel(RESULTS_CHANNEL)
    results.send_fails = http_error(status=403, text="Missing Access")
    holder = await block_queue(league, lane=LANE)
    await _open(league)
    await discard_job(league.bot, lane="league")
    results.send_fails = None
    [asked] = await changes_of(league.db_path, PROMPT_KIND)
    payload = json.loads(asked["payload"])
    again, by_command = payload["left_reposted"], set(payload["left"]) - set(payload["left_reposted"])
    assert again and by_command
    _gone(league)
    before = league.log()

    await _release(league, holder, LANE)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    assert len(_prompts_in(league, made)) == 1
    assert len(league.sent_to(RESULTS_CHANNEL)) == 1
    told = league.log()[len(before):]
    assert all(told.count(line) == 1 for line in again)
    assert not any(line in told for line in by_command)
    assert told.count("| Penalty review | Incomplete") == 1
    assert told.count("Penalty review opened") == 1
    assert "Penalty review opened | Success" in told


async def test_a_prompt_finding_its_channel_gone_records_its_held_back_tables_as_incomplete(
    tmp_path,
):
    """Alex's last paste of round 3 opens its review while round 2 of Pro is being amended, so its
    tables are held back, and the channel is gone, no deletion heard, when the review's prompt
    comes to be posted. One prompt stands in the fresh channel, saying that not all the tables were
    posted; none is, and they do not count as posted. The log channel names them as held back once,
    recording the opening as Incomplete and never as a Success, and its entry of the deletion says
    nothing of them [RES-REV-024, RES-REV-134]."""
    league = await _league(tmp_path)
    await _amend_round_two(league)
    holder = await block_queue(league, lane=LANE)
    await _open(league, for_alex=True)
    assert len(await changes_of(league.db_path, PROMPT_KIND)) == 1
    _gone(league)

    await _release(league, holder, LANE)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    assert NOT_ALL_POSTED in _prompt_text_in(league, made)
    assert league.sent_to(RESULTS_CHANNEL) == league.sent_to(STANDINGS_CHANNEL) == []
    assert (await _channel_row(league.db_path))["results_posted"] == 0
    assert league.log().count(HELD_BACK) == 1
    [opened] = [line for line in league.bot.log_channel.sent if "Penalty review opened" in line]
    assert "Penalty review opened | Incomplete" in opened
    assert HELD_BACK in opened
    assert STILL_HELD_BACK not in league.log()


async def test_an_opening_waiting_as_its_channel_is_replaced_names_its_held_back_tables_once(
    tmp_path,
):
    """Round 2 of Pro is being amended and the league's lane is stopped at another job when round
    3's submission channel is deleted by hand and Alex's last paste then asks for its review. Once
    the stop is cleared the channel is replaced with that opening still waiting, and one prompt
    stands in the fresh channel, no table posted. The log channel says once that the tables are
    held back, in the opening's Incomplete line, the deletion's entry saying nothing of them
    [RES-REV-134]."""
    league = await _league(
        tmp_path, sessions=(("FEATURE_QUALIFYING", "CANCELLED"), ("FEATURE_RACE", "ACTIVE")),
    )
    await _amend_round_two(league)
    holder = await block_queue(league)
    await _delete_by_hand(league)
    await _open(league, for_alex=True)

    await _release(league, holder)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    assert len(_prompts_in(league, made)) == 1
    assert _in_tables_channels(league) == []
    assert len(await changes_of(league.db_path, REVIEW_OPEN)) == 1
    assert league.log().count(HELD_BACK) == 1
    [opened] = [line for line in league.bot.log_channel.sent if "Penalty review opened" in line]
    assert "Penalty review opened | Incomplete" in opened
    assert HELD_BACK in opened
    assert HELD_BACK not in _replacement_entry(league)
    assert STILL_HELD_BACK not in league.log()


@pytest.mark.parametrize("case", ["the-bot-s", "a-cancel-s"])
async def test_an_opening_waiting_that_records_no_held_back_tables_leaves_it_to_the_deletion_s_entry(
    tmp_path, case,
):
    """Round 2 of Pro is being amended, and round 3's race table was never posted. Its review is
    being put back by the bot after a restart, or by Alex's Cancel of a resubmission, and its
    prompt, which Discord refuses, stops. The submission channel is then deleted by hand and a
    league admin discards the prompt, so the review is asked for again, and is still waiting as the
    channel is replaced. That opening writes nothing of the tables, being the bot's or a cancel's,
    so the entry of the deletion says once that they are held back. One prompt stands in the fresh
    channel, no table posted [RES-REV-134]."""
    holder = None
    if case == "the-bot-s":
        league = await _league(tmp_path, in_review=True, round_status="AWAITING_REPORT_VERDICTS")
        lane = "league"
    else:
        league = await _cancelled_resubmission(tmp_path)
        await _write(league, "UPDATE round_submission_channels SET results_posted = 0")
        lane = LANE
    await _amend_round_two(league)
    league.channel(SUBMISSION_CHANNEL).fail_when = _refuses_prompts
    if case == "the-bot-s":
        await _open(league, by_bot=True)
    else:
        await _open(league, publish=False, returning="cancelled", cancel_message_id=CANCEL_MESSAGE)
        holder = await block_queue(league, lane="league")
    assert await stopped_job(league.db_path, lane) is not None
    await _delete_by_hand(league)

    await discard_job(league.bot, lane=lane)
    if holder is not None:
        await _release(league, holder)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    assert NOT_ALL_POSTED in _prompt_text_in(league, made)
    assert _in_tables_channels(league) == []
    assert (await _channel_row(league.db_path))["results_posted"] == 0
    assert _replacement_entry(league).count(STILL_HELD_BACK) == 1
    assert league.log().count(STILL_HELD_BACK) == 1
    assert HELD_BACK not in league.log()


# ---------------------------------------------------------------------------
# What is said to be lost
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", ["reports-approved", "resubmitting", "review-reopening"])
async def test_nothing_is_said_to_have_been_staged_where_nothing_was_lost(
    tmp_path, monkeypatch, case,
):
    """Round 3's submission channel is deleted by hand where nothing staged goes with it: an
    approval of its penalties waits ahead of the replacement and applies them; Alex is
    resubmitting the round, whose press discarded what was staged; or the review is still to be
    put up again. The log channel is told of the deletion, and not to stage anything again."""
    from leaguebot.framework.models.change import ChangeOrigin
    from tests.results.test_report_approval_change import _approve

    if case == "resubmitting":
        league = await _resubmitting(tmp_path, monkeypatch)
        await _delete_by_hand(league)
    else:
        league = await (
            review_league(tmp_path, other_division=False)
            if case == "reports-approved" else _in_review(tmp_path)
        )
        holder = await block_queue(league)
        if case == "reports-approved":
            await _approve(league)
            await _delete_by_hand(league)
        else:
            await _delete_by_hand(league)
            await league.bot.change_queue.ask(
                REVIEW_OPEN,
                {"round_id": ROUND_ID, "label": "Provisional Results", "publish": False,
                 "round_number": 3, "division_name": "Pro"},
                origin=ChangeOrigin.BOT, what="opening the penalty review of round 3 (Pro) again",
            )
        await _release(league, holder)

    assert await stopped_job(league.db_path) is None
    assert league.log().count(f"{DELETED}.") == 1
    assert STAGED_LOST not in league.log()


async def test_a_prompt_left_in_an_earlier_deleted_channel_does_not_hide_that_staging_was_lost(
    tmp_path,
):
    """After round 3's last paste Discord refuses the review's prompt in channel 702 and the
    round's lane stops. The channel is deleted by hand and replaced, the review standing in the
    fresh channel, and the old job is left stopped. The fresh channel is then deleted by hand too:
    the log channel is told this time that anything staged was lost, the review having opened in
    the channel just deleted."""
    league = await _league(tmp_path)
    league.channel(SUBMISSION_CHANNEL).fail_when = _refuses_prompts
    await _open(league)
    assert (await stopped_job(league.db_path, LANE))["name"] == "post_review_prompt"
    await _delete_by_hand(league)
    [first] = league.created
    assert len(_prompts_in(league, first)) == 1
    before = league.log()
    assert STAGED_LOST not in before

    await _delete_by_hand(league, first)

    assert (await stopped_job(league.db_path, LANE)) is not None
    assert await stopped_job(league.db_path, "league") is None
    assert STAGED_LOST in league.log()[len(before):]


@pytest.mark.parametrize("case", [
    pytest.param("prompt-standing"),
    pytest.param("prompt-stopped"),
    "prompt-stopped-held-back",
])
async def test_a_review_replaced_while_another_round_is_amended_comes_back_publishing_nothing(
    tmp_path, case,
):
    """Discord refused the race's table of round 3 and a league admin discarded it; the review's
    prompt then stands, or Discord refused it and the round's lane stopped. Another round of Pro
    is being amended when channel 702 is deleted by hand; or it was already as the review opened,
    so that its tables were held back rather than discarded, its prompt stopped. One prompt stands
    in the fresh channel, saying that not all the tables were posted, nothing more is posted or
    redrawn, and the tables are still not recorded as posted [RES-REV-018]. The log channel's entry
    of the deletion says once that the tables are held back and what posts them [RES-REV-134]:
    where the prompt had stopped with them held back, in the line the opening had still to write;
    else in a line of its own, beneath the one naming the discarded table, with the command that
    posts it, where the prompt had stopped."""
    league = await _league(tmp_path)
    prompt_stopped, held_back = case != "prompt-standing", case == "prompt-stopped-held-back"
    if prompt_stopped:
        league.channel(SUBMISSION_CHANNEL).fail_when = _refuses_prompts
    if held_back:
        await _amend_round_two(league)
        await _open(league, for_alex=True)
    else:
        results = league.channel(RESULTS_CHANNEL)
        results.send_fails = http_error(status=403, text="Missing Access")
        await _open(league)
        await discard_job(league.bot, lane="league")
        results.send_fails = None
        await _amend_round_two(league)
    named_once: set[str] = {HELD_BACK} if held_back else set()
    if prompt_stopped:
        assert (await stopped_job(league.db_path, LANE))["name"] == "post_review_prompt"
    if prompt_stopped and not held_back:
        [asked] = await changes_of(league.db_path, PROMPT_KIND)
        payload = json.loads(asked["payload"])
        named_once = set(payload["left"]) - set(payload["left_reposted"])
        assert named_once
    before = _in_tables_channels(league)

    await _delete_by_hand(league)

    assert await stopped_job(league.db_path, "league") is None
    [made] = league.created
    assert NOT_ALL_POSTED in _prompt_text_in(league, made)
    assert _in_tables_channels(league) == before
    assert (await _channel_row(league.db_path))["results_posted"] == 0
    assert all(league.log().count(line) == 1 for line in named_once)
    entry = _replacement_entry(league)
    assert all(line in entry for line in named_once)
    assert league.log().count(STILL_HELD_BACK) == (0 if held_back else 1)
    # The last line of the entry, but for the rule the log draws under each.
    assert held_back or entry.splitlines()[-2] == f"  {STILL_HELD_BACK}"


async def test_an_appeals_review_replaced_while_another_round_is_amended_says_nothing_of_tables(
    tmp_path,
):
    """A table of round 3 was discarded as its review opened, so that its tables never counted as
    posted, and the approval of its reports has posted them since. The round is in its appeals
    review, and round 2 of Pro is being amended, when its submission channel is deleted by hand.
    One appeals prompt stands in the fresh channel, no table is posted, and the log channel tells
    of the deletion once, saying nothing of tables held back [RES-REV-134]."""
    league = await _in_review(tmp_path, appeals=True)
    await _write(league, "UPDATE round_submission_channels SET results_posted = 0")
    await _amend_round_two(league)

    await _delete_by_hand(league)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    assert len(_prompts_in(league, made, APPEALS_VIEW)) == 1
    assert _in_tables_channels(league) == []
    assert "held back" not in _replacement_entry(league)
    assert STILL_HELD_BACK not in league.log() and HELD_BACK not in league.log()


async def test_a_channel_deleted_ahead_of_an_ended_resubmission_s_failed_return_gets_its_review(
    tmp_path, monkeypatch,
):
    """The replacement of round 3's results is stopped, Alex has pressed Cancel, which waits behind
    it, and the submission channel is deleted by hand. A league admin then discards the stopped
    job: the Cancel ends the resubmission, and the review asked for as failed waits behind the
    channel's replacement, where it will do nothing. The replacement does not count it as the
    review in hand: it asks for one itself, and one review prompt stands in the fresh channel."""
    from tests.results.test_resubmission_changes import (
        RACE_PASTE, SWAP_KIND, _press_cancel, _row, _type,
    )

    league = await _resubmitting(tmp_path, monkeypatch)
    await _refuse_the_job(league.db_path, SWAP_KIND, True, job="swap")
    await _type(league, RACE_PASTE)
    await _press_cancel(league)
    await _delete_by_hand(league)

    await discard_job(league.bot, lane="league")

    assert await stopped_job(league.db_path) is None
    assert (await _row(league))["resubmitting"] == 0
    [made] = league.created
    assert len(_prompts_in(league, made)) == 1
