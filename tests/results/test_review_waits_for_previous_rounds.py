"""A round's initial results wait until every earlier round of its division is final (#1043).

A round whose last session is saved while an earlier round of its division is neither final nor
cancelled keeps its sessions and waits: nothing of it is posted, its penalty review stays closed,
and its submission channel names every round waited for [RES-SUB-048, RES-SUB-049]. When the last
of them ends, the bot posts the results and standings, opens the review and takes the message down
by itself [RES-SUB-050], one round at a time in their order [RES-SUB-051]. The wait outlasts a
restart and the channel's deletion.

The league is `test_submission_restart_change`'s: Pro's round 1 is final, round 2 in its penalty
review unless said otherwise, and round 3's submission open in channel 690 with its qualifying
saved, so that one paste of the race ends it. Am's four rounds are all still to run. Admin 77 is a
league manager. The division's seats, as a paste's validation reads them, are
`test_submission_turn_change`'s.
"""
from __future__ import annotations

from datetime import timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock

import pytest

from leaguebot.results.services.submission import paste_reading
from tests.results.test_submission_channel_deleted import DELETED, _delete_by_hand, _gone
from tests.results.test_submission_restart_change import _league as _submitting, _restart
from tests.results.test_submission_turn_change import _SEATED, RACE_PASTE
from tests.support.change_queue import (
    MARK,
    change_rows,
    http_error,
    run_queue,
    stopped_job,
    typed_message,
)
from tests.support.season_league import (
    ADMIN_ID,
    DIVISIONS,
    ECHO,
    LIAM,
    MARCO,
    PRO,
    SUBMISSION_CHANNEL,
    SeasonLeague,
    _admin_interaction,
    accept_session,
    amend_round,
    cancel_round,
    open_submission,
    reply,
    round_id,
)
from tests.support.undecorate import undecorate

ROUND_1, ROUND_2, ROUND_3, ROUND_4 = (round_id(PRO, number) for number in (1, 2, 3, 4))
RESULTS, STANDINGS = DIVISIONS[PRO][3].results, DIVISIONS[PRO][3].standings
#: The submission channels of rounds 2 and 4, round 3's being `SUBMISSION_CHANNEL`.
CHANNEL_2, CHANNEL_4 = 691, 692


# ---------------------------------------------------------------------------
# The league and what is done in it
# ---------------------------------------------------------------------------


async def _league(tmp_path: Any, monkeypatch: Any, *, round_2: str | None = None) -> SeasonLeague:
    """The league of the module docstring, its round 2 in the status *round_2* where given; one
    still to run is ten days ahead."""
    league = await _submitting(tmp_path)
    await league.write(
        "UPDATE session_results SET session_type = 'FEATURE_QUALIFYING' WHERE round_id = ?", ROUND_3
    )
    monkeypatch.setattr(
        paste_reading, "_build_division_validation_data", AsyncMock(return_value=_SEATED)
    )
    if round_2 is not None:
        await league.write("UPDATE rounds SET status = ? WHERE id = ?", round_2, ROUND_2)
    if round_2 == "NOT_RUN":
        await league.write(
            "UPDATE rounds SET scheduled_at = ? WHERE id = ?",
            (league.clock.now + timedelta(days=10)).astimezone(timezone.utc).isoformat(), ROUND_2,
        )
    return league


async def _one_session_left(
    league: SeasonLeague, round_: int, channel_id: int, *, status: str = "ACTIVE",
) -> None:
    """*round_* awaits its results, its submission open in *channel_id* with its qualifying
    saved, or entered as not held where *status* is ``CANCELLED``."""
    await league.write("UPDATE rounds SET status = 'AWAITING_RESULTS' WHERE id = ?", round_)
    await open_submission(league, round_, channel_id=channel_id)
    await accept_session(league, round_, session="FEATURE_QUALIFYING", status=status)
    league.channel(channel_id).posted = []


