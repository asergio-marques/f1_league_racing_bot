"""The approval step and the appeals prompt — the two views that finish a round.

Issue #208. `ApprovalView` and `AppealsReviewView` were uncovered. Between them they take a
round from "the stewards have staged their penalties" to FINAL, which is the point after which
nothing about the round can be corrected except by amending it destructively.

**A view whose state did not survive a restart says so rather than acting.** These are
persistent views: Discord re-attaches the buttons after a restart but the wizard state is
in-memory and is rebuilt asynchronously, so for a few seconds a button exists with `state is
None`. Pressing one then must not raise — an unhandled exception in a component callback shows
a league "This interaction failed" and leaves them guessing — and it must not finalise anything
either. Every button is tested for it, by the `restarted-` cases of the refusal tests here and in
`test_penalty_review_buttons.py`, because the guard is one `if` and it is the sort of thing a
reader deletes as defensive clutter.

**Only a league manager may press any of them.** The review happens in the submission channel,
which drivers can see; a driver confirming the appeals step would finalise a round over the
stewards' heads.

**An archived season cannot be finalised into.** A COMPLETED season is the league's published
record, and approving a review inside one would rewrite results already standing. The guard is
on Approve specifically, because that is the button that writes.

**Make Changes goes back without discarding anything.** A steward who reaches the approval step
and realises they have missed a penalty must be able to return to staging with the list intact —
otherwise the safe thing to do at that screen is to approve, which is exactly wrong.

**Confirming with corrections staged asks first; confirming with none does not.** "No Changes /
Confirm" means two different things depending on what is staged, and pressing it with a list
built up would otherwise silently discard that work. With nothing staged there is nothing to
lose and a confirmation would be a click for its own sake.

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
from tests.support.review_league import attendance_after_review_of
from tests.support.change_queue import (
    acknowledgement,
    attach_queue,
    change_rows,
    lapses_at_next_start,
    league_double,
    member_interaction,
    panel_closings,
    run_queue,
    settle_background,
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

CLEAR_NOT_YET = (
    "#750: the appeals review's clear confirmation is not yet a one-shot panel, handed the "
    "member, the queue and the router, that closes in place, its clear a job of the round's lane"
)
#: What the clear confirmation reads once Alex presses Yes, or No, go back, or leaves it to lapse.
CLEARING = "🗑️ Clearing the staged corrections. The outcome follows."
CLEAR_CANCELLED = "↩️ Cancelled. The staged corrections are kept."
CLEAR_LAPSED = (
    "⏱️ This confirmation lapsed. Nothing was cleared; the staged list stands. "
    "Press “No Changes / Confirm” again to clear it."
)
PICKER_NOT_YET = (
    "#750: the Add Correction session picker is not yet a one-shot panel that closes in place, "
    "and its lapse is not recorded"
)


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
            "INSERT INTO server_configs (server_id, interaction_role_id, "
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
    # A press answered by closing the panel it is on in place, and the edit of the reply a panel
    # was posted as (#750).
    interaction.response.edit_message = AsyncMock(side_effect=_answer)
    interaction.edit_original_response = AsyncMock()
    interaction.delete_original_response = AsyncMock()
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock()
    # An approval is asked of the change queue (#439), reached through the interaction's bot.
    interaction.client.change_queue = MagicMock()
    interaction.client.change_queue.ask = AsyncMock()
    return interaction


def _noted(call) -> bool:
    """Whether *call* asks the queue to note a panel open or ended, the bot's bookkeeping (#750)
    rather than a change a press asked for."""
    return str(call.args[0]).startswith("confirmation.")


def _asked(interaction, state=None) -> list[tuple[str, dict]]:
    """Every change asked of the queue by a press, through the interaction's bot or the
    review's, as (kind, payload); a panel's notes of itself left out."""
    asks = list(interaction.client.change_queue.ask.await_args_list)
    if state is not None:
        asks += state.bot.change_queue.ask.await_args_list
    return [(call.args[0], call.args[1]) for call in asks if not _noted(call)]


def _asked_once(interaction, state, kind: str) -> dict:
    """The payload of the one change of *kind* a press asked, with the press itself handed to
    the queue for its acknowledgement."""
    asks = [
        call for call in interaction.client.change_queue.ask.await_args_list
        + state.bot.change_queue.ask.await_args_list
        if not _noted(call)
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


async def _clear_asked(state: PenaltyReviewState, asking=None):
    """Alex presses No Changes / Confirm on round 3's appeals review, *state*'s corrections
    staged, through *asking* (a fresh press where none is given): gives the clear confirmation
    posted in answer, as the review builds it, and the press that asked."""
    asking = asking if asking is not None else _interaction()
    p1, p2 = _refreshers()
    with _manager(True), p1, p2:
        await _press(AppealsReviewView(state=state), "no_changes_btn", asking)
    return _sent_view(asking), asking


def _pressed_after(asking):
    """A second press by Alex, through *asking*'s bot, on the panel *asking* was answered with."""
    press = member_interaction(asking.client, user=asking.user)
    press.guild_id = SERVER_ID
    press.channel_id = 700
    press.message.id = APPROVAL_MESSAGE_ID
    return press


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


