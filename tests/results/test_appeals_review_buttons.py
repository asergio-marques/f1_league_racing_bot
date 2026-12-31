"""The approval step and the appeals prompt — the two views that finish a round.

Issue #208. `ApprovalView` and `AppealsReviewView` were uncovered. Between them they take a
round from "the stewards have staged their penalties" to FINAL, which is the point after which
nothing about the round can be corrected except by amending it destructively.

**A button left over a restart is answered by no view of the review's.** The wizard state is
in memory and does not outlive the process, so no view is registered at start-up for an old
approval message or appeals prompt: every one of its buttons reaches the bot's shared answer to a
press no view answers, which refuses and records it and finalises nothing (#750,
`test_penalty_wizard.py`).

**Only a league manager may press any of them.** The review happens in the submission channel,
which drivers can see; a driver confirming the appeals step would finalise a round over the
stewards' heads.

**An archived season cannot be finalised into.** A COMPLETED season is the league's published
record, and approving a review inside one would rewrite results already standing. The guard is
on Approve specifically, because that is the button that writes.

**Make Changes goes back without discarding anything.** A steward who reaches the approval step
and realises they have missed a penalty must be able to return to staging with the list intact —
otherwise the safe thing to do at that screen is to approve, which is exactly wrong.

**Corrections staged hold No Changes / Confirm back.** The button ends the review with no
correction applied, so with any staged it is refused, saying how many and to remove them or press
Approve [RES-REV-115]. With nothing staged it posts the approval question.

**No Changes / Confirm does not finish the round itself** (#783). Finishing is the step that
cannot be undone, so the press posts the approval question, as the penalty review's No Penalties
/ Confirm does, and only its Approve finalises; its Make Changes returns to the appeals review.

**A Remove button is one per staged correction and resolves its index at press time.** The list
shifts as entries are removed, so a button pointing past the end is answered rather than
removing the wrong correction — which would be invisible, because both are removals.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review.penalty_review_views import ApprovalView
from leaguebot.results.services.review.appeals_review_views import AppealsReviewView
from leaguebot.results.services.review.penalty_service import StagedPenalty
from leaguebot.results.services.review.review_state import PenaltyReviewState
from tests.support.review_forms import ROUND_DRIVERS, member_cache_guild, seed_round_results
from tests.support.review_league import attendance_after_review_of
from tests.support.change_queue import (
    acknowledgement,
    attach_queue,
    change_rows,
    league_double,
    member_interaction,
    run_queue,
    settle_background,
    in_a_job,
    text_channel,
    updated_reply,
)

SERVER_ID = 11608
SEASON_ID = 1
DIVISION_ID = 11
ROUND_ID = 21
#: The approval message every interaction here is pressed on, and every state records as its
#: own. Its buttons act on no other (#402).
APPROVAL_MESSAGE_ID = 880401
PRESSED_AT = datetime(2026, 2, 1, 20, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


async def _make_db(
    tmp_path,
    *,
    name: str = "appeals",
    season_status: str = "ACTIVE",
    round_status: str = "AWAITING_APPEAL_VERDICTS",
) -> str:
    """*round_status* is the report stage's for the approval step, which belongs to that stage
    and refuses once the round has moved on to appeals (#402)."""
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
            "VALUES (?, 1, '2026-01-01', ?)",
            (SEASON_ID, season_status),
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
            "in_penalty_review, results_posted) "
            "VALUES (?, 700, '2026-02-01T00:00:00+00:00', 1, 1)",
            (ROUND_ID,),
        )
        await db.commit()
    return db_path


def _penalty(driver: int = 101) -> StagedPenalty:
    return StagedPenalty(
        driver_user_id=driver,
        session_type=SessionType.FEATURE_RACE,
        penalty_type="TIME",
        penalty_seconds=5,
        description="Corner cutting",
    )


def _state(db_path: str, *, appeals=None) -> PenaltyReviewState:
    bot = MagicMock()
    bot.db_path = db_path
    bot.output_router = MagicMock()
    bot.output_router.post_log = AsyncMock(return_value=None)
    # An approval is asked of the change queue (#439); a stub here, so that a press is seen by
    # what it asks rather than by a change run against a stub bot.
    bot.change_queue = MagicMock()
    bot.change_queue.ask = AsyncMock()
    return PenaltyReviewState(
        round_id=ROUND_ID,
        division_id=DIVISION_ID,
        submission_channel_id=700,
        session_types_present=[SessionType.FEATURE_RACE],
        db_path=db_path,
        bot=bot,
        queue=bot.change_queue, server_config=bot.config_service.get_server_config, router=bot.output_router, attendance=attendance_after_review_of(db_path),
        staged_appeals=list(appeals or []),
        approval_message_id=APPROVAL_MESSAGE_ID,
        round_number=3,
        division_name="Pro",
    )


