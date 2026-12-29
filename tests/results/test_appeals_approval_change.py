"""Approving a round's appeals through the change queue: `results.appeals.approve` (#439, slice 2).

`results/services/review/appeals_approval_change.py` carries stage two of a round's penalty review as a
change: `names`, then `apply`, one save holding the corrections, the points, the appeal records,
the standings snapshots from this round on, the round made FINAL with its former drivers marked,
the division's status refreshed, the submission channel's row closed, and the season's wind-down
asked as a change of its own where the division is now done. After it come the republication under
"Final Results", one `announce_verdict` per correction, the appeals prompt's deletion, the
submission channel's deletion (`delete_channel`), and `close`, which writes
`Appeals review approved`.

The approval is asked for as the appeals review's Approve asks it:
`bot.change_queue.ask("results.appeals.approve", payload, ...)`, the payload carrying the staged
corrections as plain data (`to_payload`) and the appeals prompt pressed on.

The league, its fake channels and the attendance hook's double are `tests.support.review_league`'s:
round 3 of division 11 (Pro) awaits its appeal verdicts, the appeals prompt open in its submission
channel.
"""
from __future__ import annotations

import logging
import re
from typing import Any

import pytest

from leaguebot.framework.db.database import get_connection
from tests.support.change_queue import (
    MEMBER_ID,
    acknowledgement,
    discard_job,
    http_error,
    member_interaction,
    reply_lost,
    restart_queue,
    retry_job,
    run_queue,
    stopped_job,
    tier_member,
    updated_reply,
)
from tests.support.review_league import (
    DIVISION_ID,
    LIAM,
    MARCO,
    NOW,
    RESULTS_CHANNEL,
    ROUND_ID,
    SUBMISSION_CHANNEL,
    VERDICTS_CHANNEL,
    ReviewLeague,
    appeals_prompts,
    as_read,
    audited,
    block_queue,
    changes_of,
    one,
    penalty,
    points_fail,
    points_for_the_places,
    review_league,
    round_status,
    run_until_done,
    stopped_at,
    verdict_headings,
)
from tests.results.test_review_open_change import _refuse_the_job

KIND = "results.appeals.approve"

_NOT_IN_WORDS = pytest.mark.xfail(
    strict=True, reason="#1149: the log line of a round's appeals approved is not in words",
)
_NOT_AUDITED = pytest.mark.xfail(
    strict=True, reason="#1149: the approval of a round's appeals is not audited",
)
APPEALS_PROMPT = 8902
#: The appeals review's approval question the submission row names (#783), and one it replaced.
APPROVAL_QUESTION = 8905
REPLACED_QUESTION = 8904


async def _league(tmp_path: Any, **options: Any) -> ReviewLeague:
    """Round 3 awaiting its appeal verdicts, its appeals prompt standing in the submission
    channel; division 11 the season's only division, round 3 its last round still open."""
    league = await review_league(
        tmp_path, round_status="AWAITING_APPEAL_VERDICTS", other_division=False,
        appeals_prompt=APPEALS_PROMPT, **options,
    )
    league.channel(SUBMISSION_CHANNEL).seed(APPEALS_PROMPT, "appeals review")
    return league


def _payload(
    *, staged: Any = None, prompt: int = APPEALS_PROMPT, approval: int | None = None
) -> dict[str, Any]:
    """One upheld appeal by default: Liam's 5-second penalty taken back. Given *approval*, the
    press was on that approval question of the appeals review (#783), not on its prompt."""
    staged = [penalty(LIAM, seconds=-5)] if staged is None else staged
    payload = {
        "round_id": ROUND_ID,
        "division_id": DIVISION_ID,
        "staged": [correction.to_payload() for correction in staged],
        "appeals_prompt_message_id": prompt,
    }
    if approval is not None:
        payload["approval_message_id"] = approval
    return payload


async def _question_on_the_row(league: ReviewLeague, message_id: int) -> None:
    """Round 3's submission row names *message_id* as its approval question, as the appeals
    review's No Changes / Confirm leaves it once its question is posted (#783)."""
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE round_submission_channels SET approval_message_id = ?, "
            "approval_message_ids = ? WHERE round_id = ?",
            (message_id, f"[{message_id}]", ROUND_ID),
        )
        await db.commit()