#: (view class, button attribute) for every button of the approval step and the appeals prompt
#: that only a league manager may press. Each is guarded against a lost state too, which the
#: refusal tests' `restarted-` cases pin, here and in `test_penalty_review_buttons.py`.
MANAGER_ONLY = [
    (ApprovalView, "make_changes_btn"),
    (ApprovalView, "approve_btn"),
    (AppealsReviewView, "add_correction_btn"),
    (AppealsReviewView, "no_changes_btn"),
]


# ---------------------------------------------------------------------------
# Who may press
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("view_cls,button", MANAGER_ONLY)
async def test_only_a_league_manager_may_press(tmp_path, view_cls, button):
    """The review happens in the submission channel, which drivers can see. A driver
    confirming the appeals step would finalise a round over the stewards' heads."""
    db_path = await _make_db(tmp_path, name=f"lm_{view_cls.__name__}_{button}")
    state = _state(db_path)
    view = view_cls(state=state)
    interaction = _interaction()
    p1, p2 = _refreshers()

    with _manager(False), p1, p2:
        await _press(view, button, interaction)

    assert "Only league managers" in _replied(interaction)
    assert _asked(interaction, state) == []


# ---------------------------------------------------------------------------
# The approval step
# ---------------------------------------------------------------------------


async def test_make_changes_returns_to_staging_with_the_list_intact(tmp_path):
    """A steward who reaches approval and realises they have missed a penalty must be able
    to go back — otherwise the safe thing to do at that screen is to approve."""
    db_path = await _make_db(
        tmp_path, name="make_changes", round_status="AWAITING_REPORT_VERDICTS"
    )
    state = _state(db_path)
    state.staged.append(_penalty())
    view = ApprovalView(state=state)
    interaction = _staging_press(state)

    with _manager(), patch(
        "leaguebot.results.services.review.penalty_review_views._refresh_prompt", new=AsyncMock()
    ) as refresh:
        await _press(view, "make_changes_btn", interaction)
        await run_queue(state.bot)

    refresh.assert_awaited_once()
    assert len(state.staged) == 1
    assert "staged list is intact" in _answered(interaction)


async def test_approving_finalises_the_review(tmp_path):
    """Alex presses Approve on the approval message of round 3's review, one 5-second penalty
    for driver 101 staged. The press asks the queue for `results.reports.approve` of round 3,
    handing it the press for its acknowledgement, with the penalty and the approval message in
    its payload."""
    db_path = await _make_db(
        tmp_path, name="approve", round_status="AWAITING_REPORT_VERDICTS"
    )
    state = _state(db_path)
    state.staged.append(_penalty())
    view = ApprovalView(state=state)
    interaction = _interaction()
    p1, p2 = _refreshers()

    with _manager(), p1, p2:
        await _press(view, "approve_btn", interaction)

    payload = _asked_once(interaction, state, "results.reports.approve")
    assert payload["round_id"] == ROUND_ID
    assert payload["division_id"] == DIVISION_ID
    assert payload["approval_message_id"] == APPROVAL_MESSAGE_ID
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


