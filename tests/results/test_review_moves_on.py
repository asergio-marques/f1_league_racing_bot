"""The penalty review once the job its controls belong to has moved on.

Issue #402. Every control of a round's penalty review acts on a `PenaltyReviewState` held in
memory, and nothing they ran asked whether the stage that state was built for was still the
round's current one. So the approval message's **Approve** finalised a round on results a
resubmission was replacing, the review prompt's **Remove** said a penalty was removed through the
appeals stage when it had been applied, and a second **Approve** ran the whole approval again.

**One check answers for every control**, `_review_moved_on`. A first pass is current while its
reports are not already being approved, the round still awaits its report verdicts, no
resubmission is collecting, and its prompt is the one the channel records — the last is how a
review is told apart from the one that replaced it, since each review posts its own prompt and
records it. Each of the four is a test here, against the production schema.

**An amendment is FINAL throughout**, so none of the four applies to it. Its review closes once
its reports are approved, pardons included, as a first pass's does (decided 2026-09-23). Its
pardons are still written only when its appeals are approved, as everything an amendment commits
is (#345), but they are changed in its report stage alone.

**The approval message confirms the review as it stood when it was posted**, and its Approve
commits the review as it stands when pressed. So it is withdrawn whenever the review changes, a
second one replaces the first, and its buttons act only on the message the review records. Its
withdrawal when the staged list changes is a job of the staging's change (#439, slice 6b), pinned
in `test_review_stage_change.py`.
"""
from __future__ import annotations

import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review.penalty_review_views import (
    AddPardonModal,
    ApprovalView,
    PenaltyReviewView,
)
from leaguebot.results.services.review.review_state import PenaltyReviewState, StagedPardon, _review_moved_on
from tests.support.review_league import attendance_after_review_of

SERVER_ID = 14402
SEASON_ID = 1
DIVISION_ID = 11
ROUND_ID = 21
CHANNEL_ID = 700
PROMPT_ID = 880001


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


async def _make_db(
    tmp_path,
    *,
    round_status: str = "AWAITING_REPORT_VERDICTS",
    resubmitting: int = 0,
    prompt_message_id: int | None = PROMPT_ID,
    closed: int = 0,
) -> str:
    db_path = os.path.join(str(tmp_path), "moves_on.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, interaction_role_id, "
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
            "in_penalty_review, results_posted, resubmitting, prompt_message_id, closed) "
            "VALUES (?, ?, '2026-02-01T00:00:00+00:00', 1, 1, ?, ?, ?)",
            (ROUND_ID, CHANNEL_ID, resubmitting, prompt_message_id, closed),
        )
        await db.commit()
    return db_path


def _state(db_path: str, *, prompt_message_id: int | None = PROMPT_ID) -> PenaltyReviewState:
    state = PenaltyReviewState(
        round_id=ROUND_ID,
        division_id=DIVISION_ID,
        submission_channel_id=CHANNEL_ID,
        session_types_present=[SessionType.FEATURE_RACE],
        db_path=db_path,
        bot=MagicMock(),
        queue=MagicMock(), server_config=AsyncMock(return_value=None), router=MagicMock(), attendance=attendance_after_review_of(db_path),
        round_number=3,
        division_name="Pro",
    )
    state.prompt_message_id = prompt_message_id
    return state


# ---------------------------------------------------------------------------
# A first pass
# ---------------------------------------------------------------------------


async def test_a_review_awaiting_its_reports_is_current(tmp_path):
    db_path = await _make_db(tmp_path)

    assert await _review_moved_on(_state(db_path)) is None


async def test_a_review_whose_reports_are_approved_has_moved_on(tmp_path):
    """**The review prompt stayed up, and worked, through the appeals stage.** Its Remove said a
    penalty was removed that had been applied, and its Approve ran the approval a second time.
    A first pass writes its pardons as its reports are approved, so they close with them."""
    db_path = await _make_db(tmp_path, round_status="AWAITING_APPEAL_VERDICTS")

    refusal = await _review_moved_on(_state(db_path))

    assert refusal is not None
    assert "already been approved" in refusal
    assert "appeals are reviewed below" in refusal