def _interaction():
    """A press by the league manager Alex (id 77), answering as Discord's does — not done until
    it replies, defers or opens a form — and connected to a log channel of its own."""
    answered = {"done": False}

    async def _answer(*_args, **_kwargs):
        answered["done"] = True

    interaction = MagicMock()
    interaction.message.id = APPROVAL_MESSAGE_ID
    interaction.guild_id = SERVER_ID
    interaction.user = MagicMock()
    interaction.user.id = 77
    interaction.user.display_name = "Alex"
    interaction.client = MagicMock()
    interaction.client.output_router = MagicMock()
    interaction.client.output_router.post_log = AsyncMock(return_value=None)
    interaction.response = MagicMock()
    interaction.response.is_done = MagicMock(side_effect=lambda: answered["done"])
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.response.send_modal = AsyncMock(side_effect=_answer)
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock()
    # An approval is asked of the change queue (#439), reached through the interaction's bot.
    interaction.client.change_queue = MagicMock()
    interaction.client.change_queue.ask = AsyncMock()
    return interaction


def _asked(interaction, state=None) -> list[tuple[str, dict]]:
    """Every change asked of the queue by a press, through the interaction's bot or the
    review's, as (kind, payload)."""
    asks = list(interaction.client.change_queue.ask.await_args_list)
    if state is not None:
        asks += state.bot.change_queue.ask.await_args_list
    return [(call.args[0], call.args[1]) for call in asks]


def _asked_once(interaction, state, kind: str) -> dict:
    """The payload of the one change of *kind* a press asked, with the press itself handed to
    the queue for its acknowledgement."""
    asks = [
        *interaction.client.change_queue.ask.await_args_list,
        *state.bot.change_queue.ask.await_args_list,
    ]
    assert len(asks) == 1, asks
    (call,) = asks
    assert call.args[0] == kind
    assert call.kwargs.get("interaction") is interaction
    return call.args[1]


def _replied(interaction) -> str:
    return "\n".join(
        str(call.args[0])
        for call in interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
        if call.args
    )


def _staging_press(state: PenaltyReviewState):
    """A press by the league manager Alex (77) on the approval message, its bot the review's and
    carrying a real change queue on the review's database: Make Changes and a Remove button ask
    the queue to stage their change (#439, slice 6b, C55), which the tests run."""
    bot = league_double(state.db_path)
    attach_queue(bot, state.db_path, now=PRESSED_AT)
    state.bot = bot
    state.queue = bot.change_queue
    # The approval message's withdrawal is the shared delete step (#439, C54), which finds the
    # channel through the league's server, so the server answers as the bot double does.
    bot.get_guild = MagicMock(return_value=MagicMock(get_channel=bot.get_channel))
    user = MagicMock()
    user.id = 77
    user.display_name = "Alex"
    user.mention = "<@77>"
    user.bot = False
    interaction = member_interaction(bot, user=user)
    interaction.guild_id = SERVER_ID
    interaction.channel_id = 700
    interaction.message.id = APPROVAL_MESSAGE_ID
    return interaction


def _answered(interaction) -> str:
    """Everything Alex was answered: the acknowledgement, its updates and any follow-ups."""
    return "\n".join(
        part for part in (acknowledgement(interaction), updated_reply(interaction)) if part
    )


def _sent_view(interaction):
    for call in interaction.response.send_message.await_args_list:
        if "view" in call.kwargs:
            return call.kwargs["view"]
    return None


def _press(view, name, interaction):
    """A decorated button leaves the plain function on the class."""
    return getattr(type(view), name)(view, interaction, MagicMock())


def _submission_channel(state: PenaltyReviewState):
    """Make round 3's submission channel (700) reachable through the review's bot, as a channel
    recording what it is sent, and give it."""
    channel = text_channel(700)
    found = state.bot.get_channel.side_effect
    state.bot.get_channel.side_effect = lambda cid: channel if cid == 700 else found(cid)
    return channel


#: The view of the appeals review's approval question (#783), named rather than imported, so that
#: this file collects before the class exists.
APPEALS_APPROVAL = "AppealsApprovalView"

#: What the appeals review's approval question reads with nothing staged on a first pass (#783).
NO_CORRECTIONS_QUESTION = (
    "✅ **No corrections staged.** Approve to finalise the round with no correction applied."
)


def _view_class(view_cls):
    """*view_cls*, or the view of *appeals_review_views* it names where it is a name."""
    if isinstance(view_cls, str):
        from leaguebot.results.services.review import appeals_review_views

        return getattr(appeals_review_views, view_cls)
    return view_cls


async def _round_status(db_path: str) -> str:
    async with get_connection(db_path) as db:
        row = await (
            await db.execute("SELECT status FROM rounds WHERE id = ?", (ROUND_ID,))
        ).fetchone()
    return str(row[0])