async def test_removing_a_correction_says_which_one_went(tmp_path):
    """Two corrections against the same driver differ only in their penalty, and a steward
    who removed the wrong one needs to see it immediately."""
    db_path = await _make_db(tmp_path, name="appeals_remove_says")
    state = _state(db_path, appeals=[_penalty(101)])
    view = AppealsReviewView(state=state)
    interaction = _staging_press(state)

    with _manager(), patch(
        "leaguebot.results.services.review.appeals_review_views._refresh_appeals_prompt", new=AsyncMock()
    ):
        await view._make_remove_cb(0, state)(interaction)
        await run_queue(state.bot)

    assert "101" in _answered(interaction)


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


@pytest.mark.xfail(strict=True, reason=PICKER_NOT_YET)
async def test_adding_a_correction_asks_which_session(tmp_path):
    """A round has up to four and a correction applies to one of them; the appeals flow
    stages into its own list, not the penalty one.

    Alex presses ➕ Add Correction on round 3's appeals review (Pro) and is offered its sessions,
    then chooses Feature Race. The Add Correction form for Feature Race opens, and the picker
    itself reads "➕ Opened the correction form for Feature Race.", its buttons gone, rather than
    being deleted (#750)."""
    db_path = await _make_db(tmp_path, name="appeals_add")
    view = AppealsReviewView(state=_state(db_path))
    interaction = _interaction()

    with _manager():
        await _press(view, "add_correction_btn", interaction)

    assert "Select which session" in _replied(interaction)
    picker = _sent_view(interaction)
    assert picker is not None
    choice = _interaction()
    await next(b for b in picker.children if b.label == "Feature Race").callback(choice)
    await settle_background()

    (form,) = [call.args[0] for call in choice.response.send_modal.await_args_list]
    assert form.title == "Add Correction — Feature Race"
    assert form.use_appeals_staging
    assert panel_closings(choice.response.edit_message, interaction.edit_original_response) == [
        "➕ Opened the correction form for Feature Race."
    ]
    interaction.delete_original_response.assert_not_awaited()


@pytest.mark.xfail(strict=True, reason=PICKER_NOT_YET)
async def test_a_correction_session_picker_left_to_lapse_is_recorded(tmp_path):
    """Alex presses ➕ Add Correction on round 3's appeals review (Pro) and is offered its
    sessions, then chooses none until the picker lapses. Nothing is staged, the picker itself
    reads "⏱️ No session was chosen, so nothing was added. Press “➕ Add Correction” again to add
    one.", its buttons gone, rather than being deleted, and exactly one lapse line records it,
    naming the session choice of the appeals review and Alex as the one who started it, with
    what became of it beneath (#750). The picker noted itself open on the queue as it was posted,
    naming Alex and the session choice as its lapse line does, so that a stop while it stood
    would have the next start record the same lapse, "It lapsed when the bot stopped." beneath
    (#750)."""
    db_path = await _make_db(tmp_path, name="appeals_add_lapse")
    state = _state(db_path)
    interaction = _interaction()

    with _manager():
        await _press(AppealsReviewView(state=state), "add_correction_btn", interaction)
    await _sent_view(interaction).on_timeout()
    await settle_background()

    assert state.staged_appeals == []
    assert panel_closings(interaction.edit_original_response) == [
        "⏱️ No session was chosen, so nothing was added. Press “➕ Add Correction” again to add "
        "one."
    ]
    interaction.delete_original_response.assert_not_awaited()
    (line,) = _all_lines(interaction, state)
    first, *detail = line.splitlines()
    assert first == (
        "⌛ the session choice of the appeals review of round 3 (Pro) lapsed unconfirmed "
        "(started by Alex (<@77>))"
    ), line
    assert "nothing was added" in "\n".join(detail).lower(), line
    assert lapses_at_next_start(state.queue.ask) == [f"{line}\n  It lapsed when the bot stopped."]