@pytest.mark.parametrize("status", ["FINAL", "CANCELLED"])
async def test_a_settled_round_has_moved_on(tmp_path, status):
    """Disabling the results module closes every round still awaiting a review (#167), and a
    client still holding the prompt can press it."""
    db_path = await _make_db(tmp_path, round_status=status, closed=1)

    refusal = await _review_moved_on(_state(db_path))

    assert refusal is not None
    assert "review is over" in refusal


async def test_a_review_being_resubmitted_has_moved_on(tmp_path):
    """**The approval message outlived the resubmission**, and its Approve finalised the round on
    the results the manager had just said were wrong."""
    db_path = await _make_db(tmp_path, resubmitting=1)

    refusal = await _review_moved_on(_state(db_path))

    assert refusal is not None
    assert "being resubmitted" in refusal


async def test_a_review_replaced_by_a_newer_prompt_has_moved_on(tmp_path):
    """**Cancelling a resubmission posts a fresh review**, and left the old approval message
    working beside it, holding the state from before. Round and channel look exactly as they did,
    so only the prompt the channel records tells the two reviews apart."""
    db_path = await _make_db(tmp_path, prompt_message_id=PROMPT_ID + 1)

    refusal = await _review_moved_on(_state(db_path))

    assert refusal is not None
    assert "replaced by a newer one" in refusal


async def test_a_review_being_approved_has_moved_on(tmp_path):
    """**The controls stay on screen while the approval is carried out**, and nothing in the
    round says the review is closing until the approval moves it on. A second Approve pressed
    then ran the whole approval twice.

    The approval is a change on the queue (#439), and the check finds it there: round 3's
    approval waits behind a job that has stopped the queue."""
    from tests.support.change_queue import member_interaction
    from tests.support.review_league import (
        DIVISION_ID as LEAGUE_DIVISION,
        LEWIS,
        PROMPT,
        ROUND_ID as LEAGUE_ROUND,
        SUBMISSION_CHANNEL,
        block_queue,
        penalty,
        review_league,
    )

    league = await review_league(tmp_path)
    await block_queue(league)
    await league.bot.change_queue.ask(
        "results.reports.approve",
        {
            "round_id": LEAGUE_ROUND, "division_id": LEAGUE_DIVISION,
            "staged": [penalty(LEWIS).to_payload()], "pardons": [],
            "prompt_message_id": PROMPT, "approval_message_id": None,
        },
        interaction=member_interaction(league.bot), what="✅ Approve on round 3's penalty review",
    )
    state = PenaltyReviewState(
        round_id=LEAGUE_ROUND, division_id=LEAGUE_DIVISION, submission_channel_id=SUBMISSION_CHANNEL,
        session_types_present=[SessionType.FEATURE_RACE], db_path=league.db_path, bot=league.bot, queue=league.bot.change_queue, server_config=league.bot.config_service.get_server_config, router=league.bot.output_router, attendance=attendance_after_review_of(league.db_path),
        prompt_message_id=PROMPT, round_number=3, division_name="Pro",
    )

    refusal = await _review_moved_on(state)

    assert refusal is not None
    assert "being approved" in refusal


# ---------------------------------------------------------------------------
# An amendment
# ---------------------------------------------------------------------------


def _interaction():
    """A press by the league manager Alex (id 77), answering as Discord's does — not done until
    it replies, defers or opens a form — and connected to a log channel of its own."""
    answered = {"done": False}

    async def _answer(*_args, **_kwargs):
        answered["done"] = True

    interaction = MagicMock()
    interaction.user.id = 77
    interaction.user.display_name = "Alex"
    interaction.client.output_router.post_log = AsyncMock(return_value=None)
    interaction.response.is_done = MagicMock(side_effect=lambda: answered["done"])
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.send_modal = AsyncMock(side_effect=_answer)
    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.followup.send = AsyncMock()
    return interaction