async def _appeals_approvals_asked(db_path: str) -> list[dict]:
    return [row for row in await change_rows(db_path) if row["kind"] == "results.appeals.approve"]


def _manager(is_manager: bool = True):
    return patch(
        "leaguebot.results.services.review.penalty_wizard._is_league_manager",
        new=AsyncMock(return_value=is_manager),
    )


def _refreshers():
    """Patch the two prompt refreshers, so that a press that reaches one fails on what it asks of
    the queue, never on a refresh run against a stub bot."""
    return (
        patch("leaguebot.results.services.review.penalty_review_views._refresh_prompt", new=AsyncMock()),
        patch("leaguebot.results.services.review.appeals_review_views._refresh_appeals_prompt", new=AsyncMock()),
    )


#: (view class, button attribute) for every button of the approval step, the appeals prompt and
#: the appeals review's approval question that only a league manager may press.
MANAGER_ONLY = [
    (ApprovalView, "make_changes_btn"),
    (ApprovalView, "approve_btn"),
    (AppealsReviewView, "add_correction_btn"),
    (AppealsReviewView, "no_changes_btn"),
    *(
        pytest.param(APPEALS_APPROVAL, button)
        for button in ("make_changes_btn", "approve_btn")
    ),
]


# ---------------------------------------------------------------------------
# Who may press
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("view_cls,button", MANAGER_ONLY)
async def test_only_a_league_manager_may_press(tmp_path, view_cls, button):
    """The review happens in the submission channel, which drivers can see. A driver
    confirming the appeals step would finalise a round over the stewards' heads."""
    db_path = await _make_db(
        tmp_path, name=f"lm_{getattr(view_cls, '__name__', view_cls)}_{button}"
    )
    state = _state(db_path)
    view = _view_class(view_cls)(state=state)
    interaction = _interaction()
    p1, p2 = _refreshers()

    with _manager(False), p1, p2:
        await _press(view, button, interaction)

    assert "Only league managers" in _replied(interaction)
    assert _asked(interaction, state) == []


# ---------------------------------------------------------------------------
# The approval step
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("view_cls, round_status, refreshed, returned", [
    pytest.param(
        ApprovalView, "AWAITING_REPORT_VERDICTS",
        "leaguebot.results.services.review.penalty_review_views._refresh_prompt",
        "staged list is intact",
        id="penalty-review",
    ),
    pytest.param(
        APPEALS_APPROVAL, "AWAITING_APPEAL_VERDICTS",
        "leaguebot.results.services.review.appeals_review_views._refresh_appeals_prompt",
        "↩️ Returned to the appeals review. The staged corrections are intact.",
        id="appeals-review",
    ),
])
async def test_make_changes_returns_to_staging_with_the_list_intact(
    tmp_path, view_cls, round_status, refreshed, returned
):
    """A steward who reaches approval and realises they have missed a penalty must be able
    to go back — otherwise the safe thing to do at that screen is to approve.

    Round 3 (Pro) has one 5-second item staged and its approval question standing, in the penalty
    review or, once the reports are approved, in the appeals review (#783). Alex presses ✏️ Make
    Changes on it. The review's prompt is redrawn once, the item is still staged, and Alex is told
    the list is intact."""
    db_path = await _make_db(tmp_path, name="make_changes", round_status=round_status)
    state = _state(db_path)
    appeals = view_cls == APPEALS_APPROVAL
    (state.staged_appeals if appeals else state.staged).append(_penalty())
    view = _view_class(view_cls)(state=state)
    interaction = _staging_press(state)

    with _manager(), patch(refreshed, new=AsyncMock()) as refresh:
        await _press(view, "make_changes_btn", interaction)
        await run_queue(state.bot)

    refresh.assert_awaited_once()
    assert len(state.staged_appeals if appeals else state.staged) == 1
    assert returned in _answered(interaction)


@pytest.mark.parametrize("view_cls", [
    pytest.param(ApprovalView, id="penalty-review"),
    pytest.param(APPEALS_APPROVAL, id="appeals-review"),
])
async def test_approving_finalises_the_review(tmp_path, view_cls):
    """Alex presses Approve on the approval message of round 3's review, one 5-second penalty
    for driver 101 staged. The press asks the queue for `results.reports.approve` of round 3,
    handing it the press for its acknowledgement, with the penalty and the approval message in
    its payload.

    On the appeals review's approval question (#783), nothing staged, awaiting appeal verdicts,
    the press asks the queue for `results.appeals.approve` of round 3 with no corrections, as No
    Changes / Confirm asked it until now, and with the question's id, so that a press on a
    replaced question meets the approval's refusal."""
    appeals = view_cls == APPEALS_APPROVAL
    db_path = await _make_db(
        tmp_path, name="approve",
        round_status="AWAITING_APPEAL_VERDICTS" if appeals else "AWAITING_REPORT_VERDICTS",
    )
    state = _state(db_path)
    if not appeals:
        state.staged.append(_penalty())
    view = _view_class(view_cls)(state=state)
    interaction = _interaction()
    p1, p2 = _refreshers()

    with _manager(), p1, p2:
        await _press(view, "approve_btn", interaction)

    payload = _asked_once(
        interaction, state, "results.appeals.approve" if appeals else "results.reports.approve"
    )
    assert payload["round_id"] == ROUND_ID
    assert payload["division_id"] == DIVISION_ID
    assert payload["approval_message_id"] == APPROVAL_MESSAGE_ID
    if appeals:
        assert payload["staged"] == []
    else:
        assert payload["staged"] == [_penalty().to_payload()]