async def test_confirming_with_nothing_staged_finalises_at_once(tmp_path):
    """There is nothing to lose, and a confirmation would be a click for its own sake.

    Alex presses No Changes / Confirm on round 3's appeals review with nothing staged. The press
    asks the queue at once for `results.appeals.approve` of round 3 with no corrections, handing
    it the press for its acknowledgement. The approval (the queue's ask, stubbed) writes its own
    line, as its `close` does, and the press writes no second one: one action, one line."""
    db_path = await _make_db(tmp_path, name="appeals_confirm_empty")
    state = _state(db_path)
    view = AppealsReviewView(state=state)
    interaction = _interaction()

    async def _approved(_kind, _payload, *, interaction, **_kwargs):
        await interaction.client.output_router.post_log("the approval's own line")

    # Each queue gets its own stub, so the one ask is counted once by `_asked_once`.
    interaction.client.change_queue.ask = AsyncMock(side_effect=_approved)
    state.bot.change_queue.ask = AsyncMock(side_effect=_approved)
    p1, p2 = _refreshers()

    with _manager(), p1, p2:
        await _press(view, "no_changes_btn", interaction)

    payload = _asked_once(interaction, state, "results.appeals.approve")
    assert payload["round_id"] == ROUND_ID
    assert payload["division_id"] == DIVISION_ID
    assert payload["staged"] == []
    assert _all_lines(interaction, state) == ["the approval's own line"]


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


async def test_confirming_with_corrections_staged_asks_first(tmp_path):
    """The button means two different things depending on what is staged, and pressing it
    with a list built up would otherwise silently discard that work."""
    db_path = await _make_db(tmp_path, name="appeals_confirm_staged")
    view = AppealsReviewView(state=_state(db_path, appeals=[_penalty(), _penalty(102)]))
    interaction = _interaction()
    p1, p2 = _refreshers()

    with _manager(), p1, p2:
        await _press(view, "no_changes_btn", interaction)

    assert _asked(interaction, view.state) == []
    assert "**2** staged correction(s)" in _replied(interaction)


async def test_the_confirmation_says_what_clearing_would_do(tmp_path):
    """"Confirm" alone reads as confirming the corrections, which is the opposite."""
    db_path = await _make_db(tmp_path, name="appeals_confirm_says")
    view = AppealsReviewView(state=_state(db_path, appeals=[_penalty()]))
    interaction = _interaction()

    with _manager():
        await _press(view, "no_changes_btn", interaction)

    replied = _replied(interaction)
    assert "discard all of them" in replied
    assert "without any appeal corrections" in replied


# ---------------------------------------------------------------------------
# Clearing the staged corrections
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason=CLEAR_NOT_YET)
async def test_confirming_the_clear_discards_and_finalises(tmp_path):
    """Round 3's appeals review has one correction staged; Alex presses No Changes / Confirm and
    then "Yes, clear and proceed with no corrections". The confirmation itself reads "🗑️ Clearing
    the staged corrections. The outcome follows.", its buttons gone (#750), and the queue is asked
    for `results.appeals.approve` of round 3. What becomes of the staged list, and that the
    approval carries no corrections, `test_finalize_reviews.py` pins through a real round."""
    db_path = await _make_db(tmp_path, name="appeals_clear")
    state = _state(db_path, appeals=[_penalty()])
    view, asking = await _clear_asked(state, _staging_press(state))
    press = _pressed_after(asking)
    p1, p2 = _refreshers()

    with _manager(), p1, p2:
        await _press(view, "confirm_btn", press)
    await settle_background()

    (payload,) = [
        json.loads(row["payload"]) for row in await change_rows(db_path)
        if row["kind"] == "results.appeals.approve"
    ]
    assert payload["round_id"] == ROUND_ID
    assert panel_closings(press.response.edit_message, asking.edit_original_response) == [
        CLEARING
    ]