async def _amendment(db_path: str, *, reports_approved: bool) -> PenaltyReviewState:
    """Round 3 under an amendment, its report stage approved where *reports_approved*: read from
    the amendment row's `reports_approved_at` (#439), not from the review's memory."""
    state = _state(db_path, prompt_message_id=990001)
    state.is_amendment = True
    approved = ", reports_approved_at" if reports_approved else ""
    async with get_connection(db_path) as db:
        await db.execute("DELETE FROM round_amend_channels WHERE round_id = ?", (ROUND_ID,))
        await db.execute(
            "INSERT INTO round_amend_channels (round_id, channel_id, session_types, "
            f"created_at, pre_amendment_state, expires_at{approved}) VALUES (?, 8200, "
            "'[\"FEATURE_RACE\"]', '2026-02-02T00:00:00+00:00', '{}', "
            "'2099-01-01T00:00:00+00:00'"
            + (", '2026-02-02T00:10:00+00:00'" if reports_approved else "") + ")",
            (ROUND_ID,),
        )
        await db.commit()
    return state


async def test_an_amendments_reports_close_once_approved(tmp_path):
    """Its Remove said a report was removed after the stage that applied it was approved, and its
    Add staged one that would never be applied."""
    db_path = await _make_db(tmp_path, round_status="FINAL", closed=1)

    assert await _review_moved_on(await _amendment(db_path, reports_approved=False)) is None
    refusal = await _review_moved_on(await _amendment(db_path, reports_approved=True))
    assert refusal is not None
    assert "already approved" in refusal


@pytest.mark.parametrize("control", [
    "pardon_btn",
    "pw_pardon_remove_0",
    pytest.param("AddPardonModal"),
])
async def test_an_amendments_pardons_close_with_its_reports(tmp_path, control):
    """**As a first pass's do** (decided 2026-09-23). They stayed open through an amendment's
    appeals, because that is when it writes them; the specs had them changed in the report stage
    alone. Each of the three pardon controls is driven here, with the real check behind it."""
    db_path = await _make_db(tmp_path, round_status="FINAL", closed=1)
    state = await _amendment(db_path, reports_approved=True)
    state.staged_pardons = [
        StagedPardon(
            driver_user_id=4001, driver_profile_id=31, attendance_id=41,
            pardon_type="ABSENT", justification="Ill", grantor_id=77,
        )
    ]
    interaction = _interaction()

    with patch(
        "leaguebot.results.services.review.penalty_wizard._is_league_manager", new=AsyncMock(return_value=True)
    ), patch("leaguebot.results.services.review.penalty_review_views._refresh_prompt", new=AsyncMock()) as refresh:
        if control == "AddPardonModal":
            from leaguebot.results.services.review.review_driver_choices import DriverChoice

            drivers = [DriverChoice(user_id=4001, label="Max", account_name="maxv")]
            await AddPardonModal(state, drivers).on_submit(interaction)
            replied = interaction.followup.send.await_args.args[0]
        else:
            view = PenaltyReviewView(state)
            if control == "pardon_btn":
                await type(view).pardon_btn(view, interaction, MagicMock())
            else:
                await next(
                    c for c in view.children if c.custom_id == control
                ).callback(interaction)
            replied = interaction.response.send_message.await_args.args[0]

    assert "nor its pardons" in replied
    assert len(state.staged_pardons) == 1
    interaction.response.send_modal.assert_not_awaited()
    refresh.assert_not_awaited()


# ---------------------------------------------------------------------------
# The approval message
# ---------------------------------------------------------------------------


#: Round 3's appeals prompt in `review_league`'s submission channel, where its reports are approved.
APPEALS_PROMPT = 8902