async def _type(
    league: SeasonLeague, content: str = RACE_PASTE, *, channel_id: int = SUBMISSION_CHANNEL,
    run: bool = True,
) -> Any:
    """Admin 77 types *content*, the race's results unless said otherwise, in *channel_id*, the
    results cog hears it, and the queue is run unless *run* is false. Gives the message."""
    from leaguebot.results.cogs.results_cog import ResultsCog

    message = typed_message(
        league.channel(channel_id), league._member(ADMIN_ID), content, created_at=league.clock.now,
    )
    await ResultsCog(league.bot).on_message(message)
    if run:
        await run_queue(league.bot)
        assert await stopped_job(league.db_path) is None
    return message


async def _in_appeals(league: SeasonLeague, round_: int, channel_id: int = CHANNEL_2) -> None:
    """*round_*'s reports are approved and its appeals review stands in its submission channel,
    *channel_id*; one with no submission is given one, Liam ahead of Marco in its race."""
    if not await league.rows("SELECT 1 FROM round_submission_channels WHERE round_id = ?", round_):
        await open_submission(league, round_, channel_id=channel_id)
        await accept_session(league, round_)
        for position, user in enumerate((LIAM, MARCO), start=1):
            await league.write(
                "INSERT INTO race_session_results (session_result_id, driver_user_id, "
                "team_instance_id, finishing_position) "
                "SELECT id, ?, ?, ? FROM session_results WHERE round_id = ?",
                user, ECHO, position, round_,
            )
    await league.write(
        "UPDATE rounds SET status = 'AWAITING_APPEAL_VERDICTS' WHERE id = ?", round_
    )
    await league.write(
        "UPDATE round_submission_channels SET in_penalty_review = 1, results_posted = 1, "
        "appeals_prompt_message_id = ? WHERE round_id = ?", 8000 + round_, round_,
    )


async def _approve_appeals(league: SeasonLeague, round_: int, *, run: bool = True) -> None:
    """Admin 77 approves *round_*'s appeals with nothing staged, on the prompt its submission row
    names now, which makes the round final once the queue is run, as it is unless *run* is
    false."""
    [row] = await league.rows(
        "SELECT appeals_prompt_message_id FROM round_submission_channels WHERE round_id = ?", round_
    )
    await league.bot.change_queue.ask(
        "results.appeals.approve",
        {
            "round_id": round_, "division_id": PRO, "staged": [],
            "appeals_prompt_message_id": row["appeals_prompt_message_id"],
        },
        interaction=_admin_interaction(league, "the appeals review"),
        what=f"approving the appeals of round {round_}",
    )
    if run:
        await run_queue(league.bot)
        await _ended(league, round_, "FINAL")


async def _cancel(league: SeasonLeague, number: int) -> None:
    """Admin 77 cancels Pro's round *number* with `/round cancel`, and the queue is run."""
    await cancel_round(league, "Pro", number)
    await run_queue(league.bot)
    await _ended(league, round_id(PRO, number), "CANCELLED")