@pytest.mark.xfail(strict=True, reason=CLEAR_NOT_YET)
async def test_going_back_keeps_the_corrections(tmp_path):
    """The whole purpose of the question: a steward who pressed Confirm by habit gets their
    work back.

    Round 3's appeals review (division Pro) has one correction staged, and Alex is asked whether
    to clear it. Alex presses "No, go back". The correction stays staged, nothing is approved,
    the confirmation itself reads "↩️ Cancelled. The staged corrections are kept.", its buttons
    gone and no separate message sent (#750), and exactly one cancel line records it, naming the
    review and Alex, with what became of the list and what to do next beneath it."""
    db_path = await _make_db(tmp_path, name="appeals_goback")
    state = _state(db_path, appeals=[_penalty()])
    view, asking = await _clear_asked(state)
    interaction = _interaction()

    p1, p2 = _refreshers()

    with _manager(True), p1, p2:
        await _press(view, "cancel_btn", interaction)
    await settle_background()

    assert len(state.staged_appeals) == 1
    assert _asked(interaction, state) == []
    assert panel_closings(interaction.response.edit_message, asking.edit_original_response) == [
        CLEAR_CANCELLED
    ]
    assert _replied(interaction) == "", "a separate message was sent"
    (line,) = _all_lines(interaction, state)
    _assert_appeals_clear_abandoned(line, "cancelled by Alex (<@77>)")


# ---------------------------------------------------------------------------
# Every refusal is recorded (#482)
#
# The core specification's "The record of what changed": a refusal replies as today and writes
# one line naming the member, what was refused and why. A button names itself and the review it
# belongs to; one pressed after a restart has no review to name.
# ---------------------------------------------------------------------------

_OF_THE_APPEALS_REVIEW = "of the appeals review of round 3 (Pro)"
_APPEALS_RESTARTED = "⚠️ The bot was restarted. Please wait for the appeals prompt to refresh."
_APPEALS_NOT_A_MANAGER = "⛔ Only league managers can interact with the penalty review."
_ENTRY_GONE = "⚠️ That entry no longer exists (the list may have changed)."
_NOTHING_TO_APPROVE = (
    "⚠️ No corrections are staged. Use **No Changes / Confirm** to finalise without corrections."
)
_APPEALS_BUTTONS = ["➕ Add Correction", "No Changes / Confirm", "✅ Approve"]
_APPEALS_CLEAR = "Yes, clear and proceed with no corrections"


def _appeals_refusal(case_id, kind, label, reply, *, restarted=False, manager=True,
                     staged=1, remaining=None):
    return pytest.param(
        kind, label, reply, restarted, manager, staged, remaining,
        id=case_id,
    )


_APPEALS_REFUSALS = [
    *(
        _appeals_refusal(f"restarted-{label}", "review", label, _APPEALS_RESTARTED,
                         restarted=True)
        for label in _APPEALS_BUTTONS
    ),
    *(
        _appeals_refusal(f"not-a-manager-{label}", "review", label, _APPEALS_NOT_A_MANAGER,
                         manager=False)
        for label in [*_APPEALS_BUTTONS, "Remove #1"]
    ),
    _appeals_refusal("not-a-manager-clear", "clear", _APPEALS_CLEAR, _APPEALS_NOT_A_MANAGER,
                     manager=False),
    _appeals_refusal("entry-gone-Remove #1", "review", "Remove #1", _ENTRY_GONE, remaining=0),
    _appeals_refusal("nothing-staged-Approve", "review", "✅ Approve", _NOTHING_TO_APPROVE,
                     staged=0),
]


@pytest.mark.parametrize(
    "kind, label, reply, restarted, manager, staged, remaining", _APPEALS_REFUSALS
)
async def test_every_refused_press_of_the_appeals_review_is_recorded(
    tmp_path, kind, label, reply, restarted, manager, staged, remaining
):
    """Alex presses a button of round 3's appeals review (division Pro, awaiting appeal
    verdicts, one correction staged) — the review itself or the clear confirmation — and is
    refused: after a restart, without the tier, on a Remove whose correction has already gone,
    or approving with nothing staged. The reply is today's, nothing is staged, removed or
    approved, and exactly one line records the refusal, naming the button, the review, Alex and
    the reason.

    After a restart the button exists with no state behind it, and the press must neither raise,
    which shows a league "This interaction failed" and nothing else, nor finalise: a round
    finalised from a half-recovered view would publish whatever the empty state contained. A
    Remove button left over a restart is answered by no view of the review's: the bot's shared
    answer to a press no view answers refuses it (#750, `tests/framework/test_leftover_press.py`)."""
    db_path = await _make_db(tmp_path, name="appeals_refusals")
    state = None if restarted else _state(db_path, appeals=[_penalty()] * staged)
    asking = None
    if kind == "clear":
        view, asking = await _clear_asked(state)
    else:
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
    if state is not None:
        assert len(state.staged_appeals) == (staged if remaining is None else remaining)
    (replied,) = [
        call.args[0] for call in interaction.response.send_message.await_args_list
    ] + [call.args[0] for call in interaction.followup.send.await_args_list]
    assert replied == reply
    if asking is not None:
        # Not Alex's to answer: the confirmation is left as it is, its buttons still there (#750).
        assert panel_closings(
            interaction.response.edit_message, asking.edit_original_response
        ) == []
    reason = reply.split(" ", 1)[1]
    (line,) = [call.args[0] for call in interaction.client.output_router.post_log.await_args_list]
    if restarted:
        assert line.startswith(f"⛔ the “{label}” button"), line
        assert line.endswith(f" refused for Alex (<@77>) — {reason}"), line
    else:
        assert line == (
            f"⛔ the “{label}” button {_OF_THE_APPEALS_REVIEW} refused for Alex (<@77>) — {reason}"
        )