async def _league_at(tmp_path, *, appeals: bool):
    """`review_league`'s round 3 of Pro in its penalty review or, where *appeals*, in its appeals
    review (awaiting appeal verdicts, its appeals prompt 8902 standing in submission channel 702),
    nothing staged, and the review as it is held in memory, its prompts the ones the channel
    records."""
    from tests.support.review_league import (
        DIVISION_ID as LEAGUE_DIVISION,
        PROMPT,
        ROUND_ID as LEAGUE_ROUND,
        SUBMISSION_CHANNEL,
        review_league,
    )

    league = await review_league(
        tmp_path,
        round_status="AWAITING_APPEAL_VERDICTS" if appeals else "AWAITING_REPORT_VERDICTS",
        appeals_prompt=APPEALS_PROMPT if appeals else None,
    )
    if appeals:
        league.channel(SUBMISSION_CHANNEL).seed(APPEALS_PROMPT, "appeals review")
    state = PenaltyReviewState(
        round_id=LEAGUE_ROUND, division_id=LEAGUE_DIVISION, submission_channel_id=SUBMISSION_CHANNEL,
        session_types_present=[SessionType.FEATURE_RACE], db_path=league.db_path, bot=league.bot,
        queue=league.bot.change_queue, server_config=league.bot.config_service.get_server_config,
        router=league.bot.output_router, attendance=attendance_after_review_of(league.db_path),
        prompt_message_id=PROMPT, appeals_prompt_message_id=APPEALS_PROMPT if appeals else None,
        round_number=3, division_name="Pro",
    )
    return league, state


async def _confirm(league, state, *, appeals: bool) -> None:
    """The league manager Alex presses the review's confirm button with nothing staged: No
    Changes / Confirm on the appeals prompt where *appeals*, No Penalties / Confirm on the prompt
    otherwise."""
    from leaguebot.results.services.review.appeals_review_views import AppealsReviewView
    from tests.support.change_queue import member_interaction, tier_member
    from tests.support.review_league import SUBMISSION_CHANNEL

    interaction = member_interaction(
        league.bot, user=tier_member("manager", display_name="Alex", name="Alex#0001"),
    )
    interaction.channel_id = SUBMISSION_CHANNEL
    if appeals:
        interaction.message.id = APPEALS_PROMPT
        view, label = AppealsReviewView(state=state), "No Changes / Confirm"
    else:
        interaction.message.id = state.prompt_message_id
        view, label = PenaltyReviewView(state), "No Penalties / Confirm"
    [button] = [item for item in view.children if getattr(item, "label", None) == label]
    await button.callback(interaction)


async def _approval_on_the_row(db_path: str) -> int | None:
    from tests.support.review_league import ROUND_ID as LEAGUE_ROUND, one

    return await one(
        db_path, "SELECT approval_message_id FROM round_submission_channels WHERE round_id = ?",
        LEAGUE_ROUND,
    )