async def _amended_to(league: SeasonLeague, number: int, *, days: int, run: bool = True) -> None:
    """Admin 77 moves Pro's round *number* to *days* from now with `/round amend`, and the queue
    is run unless *run* is false."""
    moment = (league.clock.now + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
    assert await amend_round(league, "Pro", number, scheduled_at=moment) is not None
    if run:
        await run_queue(league.bot)
        assert await stopped_job(league.db_path) is None


# ---------------------------------------------------------------------------
# What is read
# ---------------------------------------------------------------------------


async def _status(league: SeasonLeague, round_: int) -> str:
    [row] = await league.rows("SELECT status FROM rounds WHERE id = ?", round_)
    return str(row["status"])


async def _ended(league: SeasonLeague, round_: int, status: str) -> None:
    """The queue went through, and *round_* ended as *status*."""
    assert await stopped_job(league.db_path) is None
    assert await _status(league, round_) == status


async def _sessions(league: SeasonLeague, round_: int = ROUND_3) -> list[str]:
    return [row["session_type"] for row in await league.rows(
        "SELECT session_type FROM session_results WHERE round_id = ? ORDER BY id", round_
    )]


def _waiting(league: SeasonLeague, channel_id: int = SUBMISSION_CHANNEL) -> dict[int, str]:
    """The messages standing in *channel_id* that say its round's results cannot be posted yet, by
    id."""
    return {
        message_id: str(message.content)
        for message_id, message in league.channel(channel_id).messages.items()
        if "cannot be posted yet" in str(message.content)
    }


def _prompts(league: SeasonLeague, channel_id: int = SUBMISSION_CHANNEL) -> list[int]:
    """The penalty review prompts standing in *channel_id*."""
    return [message_id for message_id, message in league.channel(channel_id).messages.items()
            if type(message.view).__name__ == "PenaltyReviewView"]


def _tables(league: SeasonLeague, number: int) -> list[str]:
    """What Pro's results and standings channels were sent of round *number*."""
    return [text for channel_id in (RESULTS, STANDINGS) for text in league.texts(channel_id)
            if f"Round {number} " in text]


def _provisional_posted(league: SeasonLeague, number: int) -> None:
    """Round *number* of Pro's Provisional Results are in the results channel, and its standings in
    the standings channel."""
    heading = f"Round {number} "
    assert any(
        heading in text and "Provisional Results" in text for text in league.texts(RESULTS)
    )
    assert any(heading in text for text in league.texts(STANDINGS))


def _says_it_waits(
    league: SeasonLeague, rounds: str, channel_id: int = SUBMISSION_CHANNEL,
) -> int:
    """One message stands in *channel_id* saying that its round's results wait for *rounds*
    ("round 2", "rounds 2 and 3"), and no review prompt does. Gives the message's id."""
    assert list(_waiting(league, channel_id).values()) == [
        "⏳ Every session of this round is in, but its initial results cannot be posted yet: they "
        f"wait for **{rounds}** to be final or cancelled. The bot then posts them and opens the "
        "penalty review by itself."
    ]
    assert _prompts(league, channel_id) == []
    [message_id] = _waiting(league, channel_id)
    return message_id


async def _opened(
    league: SeasonLeague, round_: int = ROUND_3, channel_id: int = SUBMISSION_CHANNEL,
) -> None:
    """*round_*'s penalty review is open: one prompt stands in *channel_id*, where nothing says
    any longer that the round waits, and the queue is not stopped."""
    assert await stopped_job(league.db_path) is None
    assert await _status(league, round_) == "AWAITING_REPORT_VERDICTS"
    assert len(_prompts(league, channel_id)) == 1
    assert _waiting(league, channel_id) == {}


# ---------------------------------------------------------------------------
# The last session saved
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("round_2", [
    "NOT_RUN", "AWAITING_RESULTS", "AWAITING_REPORT_VERDICTS", "AWAITING_APPEAL_VERDICTS",
])
async def test_the_last_paste_waits_for_a_previous_round(tmp_path, monkeypatch, round_2):
    """Round 2 of Pro is still to run, or awaits its results, its report verdicts or its appeal
    verdicts, when the admin pastes round 3's race, its last session. Both sessions are saved.
    Nothing is posted in Pro's results or standings channel, no review prompt appears, round 3
    still awaits its results, and its channel says that they cannot be posted yet, naming round 2,
    and never that they are being posted [RES-SUB-048, RES-SUB-049, RES-SUB-053]."""
    league = await _league(tmp_path, monkeypatch, round_2=round_2)

    await _type(league)

    _says_it_waits(league, "round 2")
    assert await _sessions(league) == ["FEATURE_QUALIFYING", "FEATURE_RACE"]
    assert await _status(league, ROUND_3) == "AWAITING_RESULTS"
    assert league.texts(RESULTS) == [] and league.texts(STANDINGS) == []
    assert "Posting the provisional" not in "\n".join(league.texts(SUBMISSION_CHANNEL))


@pytest.mark.parametrize("round_2", ["FINAL", "CANCELLED"])
async def test_a_round_with_nothing_to_wait_for_opens_at_once(tmp_path, monkeypatch, round_2):
    """Pro's round 2 is final, or cancelled, and Am's four rounds are all still to run. The admin
    pastes round 3's race: its Provisional Results and its standings are posted and its review
    opened at once, and its channel never says that it waits [RES-SUB-048, RES-SUB-053]."""
    league = await _league(tmp_path, monkeypatch, round_2=round_2)

    await _type(league)

    await _opened(league)
    _provisional_posted(league, 3)
    assert "cannot be posted yet" not in "\n".join(league.texts(SUBMISSION_CHANNEL))


async def test_a_message_typed_while_the_round_waits_is_left_alone(tmp_path, monkeypatch):
    """Round 3 waits for round 2 when the admin types "when does this go up?" in its channel. The
    message is not marked, answered or deleted, nothing is asked of the queue, and the message
    saying that the round waits still stands [RES-REV-006]."""
    league = await _league(tmp_path, monkeypatch)
    await _type(league)
    standing = _says_it_waits(league, "round 2")
    said, asked = league.texts(SUBMISSION_CHANNEL), len(await change_rows(league.db_path))

    typed = await _type(league, "when does this go up?")

    assert MARK not in typed.marks and not typed.gone
    assert league.texts(SUBMISSION_CHANNEL) == said
    assert len(await change_rows(league.db_path)) == asked
    assert _says_it_waits(league, "round 2") == standing


# ---------------------------------------------------------------------------
# The wait ends
# ---------------------------------------------------------------------------


async def test_approving_the_appeals_of_the_round_waited_for_opens_the_waiting_one(
    tmp_path, monkeypatch,
):
    """Round 2 is in its appeals review and round 3, its last session in, waits for it. The admin
    approves round 2's appeals. Round 2's Final Results are posted first, then round 3's
    Provisional Results and its standings, then round 3's review prompt; the message saying that
    it waited is gone, and nobody pressed anything else [RES-SUB-050]."""
    league = await _league(tmp_path, monkeypatch)
    await _in_appeals(league, ROUND_2)
    await _type(league)
    _says_it_waits(league, "round 2")
    before = len(league.events)

    await _approve_appeals(league, ROUND_2)

    await _opened(league)
    sent = [(channel_id, message_id) for kind, channel_id, message_id in league.events[before:]
            if kind == "send" and channel_id in (RESULTS, STANDINGS, SUBMISSION_CHANNEL)]

    def places(channel_id: int, *words: str) -> list[int]:
        messages = league.channel(channel_id).messages
        return [
            place for place, (where, message_id) in enumerate(sent)
            if where == channel_id and message_id in messages
            and all(word in str(messages[message_id].content) for word in words)
        ]

    final = places(RESULTS, "Round 2 ", "Final Results")
    provisional = places(RESULTS, "Round 3 ", "Provisional Results")
    standings = places(STANDINGS, "Round 3 ")
    [prompt] = [sent.index((SUBMISSION_CHANNEL, each)) for each in _prompts(league)]
    assert final and provisional and standings
    assert max(final) < min(provisional + standings)
    assert max(provisional + standings) < prompt


async def _cancelled_by_command(league: SeasonLeague) -> None:
    await _cancel(league, 2)


async def _entered_as_not_held(league: SeasonLeague) -> None:
    await _type(league, "CANCELLED", channel_id=CHANNEL_2)
    await _ended(league, ROUND_2, "CANCELLED")


async def _moved_after_round_3(league: SeasonLeague) -> None:
    await _amended_to(league, 2, days=100)
    assert await league.rows(
        "SELECT id FROM rounds WHERE division_id = ? AND round_number = 3", PRO
    ) == [{"id": ROUND_2}]


@pytest.mark.parametrize("ending", [
    pytest.param(_cancelled_by_command, id="cancelled with the command"),
    pytest.param(_entered_as_not_held, id="every session entered as not held"),
    pytest.param(_moved_after_round_3, id="moved after the waiting round"),
])
async def test_the_waiting_round_opens_when_the_one_waited_for_ends_otherwise(
    tmp_path, monkeypatch, ending,
):
    """Round 3 waits for round 2, which is then cancelled with `/round cancel`, or ends cancelled
    as its last session is entered as `CANCELLED` like the one before it, or is moved after round
    3 with `/round amend`. The Provisional Results of the round that waited are posted in the
    results channel and its standings in the standings channel, its review opens and the message
    saying that it waited is gone [RES-SUB-048, RES-SUB-050, COR-RND-003, COR-RND-014]."""
    league = await _league(tmp_path, monkeypatch, round_2="NOT_RUN")
    if ending is _entered_as_not_held:
        await _one_session_left(league, ROUND_2, CHANNEL_2, status="CANCELLED")
    await _type(league)
    _says_it_waits(league, "round 2")

    await ending(league)

    await _opened(league)
    _provisional_posted(league, 2 if ending is _moved_after_round_3 else 3)


async def test_several_waiting_rounds_go_in_order(tmp_path, monkeypatch):
    """Round 2 is in its appeals review, and rounds 3 and 4 both have their last session in and
    wait. Round 2 is made final: round 3's review opens alone, nothing of round 4 being posted,
    and round 4 now waits for round 3. Once round 3 is final in its turn, round 4's Provisional
    Results and standings are posted and its review opens [RES-SUB-051]."""
    league = await _league(tmp_path, monkeypatch)
    await _in_appeals(league, ROUND_2)
    await _one_session_left(league, ROUND_4, CHANNEL_4)
    await _type(league)
    await _type(league, channel_id=CHANNEL_4)
    _says_it_waits(league, "round 2")
    _says_it_waits(league, "rounds 2 and 3", CHANNEL_4)

    await _approve_appeals(league, ROUND_2)

    await _opened(league)
    _says_it_waits(league, "round 3", CHANNEL_4)
    assert _tables(league, 4) == []

    await _in_appeals(league, ROUND_3)
    await _approve_appeals(league, ROUND_3)

    await _opened(league, ROUND_4, CHANNEL_4)
    _provisional_posted(league, 4)


@pytest.mark.parametrize(("ended", "left"), [
    pytest.param(2, 3, id="round 2 final"),
    pytest.param(3, 2, id="round 3 cancelled"),
])
async def test_the_message_names_the_round_still_waited_for(tmp_path, monkeypatch, ended, left):
    """Round 2 is in its appeals review and round 3 still to run. Round 4, its last session in,
    waits, its channel naming rounds 2 and 3. Round 2 is then made final, or round 3 cancelled: the
    message is replaced by one naming the other round alone, and round 4 goes on waiting
    [RES-SUB-049]."""
    league = await _league(tmp_path, monkeypatch)
    await _in_appeals(league, ROUND_2)
    await league.write("DELETE FROM round_submission_channels WHERE round_id = ?", ROUND_3)
    await league.write("DELETE FROM session_results WHERE round_id = ?", ROUND_3)
    await league.write("UPDATE rounds SET status = 'NOT_RUN' WHERE id = ?", ROUND_3)
    await _one_session_left(league, ROUND_4, CHANNEL_4)
    await _type(league, channel_id=CHANNEL_4)
    first = _says_it_waits(league, "rounds 2 and 3", CHANNEL_4)

    if ended == 2:
        await _approve_appeals(league, ROUND_2)
    else:
        await _cancel(league, 3)

    assert _says_it_waits(league, f"round {left}", CHANNEL_4) != first
    assert await _status(league, ROUND_4) == "AWAITING_RESULTS"
    assert _tables(league, 4) == []


async def test_the_message_still_being_posted_as_the_wait_ends_is_taken_down(
    tmp_path, monkeypatch,
):
    """Round 2 is in its appeals review as round 3's last session is saved. While Discord is still
    taking the message saying that round 3 waits, the admin's approval of round 2's appeals makes
    round 2 final. Round 3's review opens, and the message does not stay beside it
    [RES-SUB-050]."""
    league = await _league(tmp_path, monkeypatch)
    await _in_appeals(league, ROUND_2)
    channel = league.channel(SUBMISSION_CHANNEL)
    sending, posted = channel.send.side_effect, []

    async def _send(content: str = "", **kwargs: Any) -> Any:
        message = await sending(content, **kwargs)
        if "cannot be posted yet" in str(content) and not posted:
            posted.append(message.id)
            await _approve_appeals(league, ROUND_2, run=False)
            await league.bot.change_queue.run_until_idle(lane="league")
            await _ended(league, ROUND_2, "FINAL")
        return message

    channel.send = AsyncMock(side_effect=_send)

    await _type(league)

    assert len(posted) == 1
    await _opened(league)


async def test_a_round_put_back_to_waiting_before_its_opening_runs_goes_on_waiting(
    tmp_path, monkeypatch,
):
    """Round 3 waits for round 2, in its appeals review. The admin approves round 2's appeals and,
    before the queue has run, moves round 4 ahead of round 3 with `/round amend`. The queue makes
    round 2 final, then moves round 4, which becomes round 3 and is still to run; the round that
    waited, now round 4, posts nothing and opens no review, and its channel says that it waits for
    round 3 [RES-SUB-048, RES-SUB-049]."""
    league = await _league(tmp_path, monkeypatch)
    await _in_appeals(league, ROUND_2)
    await _type(league)
    _says_it_waits(league, "round 2")

    await _approve_appeals(league, ROUND_2, run=False)
    await _amended_to(league, 4, days=80, run=False)
    await run_queue(league.bot)

    await _ended(league, ROUND_2, "FINAL")
    assert await league.rows(
        "SELECT id FROM rounds WHERE division_id = ? AND round_number > 2 ORDER BY round_number",
        PRO,
    ) == [{"id": ROUND_4}, {"id": ROUND_3}]
    _says_it_waits(league, "round 3")
    assert await _status(league, ROUND_3) == "AWAITING_RESULTS"
    assert _tables(league, 3) == _tables(league, 4) == []


@pytest.mark.parametrize("refused", [
    pytest.param(False, id="Discord takes the hourglass off"),
    pytest.param(True, id="Discord refuses to", marks=pytest.mark.xfail(
        strict=True,
        reason="#1043: an hourglass Discord will not take off stops the league's lane, not the "
               "round's own channel's",
    )),
])
async def test_a_last_paste_whose_round_is_put_to_waiting_by_an_amendment_queued_ahead(
    tmp_path, monkeypatch, refused,
):
    """Round 2 is final. The admin moves round 4, still to run, ahead of round 3 with
    `/round amend`, and pastes round 3's race, its last session, before the amendment has run: the
    paste is saved and asks for the review, which stands behind the amendment. As its turn comes
    the round, now round 4, waits for round 3: nothing is posted, no review opens, its channel says
    that it waits, and the league's queue is not stopped. The paste's hourglass is taken off; where
    Discord refuses to, only the queue of the round's own channel stops [RES-SUB-048,
    RES-SUB-049]."""
    league = await _league(tmp_path, monkeypatch, round_2="FINAL")
    lane = f"channel:{SUBMISSION_CHANNEL}"
    await _amended_to(league, 4, days=80, run=False)
    paste = await _type(league, run=False)
    await league.bot.change_queue.run_until_idle(lane=lane)
    [opening] = [row for row in await change_rows(league.db_path)
                 if row["kind"] == "results.review.open"]
    assert opening["state"] == "QUEUED" and MARK in paste.marks
    if refused:
        paste.fails_marks = http_error()

    await run_queue(league.bot)

    assert await league.rows(
        "SELECT id FROM rounds WHERE division_id = ? AND round_number > 2 ORDER BY round_number",
        PRO,
    ) == [{"id": ROUND_4}, {"id": ROUND_3}]
    assert await stopped_job(league.db_path, "league") is None
    _says_it_waits(league, "round 3")
    assert await _status(league, ROUND_3) == "AWAITING_RESULTS"
    assert _tables(league, 3) == _tables(league, 4) == []
    assert (await stopped_job(league.db_path, lane) is not None) == refused
    assert (MARK in paste.marks) == refused


async def test_a_wait_ended_during_an_amendment_opens_the_review_without_its_tables(
    tmp_path, monkeypatch,
):
    """Round 3 waits for round 2, still to run, and round 1's results are being amended. The admin
    cancels round 2. Round 3's review opens and the message saying that it waited is gone, but
    none of its results or standings are posted, and the round is recorded as owing them
    [RES-REV-133]."""
    league = await _league(tmp_path, monkeypatch, round_2="NOT_RUN")
    await _type(league)
    _says_it_waits(league, "round 2")
    await league.write(
        "INSERT INTO round_amend_channels (round_id, channel_id, session_types, created_at) "
        "VALUES (?, 7700, '[\"FEATURE_RACE\"]', ?)", ROUND_1, league.clock.now.isoformat(),
    )

    await _cancel(league, 2)

    await _opened(league)
    assert _tables(league, 3) == []
    assert await league.rows(
        "SELECT results_posted FROM round_submission_channels WHERE round_id = ?", ROUND_3
    ) == [{"results_posted": 0}]


# ---------------------------------------------------------------------------
# A restart, a deleted channel, and the commands
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("recorded", [
    pytest.param(True, id="its message standing"),
    pytest.param(False, id="stopped before its message was posted"),
])
async def test_a_restart_keeps_a_waiting_round_waiting(tmp_path, monkeypatch, recorded):
    """Round 3 waits for round 2 when the bot restarts. It keeps its sessions and its channel and
    goes on waiting. Where its message stands, nothing is asked of the queue and the message is
    the same one; where the bot had stopped before posting any, it is posted now [RES-RST-004]."""
    league = await _league(tmp_path, monkeypatch)
    await _type(league)
    standing = _says_it_waits(league, "round 2")
    if not recorded:
        del league.channel(SUBMISSION_CHANNEL).messages[standing]
        await league.write(
            "UPDATE round_submission_channels SET waiting_message_id = NULL, waiting_for = NULL"
        )
    asked = len(await change_rows(league.db_path))

    await _restart(league)

    assert await stopped_job(league.db_path) is None
    now_standing = _says_it_waits(league, "round 2")
    assert await _sessions(league) == ["FEATURE_QUALIFYING", "FEATURE_RACE"]
    assert await _status(league, ROUND_3) == "AWAITING_RESULTS"
    assert await league.rows(
        "SELECT channel_id, closed FROM round_submission_channels WHERE round_id = ?", ROUND_3
    ) == [{"channel_id": SUBMISSION_CHANNEL, "closed": 0}]
    assert league.created == []
    if recorded:
        assert now_standing == standing
        assert len(await change_rows(league.db_path)) == asked


@pytest.mark.parametrize("stopped", [
    pytest.param(False, id="while the bot runs"),
    pytest.param(True, id="while the bot was stopped"),
])
async def test_a_deleted_channel_of_a_waiting_round_is_replaced_and_says_it_waits(
    tmp_path, monkeypatch, stopped,
):
    """Round 3 waits for round 2, in its appeals review, when someone deletes round 3's submission
    channel, the bot running, or stopped and then started again. One fresh channel is created,
    which says that the round waits for round 2; both sessions are kept; and the log channel is
    told once, with the fresh channel, that the results are kept and that they go on waiting for
    round 2. Once round 2 is final, round 3's review opens in the fresh channel [RES-REV-011,
    RES-REV-012]."""
    league = await _league(tmp_path, monkeypatch)
    await _in_appeals(league, ROUND_2)
    await _type(league)
    _says_it_waits(league, "round 2")

    if stopped:
        _gone(league, SUBMISSION_CHANNEL)
        await _restart(league)
    else:
        await _delete_by_hand(league, SUBMISSION_CHANNEL)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    _says_it_waits(league, "round 2", made)
    assert await _sessions(league) == ["FEATURE_QUALIFYING", "FEATURE_RACE"]
    [entry] = [line for line in league.bot.log_channel.sent if f"{DELETED}." in line]
    assert f"<#{made}>" in entry and "The round's results are kept" in entry
    assert "round 2" in entry and "its review is being posted there" not in entry

    await _approve_appeals(league, ROUND_2)

    await _opened(league, channel_id=made)


async def test_a_waiting_round_cannot_be_amended(tmp_path, monkeypatch):
    """Round 3 waits for round 2 when the admin runs `/round amend` to change its track. The
    command is refused, once, in the words it uses of any round whose results are in, nothing is
    offered to confirm, and the track stands [COR-AMD-013]."""
    from leaguebot.core.cogs.round_cog import RoundCog

    league = await _league(tmp_path, monkeypatch)
    await _type(league)
    _says_it_waits(league, "round 2")

    asking = _admin_interaction(league, "round amend")
    await undecorate(RoundCog.round_amend)(
        league.round_cog, asking, "Pro", 3, "Hungaroring", "", ""
    )

    assert reply(asking).count(
        "This round's results have been entered, so it can no longer be amended. Drivers have "
        "reports and appeals to lodge against them."
    ) == 1
    assert not [call for call in asking.followup.send.call_args_list
                if call.kwargs.get("view") is not None]
    assert await league.rows("SELECT track_name FROM rounds WHERE id = ?", ROUND_3) == [
        {"track_name": "Silverstone"}
    ]