@pytest.mark.parametrize(
    "kind, label",
    [
        *(("review", label) for label in [*_APPEALS_BUTTONS, "Remove #1"]),
        pytest.param(
            "clear", _APPEALS_CLEAR, marks=pytest.mark.xfail(strict=True, reason=CLEAR_NOT_YET)
        ),
    ],
)
async def test_every_appeals_control_refuses_once_the_appeals_are_approved(
    tmp_path, kind, label
):
    """**D3.** Round 3's appeals (division Pro) have been approved and the round is FINAL, but
    the appeals prompt and its clear confirmation, asked for before the approval, are still on
    screen with one correction staged. Alex, a league manager, presses one of their buttons. It is
    refused: nothing is staged, removed, cleared or approved, and exactly one line records the
    refusal, naming the button, the review, Alex and the reason. The clear confirmation is closed
    in place with the refusal's words, its buttons gone (#750)."""
    db_path = await _make_db(tmp_path, name="appeals_approved")
    state = _state(db_path, appeals=[_penalty()])
    if kind == "clear":
        view, asking = await _clear_asked(state)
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
    if kind == "clear":
        (replied,) = panel_closings(
            interaction.response.edit_message, asking.edit_original_response
        )
    else:
        (replied,) = [
            str(call.args[0])
            for call in interaction.response.send_message.await_args_list
            + interaction.followup.send.await_args_list
        ]
    reason = replied.splitlines()[0].split(" ", 1)[1]
    (line,) = [call.args[0] for call in interaction.client.output_router.post_log.await_args_list]
    assert line == (
        f"⛔ the “{label}” button {_OF_THE_APPEALS_REVIEW} refused for Alex (<@77>) — {reason}"
    )


# ---------------------------------------------------------------------------
# Every press is recorded (#482)
#
# The owner's decision "Every press": each press that changes the appeals review writes one line
# in the success form, naming the member, the review and what was removed or cleared.
# ---------------------------------------------------------------------------


def _all_lines(interaction, state) -> list[str]:
    """Every line written, through the press's client or through the review's bot."""
    return [
        call.args[0]
        for call in interaction.client.output_router.post_log.await_args_list
        + state.bot.output_router.post_log.await_args_list
    ]