async def _approve(league: ReviewLeague, *, pressed_in: int | None = None, **payload: Any) -> Any:
    """Press Approve on round 3's appeals review as the league manager Alex; the queue is not
    yet run. Gives Alex's interaction, answered in the interaction channel, or in the channel
    *pressed_in* where given (the submission channel, as the review's buttons stand there)."""
    interaction = member_interaction(
        league.bot, user=tier_member("manager", display_name="Alex", name="Alex#0001"),
    )
    if pressed_in is not None:
        interaction.channel_id = pressed_in
    await league.bot.change_queue.ask(
        KIND, _payload(**payload), interaction=interaction,
        what="✅ Approve on round 3's appeals review",
    )
    return interaction


async def _appeal_penalty(db_path: str) -> int:
    return await one(
        db_path,
        "SELECT appeal_time_penalties_ms FROM race_session_results WHERE driver_user_id = ?",
        LIAM,
    )


async def _appeal_records(db_path: str) -> int:
    return await one(db_path, "SELECT COUNT(*) FROM appeal_records")


async def _closed(db_path: str) -> int:
    return await one(db_path, "SELECT closed FROM round_submission_channels WHERE round_id = ?",
                     ROUND_ID)


async def _division_active(league: ReviewLeague) -> None:
    """Division 11 ACTIVE, as a division of an ongoing season is: only an ACTIVE division is
    moved on to FINISHED."""
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE divisions SET status = 'ACTIVE' WHERE id = ?", (DIVISION_ID,))
        await db.commit()


async def _marco_won(league: ReviewLeague) -> None:
    """Marco won round 3's race, on 25 points, a second ahead of Liam, on 18."""
    async with get_connection(league.db_path) as db:
        await db.executemany(
            "UPDATE race_session_results SET finishing_position = ?, base_time_ms = ?, "
            "points_awarded = ? WHERE driver_user_id = ?",
            [(1, 3_601_000, 25, MARCO), (2, 3_602_000, 18, LIAM)],
        )
        await db.commit()


def _the_line(league: ReviewLeague) -> str:
    """The one line logged of the approval, as a league reads it."""
    [line] = [line for line in league.bot.log_channel.sent if "Appeals review approved" in line]
    return as_read(line)


def _told(league: ReviewLeague) -> str:
    """What the interaction channel (#bot-commands) was sent, every message in order."""
    return "\n".join(league.bot.interaction_channel.sent)


def _reply_errors(caplog: Any) -> list[logging.LogRecord]:
    """The host's error records of a reply the queue could not update."""
    return [r for r in caplog.records
            if r.levelno >= logging.ERROR and "could not update the reply" in r.getMessage()]


def _channel_deletions(league: ReviewLeague) -> list[int]:
    return [cid for kind, cid, _ in league.events if kind == "delete_channel"]


# ---------------------------------------------------------------------------
# Defect 1: appeals applied twice
# ---------------------------------------------------------------------------


async def test_appeals_approved_then_asked_again_after_a_restart_are_applied_once(tmp_path):
    from leaguebot.results.services.review.review_state import _APPEALS_BEING_APPROVED

    league = await _league(tmp_path)
    await _approve(league)
    await run_queue(league.bot)
    assert await _appeal_penalty(league.db_path) == -5000

    await restart_queue(league.bot)
    again = await _approve(league)
    await run_queue(league.bot)

    assert acknowledgement(again) != ""
    assert _APPEALS_BEING_APPROVED not in acknowledgement(again)
    assert len(await changes_of(league.db_path, KIND)) == 1
    assert await _appeal_penalty(league.db_path) == -5000
    assert await _appeal_records(league.db_path) == 1


