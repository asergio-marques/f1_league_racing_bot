"""Tests for penalty_wizard.py structural contracts.

Covers:
- PenaltyReviewState dataclass fields
- AddPenaltyModal fields and constructor
- PenaltyReviewView, AppealsReviewView and ApprovalView button custom_ids
- _AppealsConfirmClearView existence and button styles

`_pen_label` is covered in `test_penalty_wizard_rendering.py`.

Every test that constructs a Modal or a View is ``async def``, and must stay that way.
discord.py 2.5.0 builds a View's ``__stopped`` future in ``View.__init__`` with a bare
``asyncio.get_running_loop()``, so constructing one without a live loop raises
``RuntimeError: no running event loop``. 2.6 onwards wraps that call in ``try/except`` and
falls back to ``None``, which is why these pass as plain ``def`` against a recent discord.py
and fail against an older one — a host installing the library from Debian's apt packages
rather than from ``requirements.txt`` gets 2.5.0 and sees all of them fail at once.

``pytest.ini`` sets ``asyncio_mode = auto``, so an ``async def`` body runs inside a live loop
and satisfies every discord.py 2.x. Pinning the dependency would not do this: the pin governs
what pip installs, not what a system-packaged interpreter imports.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

import discord

from leaguebot.results.services.review.penalty_wizard import (
    _CID_AR_ADD,
    _CID_AR_CONFIRM,
    _CID_AR_APPROVE,
    _CID_ADD,
    _CID_CONFIRM,
    _CID_APPROVE,
)
from leaguebot.results.services.review.penalty_review_views import (
    PenaltyReviewView,
    ApprovalView,
    AddPenaltyModal,
)
from leaguebot.results.services.review.appeals_review_views import AppealsReviewView
from leaguebot.results.services.review.review_state import PenaltyReviewState, StagedPardon
from leaguebot.results.services.review.penalty_service import StagedPenalty
from leaguebot.results.models.points_config import SessionType


# ---------------------------------------------------------------------------
# PenaltyReviewState — dataclass fields
# ---------------------------------------------------------------------------

class TestPenaltyReviewState:
    def _make_state(self) -> PenaltyReviewState:
        return PenaltyReviewState(
            round_id=1,
            division_id=2,
            submission_channel_id=3,
            session_types_present=[],
            db_path=":memory:",
            bot=None,
            queue=MagicMock(), server_config=AsyncMock(return_value=None), router=MagicMock(), attendance=MagicMock(),
        )

    @pytest.mark.parametrize(
        "field, default",
        [
            ("staged", []),
            ("staged_appeals", []),
            ("prompt_message_id", None),
            ("appeals_prompt_message_id", None),
            ("round_number", 0),
            ("division_name", ""),
        ],
        ids=[
            "staged",
            "staged_appeals",
            "prompt_message_id",
            "appeals_prompt_message_id",
            "round_number",
            "division_name",
        ],
    )
    def test_each_field_has_its_default(self, field, default):
        state = self._make_state()
        if default is None:
            assert getattr(state, field) is None
        else:
            assert getattr(state, field) == default

    def test_staged_and_staged_appeals_are_independent(self):
        """Staged and staged_appeals must be separate list instances."""
        state = self._make_state()
        state.staged.append(object())
        assert len(state.staged_appeals) == 0

    def test_two_instances_have_independent_staged_lists(self):
        s1 = self._make_state()
        s2 = self._make_state()
        s1.staged.append(object())
        assert len(s2.staged) == 0


# ---------------------------------------------------------------------------
# AddPenaltyModal — field existence and config
# ---------------------------------------------------------------------------

class TestAddPenaltyModal:
    def _make_modal(self, *, use_appeals_staging: bool = False) -> AddPenaltyModal:
        state = PenaltyReviewState(
            round_id=1,
            division_id=2,
            submission_channel_id=3,
            session_types_present=[SessionType.FEATURE_RACE],
            db_path=":memory:",
            bot=None,
            queue=MagicMock(), server_config=AsyncMock(return_value=None), router=MagicMock(), attendance=MagicMock(),
        )
        return AddPenaltyModal(
            state=state,
            session_type=SessionType.FEATURE_RACE,
            use_appeals_staging=use_appeals_staging,
        )

    @pytest.mark.parametrize(
        "field", ["driver_input", "penalty_input", "description_input", "justification_input"]
    )
    async def test_each_input_is_a_text_input(self, field):
        modal = self._make_modal()
        assert hasattr(modal, field)
        assert isinstance(getattr(modal, field), discord.ui.TextInput)

    @pytest.mark.parametrize("field", ["description_input", "justification_input"])
    async def test_the_text_input_is_required(self, field):
        modal = self._make_modal()
        assert getattr(modal, field).required is True

    @pytest.mark.parametrize("field", ["description_input", "justification_input"])
    async def test_the_text_input_takes_at_most_200_characters(self, field):
        modal = self._make_modal()
        assert getattr(modal, field).max_length == 200

    @pytest.mark.parametrize(
        "use_appeals_staging, word",
        [(False, "Add Penalty"), (True, "Add Correction")],
        ids=["penalty", "appeals"],
    )
    async def test_the_title_names_the_mode(self, use_appeals_staging, word):
        modal = self._make_modal(use_appeals_staging=use_appeals_staging)
        assert word in modal.title

    async def test_session_label_in_title(self):
        modal = self._make_modal()
        assert "Feature Race" in modal.title


def _review_state() -> PenaltyReviewState:
    """Round 1's review (division 2) in submission channel 3, a Feature Race entered and nothing
    staged."""
    return PenaltyReviewState(
        round_id=1,
        division_id=2,
        submission_channel_id=3,
        session_types_present=[SessionType.FEATURE_RACE],
        db_path=":memory:",
        bot=None,
        queue=MagicMock(), server_config=AsyncMock(return_value=None), router=MagicMock(), attendance=MagicMock(),
    )


# ---------------------------------------------------------------------------
# PenaltyReviewView — custom_ids
# ---------------------------------------------------------------------------

class TestPenaltyReviewView:
    @pytest.mark.parametrize(
        "cid", [_CID_ADD, _CID_CONFIRM, _CID_APPROVE], ids=["add", "confirm", "approve"]
    )
    async def test_has_each_button(self, cid):
        view = PenaltyReviewView(state=_review_state())
        cids = {item.custom_id for item in view.children if isinstance(item, discord.ui.Button)}
        assert cid in cids


# ---------------------------------------------------------------------------
# AppealsReviewView — custom_ids
# ---------------------------------------------------------------------------

class TestAppealsReviewView:
    def _button_cids(self, view: AppealsReviewView) -> set[str]:
        return {
            item.custom_id
            for item in view.children
            if isinstance(item, discord.ui.Button) and item.custom_id
        }

    @pytest.mark.parametrize(
        "cid",
        [_CID_AR_ADD, _CID_AR_CONFIRM, _CID_AR_APPROVE],
        ids=["add", "confirm", "approve"],
    )
    async def test_has_each_ar_button(self, cid):
        view = AppealsReviewView(state=_review_state())
        assert cid in self._button_cids(view)

    @pytest.mark.parametrize(
        "staged_appeals, disabled",
        [
            ([], True),
            (
                [
                    StagedPenalty(
                        driver_user_id=99,
                        session_type=SessionType.FEATURE_RACE,
                        penalty_type="TIME",
                        penalty_seconds=5,
                    )
                ],
                False,
            ),
        ],
        ids=["nothing-staged", "a-correction-staged"],
    )
    async def test_approve_is_enabled_only_with_a_correction_staged(
        self, staged_appeals, disabled
    ):
        state = PenaltyReviewState(
            round_id=1,
            division_id=2,
            submission_channel_id=3,
            session_types_present=[SessionType.FEATURE_RACE],
            db_path=":memory:",
            bot=None,
            queue=MagicMock(), server_config=AsyncMock(return_value=None), router=MagicMock(), attendance=MagicMock(),
        )
        state.staged_appeals.extend(staged_appeals)
        view = AppealsReviewView(state=state)
        approve_btn = next(
            item for item in view.children
            if isinstance(item, discord.ui.Button) and item.custom_id == _CID_AR_APPROVE
        )
        assert approve_btn.disabled is disabled

    async def test_dynamic_remove_buttons_added_per_entry(self):
        state = PenaltyReviewState(
            round_id=1,
            division_id=2,
            submission_channel_id=3,
            session_types_present=[SessionType.FEATURE_RACE],
            db_path=":memory:",
            bot=None,
            queue=MagicMock(), server_config=AsyncMock(return_value=None), router=MagicMock(), attendance=MagicMock(),
        )
        state.staged_appeals.append(
            StagedPenalty(driver_user_id=1, session_type=SessionType.FEATURE_RACE, penalty_type="TIME", penalty_seconds=5)
        )
        state.staged_appeals.append(
            StagedPenalty(driver_user_id=2, session_type=SessionType.FEATURE_RACE, penalty_type="DSQ", penalty_seconds=None)
        )
        view = AppealsReviewView(state=state)
        remove_btns = [
            item for item in view.children
            if isinstance(item, discord.ui.Button)
            and item.custom_id is not None
            and item.custom_id.startswith("ar_remove_")
        ]
        assert len(remove_btns) == 2

    async def test_timeout_is_none(self):
        """Persistent views must have timeout=None."""
        view = AppealsReviewView(state=_review_state())
        assert view.timeout is None


# ---------------------------------------------------------------------------
# ApprovalView
# ---------------------------------------------------------------------------

class TestApprovalView:
    async def test_timeout_is_none(self):
        view = ApprovalView(state=_review_state())
        assert view.timeout is None


# ---------------------------------------------------------------------------
# Every button an old review message can carry is answered after a restart (#623, #750)
# ---------------------------------------------------------------------------

def _crowded_state(*, penalties=0, pardons=0, corrections=0) -> PenaltyReviewState:
    """A review state holding as many entries as a prompt has room to show a Remove button for."""
    state = _review_state()
    penalty = StagedPenalty(
        driver_user_id=2, session_type=SessionType.FEATURE_RACE, penalty_type="DSQ", penalty_seconds=None
    )
    state.staged = [penalty] * penalties
    state.staged_appeals = [penalty] * corrections
    state.staged_pardons = [
        StagedPardon(
            driver_user_id=2 + n, driver_profile_id=31 + n, attendance_id=41 + n,
            pardon_type="ABSENT", justification="Ill", grantor_id=77,
        )
        for n in range(pardons)
    ]
    return state


_STATIC_VIEWS_GO = (
    "#750: the bot still registers results' static review views at start-up, which answer an "
    "old message's fixed buttons with 'The bot was restarted' rather than the shared fallback"
)


@pytest.mark.parametrize(
    "view_type, state",
    [
        pytest.param(
            PenaltyReviewView, _crowded_state(penalties=20), id="penalty-prompt-penalties",
            marks=pytest.mark.xfail(strict=True, reason=_STATIC_VIEWS_GO),
        ),
        pytest.param(
            PenaltyReviewView, _crowded_state(pardons=20), id="penalty-prompt-pardons",
            marks=pytest.mark.xfail(strict=True, reason=_STATIC_VIEWS_GO),
        ),
        pytest.param(
            ApprovalView, _crowded_state(penalties=1), id="approval-message",
            marks=pytest.mark.xfail(strict=True, reason=_STATIC_VIEWS_GO),
        ),
        pytest.param(
            AppealsReviewView, _crowded_state(corrections=20), id="appeals-prompt",
            marks=pytest.mark.xfail(strict=True, reason=_STATIC_VIEWS_GO),
        ),
    ],
)
async def test_every_button_an_old_review_message_can_carry_is_answered_after_a_restart(
    tmp_path, monkeypatch, view_type, state
):
    """A penalty prompt, an approval message or an appeals prompt standing over a restart keeps
    every button on screen, and no view the bot registers at start-up answers one: every button
    such a message can show, its fixed buttons and each Remove of twenty entries alike, goes to
    the bot's shared answer for a press no view answers, which refuses it privately with "⛔ This
    is no longer in use. Nothing was changed." and records it (#750), rather than to a stand-in of
    results' own saying the bot was restarted, or to nothing, which would leave the manager "This
    interaction failed" and the log nothing. The bot is built as the entry point builds it, with
    every view it registers at start-up."""
    import asyncio
    from datetime import datetime, timezone

    from leaguebot.framework.utils import background, leftover_press
    from tests.support.change_queue import built_bot

    pressed = [
        item.custom_id
        for item in view_type(state).children
        if isinstance(item, discord.ui.Button) and item.custom_id is not None
    ]
    assert pressed, "the message carries no button, so the check proves nothing"
    fallback = AsyncMock()
    monkeypatch.setattr(leftover_press, "answer_leftover_press", fallback)
    bot = await built_bot(tmp_path, now=datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc))

    for custom_id in pressed:
        press = MagicMock()
        press.message.id = 900
        bot._connection._view_store.dispatch_view(
            discord.ComponentType.button.value, custom_id, press
        )
    for _ in range(5):
        await asyncio.sleep(0)
        if background._running:
            await asyncio.gather(*list(background._running))

    assert fallback.await_count == len(pressed)