@pytest.mark.parametrize(
    "kind, label",
    [
        pytest.param("review", "Remove #1", id="remove-correction"),
        pytest.param(
            "clear", _APPEALS_CLEAR, id="clear",
            marks=pytest.mark.xfail(strict=True, reason=CLEAR_NOT_YET),
        ),
    ],
)
async def test_every_press_of_the_appeals_review_writes_one_line(tmp_path, kind, label):
    """Round 3's appeals review (division Pro) has two +5s corrections staged, for drivers 101
    and 102. Alex, a league manager, presses Remove #1, or "Yes, clear and proceed with no
    corrections". Each is a change on the round's lane, which the test runs (#439, C55; #750,
    S2-3). The press does what it does today, and exactly one line records it, naming Alex, the
    button, the review and what was removed or cleared: the change's own line, written once the
    queue runs it, not at the press."""
    db_path = await _make_db(tmp_path, name=f"appeals_press_{kind}")
    state = _state(db_path, appeals=[_penalty(101), _penalty(102)])
    if kind == "clear":
        view, asking = await _clear_asked(state, _staging_press(state))
        interaction = _pressed_after(asking)
        # The review's lines reach the same log channel as the queue's, so a line written at the
        # press would be seen.
        state.router = asking.client.output_router
    else:
        view = AppealsReviewView(state=state)
        interaction = _staging_press(state)
    button = next(item for item in view.children if getattr(item, "label", None) == label)
    p1, p2 = _refreshers()

    def _logged() -> list[str]:
        return [
            "\n".join(part for part in str(sent).splitlines() if part.strip("\u2015"))
            .replace("`<@", "<@").replace(">`", ">")
            for sent in state.bot.log_channel.sent
        ]

    with _manager(True), p1, p2:
        await button.callback(interaction)
        assert not [line for line in _logged() if "+5s" in line], "recorded at the press"
        await run_queue(state.bot)
    await settle_background()

    removed = ["<@101>", "<@102>"] if kind == "clear" else ["<@101>"]
    assert [p.driver_user_id for p in state.staged_appeals] == ([] if kind == "clear" else [102])
    # The clear's approval, which follows it on the queue, writes lines of its own that name no
    # correction.
    (line,) = [line for line in _logged() if "+5s" in line]
    assert not line.startswith(("⛔", "↩️", "⌛")), line
    for fragment in ("Alex (<@77>)", label, "appeals review of round 3 (Pro)", "+5s", *removed):
        assert fragment in line, (fragment, line)


# ---------------------------------------------------------------------------
# The clear confirmation's cancel and lapse are recorded (#482)
# ---------------------------------------------------------------------------

_APPEALS_CLEAR_KEPT = "Nothing was cleared; the staged list stands."


def _assert_appeals_clear_abandoned(line: str, ending: str) -> None:
    """*line* is one cancel or lapse line of the clear confirmation of round 3's appeals review
    (Pro), ending its first line with *ending*, and saying beneath that nothing was cleared and
    what to do next."""
    first, *detail = line.splitlines()
    assert first.startswith(("↩️ ", "⌛ ")), line
    assert "appeals review of round 3 (Pro)" in first, line
    assert first.endswith(ending), line
    assert _APPEALS_CLEAR_KEPT in "\n".join(detail), line
    assert not detail[-1].strip().endswith(_APPEALS_CLEAR_KEPT), f"no next step: {line}"


@pytest.mark.xfail(strict=True, reason=CLEAR_NOT_YET)
async def test_an_appeals_clear_confirmation_left_to_lapse_is_recorded(tmp_path):
    """Round 3's appeals review (division Pro) has one correction staged. Alex presses No
    Changes / Confirm and is asked whether to clear it, then answers nothing until the question
    lapses. The correction stays staged, nothing is approved, the confirmation itself reads
    "⏱️ This confirmation lapsed. Nothing was cleared; the staged list stands. Press “No Changes /
    Confirm” again to clear it.", its buttons gone (#750), and exactly one lapse line records it,
    naming the review and Alex as the one who started it, with what became of the list and what
    to do next beneath it. The confirmation noted itself open on the queue as it was posted,
    naming Alex and the confirmation as its lapse line does, so that a stop while it stood would
    have the next start record the same lapse, "It lapsed when the bot stopped." beneath (#750)."""
    db_path = await _make_db(tmp_path, name="appeals_clear_lapse")
    state = _state(db_path, appeals=[_penalty()])
    asked, interaction = await _clear_asked(state)

    p1, p2 = _refreshers()

    with _manager(True), p1, p2:
        await asked.on_timeout()
    await settle_background()

    assert len(state.staged_appeals) == 1
    assert _asked(interaction, state) == []
    assert panel_closings(interaction.edit_original_response) == [CLEAR_LAPSED]
    (line,) = _all_lines(interaction, state)
    assert line.startswith("⌛ "), line
    _assert_appeals_clear_abandoned(line, "lapsed unconfirmed (started by Alex (<@77>))")
    assert lapses_at_next_start(state.queue.ask) == [f"{line}\n  It lapsed when the bot stopped."]