async def test_an_archived_season_cannot_be_approved_into(tmp_path):
    """A COMPLETED season is the league's published record, and approving a review inside
    one would rewrite results already standing."""
    db_path = await _make_db(tmp_path, name="approve_archived", season_status="COMPLETED")
    view = ApprovalView(state=_state(db_path))
    interaction = _interaction()

    p1, p2 = _refreshers()

    with _manager(), p1, p2:
        await _press(view, "approve_btn", interaction)

    assert "archived" in _replied(interaction)
    assert _asked(interaction, view.state) == []


async def test_a_round_with_no_season_row_is_still_approvable(tmp_path):
    """The guard refuses an archived season, not an unresolvable one — a round whose chain
    cannot be read is a broken state, and refusing to finalise it would strand a review
    with nothing a steward could do about it."""
    db_path = await _make_db(tmp_path, name="approve_noseason")
    state = _state(db_path)
    state.round_id = 9999
    view = ApprovalView(state=state)
    interaction = _interaction()
    p1, p2 = _refreshers()

    with _manager(), p1, p2:
        await _press(view, "approve_btn", interaction)

    payload = _asked_once(interaction, state, "results.reports.approve")
    assert payload["round_id"] == 9999


# ---------------------------------------------------------------------------
# The appeals prompt
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "drivers, expected",
    [([101, 102], ["Remove #1", "Remove #2"]), ([], [])],
    ids=["two-staged", "nothing-staged"],
)
async def test_a_remove_button_is_offered_for_each_staged_correction(tmp_path, drivers, expected):
    db_path = await _make_db(tmp_path, name="appeals_buttons")
    state = _state(db_path, appeals=[_penalty(driver) for driver in drivers])

    view = AppealsReviewView(state=state)

    assert [i.label for i in view.children if str(i.label).startswith("Remove")] == expected


async def test_removing_a_correction_takes_it_off_the_list(tmp_path):
    db_path = await _make_db(tmp_path, name="appeals_remove")
    state = _state(db_path, appeals=[_penalty(101), _penalty(102)])
    view = AppealsReviewView(state=state)
    interaction = _staging_press(state)

    with _manager(), patch(
        "leaguebot.results.services.review.appeals_review_views._refresh_appeals_prompt", new=AsyncMock()
    ) as refresh:
        await view._make_remove_cb(0, state)(interaction)
        await run_queue(state.bot)

    assert [p.driver_user_id for p in state.staged_appeals] == [102]
    refresh.assert_awaited_once()


@pytest.mark.parametrize("test_name, named", [
    pytest.param(None, "<@101>", id="real-driver"),
    pytest.param("Test Liam", "<@101> (Test Liam)", id="test-driver"),
])
async def test_removing_a_correction_says_which_one_went(tmp_path, test_name, named):
    """Two corrections against the same driver differ only in their penalty, and a steward
    who removed the wrong one needs to see it immediately. A driver test mode created, who has
    no Discord account, is named by its test name beside the mention, a real driver by mention
    alone (#706)."""
    db_path = await _make_db(tmp_path, name="appeals_remove_says")
    if test_name is not None:
        async with get_connection(db_path) as db:
            await db.execute(
                "INSERT INTO driver_profiles (discord_user_id, current_state, "
                "is_test_driver, test_display_name) VALUES ('101', 'ACTIVE', 1, ?)",
                (test_name,),
            )
            await db.commit()
    state = _state(db_path, appeals=[_penalty(101)])
    view = AppealsReviewView(state=state)
    interaction = _staging_press(state)

    with _manager(), patch(
        "leaguebot.results.services.review.appeals_review_views._refresh_appeals_prompt", new=AsyncMock()
    ):
        await view._make_remove_cb(0, state)(interaction)
        await run_queue(state.bot)

    assert f"\U0001f5d1\ufe0f Removed: {named} | +5s" in _answered(interaction)