async def test_a_press_after_a_stopped_approval_does_not_apply_the_corrections_twice(tmp_path):
    from leaguebot.results.services.review.review_state import _APPEALS_BEING_APPROVED

    league = await _league(tmp_path)
    league.channel(RESULTS_CHANNEL).send_fails = http_error(text="Discord is down")
    await _approve(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "post_session_results"

    second = await _approve(league)
    assert acknowledgement(second) == _APPEALS_BEING_APPROVED

    league.channel(RESULTS_CHANNEL).send_fails = None
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert await _appeal_penalty(league.db_path) == -5000
    assert await _appeal_records(league.db_path) == 1


# ---------------------------------------------------------------------------
# Defect 6: a stop part-way through
# ---------------------------------------------------------------------------


async def test_a_stop_after_the_corrections_are_saved_announces_the_appeals_and_deletes_the_channel_on_restart(
    tmp_path,
):
    league = await _league(tmp_path)
    await _approve(league)
    await run_until_done(league, "apply")

    await restart_queue(league.bot)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    sent = league.sent_to(VERDICTS_CHANNEL)
    assert verdict_headings(league) == sent[:1]
    assert len(sent) == 2
    assert APPEALS_PROMPT not in league.channel(SUBMISSION_CHANNEL).messages
    assert _channel_deletions(league) == [SUBMISSION_CHANNEL]
    assert appeals_prompts(league) == []


async def test_a_stop_part_way_through_the_reposts_finishes_them_and_announces_each_appeal_once(
    tmp_path,
):
    """Round 3's appeals approval, Liam's 5-second penalty taken back, stops just after its
    first Final Results repost; the bot restarts and the queue runs again. The results channel
    holds exactly the reposts sent, the appeal is announced once under one heading, the
    submission channel is deleted once, and the appeal is recorded once with its 5 seconds."""
    league = await _league(tmp_path)
    await _approve(league)
    await run_until_done(league, "post_session_results")

    await restart_queue(league.bot)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    results = league.sent_to(RESULTS_CHANNEL)
    assert set(league.channel(RESULTS_CHANNEL).messages) == set(results)
    sent = league.sent_to(VERDICTS_CHANNEL)
    assert verdict_headings(league) == sent[:1]
    assert len(sent) == 2
    assert _channel_deletions(league) == [SUBMISSION_CHANNEL]
    assert await _appeal_records(league.db_path) == 1
    assert await _appeal_penalty(league.db_path) == -5000


async def test_a_restart_between_two_verdicts_announces_each_once_under_one_heading(tmp_path):
    """Round 3's appeals approval carries two upheld appeals, Liam's and Marco's 5-second
    penalties taken back, and stops just after the first verdict is announced; the bot restarts
    and the queue runs again. One heading and two verdicts stand in the verdicts channel, and
    each appeal is recorded once."""
    league = await _league(tmp_path)
    await _approve(league, staged=[penalty(LIAM, seconds=-5), penalty(MARCO, seconds=-5)])
    await run_until_done(league, "announce_verdict")

    await restart_queue(league.bot)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    sent = league.sent_to(VERDICTS_CHANNEL)
    assert verdict_headings(league) == sent[:1]
    assert len(sent) == 3
    assert await _appeal_records(league.db_path) == 2


async def test_a_final_round_leaves_no_review_to_restore(tmp_path):
    league = await _league(tmp_path)
    await _approve(league)
    await run_until_done(league, "apply")

    assert await round_status(league.db_path) == "FINAL"
    assert await _closed(league.db_path) == 1
    assert _channel_deletions(league) == []


# ---------------------------------------------------------------------------
# Defect 3 and defect 11
# ---------------------------------------------------------------------------


async def test_a_correction_whose_points_cannot_be_recalculated_changes_nothing(tmp_path):
    league = await _league(tmp_path)
    with points_fail():
        await _approve(league)
        await run_queue(league.bot)

    assert await stopped_at(league) == "apply"
    assert await _appeal_penalty(league.db_path) == 0
    assert await _appeal_records(league.db_path) == 0
    assert await round_status(league.db_path) == "AWAITING_APPEAL_VERDICTS"
    assert await _closed(league.db_path) == 0


async def test_a_final_results_repost_discord_refuses_is_retried(tmp_path):
    league = await _league(tmp_path)
    league.channel(RESULTS_CHANNEL).send_fails = http_error(text="Discord is down")
    interaction = await _approve(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "post_session_results"

    league.channel(RESULTS_CHANNEL).send_fails = None
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    posted = league.sent_to(RESULTS_CHANNEL)
    assert len(posted) == 1
    assert "Final Results" in league.channel(RESULTS_CHANNEL).messages[posted[0]].content
    assert "The round is final" in updated_reply(interaction)


@_NOT_IN_WORDS
async def test_a_discarded_final_results_repost_is_named_in_the_interaction_channel(
    tmp_path, caplog,
):
    """Alex presses Approve on round 3's appeals review in the submission channel, and Discord
    refuses the Final Results repost, which a league admin discards. At the stop the channel still
    stands, so Alex's reply is updated once, to say the approval is stopped. The rest of the
    approval then runs and the submission channel is deleted, and with it the reply, which is not
    edited again, no error logged for it. The interaction channel is told round 3 of Pro is final by
    Alex's approval, then that its results were not posted, and the command that posts them
    [RES-REV-126]."""
    league = await _league(tmp_path)
    league.channel(RESULTS_CHANNEL).send_fails = http_error(text="Discord is down")
    interaction = await _approve(league, pressed_in=SUBMISSION_CHANNEL)
    with caplog.at_level(logging.INFO):
        await run_queue(league.bot)
        assert await stopped_at(league) == "post_session_results"
        reply_lost(interaction)

        await discard_job(league.bot)

    assert await stopped_at(league) is None
    assert _channel_deletions(league) == [SUBMISSION_CHANNEL]
    told = _told(league)
    assert told.startswith(f"✅ Round 3 (Pro) is final: its appeals were approved by <@{MEMBER_ID}>"), told
    assert told.index("were not posted") < told.index("/results rounds sync"), told
    assert interaction.edit_original_response.await_count == 1
    assert re.fullmatch(
        r"❌ .+ is stopped at job #\d+ and will be tried again\.", updated_reply(interaction),
    ), updated_reply(interaction)
    assert _reply_errors(caplog) == []
    assert "Appeals review approved | Incomplete" in league.log()


#: The words of the one render notice round 3's republished Feature Race picture is drawn with.
SESSION_NOTICE = "Font7 was unavailable, so a substitute was drawn"


@pytest.mark.parametrize("refused", [
    pytest.param(False, id="first try"),
    pytest.param(True, id="retried as text"),
])
async def test_the_approval_s_outcome_names_the_session_picture_drawn_with_notices(
    tmp_path, refused, caplog,
):
    """Images on and the results picture's template sound: the league manager Alex presses
    Approve on round 3's appeals review, and the Feature Race picture republished under "Final
    Results" draws as a PNG with one font substituted. Either it posts at the first try, or
    (*refused*) Discord refuses the results channel's post, the queue stops at the session's
    table, and once Discord takes posts again Retry posts the table as text. The notice reaches
    the log channel once, in a block opening with Alex and the press ("| ✅ Approve on round 3's
    appeals review |"), then "Image render notices — <picture>:" and the notice grouped beneath
    "Font substituted", naming its field. Alex pressed in the submission channel, which the approval
    deletes last. At a stop the channel still stands, so Alex's reply is updated once, to say the
    approval is stopped; after the deletion it is not edited again (and never, where the post goes
    through at the first try), no error is logged for the lost reply, and the interaction channel
    is told the round is final and the line ends in one "Image notices" section listing the
    picture under the name its log line gives it, linked to the log channel's message holding it,
    and the notice beneath, once (owner decision 2026-11-24; [IMG-PST-025],
    #550; issues #635, #705)."""
    from leaguebot.image.models.image_module import RenderNotice
    from tests.results.test_rounds_sync_change import _results_drawn

    league = await _league(tmp_path)
    results = league.channel(RESULTS_CHANNEL)
    stack, render = _results_drawn(league, tmp_path)
    render.return_value.notices = [RenderNotice(
        image_type="results_race_template", notice_kind="FONT_SUBSTITUTED",
        field_id="driver_name_1", detail=SESSION_NOTICE,
    )]
    if refused:
        results.send_fails = http_error(text="Discord is down")
    with stack, caplog.at_level(logging.INFO):
        interaction = await _approve(league, pressed_in=SUBMISSION_CHANNEL)
        if not refused:
            reply_lost(interaction)
        await run_queue(league.bot)
        if refused:
            assert await stopped_at(league) == "post_session_results"
            reply_lost(interaction)
            results.send_fails = None
            await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert interaction.edit_original_response.await_count == (1 if refused else 0)
    if refused:
        assert re.fullmatch(
            r"❌ .+ is stopped at job #\d+ and will be tried again\.", updated_reply(interaction),
        ), updated_reply(interaction)
    assert _reply_errors(caplog) == []
    told = _told(league)
    assert "✅ Round 3 (Pro) is final" in told, told
    assert told.count("⚠️ **Image notices**") == 1, told
    held = [(n, line) for n, line in enumerate(league.bot.log_channel.sent, 1)
            if SESSION_NOTICE in line]
    assert len(held) == 1, league.bot.log_channel.sent
    n, line = held[0]
    opening = (f"`Alex` (`<@{MEMBER_ID}>`) | ✅ Approve on round 3's appeals review | "
               "Image render notices — ")
    assert line.startswith(opening), line
    label, grouped = line.removeprefix(opening).split(":\n", 1)
    assert grouped.splitlines()[:2] == [
        "Font substituted",
        f"- `driver_name_1` — {SESSION_NOTICE}",
    ], line
    assert f"**{label.replace('**', '')}** ([see them in the log](https://discord.test/{n}))" in told, told
    assert told.count(SESSION_NOTICE) == 1, told


# ---------------------------------------------------------------------------
# Discards and stops
# ---------------------------------------------------------------------------


@_NOT_IN_WORDS
async def test_a_discarded_channel_deletion_names_the_channel_for_deletion_by_hand(tmp_path):
    """Alex presses Approve in the submission channel, and Discord refuses its deletion, which a
    league admin discards: the channel still stands, so Alex's reply there is updated, naming the
    channel to delete by hand, and the interaction channel is told nothing."""
    league = await _league(tmp_path)
    league.channel(SUBMISSION_CHANNEL).delete_fails = http_error(status=403, text="Missing Access")
    interaction = await _approve(league, pressed_in=SUBMISSION_CHANNEL)
    await run_queue(league.bot)
    assert await stopped_at(league) == "delete_channel"

    await discard_job(league.bot)

    assert await stopped_at(league) is None
    reply = updated_reply(interaction)
    assert f"<#{SUBMISSION_CHANNEL}>" in reply
    assert "by hand" in reply
    assert "Round 3 (Pro)" not in _told(league)
    assert "Appeals review approved | Incomplete" in league.log()
    assert await round_status(league.db_path) == "FINAL"


async def test_a_division_with_no_verdicts_channel_stops_the_queue_at_its_heading(tmp_path):
    """The heading is a job of its own planned ahead of the verdicts, needing the same channel
    (owner, Gate 2), so it is where the queue stops; the missing channel is not stepped over."""
    league = await _league(tmp_path, verdicts_channel=False)
    await _approve(league)
    await run_queue(league.bot)

    assert await stopped_at(league) == "announce_heading"
    assert await round_status(league.db_path) == "FINAL"


#: The earlier part of an appeals prompt too long for one message, the part carrying the buttons
#: being `APPEALS_PROMPT` (#722).
EARLIER_APPEALS_PART = 8903


@pytest.mark.parametrize("split", [
    pytest.param(False, id="one-message"),
    pytest.param(True, id="several-parts"),
])
async def test_a_discarded_appeals_apply_reopens_the_appeals_review(tmp_path, split):
    """The appeals approval's apply is discarded: nothing is changed, and the appeals review is
    opened again with a fresh prompt in place of the dead one. Where the dead prompt was too long
    for one message and was posted in two parts, the buttons on the second, both parts are taken
    down (#722), though the press carries only the part with the buttons."""
    league = await _league(tmp_path)
    if split:
        async with get_connection(league.db_path) as db:
            await db.execute(
                "UPDATE round_submission_channels SET appeals_prompt_message_ids = ?",
                (f"[{EARLIER_APPEALS_PART}, {APPEALS_PROMPT}]",),
            )
            await db.commit()
        league.channel(SUBMISSION_CHANNEL).seed(EARLIER_APPEALS_PART, "appeals review, part 1")
    with points_fail():
        interaction = await _approve(league)
        await run_queue(league.bot)
    assert await stopped_at(league) == "apply"

    await discard_job(league.bot)
    await run_queue(league.bot)

    reopened = await changes_of(league.db_path, "results.appeals.open")
    assert len(reopened) == 1
    assert reopened[0]["origin"] == "BOT"
    assert APPEALS_PROMPT not in league.channel(SUBMISSION_CHANNEL).messages
    assert EARLIER_APPEALS_PART not in league.channel(SUBMISSION_CHANNEL).messages
    prompts = appeals_prompts(league)
    assert len(prompts) == 1
    assert await one(
        league.db_path, "SELECT appeals_prompt_message_id FROM round_submission_channels"
    ) == prompts[0]
    assert await round_status(league.db_path) == "AWAITING_APPEAL_VERDICTS"
    assert "Nothing was changed" in updated_reply(interaction)


@pytest.mark.parametrize("case, follows", [
    pytest.param(
        "approved", "the approval of round 3 in **Pro** would go unrecorded", id="approved",
        marks=_NOT_IN_WORDS,
    ),
    pytest.param(
        "apply discarded", "round 3 in **Pro**'s appeals review could be left with no prompt, "
        "never final, until the bot restarts", id="apply discarded",
    ),
])
async def test_the_approval_s_closing_job_cannot_be_discarded(tmp_path, case, follows):
    """Alex approves round 3's appeals in Pro, one upheld appeal taking Liam's 5 seconds back.
    Either the approval goes through, or its save fails and a league admin discards it. Then the
    save of the approval's last job fails and stops the queue at `close`. A league admin's Discard
    on it is refused, saying, where the approval went through, that the approval of round 3 in Pro
    would go unrecorded, and, where it was discarded, that round 3's appeals review could be left
    with no prompt, never final, until the bot restarts. The queue stays stopped there. Once the
    fault is lifted, a Retry finishes it: the approval is logged, or the appeals review is opened
    again with a fresh prompt."""
    league = await _league(tmp_path)
    await _refuse_the_job(league.db_path, KIND, True)
    if case == "approved":
        await _approve(league)
        await run_queue(league.bot)
    else:
        with points_fail():
            await _approve(league)
            await run_queue(league.bot)
        assert await stopped_at(league) == "apply"
        await discard_job(league.bot)
    stopped = await stopped_job(league.db_path, "league")
    assert stopped is not None and stopped["name"] == "close"

    refused = await discard_job(league.bot)

    assert acknowledgement(refused) == (
        f"⛔ This job can't be discarded: without it {follows}. Fix what stopped it and press "
        "**Retry**."
    )
    assert (await stopped_job(league.db_path, "league"))["id"] == stopped["id"]
    assert "Appeals review approved" not in league.log()
    assert await changes_of(league.db_path, "results.appeals.open") == []

    await _refuse_the_job(league.db_path, KIND, False)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    if case == "approved":
        assert "Appeals review approved | Success" in league.log()
    else:
        assert len(await changes_of(league.db_path, "results.appeals.open")) == 1
        assert len(appeals_prompts(league)) == 1


# ---------------------------------------------------------------------------
# The round finished
# ---------------------------------------------------------------------------


async def test_the_round_is_final_and_its_division_status_refreshed_in_the_same_save(tmp_path):
    league = await _league(tmp_path)
    await _division_active(league)
    await _approve(league)
    await run_until_done(league, "apply")

    assert await round_status(league.db_path) == "FINAL"
    assert await one(
        league.db_path, "SELECT status FROM divisions WHERE id = ?", DIVISION_ID
    ) == "FINISHED"
    assert await _appeal_penalty(league.db_path) == -5000
    assert league.sent_to(RESULTS_CHANNEL) == []


async def test_the_season_is_wound_down_as_a_change_of_its_own_when_the_division_finishes(
    tmp_path,
):
    league = await _league(tmp_path)
    await _division_active(league)
    await _approve(league)
    await run_until_done(league, "apply")

    wind_downs = await changes_of(league.db_path, "season.wind_down")
    assert len(wind_downs) == 1
    assert wind_downs[0]["origin"] == "BOT"
    approvals = await changes_of(league.db_path, KIND)
    assert wind_downs[0]["id"] > approvals[0]["id"]


@_NOT_IN_WORDS
async def test_approve_with_nothing_staged_finishes_the_round_through_the_queue(tmp_path, caplog):
    """Alex presses ✅ Approve on the appeals review's approval question (8905, the one round 3's
    submission row names) in the submission channel with no correction staged (#783): the round is
    made final through the queue, no appeal recorded, and the submission channel deleted. The
    reply went with the channel and is never edited, no error is logged for it, and the
    interaction channel is told the round is final with no corrections staged. The log line says that
    no correction was applied, and lists no driver [RES-LOG-008]."""
    league = await _league(tmp_path)
    await _question_on_the_row(league, APPROVAL_QUESTION)
    interaction = await _approve(
        league, staged=[], approval=APPROVAL_QUESTION, pressed_in=SUBMISSION_CHANNEL
    )
    reply_lost(interaction)
    with caplog.at_level(logging.INFO):
        await run_queue(league.bot)

    assert len(await changes_of(league.db_path, KIND)) == 1
    assert await round_status(league.db_path) == "FINAL"
    assert await _appeal_records(league.db_path) == 0
    assert _channel_deletions(league) == [SUBMISSION_CHANNEL]
    told = _told(league)
    assert (
        f"✅ Round 3 (Pro) is final: its appeals were approved by <@{MEMBER_ID}>, with no "
        "corrections staged."
    ) in told, told
    assert "0 corrections" not in told
    assert interaction.edit_original_response.await_count == 0
    assert _reply_errors(caplog) == []
    assert _the_line(league) == (
        f"`Alex` (<@{MEMBER_ID}>) | Appeals review approved | Success\n"
        "  round: 3 (Pro)\n"
        "  corrections applied: none"
    )


async def test_approve_on_a_replaced_appeals_approval_question_is_refused(tmp_path):
    """Round 3 awaits its appeal verdicts with nothing staged. Alex pressed No Changes / Confirm
    twice, so its approval question 8904 was replaced by 8905, which the submission row now names
    (#783). Alex presses ✅ Approve on 8904. It is refused at the press, telling him "❌ This
    approval message has been replaced by a newer one in this channel. Use that one."; no change
    of the approval's is saved, no appeal recorded, and round 3 still awaits its appeal verdicts,
    as stage one's Approve on a replaced question is refused."""
    from leaguebot.results.services.review.review_confirm_change import APPROVAL_REPLACED

    league = await _league(tmp_path)
    await _question_on_the_row(league, APPROVAL_QUESTION)

    interaction = await _approve(
        league, staged=[], approval=REPLACED_QUESTION, pressed_in=SUBMISSION_CHANNEL
    )
    await run_queue(league.bot)

    assert await changes_of(league.db_path, KIND) == []
    assert APPROVAL_REPLACED in acknowledgement(interaction) + updated_reply(interaction)
    assert await _appeal_records(league.db_path) == 0
    assert await round_status(league.db_path) == "AWAITING_APPEAL_VERDICTS"


async def test_a_second_appeals_approval_while_the_first_is_in_hand_is_refused(tmp_path):
    from leaguebot.results.services.review.review_state import _APPEALS_BEING_APPROVED

    league = await _league(tmp_path)
    await _approve(league)
    second = await _approve(league)

    assert acknowledgement(second) == _APPEALS_BEING_APPROVED
    await run_queue(league.bot)
    assert len(await changes_of(league.db_path, KIND)) == 1
    assert await _appeal_penalty(league.db_path) == -5000


@_NOT_IN_WORDS
async def test_the_manager_is_told_the_round_is_final(tmp_path, caplog):
    """Alex presses Approve in the submission channel with one correction staged: Alex is answered
    at once, naming the job. The approval deletes the submission channel, and with it the reply,
    which is never edited, no error logged for it; the interaction channel is told the round is
    final, who approved it, and the one correction applied, mentioning nobody. The one
    log line names Alex, the round and the correction, with Liam, the session, the sanction, the
    description and the justification; then Liam's championship points and his position and points
    in the race, before and after, the 5 seconds taken off moving him from second to first
    [RES-LOG-008, RES-LOG-011]."""
    league = await _league(tmp_path)
    await points_for_the_places(league.db_path)
    await _marco_won(league)
    interaction = await _approve(league, pressed_in=SUBMISSION_CHANNEL)
    assert acknowledgement(interaction).startswith("⏳")
    assert re.search(r"job #\d+", acknowledgement(interaction)), (
        "the appeals approval's acknowledgement does not name its job"
    )
    reply_lost(interaction)

    with caplog.at_level(logging.INFO):
        await run_queue(league.bot)

    told = _told(league)
    assert told.startswith(
        f"✅ Round 3 (Pro) is final: its appeals were approved by <@{MEMBER_ID}>, 1 correction "
        "applied."
    ), told
    allowed = league.bot.interaction_channel.send.await_args.kwargs["allowed_mentions"]
    assert not allowed.everyone and not allowed.roles and not allowed.users
    assert interaction.edit_original_response.await_count == 0
    assert _reply_errors(caplog) == []
    assert _the_line(league) == (
        f"`Alex` (<@{MEMBER_ID}>) | Appeals review approved | Success\n"
        "  round: 3 (Pro)\n"
        "  corrections applied: 1\n"
        f"    <@{LIAM}> — Race: 5 seconds removed\n"
        "      description: Corner cutting\n"
        "      justification: Turn 4, lap 12\n"
        "  drivers sanctioned, before → after:\n"
        f"    <@{LIAM}>: 18 → 25 points in the championship\n"
        "      Race: P2, 18 points → P1, 25 points"
    )


@_NOT_AUDITED
async def test_the_appeals_approval_is_audited(tmp_path):
    """Marco won round 3's race and Liam came second. Alex approves the round's appeals with one
    correction staged, 5 seconds taken off Liam. As soon as the save that applies it is made, the
    audit holds one entry for it, by Alex, in Pro: the round and its state before and after; the
    correction with its driver, session, sanction, description and justification, and that Alex
    gave it and when; and Liam second on 18 points before and first on 25 after
    [RES-LOG-012, RES-LOG-013]."""
    league = await _league(tmp_path)
    await points_for_the_places(league.db_path)
    await _marco_won(league)
    await _approve(league)
    await run_until_done(league, "apply")

    [entry] = await audited(league.db_path, "APPEALS_REVIEW_APPROVED")
    assert (entry["actor_id"], entry["division_id"]) == (MEMBER_ID, DIVISION_ID)
    assert "Alex" in entry["actor_name"]
    old, new = entry["old_value"], entry["new_value"]
    assert (new["round_id"], new["round_number"]) == (ROUND_ID, 3)
    assert (old["status"], new["status"]) == ("AWAITING_APPEAL_VERDICTS", "FINAL")
    [given] = new["decisions"]
    assert {**given, "decided_by": str(given["decided_by"])} == {
        "driver_user_id": LIAM, "session_type": "FEATURE_RACE", "penalty_type": "TIME",
        "penalty_seconds": -5, "description": "Corner cutting",
        "justification": "Turn 4, lap 12", "decided_by": str(MEMBER_ID),
        "decided_at": NOW.isoformat(),
    }
    for drivers, position, points in (
        (old["affected_drivers"], 2, 18), (new["affected_drivers"], 1, 25),
    ):
        [liam] = drivers
        assert (liam["driver_user_id"], liam["total_points"]) == (LIAM, points)
        [race] = liam["sessions"]
        assert (race["session_type"], race["finishing_position"], race["session_points"]) == (
            "FEATURE_RACE", position, points,
        )


async def test_the_final_approval_deletes_the_channel_on_the_league_and_ends_the_conversation(
    tmp_path,
):
    """Round 3 awaits its appeal verdicts, its appeals prompt 8902 standing in submission channel
    702, and Discord refuses the channel's deletion. Alex approves the appeals. The league lane
    stops at the channel's deletion, round 3's lane does not, and the submission row is closed:
    the conversation is ended. No job deletes the appeals prompt on its own; Retry deletes the
    channel, the prompt with it."""
    league = await _league(tmp_path)
    league.channel(SUBMISSION_CHANNEL).delete_fails = http_error(status=403, text="Missing Access")

    await _approve(league)
    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path, "league")
    assert stopped is not None and stopped["name"] == "delete_channel"
    assert await stopped_job(league.db_path, f"channel:{SUBMISSION_CHANNEL}") is None
    assert await _closed(league.db_path) == 1

    league.channel(SUBMISSION_CHANNEL).delete_fails = None
    await retry_job(league.bot, lane="league")

    assert await stopped_job(league.db_path) is None
    assert _channel_deletions(league) == [SUBMISSION_CHANNEL]
    assert ("delete", SUBMISSION_CHANNEL, APPEALS_PROMPT) not in league.events


async def test_appeals_approve_is_refused_while_a_staging_is_in_hand(tmp_path):
    """Round 3 awaits its appeal verdicts and its lane is stopped, so the correction for Liam
    Alex has just added is still waiting to be shown on the appeals prompt. Alex presses Approve
    on the appeals review: it is refused at the press, telling him a change to the review is still
    being shown; no appeal is recorded and round 3 still awaits its appeal verdicts."""
    from tests.results.test_review_stage_change import LANE, _add_penalty, _alex, _state

    league = await _league(tmp_path)
    await block_queue(league, lane=LANE)
    await _add_penalty(_state(league, appeals=True), _alex(league), appeals=True)

    interaction = await _approve(league)
    await run_queue(league.bot)

    # Refused at the press, so no change of the approval's is saved at all.
    assert await changes_of(league.db_path, KIND) == []
    assert "still being shown" in acknowledgement(interaction) + updated_reply(interaction)
    assert await _appeal_records(league.db_path) == 0
    assert await round_status(league.db_path) == "AWAITING_APPEAL_VERDICTS"
