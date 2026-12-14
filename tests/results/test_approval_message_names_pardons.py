"""The approval message names the attendance pardons its Approve grants.

Issue #403. The review prompt's **✅ Approve** stays greyed out until a penalty is staged, so a
round whose review holds only attendance pardons is committed through **No Penalties / Confirm**
and the approval message that button posts. That message was built from the staged penalties
alone. Both ways to it arrive with none — the button only when nothing is staged, its
confirmation only after clearing the list — so it always read "No penalties staged" and named no
pardon, while its Approve granted every one. The attendance specification has the pardons shown
together with the staged penalties; the prompt showed them, and the last message a manager reads
before committing did not.

**An amendment reaches it the same way.** Its report stage is the same screen, reloaded with the
pardons the round already carries, and an amendment whose sessions carry no report goes on
through the same button.

**The justification stays out of it.** It is for the log channel alone, the prompt does not show
it, and the approval message is posted to the same channel.

The texts are read here from the messages as posted, against the production schema, with the
real currency check behind each button.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review.penalty_service import StagedPenalty
from leaguebot.results.services.review.penalty_review_views import (
    PenaltyReviewView,
    _show_approval_step,
)
from leaguebot.results.services.review.review_state import PenaltyReviewState, StagedPardon
from leaguebot.utils.messages import DISCORD_MESSAGE_LIMIT
from tests.support.review_league import WarningAttendance, attendance_after_review_of
from tests.support.change_queue import (
    attach_queue,
    in_a_job,
    league_double,
    member_interaction,
    run_queue,
)

SERVER_ID = 14403
SEASON_ID = 1
DIVISION_ID = 11
ROUND_ID = 21
CHANNEL_ID = 700
PROMPT_ID = 880001
PRESSED_AT = datetime(2026, 2, 1, 20, 0, tzinfo=timezone.utc)

#: Attendance's warning of the sanctions approving applies, as the hook would draw it.
WARNING = [
    "**Attendance limits reached on approval (1):**",
    "• <@4001> — 7 points, limit 6: approving moves them to Reserve.",
]


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


async def _make_db(
    tmp_path, *, round_status: str = "AWAITING_REPORT_VERDICTS", closed: int = 0
) -> str:
    db_path = os.path.join(str(tmp_path), "approval_pardons.db")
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
            "VALUES (?, ?, '2026-02-01T00:00:00+00:00', 1, 1, 0, ?, ?)",
            (ROUND_ID, CHANNEL_ID, PROMPT_ID, closed),
        )
        await db.commit()
    return db_path


def _pardons() -> list[StagedPardon]:
    return [
        StagedPardon(
            driver_user_id=4001, driver_profile_id=31, attendance_id=41,
            pardon_type="ABSENT", justification="Hospital visit", grantor_id=77,
        ),
        StagedPardon(
            driver_user_id=4002, driver_profile_id=32, attendance_id=42,
            pardon_type="NO_RSVP", justification="Travelling abroad", grantor_id=77,
        ),
    ]


def _penalty() -> StagedPenalty:
    return StagedPenalty(
        driver_user_id=4003, session_type=SessionType.FEATURE_RACE,
        penalty_type="TIME", penalty_seconds=5,
    )


def _bot(db_path: str):
    """The review's bot, carrying a real change queue on *db_path* and the league's log channel:
    No Penalties / Confirm and the clear's confirmation ask the queue for the approval message
    (#439, slice 6b, C55–C56), which the tests run."""
    bot = league_double(db_path)
    attach_queue(bot, db_path, now=PRESSED_AT)
    return bot


def _state(db_path: str, *, pardons: list[StagedPardon] | None = None) -> PenaltyReviewState:
    bot = _bot(db_path)
    state = PenaltyReviewState(
        round_id=ROUND_ID,
        division_id=DIVISION_ID,
        submission_channel_id=CHANNEL_ID,
        session_types_present=[SessionType.FEATURE_RACE],
        db_path=db_path,
        bot=bot,
        queue=bot.change_queue, server_config=bot.config_service.get_server_config, router=bot.output_router, attendance=attendance_after_review_of(db_path),
        staged_pardons=pardons or [],
        round_number=3,
        division_name="Pro",
    )
    state.prompt_message_id = PROMPT_ID
    return state


class _Channel:
    """The submission channel, keeping the text of every message the review posts to it."""

    def __init__(self) -> None:
        self.sent: list[str] = []
        self.views: list[object] = []

    async def send(self, content=None, *, view=None, **_kwargs):
        self.sent.append(content)
        self.views.append(view)
        message = MagicMock()
        message.id = 990000 + len(self.sent)
        return message

    async def fetch_message(self, message_id):
        message = MagicMock()
        message.delete = AsyncMock()
        return message


def _in_channel(state: PenaltyReviewState) -> _Channel:
    channel = _Channel()
    found = state.bot.get_channel.side_effect
    state.bot.get_channel = MagicMock(
        side_effect=lambda cid: channel if cid == CHANNEL_ID else found(cid)
    )
    return channel


def _interaction(state: PenaltyReviewState) -> MagicMock:
    """A press by the league manager Alex (77) in the submission channel, on the review's bot."""
    user = MagicMock()
    user.id = 77
    user.display_name = "Alex"
    user.mention = "<@77>"
    user.bot = False
    interaction = member_interaction(state.bot, user=user)
    interaction.channel_id = CHANNEL_ID
    return interaction


def _a_league_manager():
    return patch(
        "leaguebot.results.services.review.penalty_wizard._is_league_manager", new=AsyncMock(return_value=True)
    )


def _names_both_pardons(message: str) -> bool:
    """The message lists both staged pardons by their labels, an Absence and a No-RSVP, and
    neither by its code (#708)."""
    return (
        "**Staged Attendance Pardons (2):**" in message
        and "<@4001> — **Absence**" in message
        and "<@4002> — **No-RSVP**" in message
        and "ABSENT" not in message
        and "NO_RSVP" not in message
    )


# ---------------------------------------------------------------------------
# The message
# ---------------------------------------------------------------------------


async def test_the_approval_message_lists_the_staged_pardons(tmp_path):
    """**It said nothing was staged, and granted two pardons.**"""
    state = _state(await _make_db(tmp_path), pardons=_pardons())
    channel = _in_channel(state)

    with in_a_job():
        await _show_approval_step(MagicMock(), state)

    (message,) = channel.sent
    assert "No penalties staged" in message
    assert _names_both_pardons(message)
    assert "pardons granted" in message



async def _test_drivers(db_path: str, names: dict[int, str]) -> None:
    """Profiles test mode created for *names*' accounts, each carrying its test name."""
    async with get_connection(db_path) as db:
        for uid, name in names.items():
            await db.execute(
                "INSERT INTO driver_profiles (discord_user_id, current_state, "
                "is_test_driver, test_display_name) VALUES (?, 'ACTIVE', 1, ?)",
                (str(uid), name),
            )
        await db.commit()


@pytest.mark.parametrize("penalty", [False, True], ids=["pardons-only", "penalty-and-pardons"])
async def test_the_approval_message_names_a_test_driver_beside_the_mention(tmp_path, penalty):
    """A driver test mode created has no Discord account, so a mention alone shows as an unknown
    user. The question names one by its test name beside the mention, among the penalties and
    the pardons alike, and a real driver by mention alone (#706)."""
    db_path = await _make_db(tmp_path)
    await _test_drivers(db_path, {4001: "Test Lewis", 4003: "Test Max"})
    state = _state(db_path, pardons=_pardons())
    if penalty:
        state.staged.append(_penalty())
    channel = _in_channel(state)

    with in_a_job():
        await _show_approval_step(MagicMock(), state)

    (message,) = channel.sent
    lines = [line.strip() for line in message.split("\n")]
    assert "• <@4001> (Test Lewis) — **Absence**" in lines
    assert "• <@4002> — **No-RSVP**" in lines
    assert ("1. <@4003> (Test Max) | Race | **+5s**" in lines) is penalty

async def test_the_approval_message_withholds_a_pardons_justification(tmp_path):
    """The justification is for the log channel alone, and this message is posted in the open."""
    state = _state(await _make_db(tmp_path), pardons=_pardons())
    channel = _in_channel(state)

    with in_a_job():
        await _show_approval_step(MagicMock(), state)

    (message,) = channel.sent
    assert "Hospital visit" not in message
    assert "Travelling abroad" not in message


async def test_the_approval_message_with_nothing_staged_names_no_pardon_and_does_not_finalise(
    tmp_path,
):
    """Approving it opens the appeals; the round is final only once they are approved."""
    state = _state(await _make_db(tmp_path))
    channel = _in_channel(state)

    with in_a_job():
        await _show_approval_step(MagicMock(), state)

    (message,) = channel.sent
    assert "No penalties staged" in message
    assert "Attendance Pardons" not in message
    assert "appeals" in message
    assert "finali" not in message.lower()


LATER_ROUND_ID = 22


async def _a_later_round_final(db_path: str) -> None:
    """Round 4 of the division, after the round under review, is already final, as it is where
    an earlier round is reviewed out of order once later rounds are approved."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, "
            "status) VALUES (?, ?, 4, '2026-02-08T18:00:00+00:00', 'NORMAL', 'FINAL')",
            (LATER_ROUND_ID, DIVISION_ID),
        )
        await db.commit()


@pytest.mark.parametrize(
    "penalty, pardons, later_round_final",
    [(True, True, False), (False, True, False), (False, False, False), (True, True, True)],
    ids=["penalties-staged", "only-pardons", "nothing-staged", "out-of-order"],
)
async def test_the_approval_question_warns_of_each_sanction_approving_applies(
    tmp_path, penalty, pardons, later_round_final
):
    """Its Approve commits the round, so it names each driver approving moves to Reserve or sacks
    (#722), whatever is staged, asking attendance with the round under review as the subject, the
    division's latest approved round as the latest, a later round already final where one is,
    and the pardons staged on it."""
    db_path = await _make_db(tmp_path)
    if later_round_final:
        await _a_later_round_final(db_path)
    state = _state(db_path, pardons=_pardons() if pardons else None)
    if penalty:
        state.staged.append(_penalty())
    state.attendance = WarningAttendance(db_path, WARNING)
    channel = _in_channel(state)

    with in_a_job():
        await _show_approval_step(MagicMock(), state)

    (message,) = channel.sent
    assert "\n".join(WARNING) in message
    assert state.attendance.asked == [{
        "division_id": DIVISION_ID, "subject_round_id": ROUND_ID,
        "latest_round_id": LATER_ROUND_ID if later_round_final else ROUND_ID,
        "mode": "review", "pardons": state.staged_pardons,
    }]


async def test_an_amendment_s_approval_question_carries_no_warning(tmp_path):
    """An amendment's report stage sanctions nobody: its last stage applies the sanctions and
    warns of them (#722)."""
    db_path = await _make_db(tmp_path, round_status="FINAL", closed=1)
    state = _state(db_path, pardons=_pardons())
    state.is_amendment = True
    state.attendance = WarningAttendance(db_path, WARNING)
    channel = _in_channel(state)

    with in_a_job():
        await _show_approval_step(MagicMock(), state)

    (message,) = channel.sent
    assert WARNING[0] not in message


async def test_an_approval_question_too_long_for_one_message_is_split_posting_every_line(tmp_path):
    """Eighty staged penalties and forty drivers warned of make a question several messages long.
    It is posted in as many parts as it needs (#722), each within Discord's limit, every line
    whole and in order, its buttons on the last part, and every part's id kept so that the next
    staging withdraws the whole question. Each line names the session as the round names it, a
    normal round's race "Race" (#720)."""
    db_path = await _make_db(tmp_path)
    state = _state(db_path)
    state.staged.extend(
        StagedPenalty(
            driver_user_id=5000 + n, session_type=SessionType.FEATURE_RACE,
            penalty_type="TIME", penalty_seconds=5,
        )
        for n in range(1, 81)
    )
    warning = [
        "**Attendance limits reached on approval (40):**",
        *(
            f"• <@{5000 + n}> — 7 points, limit 6: approving moves them to Reserve."
            for n in range(1, 41)
        ),
    ]
    state.attendance = WarningAttendance(db_path, warning)
    channel = _in_channel(state)

    with in_a_job():
        await _show_approval_step(MagicMock(), state)

    assert len(channel.sent) > 1
    assert all(len(text) <= DISCORD_MESSAGE_LIMIT for text in channel.sent)
    posted = [line.strip() for text in channel.sent for line in text.split("\n")]
    expected = [f"{n}. <@{5000 + n}> | Race | **+5s**" for n in range(1, 81)] + warning
    at = [posted.index(line) for line in expected]
    assert at == sorted(at)
    assert [view is not None for view in channel.views] == (
        [False] * (len(channel.sent) - 1) + [True]
    )
    ids = [990000 + n for n in range(1, len(channel.sent) + 1)]
    assert state.approval_message_ids == ids
    assert state.approval_message_id == ids[-1]


# ---------------------------------------------------------------------------
# The ways to it
# ---------------------------------------------------------------------------


async def test_no_penalties_confirm_with_only_pardons_staged_names_them(tmp_path):
    """The issue's reproduction. **✅ Approve** on the prompt is greyed out with only pardons
    staged, so this button is the one the manager has."""
    state = _state(await _make_db(tmp_path), pardons=_pardons())
    channel = _in_channel(state)
    view = PenaltyReviewView(state)
    assert next(c for c in view.children if c.custom_id == "pw_approve").disabled

    with _a_league_manager():
        await type(view).no_penalties_btn(view, _interaction(state), MagicMock())
        await run_queue(state.bot)

    (message,) = channel.sent
    assert _names_both_pardons(message)


async def test_clearing_the_penalties_keeps_the_pardons_on_the_approval_message(tmp_path):
    """Confirming the clear discards the penalties and nothing else, and the message says so.
    The clear confirmation is the one Alex is answered with on pressing No Penalties / Confirm
    (#750)."""
    state = _state(await _make_db(tmp_path), pardons=_pardons())
    state.staged.append(_penalty())
    channel = _in_channel(state)
    asking = _interaction(state)
    with _a_league_manager():
        review = PenaltyReviewView(state)
        await type(review).no_penalties_btn(review, asking, MagicMock())
    view = asking.response.send_message.await_args.kwargs["view"]

    with _a_league_manager(), patch(
        "leaguebot.results.services.review.penalty_review_views._refresh_prompt", new=AsyncMock()
    ):
        await type(view).confirm_btn(view, _interaction(state), MagicMock())
        await run_queue(state.bot)

    assert state.staged == []
    (message,) = channel.sent
    assert "No penalties staged" in message
    assert "<@4003>" not in message
    assert _names_both_pardons(message)


async def test_an_amendments_approval_message_lists_the_pardons_it_reopened(tmp_path):
    """An amendment's report stage shows back the pardons the round carries, and approving it
    settles them. With no report among the amended sessions, this is the way on."""
    state = _state(await _make_db(tmp_path, round_status="FINAL", closed=1), pardons=_pardons())
    state.is_amendment = True
    channel = _in_channel(state)
    view = PenaltyReviewView(state)

    with _a_league_manager():
        await type(view).no_penalties_btn(view, _interaction(state), MagicMock())
        await run_queue(state.bot)

    (message,) = channel.sent
    assert _names_both_pardons(message)
    assert "appeals" in message