async def test_a_remove_button_past_the_end_is_answered(tmp_path):
    """The list shifts as entries are removed, so a stale button must not remove the wrong
    correction — which would be invisible, because both are removals."""
    db_path = await _make_db(tmp_path, name="appeals_remove_stale")
    state = _state(db_path, appeals=[_penalty(101)])
    view = AppealsReviewView(state=state)
    interaction = _staging_press(state)

    with _manager(), patch(
        "leaguebot.results.services.review.appeals_review_views._refresh_appeals_prompt", new=AsyncMock()
    ):
        await view._make_remove_cb(3, state)(interaction)
        await run_queue(state.bot)

    assert "no longer exists" in _answered(interaction)
    assert len(state.staged_appeals) == 1


async def test_adding_a_correction_opens_its_form_at_once_with_the_round_s_sessions_and_drivers(
    tmp_path,
):
    """Round 3 (Pro) is a normal round: Zoe and Marco qualified, Marco and Bea raced. Alex presses
    ➕ Add Correction on its appeals review. The press is answered with the Add Correction form
    itself, titled "Add Correction" and staging onto the appeals list, with no panel asking for
    the session first and no message (#720). Its five fields are, in order, the session, a list
    reading Qualifying and Race; the driver, a list reading Bea, Marco and Zoe, in name order, each
    valued by their user id; then the value, the description and the justification. Nobody is
    fetched from Discord."""
    from leaguebot.results.services.review.penalty_review_views import AddPenaltyModal

    db_path = await _make_db(tmp_path, name="appeals_add")
    await seed_round_results(db_path, ROUND_ID, DIVISION_ID)
    state = _state(db_path)
    state.session_types_present = [SessionType.FEATURE_QUALIFYING, SessionType.FEATURE_RACE]
    view = AppealsReviewView(state=state)
    interaction = _interaction()
    interaction.guild = member_cache_guild()

    with _manager():
        await _press(view, "add_correction_btn", interaction)

    (form,) = [call.args[0] for call in interaction.response.send_modal.await_args_list]
    assert isinstance(form, AddPenaltyModal)
    assert form.title == "Add Correction"
    assert form.use_appeals_staging
    assert [getattr(child, "component", child) for child in form.children] == [
        form.session_input, form.driver_input,
        form.penalty_input, form.description_input, form.justification_input,
    ]
    assert [(o.label, o.value) for o in form.session_input.options] == [
        ("Qualifying", "FEATURE_QUALIFYING"), ("Race", "FEATURE_RACE"),
    ]
    assert [(o.label, o.value) for o in form.driver_input.options] == ROUND_DRIVERS
    interaction.response.send_message.assert_not_awaited()
    interaction.guild.fetch_member.assert_not_awaited()


async def test_confirming_with_nothing_staged_posts_the_approval_question(tmp_path):
    """Finishing the round cannot be undone, so the press asks before it, as the penalty
    review's No Penalties / Confirm does (#783).

    Alex presses No Changes / Confirm on round 3's appeals review (division Pro, awaiting appeal
    verdicts) with nothing staged, and the round's lane runs. No approval of the appeals is asked
    for: one message is posted in the submission channel, reading "✅ **No corrections staged.**
    Approve to finalise the round with no correction applied." and carrying ✏️ Make Changes and
    ✅ Approve; the review records it as its approval question, and the round is still awaiting
    appeal verdicts."""
    db_path = await _make_db(tmp_path, name="appeals_confirm_empty")
    state = _state(db_path)
    state.approval_message_id = None
    interaction = _staging_press(state)
    channel = _submission_channel(state)
    p1, p2 = _refreshers()

    with _manager(), p1, p2:
        await _press(AppealsReviewView(state=state), "no_changes_btn", interaction)
        await run_queue(state.bot)
    await settle_background()

    assert await _appeals_approvals_asked(db_path) == []
    [question] = channel.posted
    assert question.content == NO_CORRECTIONS_QUESTION
    assert type(question.view).__name__ == APPEALS_APPROVAL
    assert [button.label for button in question.view.children] == ["✏️ Make Changes", "✅ Approve"]
    assert state.approval_message_id == question.id
    assert await _round_status(db_path) == "AWAITING_APPEAL_VERDICTS"