@pytest.mark.parametrize("appeals, question", [
    pytest.param(False, "ApprovalView", id="penalty-review", marks=pytest.mark.xfail(
        strict=True,
        reason="#783: the old approval question is deleted before the new one is posted, "
        "in the same job",
    )),
    pytest.param(True, "AppealsApprovalView", id="appeals-review", marks=pytest.mark.xfail(
        strict=True, reason="#783: the appeals review has no approval question yet",
    )),
])
async def test_a_second_approval_message_replaces_the_first(tmp_path, appeals, question):
    """Pressing **No Penalties / Confirm** twice left two approval messages standing, each of
    which approved the round (#402). The second press replaces the first question; and the new
    question is posted before the old one is deleted, by a step of its own after the post, so a
    review is never left with no question at all (#783), on the appeals review as on the
    penalty review.

    Alex confirms round 3's review with nothing staged, and its approval question is posted in
    submission channel 702. He presses again, and Discord refuses the new question: round 3's
    lane stops at the post, the first question still standing and still the one the submission
    row names. Once Discord allows it, Retry posts the new question, then deletes the first, as a
    step after the post: one question stands, the new one, named on the row."""
    from tests.support.change_queue import retry_job, run_queue, step_rows, stopped_job
    from tests.support.review_league import SUBMISSION_CHANNEL, changes_of

    lane = f"channel:{SUBMISSION_CHANNEL}"
    league, state = await _league_at(tmp_path, appeals=appeals)
    submission = league.channel(SUBMISSION_CHANNEL)

    await _confirm(league, state, appeals=appeals)
    await run_queue(league.bot)
    first = await _approval_on_the_row(league.db_path)
    assert first is not None and type(submission.messages[first].view).__name__ == question

    submission.fail_when = lambda _content, kwargs: type(kwargs.get("view")).__name__ == question
    await _confirm(league, state, appeals=appeals)
    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path, lane)
    assert stopped is not None and stopped["name"] == "post_approval"
    assert first in submission.messages
    assert await _approval_on_the_row(league.db_path) == first

    submission.fail_when = None
    await retry_job(league.bot, lane=lane)

    assert await stopped_job(league.db_path) is None
    second = await _approval_on_the_row(league.db_path)
    assert second is not None and second != first
    assert first not in submission.messages
    assert [
        mid for mid, message in submission.messages.items()
        if type(message.view).__name__ == question
    ] == [second]
    assert league.events.index(("send", SUBMISSION_CHANNEL, second)) < league.events.index(
        ("delete", SUBMISSION_CHANNEL, first)
    )
    confirm = (await changes_of(league.db_path, "results.review.confirm"))[-1]
    steps = [row["name"] for row in await step_rows(league.db_path, confirm["id"])]
    assert "withdraw_approval" in steps
    assert steps.index("post_approval") < steps.index("withdraw_approval")


@pytest.mark.parametrize("button", ["make_changes_btn", "approve_btn"])
@pytest.mark.parametrize("recorded", [None, 990002], ids=["withdrawn", "replaced"])
@pytest.mark.parametrize("appeals", [
    pytest.param(False, id="penalty-review"),
    pytest.param(True, id="appeals-review", marks=pytest.mark.xfail(
        strict=True, reason="#783: the appeals review has no approval question yet",
    )),
])
async def test_an_approval_message_no_longer_current_approves_nothing(
    tmp_path, button, recorded, appeals
):
    """A withdrawn message leaves the channel, but a client already showing it can still press
    it — and one left behind by a resubmission, or by a second **No Penalties / Confirm**, was
    never withdrawn at all. Only the message the review records acts.

    The appeals review's approval question (#783), asked by No Changes / Confirm, is held to the
    same: its Make Changes and its Approve, pressed on message 990001 once the review records
    none or another, are refused as withdrawn, and nothing is asked of the queue."""
    state = _state(await _make_db(
        tmp_path, round_status="AWAITING_APPEAL_VERDICTS" if appeals else "AWAITING_REPORT_VERDICTS",
    ))
    if appeals:
        from leaguebot.results.services.review.appeals_review_views import AppealsApprovalView

        state.appeals_prompt_message_id = 880002
        view = AppealsApprovalView(state=state)
        redraw = "leaguebot.results.services.review.appeals_review_views._refresh_appeals_prompt"
    else:
        view = ApprovalView(state)
        redraw = "leaguebot.results.services.review.penalty_review_views._refresh_prompt"
    state.approval_message_id = recorded
    interaction = _interaction()
    interaction.message.id = 990001
    interaction.client.change_queue.ask = AsyncMock()

    with patch(
        "leaguebot.results.services.review.penalty_wizard._is_league_manager", new=AsyncMock(return_value=True)
    ), patch(redraw, new=AsyncMock()) as refresh:
        await getattr(type(view), button)(view, interaction, MagicMock())

    assert "withdrawn" in interaction.response.send_message.await_args.args[0]
    interaction.client.change_queue.ask.assert_not_awaited()
    assert not state.bot.change_queue.ask.called
    refresh.assert_not_awaited()
    interaction.response.defer.assert_not_awaited()
