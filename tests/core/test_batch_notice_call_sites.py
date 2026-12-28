"""A round's approvals bracket their republication with a notice, and the one ordering rule in it.

What is pinned here is that each approval's notice is sent before the first post and deleted after the
last, and that the appeals batch closes its notice before it deletes the channel the notice lives in
— an ordering that would fail only in production, silently, as an ignored `NotFound`.

The season review's notice is pinned in `test_season_review_changes.py`, and the season confirmation's
in `test_season_approval_change.py`.
"""
from __future__ import annotations

# ── The results flow, on the change queue (#439) ─────────────────────────
#
# A round's approvals are changes on the queue, and their notice is a pair of jobs of its own,
# `post_batch_notice` and `delete_batch_notice`, planned around the republication. These
# drive the approvals through the queue on the review league of `tests.support.review_league` and read
# the order of what its channels saw.

APPEALS_PROMPT = 8902


def _text(call) -> str:
    return (call.args[0] if call.args else call.kwargs.get("content")) or ""


def _review_notices(league) -> list[tuple[int, str]]:
    """The notices sent to the submission channel, as (message id, text), in order."""
    from tests.support.review_league import SUBMISSION_CHANNEL

    channel = league.channel(SUBMISSION_CHANNEL)
    texts = [_text(call) for call in channel.send.call_args_list]
    return [
        (mid, text) for mid, text in zip(league.sent_to(SUBMISSION_CHANNEL), texts)
        if "one moment" in text.lower()
    ]


def _assert_brackets_the_republication(league) -> int:
    """One notice, in the submission channel alone, sent before the first results or standings
    post and deleted after the last; it carries plain text for a league. Gives its id."""
    from tests.support.review_league import (
        RESULTS_CHANNEL, STANDINGS_CHANNEL, SUBMISSION_CHANNEL, VERDICTS_CHANNEL,
    )

    notices = _review_notices(league)
    assert len(notices) == 1
    notice, text = notices[0]
    _assert_plain_text(text)
    for elsewhere in (RESULTS_CHANNEL, STANDINGS_CHANNEL, VERDICTS_CHANNEL):
        assert not any(
            "one moment" in _text(call).lower()
            for call in league.channel(elsewhere).send.call_args_list
        ), elsewhere
    events = league.events
    sent_at = events.index(("send", SUBMISSION_CHANNEL, notice))
    deleted_at = events.index(("delete", SUBMISSION_CHANNEL, notice))
    tables = [index for index, (_kind, cid, _mid) in enumerate(events)
              if cid in (RESULTS_CHANNEL, STANDINGS_CHANNEL)]
    assert tables and sent_at < min(tables) and max(tables) < deleted_at
    return notice


async def test_a_report_approval_s_notice_brackets_its_republication(tmp_path):
    """Round 3 of Pro awaits its report verdicts; a league manager approves a 5-second penalty
    for Liam, and the queue runs."""
    from tests.support.change_queue import member_interaction, run_queue, tier_member
    from tests.support.review_league import (
        DIVISION_ID, LIAM, PROMPT, ROUND_ID, penalty, review_league, stopped_at,
    )

    league = await review_league(tmp_path)
    await league.bot.change_queue.ask(
        "results.reports.approve",
        {
            "round_id": ROUND_ID, "division_id": DIVISION_ID,
            "staged": [penalty(LIAM).to_payload()], "pardons": [],
            "prompt_message_id": PROMPT, "approval_message_id": None,
        },
        interaction=member_interaction(league.bot, user=tier_member("manager")),
        what="✅ Approve on round 3's penalty review",
    )
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    _assert_brackets_the_republication(league)


async def test_an_appeals_approval_s_notice_brackets_its_republication_and_goes_before_the_channel(
    tmp_path,
):
    """The ordering rule. Round 3 of Pro awaits its appeal verdicts; a league manager approves a
    correction for Liam, and the queue runs. The notice is deleted before the submission
    channel it sits in, which the approval deletes last: deleted after, it would be swallowed as
    a `NotFound` and leave the notice standing until Discord caught up."""
    from tests.support.change_queue import member_interaction, run_queue, tier_member
    from tests.support.review_league import (
        DIVISION_ID, LIAM, ROUND_ID, SUBMISSION_CHANNEL, penalty, review_league, stopped_at,
    )

    league = await review_league(
        tmp_path, round_status="AWAITING_APPEAL_VERDICTS", other_division=False,
        appeals_prompt=APPEALS_PROMPT,
    )
    league.channel(SUBMISSION_CHANNEL).seed(APPEALS_PROMPT, "appeals review")
    await league.bot.change_queue.ask(
        "results.appeals.approve",
        {
            "round_id": ROUND_ID, "division_id": DIVISION_ID,
            "staged": [penalty(LIAM).to_payload()],
            "appeals_prompt_message_id": APPEALS_PROMPT,
        },
        interaction=member_interaction(league.bot, user=tier_member("manager")),
        what="✅ Approve on round 3's appeals review",
    )
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    notice = _assert_brackets_the_republication(league)
    events = league.events
    deleted_at = events.index(("delete", SUBMISSION_CHANNEL, notice))
    channel_deleted_at = events.index(
        ("delete_channel", SUBMISSION_CHANNEL, SUBMISSION_CHANNEL)
    )
    assert deleted_at < channel_deleted_at


# ── What the notices say ──────────────────────────────────────────────────


def _assert_plain_text(text: object) -> None:
    """The notice is deleted, so nothing in it survives — and a league reads it, so it
    names no channel ids, paths or internals."""
    assert isinstance(text, str) and text.strip()
    assert "one moment" in text.lower()
    for forbidden in ("_id", "None", "png", "svg", "division_id"):
        assert forbidden not in text