@pytest.mark.parametrize("amendment, warning", [
    pytest.param(False, [], id="first-pass"),
    pytest.param(True, ["⚠️ Approving moves <@101> to Reserve."], id="amendment"),
])
async def test_the_appeals_approval_question_says_what_approve_does(tmp_path, amendment, warning):
    """The appeals review's approval question (#783) is posted in round 3's submission channel
    (700) with nothing staged. On a first pass it reads "✅ **No corrections staged.** Approve to
    finalise the round with no correction applied."; on an amendment's last stage it says its
    Approve commits the amendment, and carries attendance's warning of the sanctions that
    approving applies. Either way it carries ✏️ Make Changes and ✅ Approve, registered for that
    message alone, and the review records it as its approval question."""
    from leaguebot.results.services.review.appeals_review_views import (
        _show_appeals_approval_step,
    )

    db_path = await _make_db(tmp_path, name="appeals_question")
    state = _state(db_path)
    state.is_amendment = amendment
    state.approval_message_id = None
    channel = text_channel(700)
    state.bot.get_channel = MagicMock(side_effect=lambda cid: channel if cid == 700 else None)

    with patch(
        "leaguebot.results.services.review.appeals_review_views._sanction_warning",
        new=AsyncMock(return_value=warning),
    ), patch(
        "leaguebot.results.services.review.penalty_review_views._sanction_warning",
        new=AsyncMock(return_value=warning),
    ), in_a_job():
        parts = await _show_appeals_approval_step(None, state)

    [question] = channel.posted
    assert parts == [question.id]
    assert state.approval_message_id == question.id
    assert type(question.view).__name__ == APPEALS_APPROVAL
    assert [button.label for button in question.view.children] == ["✏️ Make Changes", "✅ Approve"]
    state.bot.add_view.assert_called_once_with(question.view, message_id=question.id)
    if amendment:
        assert "commits the amendment" in question.content, question.content
        assert warning[0] in question.content, question.content
    else:
        assert question.content == NO_CORRECTIONS_QUESTION


async def test_confirming_with_the_submission_channel_unreachable_is_answered_and_recorded(
    tmp_path,
):
    """Round 3's appeals review (division Pro) has nothing staged and cannot reach its submission
    channel (700) any more. Alex presses No Changes / Confirm. No approval question is posted and
    nothing is approved; Alex is told the approval question could not be posted, and exactly one
    ⛔ line records the refusal, naming the button, the review, Alex and the channel (#783, as
    stage one's)."""
    db_path = await _make_db(tmp_path, name="appeals_unreachable")
    state = _state(db_path)
    state.approval_message_id = None
    press = _staging_press(state)
    p1, p2 = _refreshers()

    with _manager(), p1, p2:
        await _press(AppealsReviewView(state=state), "no_changes_btn", press)
        await run_queue(state.bot)
    await settle_background()

    assert state.approval_message_id is None
    assert await _appeals_approvals_asked(db_path) == []
    assert "could not be posted" in _answered(press), _answered(press)
    (line,) = [line for line in _logged(state) if "No Changes / Confirm" in line]
    assert line.startswith(
        f"⛔ the “No Changes / Confirm” button {_OF_THE_APPEALS_REVIEW} refused for `Alex` (<@77>) — "
    ), line
    assert "700" in line, line


async def test_approving_the_appeals_asks_for_the_corrections_staged(tmp_path):
    """Alex presses ✅ Approve on round 3's appeals review with one 5-second correction for
    driver 101 staged. The press asks the queue for `results.appeals.approve` of round 3, handing
    it the press for its acknowledgement, the correction in its payload as plain data."""
    db_path = await _make_db(tmp_path, name="appeals_approve")
    state = _state(db_path, appeals=[_penalty()])
    view = AppealsReviewView(state=state)
    interaction = _interaction()
    p1, p2 = _refreshers()

    with _manager(), p1, p2:
        await _press(view, "approve_btn", interaction)

    payload = _asked_once(interaction, state, "results.appeals.approve")
    assert payload["round_id"] == ROUND_ID
    assert payload["division_id"] == DIVISION_ID
    assert payload["staged"] == [_penalty().to_payload()]


@pytest.mark.xfail(
    strict=True,
    reason="#951: No Changes / Confirm offers to clear the staged corrections, not refused",
)
@pytest.mark.parametrize("drivers, amendment, refusal", [
    pytest.param(
        (101,), False,
        "⚠️ 1 correction is staged. Remove it, or press **✅ Approve** to apply it.",
        id="one-correction",
    ),
    pytest.param(
        (101, 102), False,
        "⚠️ 2 corrections are staged. Remove them, or press **✅ Approve** to apply them.",
        id="two-corrections",
    ),
    pytest.param(
        (101, 102), True,
        "⚠️ 2 corrections are staged. Remove them, or press **✅ Approve** to apply them.",
        id="two-corrections-on-an-amendment",
    ),
])
async def test_no_changes_confirm_is_refused_while_corrections_are_staged(
    tmp_path, drivers, amendment, refusal
):
    """[RES-REV-115] Round 3's appeals review (division Pro), a first pass or an amendment, has a
    +5s correction staged for driver 101, or for each of 101 and 102. Alex, a league manager,
    presses No Changes / Confirm. He is refused privately, told how many corrections are staged and
    to remove them or press Approve, with no question to answer. The corrections stay staged, no
    change is saved and no approval question is posted once the queue runs. Exactly one line
    records the refusal, naming the button, the review, Alex and the reason."""
    state = _state(
        await _make_db(tmp_path, name="appeals_confirm_staged"),
        appeals=[_penalty(driver) for driver in drivers],
    )
    state.is_amendment = amendment
    before = list(state.staged_appeals)
    interaction = _staging_press(state)
    channel = _submission_channel(state)
    p1, p2 = _refreshers()

    with _manager(), p1, p2:
        await _press(AppealsReviewView(state=state), "no_changes_btn", interaction)
        await settle_background()
        asked = await change_rows(state.db_path)
        await run_queue(state.bot)

    [reply] = interaction.response.send_message.await_args_list
    assert reply.args == (refusal,)
    assert reply.kwargs["ephemeral"] is True
    assert "view" not in reply.kwargs, "a panel was offered"
    assert updated_reply(interaction) == ""
    assert state.staged_appeals == before
    assert asked == []
    assert channel.posted == []
    assert _logged(state) == [
        f"⛔ the “No Changes / Confirm” button {_OF_THE_APPEALS_REVIEW} refused for "
        f"`Alex` (<@77>) — {refusal.removeprefix('⚠️ ')}"
    ]


# ---------------------------------------------------------------------------
# Every refusal is recorded (#482)
#
# The core specification's [COR-LOG-011]: a refusal replies as today and writes
# one line naming the member, what was refused and why. A button names itself and the review it
# belongs to.
# ---------------------------------------------------------------------------

_OF_THE_APPEALS_REVIEW = "of the appeals review of round 3 (Pro)"
_APPEALS_NOT_A_MANAGER = "⛔ Only league managers can interact with the penalty review."
_ENTRY_GONE = "⚠️ That entry no longer exists (the list may have changed)."
_NOTHING_TO_APPROVE = (
    "⚠️ No corrections are staged. Use **No Changes / Confirm** to finalise without corrections."
)
_APPEALS_BUTTONS = ["➕ Add Correction", "No Changes / Confirm", "✅ Approve"]


def _appeals_refusal(case_id, label, reply, *, manager=True, staged=1, remaining=None,
                     marks=()):
    return pytest.param(
        label, reply, manager, staged, remaining,
        id=case_id, marks=marks,
    )


_APPEALS_REFUSALS = [
    *(
        _appeals_refusal(f"not-a-manager-{label}", label, _APPEALS_NOT_A_MANAGER,
                         manager=False)
        for label in [*_APPEALS_BUTTONS, "Remove #1"]
    ),
    _appeals_refusal("entry-gone-Remove #1", "Remove #1", _ENTRY_GONE, remaining=0),
    _appeals_refusal("nothing-staged-Approve", "✅ Approve", _NOTHING_TO_APPROVE,
                     staged=0),
]


@pytest.mark.parametrize(
    "label, reply, manager, staged, remaining", _APPEALS_REFUSALS
)
async def test_every_refused_press_of_the_appeals_review_is_recorded(
    tmp_path, label, reply, manager, staged, remaining
):
    """Alex presses a button of round 3's appeals review (division Pro, awaiting appeal
    verdicts, one correction staged) and is refused: without the tier, on a Remove whose correction
    has already gone, or approving with nothing staged. The reply is today's, nothing is staged,
    removed or approved, and exactly one line records the refusal, naming the button, the review,
    Alex and the reason.

    A button left over a restart is answered by no view of the review's: the bot's shared answer
    to a press no view answers refuses it (#750, `test_penalty_wizard.py`)."""
    db_path = await _make_db(tmp_path, name="appeals_refusals")
    state = _state(db_path, appeals=[_penalty()] * staged)
    view = AppealsReviewView(state=state)
    press = next(
        item for item in view.children if getattr(item, "label", None) == label
    ).callback
    if remaining is not None:
        del state.staged_appeals[remaining:]
    interaction = _interaction()
    p1, p2 = _refreshers()

    with _manager(manager), p1 as refresh, p2 as refresh_appeals:
        await press(interaction)

    assert _asked(interaction, state) == []
    refresh.assert_not_awaited()
    refresh_appeals.assert_not_awaited()
    interaction.response.send_modal.assert_not_awaited()
    assert len(state.staged_appeals) == (staged if remaining is None else remaining)
    (replied,) = [
        call.args[0] for call in interaction.response.send_message.await_args_list
    ] + [call.args[0] for call in interaction.followup.send.await_args_list]
    assert replied == reply
    reason = reply.split(" ", 1)[1]
    (line,) = [call.args[0] for call in interaction.client.output_router.post_log.await_args_list]
    assert line == (
        f"⛔ the “{label}” button {_OF_THE_APPEALS_REVIEW} refused for `Alex` (<@77>) — {reason}"
    )


@pytest.mark.parametrize(
    "kind, label",
    [
        *(("review", label) for label in [*_APPEALS_BUTTONS, "Remove #1"]),
        *(
            pytest.param("approval", label)
            for label in ["✏️ Make Changes", "✅ Approve"]
        ),
    ],
)
async def test_every_appeals_control_refuses_once_the_appeals_are_approved(
    tmp_path, kind, label
):
    """**D3.** Round 3's appeals (division Pro) have been approved and the round is FINAL, but
    the appeals prompt is still on screen with one correction staged, as is an approval question of
    the appeals review (#783). Alex, a league manager, presses one of their buttons. It is refused:
    nothing is staged, removed or approved, and exactly one line records the refusal, naming the
    button, the review, Alex and the reason."""
    db_path = await _make_db(tmp_path, name="appeals_approved")
    state = _state(db_path, appeals=[_penalty()])
    if kind == "approval":
        view = _view_class(APPEALS_APPROVAL)(state=state)
    else:
        view = AppealsReviewView(state=state)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET status = 'FINAL' WHERE id = ?", (ROUND_ID,))
        await db.commit()
    button = next(item for item in view.children if getattr(item, "label", None) == label)
    interaction = _interaction()
    p1, p2 = _refreshers()

    with _manager(True), p1 as refresh, p2 as refresh_appeals:
        await button.callback(interaction)

    assert _asked(interaction, state) == []
    refresh.assert_not_awaited()
    refresh_appeals.assert_not_awaited()
    assert len(state.staged_appeals) == 1
    assert _sent_view(interaction) is None
    (replied,) = [
        str(call.args[0])
        for call in interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
    ]
    reason = replied.splitlines()[0].split(" ", 1)[1]
    (line,) = [call.args[0] for call in interaction.client.output_router.post_log.await_args_list]
    assert line == (
        f"⛔ the “{label}” button {_OF_THE_APPEALS_REVIEW} refused for `Alex` (<@77>) — {reason}"
    )


# ---------------------------------------------------------------------------
# Every press is recorded (#482)
#
# The owner's decision "Every press": each press that changes the appeals review writes one line
# in the success form, naming the member, the review and what was removed.
# ---------------------------------------------------------------------------


def _logged(state: PenaltyReviewState) -> list[str]:
    """Every line the league's log channel was sent through the review's bot, mentions
    unquoted and rule lines dropped."""
    return [
        "\n".join(part for part in str(sent).splitlines() if part.strip("\u2015"))
        .replace("`<@", "<@").replace(">`", ">")
        for sent in state.bot.log_channel.sent
    ]


@pytest.mark.parametrize(
    "kind, label, staged, said, left",
    [
        pytest.param(
            "review", "Remove #1", [101, 102], ["+5s", "<@101>"], [102], id="remove-correction"
        ),
        pytest.param(
            "review", "No Changes / Confirm", [], ["posted the approval question"], [],
            id="no-changes",
        ),
        pytest.param(
            "approval", "✏️ Make Changes", [], ["withdrew the approval question"], [],
            id="make-changes",
        ),
    ],
)
async def test_every_press_of_the_appeals_review_writes_one_line(
    tmp_path, kind, label, staged, said, left
):
    """Round 3's appeals review (division Pro) has two +5s corrections staged, for drivers 101
    and 102. Alex, a league manager, presses Remove #1. With nothing staged, he presses No
    Changes / Confirm, or ✏️ Make Changes on the approval question it posted (#783). Each is a
    change on the round's lane, which the test runs (#439, C55; #750, S2-3). The press does what
    it does, and exactly one line records it, naming Alex, the button, the review and what was
    removed, or that the approval question was posted or withdrawn: the change's own line,
    written once the queue runs it, not at the press."""
    db_path = await _make_db(tmp_path, name=f"appeals_press_{kind}_{len(staged)}")
    state = _state(db_path, appeals=[_penalty(driver) for driver in staged])
    if label == "No Changes / Confirm":
        state.approval_message_id = None
    view_cls = AppealsReviewView if kind == "review" else _view_class(APPEALS_APPROVAL)
    view = view_cls(state=state)
    interaction = _staging_press(state)
    _submission_channel(state)
    button = next(item for item in view.children if getattr(item, "label", None) == label)
    p1, p2 = _refreshers()

    with _manager(True), p1, p2:
        await button.callback(interaction)
        assert not [
            line for line in _logged(state) if all(part in line for part in said)
        ], "recorded at the press"
        await run_queue(state.bot)
    await settle_background()

    assert [p.driver_user_id for p in state.staged_appeals] == left
    (line,) = [
        line for line in _logged(state) if all(part in line for part in (label, *said))
    ]
    assert not line.startswith(("⛔", "↩️", "⌛")), line
    for fragment in ("`Alex` (<@77>)", label, "appeals review of round 3 (Pro)", *said):
        assert fragment in line, (fragment, line)
