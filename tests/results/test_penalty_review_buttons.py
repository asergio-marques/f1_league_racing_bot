"""The penalty review's buttons — the five a league manager presses to finish a round.

Issue #208. `penalty_wizard.py`'s rendering and permission gate are covered elsewhere; this file
takes the buttons themselves, which are the only way a round leaves the penalty pass.

**A button left over a restart is answered by no view of the review's.** The view's `state` —
the staged penalties, the round context — is in memory and does not outlive the process, so no
view is registered at start-up for an old prompt: every one of its buttons reaches the bot's
shared answer to a press no view answers, which refuses and records it (#750,
`test_penalty_wizard.py`), and the reopened review deletes the old prompt.

**Every button re-checks the permission** for the same reason the panel does: a review channel
is visible to both league tiers, and the buttons never disappear.

**Approving with nothing staged is refused, and pointed at the other button.** The two are
genuinely different acts — approving a round *with* penalties, and finalising one that has none
— and a manager pressing Approve on an empty list has almost certainly meant the other. Letting
it through would finalise the round by a path that expects penalties to apply.

**Every control that changes the review first asks whether it is still the round's current one**
(#402). The review outlives the stage it was built for — through a resubmission, through the
appeals stage, while an approval is still being applied — and a control pressed then must say
why it cannot act and change nothing. The check itself is tested against the database in
`test_review_moves_on.py`; here it is stubbed, and
`test_every_control_refuses_once_the_review_has_moved_on` drives every control that asks it.

**Clearing a staged list asks first, and says how many.** The list is an evening's work and
discarding it cannot be undone; the count is what makes the warning real rather than
boilerplate. `test_confirming_the_clear_discards_the_staged_list` and its cancel counterpart sit
either side.
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

import leaguebot.results.services.review.penalty_review_views as penalty_review_views
import leaguebot.results.services.review.penalty_wizard as pw
import leaguebot.results.services.review.review_state as review_state
from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.core.models.season import SeasonStatus
from leaguebot.core.services.seasons import season_service
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review.penalty_service import StagedPenalty
from leaguebot.results.services.review.penalty_review_views import (
    AddPenaltyModal,
    ApprovalView,
    PenaltyReviewView,
)
from leaguebot.results.services.review.review_state import PenaltyReviewState
from tests.support.review_forms import ROUND_DRIVERS, member_cache_guild, seed_round_results
from tests.support.change_queue import (
    acknowledgement,
    attach_queue,
    league_double,
    member_interaction,
    panel_closings,
    run_queue,
    in_a_job,
    lapses_at_next_start,
    seed_server,
    settle_background,
    updated_reply,
)

SERVER_ID = 12208
#: When Alex presses, where a press asks the change queue (#439, slice 6b).
PRESSED_AT = datetime(2026, 2, 1, 20, 0, tzinfo=timezone.utc)
ROUND_ID = 5
DIVISION_ID = 11
DRIVER = 4001

#: What the clear confirmation reads once Alex presses its act or "Keep it", the bot's shared
#: confirm-or-keep lines (#830), or leaves it to lapse.
CLEAR_CONFIRMED = "✅ Confirmed. The outcome follows."
CLEAR_KEPT = "↩️ Kept. Nothing was done from this confirmation."
CLEAR_LAPSED = (
    "⏱️ This confirmation lapsed. Nothing was done from it. "
    "Press “No Penalties / Confirm” again if it is still needed."
)

#: Every button on the review, by attribute name.
BUTTONS = [
    "add_penalty_btn",
    "no_penalties_btn",
    "approve_btn",
    "resubmit_btn",
    "pardon_btn",
]


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


def _penalty(seconds: int = 5) -> StagedPenalty:
    return StagedPenalty(
        driver_user_id=DRIVER,
        session_type=SessionType.FEATURE_RACE,
        penalty_type="TIME",
        penalty_seconds=seconds,
    )


def _state(*, staged=()) -> PenaltyReviewState:
    """A review state whose bot answers the permission gate.

    `_is_league_manager` awaits `config_service.get_server_config` before consulting
    `is_league_manager`, so a bare `MagicMock` bot fails on the await rather than on the
    permission — which would test the wrong thing even where it happened to pass.
    """
    bot = MagicMock()
    # A one-shot panel notes itself open and ended through the queue (#750).
    bot.change_queue.ask = AsyncMock()
    bot.config_service = MagicMock()
    bot.config_service.get_league_server_id = AsyncMock(return_value=SERVER_ID)
    bot.config_service.get_server_config = AsyncMock(return_value=MagicMock())

    state = PenaltyReviewState(
        round_id=ROUND_ID,
        division_id=DIVISION_ID,
        submission_channel_id=1,
        session_types_present=[SessionType.FEATURE_RACE],
        db_path=":memory:",
        bot=bot,
        queue=bot.change_queue, server_config=bot.config_service.get_server_config, router=bot.output_router, attendance=MagicMock(sanction_warnings=AsyncMock(return_value=[])),
    )
    state.round_number = 3
    state.division_name = "Division 1"
    state.staged = list(staged)
    return state


def _interaction():
    """A press by the league manager Alex (id 77), answering as Discord's does — not done until
    it replies, defers or opens a form — and connected to a log channel of its own."""
    answered = {"done": False}

    async def _answer(*_args, **_kwargs):
        answered["done"] = True

    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.user = MagicMock(spec=discord.Member)
    interaction.user.id = 77
    interaction.user.display_name = "Alex"
    interaction.client = MagicMock()
    interaction.client.output_router = MagicMock()
    interaction.client.output_router.post_log = AsyncMock(return_value=None)
    interaction.response = MagicMock()
    interaction.response.is_done = MagicMock(side_effect=lambda: answered["done"])
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.send_modal = AsyncMock(side_effect=_answer)
    interaction.response.defer = AsyncMock(side_effect=_answer)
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


def _replied(interaction) -> str:
    return "\n".join(
        str(call.args[0])
        for call in interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
        if call.args
    )


async def _on_the_queue(state: PenaltyReviewState, tmp_path) -> MagicMock:
    """A press by the league manager Alex (77) in the review's submission channel, the review's
    bot carrying a real change queue on a database of its own and the league's log channel.
    Clearing, removing, Make Changes and No Penalties / Confirm ask the queue to stage their
    change or post the approval message (#439, slice 6b, C55–C56), which the tests run."""
    db_path = os.path.join(str(tmp_path), "review.db")
    await run_migrations(db_path)
    await seed_server(db_path)
    bot = league_double(db_path)
    attach_queue(bot, db_path, now=PRESSED_AT)
    state.bot = bot
    state.queue = bot.change_queue
    state.db_path = db_path
    user = MagicMock(spec=discord.Member)
    user.id = 77
    user.display_name = "Alex"
    user.mention = "<@77>"
    user.bot = False
    interaction = member_interaction(bot, user=user)
    interaction.channel_id = state.submission_channel_id
    # The submission channel can be reached, as the approval question's change checks (a test
    # that is about it not being reached says so with `_in_channel`).
    _in_channel(state, MagicMock())
    return interaction


def _in_channel(state: PenaltyReviewState, channel) -> None:
    """The review's submission channel answers with *channel* (None: it cannot be reached); every
    other channel is the league's as the bot double has it."""
    found, fetched = state.bot.get_channel.side_effect, state.bot.fetch_channel.side_effect
    own = state.submission_channel_id

    async def _fetch(cid):
        if cid != own:
            return await fetched(cid) if callable(fetched) else fetched
        if channel is None:
            raise discord.NotFound(MagicMock(status=404), "Unknown Channel")
        return channel

    state.bot.get_channel = MagicMock(side_effect=lambda cid: channel if cid == own else found(cid))
    state.bot.fetch_channel = AsyncMock(side_effect=_fetch)
    # The approval message's withdrawal is the shared delete step (#439, C54), which finds the
    # channel through the league's server, so the server answers as the bot double does.
    state.bot.get_guild = MagicMock(return_value=MagicMock(get_channel=state.bot.get_channel))


def _answered(interaction) -> str:
    """Everything Alex was answered: the acknowledgement, its updates and any follow-ups."""
    return "\n".join(
        part for part in (acknowledgement(interaction), updated_reply(interaction)) if part
    )


def _lines(interaction) -> list[str]:
    """The lines written to the log channel, as the router writes them: the mentions it wraps in
    backticks unwrapped and the rule closing each entry dropped."""
    lines = []
    for sent in interaction.client.log_channel.sent:
        kept = [part for part in str(sent).splitlines() if part.strip("―")]
        lines.append("\n".join(kept).replace("`<@", "<@").replace(">`", ">"))
    return [line for line in lines if line]


@pytest.fixture(autouse=True)
def _permitted(monkeypatch):
    """Permit by default; the refusal is exercised explicitly where it is the subject."""
    monkeypatch.setattr(pw, "is_league_manager", lambda config, member: True)


@pytest.fixture(autouse=True)
def _current(monkeypatch):
    """Every review is current by default; its moving on is exercised explicitly (#402).

    The real check reads the round from the database, which a state on `:memory:` does not have.
    """
    monkeypatch.setattr(pw, "_review_moved_on", AsyncMock(return_value=None))
    monkeypatch.setattr(review_state, "_review_moved_on", AsyncMock(return_value=None))
    monkeypatch.setattr(penalty_review_views, "_review_moved_on", AsyncMock(return_value=None))


def _approval_step():
    return patch("leaguebot.results.services.review.penalty_review_views._show_approval_step", new=AsyncMock(return_value=None))


async def _press(view, name: str, interaction):
    await getattr(type(view), name)(view, interaction, MagicMock())


async def _clear_asked(state: PenaltyReviewState, interaction):
    """Alex presses No Penalties / Confirm on round 3's review, *state*'s penalties staged, through
    *interaction*: gives the clear confirmation posted in answer, as the review builds it."""
    with _approval_step():
        await _press(PenaltyReviewView(state), "no_penalties_btn", interaction)
    return interaction.response.send_message.await_args.kwargs["view"]


# ---------------------------------------------------------------------------
# The permission gate
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("button", BUTTONS)
async def test_every_button_refuses_somebody_without_the_tier(monkeypatch, button):
    """A review channel is visible to both league tiers and the buttons never disappear,
    so each press is checked rather than the panel's posting being trusted."""
    monkeypatch.setattr(pw, "is_league_manager", lambda config, member: False)
    view = PenaltyReviewView(_state(staged=[_penalty()]))
    interaction = _interaction()

    with _approval_step():
        await _press(view, button, interaction)

    assert "Only league managers" in _replied(interaction)


# ---------------------------------------------------------------------------
# Add penalty
# ---------------------------------------------------------------------------


async def test_add_penalty_opens_its_form_at_once_with_the_round_s_sessions_and_drivers(tmp_path):
    """Round 3 (Division 1) is a normal round: Zoe and Marco qualified, Marco and Bea raced. Alex
    presses ➕ Add Penalty on its penalty review. The press is answered with the Add Penalty form
    itself, titled "Add Penalty", with no panel asking for the session first and no message
    (#720). Its five fields are, in order, the session, a list reading Qualifying and Race; the
    driver, a list reading Bea, Marco and Zoe, in name order, each valued by their user id; then the
    value, the description and the justification. The driver names are read from the server's
    member cache, and nobody is fetched from Discord."""
    db_path = os.path.join(str(tmp_path), "add_penalty_press.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status) "
            "VALUES (1, 1, '2026-01-01', 'ACTIVE')"
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (?, 1, 'Division 1', 1, 555)",
            (DIVISION_ID,),
        )
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, scheduled_at, status) "
            "VALUES (?, ?, 3, 'NORMAL', '2026-02-01T18:00:00+00:00', 'AWAITING_REPORT_VERDICTS')",
            (ROUND_ID, DIVISION_ID),
        )
        await db.commit()
    await seed_round_results(db_path, ROUND_ID, DIVISION_ID)
    state = _state()
    state.db_path = db_path
    state.session_types_present = [SessionType.FEATURE_QUALIFYING, SessionType.FEATURE_RACE]
    interaction = _interaction()
    interaction.guild = member_cache_guild()

    await _press(PenaltyReviewView(state), "add_penalty_btn", interaction)

    (form,) = [call.args[0] for call in interaction.response.send_modal.await_args_list]
    assert isinstance(form, AddPenaltyModal)
    assert form.title == "Add Penalty"
    assert not form.use_appeals_staging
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


# ---------------------------------------------------------------------------
# No penalties / confirm
# ---------------------------------------------------------------------------


async def test_an_empty_list_goes_straight_to_approval(tmp_path):
    """Nothing to discard, so nothing to confirm — asking would be a confirmation with no
    consequence, which is how confirmations stop being read."""
    state = _state(staged=[])
    view = PenaltyReviewView(state)
    interaction = await _on_the_queue(state, tmp_path)

    with _approval_step() as approval:
        await _press(view, "no_penalties_btn", interaction)
        await run_queue(state.bot)

    approval.assert_awaited_once()


async def test_a_staged_list_is_confirmed_before_it_is_cleared():
    """It is an evening's work and discarding it cannot be undone. The confirmation says how
    many would be discarded: the count is what makes the warning real rather than
    boilerplate."""
    view = PenaltyReviewView(_state(staged=[_penalty(), _penalty(10)]))
    interaction = _interaction()

    with _approval_step() as approval:
        await _press(view, "no_penalties_btn", interaction)

    approval.assert_not_awaited()
    assert interaction.response.send_message.await_args.kwargs["view"] is not None
    assert "**2**" in _replied(interaction)


async def test_the_confirmation_says_what_will_happen_to_the_round():
    """The question names the act's button and Keep it, and says that pressing the act discards
    the staged penalties and that the approval question follows, word for word: clearing does
    not finalise the round, which only the approval question's Approve does (#783)."""
    view = PenaltyReviewView(_state(staged=[_penalty()]))
    interaction = _interaction()

    await _press(view, "no_penalties_btn", interaction)

    assert _replied(interaction) == (
        "⚠️ You have **1** staged penalty(ies). "
        "Pressing **🗑️ Clear and proceed with no penalties** will discard all of them; "
        "the approval question follows. **Keep it** leaves them staged."
    )


# ---------------------------------------------------------------------------
# The clear confirmation
# ---------------------------------------------------------------------------


async def test_confirming_the_clear_discards_the_staged_list(tmp_path):
    """Round 3's penalty review (Division 1) has two penalties staged. Alex presses No Penalties /
    Confirm and is asked whether to clear them, on a panel offering "🗑️ Clear and proceed with no
    penalties" and "Keep it", the bot's shared confirm-or-keep buttons (#830). Alex presses the
    first: the confirmation itself reads "✅ Confirmed. The outcome follows.", its buttons gone
    (#750, #830); once the queue runs, the list is cleared and the approval question posted."""
    state = _state(staged=[_penalty(), _penalty(10)])
    asking = await _on_the_queue(state, tmp_path)
    view = await _clear_asked(state, asking)
    assert [button.label for button in view.children] == _CLEAR_BUTTONS
    press = member_interaction(state.bot, user=asking.user)
    press.channel_id = state.submission_channel_id

    with _approval_step() as approval, patch(
        "leaguebot.results.services.review.review_state._shown", new=AsyncMock(return_value=DRIVER)
    ):
        await type(view).confirm(view, press, MagicMock())
        await run_queue(state.bot)
        await settle_background()

    assert state.staged == []
    approval.assert_awaited_once()
    assert panel_closings(press.response.edit_message, asking.edit_original_response) == [
        CLEAR_CONFIRMED
    ]


async def test_confirming_the_clear_redraws_the_prompt_with_nothing_staged(tmp_path):
    """**D5.** Round 3's penalty review (Division 1) has two penalties staged. Alex presses No
    Penalties / Confirm and then "🗑️ Clear and proceed with no penalties". The list is cleared
    and the prompt is redrawn from it, listing nothing staged, before the approval question is
    posted — redrawn after, it would withdraw the question it had just posted."""
    state = _state(staged=[_penalty(), _penalty(10)])
    interaction = await _on_the_queue(state, tmp_path)
    view = await _clear_asked(state, interaction)
    order: list[str] = []

    async def _redrawn(drawn_state):
        order.append(f"prompt redrawn with {len(drawn_state.staged)} staged")

    async def _asked(*_args, **_kwargs):
        order.append("approval question posted")

    with patch(
        "leaguebot.results.services.review.penalty_review_views._refresh_prompt",
        new=AsyncMock(side_effect=_redrawn),
    ), patch(
        "leaguebot.results.services.review.penalty_review_views._show_approval_step",
        new=AsyncMock(side_effect=_asked),
    ), patch(
        "leaguebot.results.services.review.review_state._shown", new=AsyncMock(return_value=DRIVER)
    ):
        await type(view).confirm(view, interaction, MagicMock())
        await run_queue(state.bot)
        await settle_background()

    assert state.staged == []
    assert order == ["prompt redrawn with 0 staged", "approval question posted"]


@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_cancelling_the_clear_keeps_every_penalty():
    """Round 3's penalty review (Division 1) has two penalties staged, and Alex is asked whether
    to clear them. Alex presses "Keep it". Both penalties stay staged, no approval question is
    posted, the confirmation itself reads "↩️ Kept. Nothing was done from this
    confirmation.", the shared panel's kept line (#830), its buttons gone and no separate message
    sent (#750), and exactly one cancel line records it, naming the review and Alex, with the same
    and what to press again beneath it."""
    state = _state(staged=[_penalty(), _penalty(10)])
    asking = _interaction()
    state.bot.output_router = state.router = asking.client.output_router
    view = await _clear_asked(state, asking)
    press = _interaction()
    press.client = asking.client

    with _approval_step() as approval:
        await type(view).cancel(view, press, MagicMock())
    await settle_background()

    assert len(state.staged) == 2
    approval.assert_not_awaited()
    assert panel_closings(press.response.edit_message) == [CLEAR_KEPT]
    assert _replied(press) == "", "a separate message was sent"
    (line,) = [call.args[0] for call in asking.client.output_router.post_log.await_args_list]
    _assert_clear_abandoned(line, "cancelled by `Alex` (<@77>)")


@pytest.mark.parametrize("button", ["confirm", "cancel"])
async def test_the_clear_confirmation_checks_the_tier_too(monkeypatch, button):
    """It is reached from a button that already checked, which makes it easy to assume —
    but a different person can press this one."""
    state = _state(staged=[_penalty()])
    asking = _interaction()
    view = await _clear_asked(state, asking)
    monkeypatch.setattr(pw, "is_league_manager", lambda config, member: False)
    interaction = _interaction()

    with _approval_step():
        await getattr(type(view), button)(view, interaction, MagicMock())

    assert len(state.staged) == 1
    assert "Only league managers" in _replied(interaction)


# ---------------------------------------------------------------------------
# Approve
# ---------------------------------------------------------------------------


async def test_approving_with_penalties_finalises_the_review():
    """Alex presses ✅ Approve on round 3's review with one 5-second penalty staged. The press
    asks the change queue for `results.reports.approve` of round 3, the penalty in its payload."""
    state = _state(staged=[_penalty()])
    interaction = _interaction()
    state.bot.change_queue = interaction.client.change_queue
    state.queue = interaction.client.change_queue
    view = PenaltyReviewView(state)

    await _press(view, "approve_btn", interaction)

    ask = interaction.client.change_queue.ask
    ask.assert_awaited_once()
    kind, payload = ask.await_args.args[:2]
    assert kind == "results.reports.approve"
    assert payload["round_id"] == ROUND_ID
    assert payload["staged"] == [_penalty().to_payload()]


async def test_approving_with_nothing_staged_is_refused():
    """Approving a round *with* penalties and finalising one that has none are different
    acts, and a manager pressing Approve on an empty list has almost certainly meant the
    other."""
    view = PenaltyReviewView(_state(staged=[]))
    interaction = _interaction()

    await _press(view, "approve_btn", interaction)

    interaction.client.change_queue.ask.assert_not_awaited()
    assert not view.state.bot.change_queue.ask.called
    assert "No penalties are staged" in _replied(interaction)
    assert "No Penalties / Confirm" in _replied(interaction)


# ---------------------------------------------------------------------------
# Resubmit and pardon
# ---------------------------------------------------------------------------


async def test_resubmit_asks_the_queue_to_start_the_resubmission():
    """Alex presses 🔄 Resubmit Initial Results on round 3's review with a penalty staged. The
    press asks the change queue for `results.resubmission.start` of round 3."""
    state = _state(staged=[_penalty()])
    interaction = _interaction()
    state.bot.change_queue = interaction.client.change_queue
    state.queue = interaction.client.change_queue
    view = PenaltyReviewView(state)

    await _press(view, "resubmit_btn", interaction)

    ask = interaction.client.change_queue.ask
    ask.assert_awaited_once()
    kind, payload = ask.await_args.args[:2]
    assert kind == "results.resubmission.start"
    assert payload["round_id"] == ROUND_ID


# ---------------------------------------------------------------------------
# Room for every Remove button, and the amendment's own controls (#345)
# ---------------------------------------------------------------------------


def _pardon(idx: int = 0):
    from leaguebot.results.services.review.review_state import StagedPardon

    return StagedPardon(
        driver_user_id=DRIVER + idx, driver_profile_id=31 + idx, attendance_id=41 + idx,
        pardon_type="ABSENT", justification="Ill", grantor_id=77,
    )


def _custom_ids(view) -> list[str]:
    return [item.custom_id for item in view.children]


@pytest.mark.parametrize("amendment", [False, True])
async def test_five_staged_penalties_still_draw_the_review(amendment):
    """**The fifth Remove button overflowed row 1**, which also holds Attendance Pardon, and the
    view raised `ValueError` as it was built — so a review with five penalties could not be shown
    at all. A first pass needed five penalties staged to reach it; an amendment reaches it by
    showing back five reports the round already carries."""
    state = _state(staged=[_penalty(s) for s in range(1, 6)])
    state.is_amendment = amendment

    view = PenaltyReviewView(state)

    assert [cid for cid in _custom_ids(view) if cid.startswith("pw_remove_")] == [
        f"pw_remove_{i}" for i in range(5)
    ]


async def test_more_penalties_than_there_is_room_for_still_draw_the_review():
    """Discord allows twenty-five components; the list beyond them is still listed and applied."""
    view = PenaltyReviewView(_state(staged=[_penalty(s) for s in range(1, 31)]))

    assert len(view.children) <= 25


async def test_an_amendment_offers_no_resubmission():
    """Resubmitting replaces every session of the round and sends it through a first-pass review —
    against a round already FINAL. An amendment corrects its classification in stage one."""
    state = _state(staged=[_penalty()])
    state.is_amendment = True

    assert pw._CID_RESUBMIT not in _custom_ids(PenaltyReviewView(state))
    assert pw._CID_RESUBMIT in _custom_ids(PenaltyReviewView(_state(staged=[_penalty()])))


@pytest.mark.parametrize("amendment", [False, True])
async def test_every_review_offers_a_remove_button_for_each_pardon(amendment):
    """A staged pardon is taken back as a staged penalty is, in a first pass as in an amendment
    (#356). Before, a first pass offered none, and the only way to drop a pardon staged by
    mistake was to resubmit the round, which threw away every staged penalty with it."""
    state = _state(staged=[_penalty()])
    state.staged_pardons = [_pardon(0), _pardon(1)]
    state.is_amendment = amendment

    ids = _custom_ids(PenaltyReviewView(state))

    assert "pw_pardon_remove_0" in ids and "pw_pardon_remove_1" in ids


async def test_five_penalties_and_two_pardons_all_get_a_remove_button():
    """The pardons' buttons follow the penalties' into whatever room row 1 has left."""
    state = _state(staged=[_penalty(s) for s in range(1, 6)])
    state.staged_pardons = [_pardon(0), _pardon(1)]

    ids = _custom_ids(PenaltyReviewView(state))

    assert [c for c in ids if "remove" in c] == [
        *(f"pw_remove_{i}" for i in range(5)), "pw_pardon_remove_0", "pw_pardon_remove_1",
    ]


@pytest.mark.parametrize("amendment", [False, True])
async def test_removing_a_pardon_takes_it_off_the_staged_list(amendment, tmp_path):
    """Round 3's review, a first pass or an amendment, has a penalty and two Absence pardons
    staged. Alex presses Remove Pardon #1: the first pardon goes, and Alex is answered
    "🗑️ Removed pardon: <@driver> | Absence", the pardon named by its label, never its code
    (#708)."""
    state = _state(staged=[_penalty()])
    state.staged_pardons = [_pardon(0), _pardon(1)]
    state.is_amendment = amendment
    view = PenaltyReviewView(state)
    button = next(c for c in view.children if c.custom_id == "pw_pardon_remove_0")
    interaction = await _on_the_queue(state, tmp_path)

    with patch("leaguebot.results.services.review.penalty_review_views._refresh_prompt", new=AsyncMock()), patch(
        "leaguebot.results.services.review.penalty_review_views._shown", new=AsyncMock(return_value=DRIVER)
    ), patch("leaguebot.results.services.review.penalty_review_views._review_moved_on", new=AsyncMock(return_value=None)):
        await button.callback(interaction)
        await run_queue(state.bot)

    assert [p.attendance_id for p in state.staged_pardons] == [42]
    assert f"🗑️ Removed pardon: <@{DRIVER}> | Absence" in _answered(interaction)
    assert "ABSENT" not in _answered(interaction)


@pytest.mark.parametrize("custom_id, reply, logged", [
    pytest.param(
        "pw_remove_0", f"🗑️ Removed: <@{DRIVER}> (Test Liam) | +5s",
        f"removed: +5s for <@{DRIVER}>", id="penalty",
    ),
    pytest.param(
        "pw_pardon_remove_0", f"🗑️ Removed pardon: <@{DRIVER}> (Test Liam) | Absence",
        f"removed: Absence pardon for <@{DRIVER}>", id="pardon",
    ),
])
async def test_a_removal_names_a_test_driver_beside_the_mention(
    tmp_path, custom_id, reply, logged
):
    """A driver test mode created has no Discord account, so a mention alone shows as an unknown
    user: the answer to Remove names one by its test name beside the mention, and the log line
    by the mention alone (#706)."""
    state = _state(staged=[_penalty()])
    state.staged_pardons = [_pardon(0)]
    view = PenaltyReviewView(state)
    button = next(c for c in view.children if c.custom_id == custom_id)
    interaction = await _on_the_queue(state, tmp_path)
    async with get_connection(state.db_path) as db:
        await db.execute(
            "INSERT INTO driver_profiles (discord_user_id, current_state, "
            "is_test_driver, test_display_name) VALUES (?, 'ACTIVE', 1, 'Test Liam')",
            (str(DRIVER),),
        )
        await db.commit()

    with patch("leaguebot.results.services.review.penalty_review_views._refresh_prompt", new=AsyncMock()), patch(
        "leaguebot.results.services.review.penalty_review_views._review_moved_on", new=AsyncMock(return_value=None)
    ):
        await button.callback(interaction)
        await run_queue(state.bot)

    assert reply in _answered(interaction)
    lines = _lines(interaction)
    assert any(logged in line for line in lines)
    assert not any("Test Liam" in line for line in lines)


async def test_the_appeals_review_draws_with_more_corrections_than_there_is_room_for():
    from leaguebot.results.services.review.appeals_review_views import AppealsReviewView

    state = _state()
    state.staged_appeals = [_penalty(s) for s in range(1, 31)]

    assert len(AppealsReviewView(state).children) <= 25


# ---------------------------------------------------------------------------
# A review that has moved on (#402)
# ---------------------------------------------------------------------------

#: Every control on the review that asks whether it is current. Remove buttons are named by their
#: custom ID.
GUARDED = [
    "add_penalty_btn",
    "no_penalties_btn",
    "resubmit_btn",
    "pw_remove_0",
    "pardon_btn",
    "pw_pardon_remove_0",
]


@pytest.mark.parametrize("control", GUARDED)
async def test_every_control_refuses_once_the_review_has_moved_on(monkeypatch, control):
    """**The review prompt stayed up, and worked, after the job it was posted for moved on** — so
    Remove said a penalty was removed through the appeals stage when it had been applied, and
    Resubmit started collecting a round already in appeals. Each control now says why it cannot
    act, and changes nothing: no list touched, no form opened, nothing posted or started.

    **Approving a first pass's reports grants its pardons** (#356). Removing one after that
    would take it off a list nothing reads again and say it was removed, while the round went on
    carrying it. An amendment is where a granted pardon is changed."""
    moved_on = AsyncMock(return_value="❌ moved on")
    monkeypatch.setattr(pw, "_review_moved_on", moved_on)
    state = _state(staged=[_penalty()])
    state.staged_pardons = [_pardon(0)]
    view = PenaltyReviewView(state)
    interaction = _interaction()
    refresh = AsyncMock()

    with _approval_step() as approval, patch(
        "leaguebot.results.services.review.penalty_review_views._refresh_prompt", new=refresh
    ):
        if control.startswith("pw_"):
            await next(c for c in view.children if c.custom_id == control).callback(interaction)
        else:
            await _press(view, control, interaction)

    assert _replied(interaction) == "❌ moved on"
    moved_on.assert_awaited_once_with(state)
    assert len(state.staged) == 1 and len(state.staged_pardons) == 1
    approval.assert_not_awaited()
    refresh.assert_not_awaited()
    interaction.response.send_modal.assert_not_awaited()
    interaction.response.defer.assert_not_awaited()


@pytest.mark.parametrize(
    ("kind", "button"),
    [
        ("clear", "confirm"),
        ("approval", "make_changes_btn"),
    ],
)
async def test_the_steps_on_the_way_to_approval_refuse_too(monkeypatch, kind, button):
    """Clearing the list and going back to it are reached from a review that was current when
    they were posted, which says nothing about whether it still is. The clear confirmation is the
    one asked for while the review was current; how its refusal is answered is the refusal test's
    to pin (#750)."""
    state = _state(staged=[_penalty()])
    asking = _interaction()
    view = await _clear_asked(state, asking) if kind == "clear" else ApprovalView(state)
    monkeypatch.setattr(pw, "_review_moved_on", AsyncMock(return_value="❌ moved on"))
    interaction = _interaction()
    # Pressed on the review's own approval message, so it is the review's stage that refuses.
    state.approval_message_id = interaction.message.id = 880401
    refresh = AsyncMock()

    with _approval_step() as approval, patch(
        "leaguebot.results.services.review.penalty_review_views._refresh_prompt", new=refresh
    ):
        await getattr(type(view), button)(view, interaction, MagicMock())

    if kind == "approval":
        assert _replied(interaction) == "❌ moved on"
    assert len(state.staged) == 1
    approval.assert_not_awaited()
    refresh.assert_not_awaited()


# ---------------------------------------------------------------------------
# Every refusal is recorded (#482)
#
# The core specification's "The record of what changed": a refusal replies as today and writes
# one line naming the member, what was refused and why. A button names itself and the review it
# belongs to.
# ---------------------------------------------------------------------------

_OF_THE_REVIEW = "of the penalty review of round 3 (Division 1)"
_NOT_A_MANAGER = "⛔ Only league managers can interact with the penalty review."
_MOVED_ON = "⏳ This round's reports are being approved."
_WITHDRAWN = (
    "❌ This approval message was withdrawn when the review changed or moved on, so it can "
    "no longer be used."
)
_ARCHIVED = "❌ This season is archived (COMPLETED) and cannot be modified."
_NOTHING_STAGED = (
    "⚠️ No penalties are staged. Use **No Penalties / Confirm** to finalise without penalties."
)
_APPROVAL_MESSAGE = 900

#: The penalty review's buttons, by label, and the view each is on.
_REVIEW_BUTTONS = [
    "➕ Add Penalty",
    "No Penalties / Confirm",
    "✅ Approve",
    "🔄 Resubmit Initial Results",
    "🏳️ Attendance Pardon",
]
_APPROVAL_BUTTONS = ["✏️ Make Changes", "✅ Approve"]
#: The clear confirmation's buttons: its act, and the shared "Keep it" (#830).
_CLEAR_BUTTONS = ["\U0001f5d1\ufe0f Clear and proceed with no penalties", "Keep it"]


def _reviewed_state():
    """Round 3 of Division 1 under review, one penalty and one pardon staged, its approval
    question posted as message 900."""
    state = _state(staged=[_penalty()])
    state.staged_pardons = [_pardon(0)]
    state.approval_message_id = _APPROVAL_MESSAGE
    return state


def _view(kind: str, state):
    return {
        "review": PenaltyReviewView,
        "approval": ApprovalView,
    }[kind](state)


def _not_a_manager(monkeypatch):
    monkeypatch.setattr(pw, "is_league_manager", lambda config, member: False)


def _moved_on(monkeypatch):
    monkeypatch.setattr(pw, "_review_moved_on", AsyncMock(return_value=_MOVED_ON))


def _archived(monkeypatch):
    """The round's season reads as COMPLETED."""

    @asynccontextmanager
    async def _connection(_path):
        yield None

    monkeypatch.setattr("leaguebot.framework.db.database.get_connection", _connection)
    monkeypatch.setattr(
        season_service, "round_facts_on",
        AsyncMock(return_value=SimpleNamespace(season_status=SeasonStatus.COMPLETED)),
    )


def _refusal(case_id, kind, label, reply, *, setup=None, on_message=True,
             nothing_staged=False, closes=False, marks=()):
    """A refused press; *closes* where the refusal closes the panel pressed with its words (#750)."""
    return pytest.param(
        kind, label, reply, setup, on_message, nothing_staged, closes,
        id=case_id, marks=marks,
    )


_REFUSALS = [
    *(
        _refusal(f"not-a-manager-review-{label}", "review", label, _NOT_A_MANAGER,
                 setup=_not_a_manager)
        for label in [*_REVIEW_BUTTONS, "Remove #1", "Remove Pardon #1"]
    ),
    *(
        _refusal(f"not-a-manager-approval-{label}", "approval", label, _NOT_A_MANAGER,
                 setup=_not_a_manager)
        for label in _APPROVAL_BUTTONS
    ),
    *(
        _refusal(f"not-a-manager-clear-{label}", "clear", label, _NOT_A_MANAGER,
                 setup=_not_a_manager)
        for label in _CLEAR_BUTTONS
    ),
    *(
        _refusal(f"moved-on-review-{label}", "review", label, _MOVED_ON, setup=_moved_on)
        for label in [
            "➕ Add Penalty", "No Penalties / Confirm", "🔄 Resubmit Initial Results",
            "🏳️ Attendance Pardon", "Remove #1", "Remove Pardon #1",
        ]
    ),
    _refusal("moved-on-approval-Make Changes", "approval", "✏️ Make Changes", _MOVED_ON,
             setup=_moved_on),
    _refusal("moved-on-clear-confirm", "clear", _CLEAR_BUTTONS[0], _MOVED_ON, setup=_moved_on,
             closes=True),
    *(
        _refusal(f"withdrawn-approval-{label}", "approval", label, _WITHDRAWN, on_message=False)
        for label in _APPROVAL_BUTTONS
    ),
    _refusal("archived-approval-Approve", "approval", "✅ Approve", _ARCHIVED, setup=_archived),
    _refusal("nothing-staged-review-Approve", "review", "✅ Approve", _NOTHING_STAGED,
             nothing_staged=True),
]


@pytest.mark.parametrize(
    "kind, label, reply, setup, on_message, nothing_staged, closes", _REFUSALS
)
async def test_every_refused_press_of_the_penalty_review_is_recorded(
    monkeypatch, kind, label, reply, setup, on_message, nothing_staged, closes
):
    """Alex presses a button of round 3's penalty review (Division 1) — the review itself, its
    approval question, or the clear confirmation — and is refused: without the tier, once the
    review has moved on, on a withdrawn approval message, in an archived season, or approving
    with nothing staged. The reply is today's, and exactly one line records the refusal, naming
    the button, the review, Alex and the reason.

    The clear confirmation is the one Alex was answered with on pressing No Penalties / Confirm
    while the review was current (#750). Refused because the review has moved on, it is closed in
    place with the refusal's words, its buttons gone; refused without the tier, it is left as it
    is."""
    state = _reviewed_state()
    if nothing_staged:
        state.staged = []
    asking = None
    if kind == "clear":
        asking = _interaction()
        view = await _clear_asked(state, asking)
    else:
        view = _view(kind, state)
    if setup is not None:
        setup(monkeypatch)
    button = next(item for item in view.children if getattr(item, "label", None) == label)
    interaction = _interaction()
    interaction.message.id = _APPROVAL_MESSAGE if on_message else _APPROVAL_MESSAGE + 1

    with _approval_step() as approval:
        await button.callback(interaction)

    approval.assert_not_awaited()
    interaction.client.change_queue.ask.assert_not_awaited()
    # A panel's notes of itself, open and ended, are the bot's bookkeeping (#750).
    assert not [
        call for call in state.bot.change_queue.ask.call_args_list
        if not str(call.args[0]).startswith("confirmation.")
    ]
    interaction.response.send_modal.assert_not_awaited()
    sent = [
        call.args[0] for call in interaction.response.send_message.await_args_list
    ] + [call.args[0] for call in interaction.followup.send.await_args_list]
    closed = (
        [] if asking is None
        else panel_closings(interaction.response.edit_message, asking.edit_original_response)
    )
    (replied,) = closed if closes else sent
    assert (sent if closes else closed) == []
    assert replied.startswith(reply)
    reason = replied.splitlines()[0].split(" ", 1)[1]
    (line,) = [call.args[0] for call in interaction.client.output_router.post_log.await_args_list]
    assert line == f"⛔ the “{label}” button {_OF_THE_REVIEW} refused for `Alex` (<@77>) — {reason}"


# ---------------------------------------------------------------------------
# Every press is recorded (#482)
#
# The owner's decision "Every press": each press that changes the review writes one line in the
# success form, naming the member, the review and what was staged, removed or cleared. The
# review's bot is the one the press came through, so a line lands in one place whichever of the
# two writes it.
# ---------------------------------------------------------------------------

def _press_case(case_id, kind, label, staged, *named, marks=()):
    return pytest.param(
        kind, label, staged, named,
        id=case_id, marks=marks,
    )


_PRESSES = [
    _press_case("remove-penalty", "review", "Remove #1", (5,), "+5s", f"<@{DRIVER}>"),
    pytest.param(
        "review", "Remove Pardon #1", (5,), (f"removed: Absence pardon for <@{DRIVER}>",),
        id="remove-pardon",
    ),
    _press_case("no-penalties-posts-the-question", "review", "No Penalties / Confirm", ()),
    _press_case("clear", "clear", _CLEAR_BUTTONS[0], (5, 10), "+5s", "+10s"),
    _press_case("make-changes", "approval", "✏️ Make Changes", (5,)),
]


async def _pressed_by_alex(state, channel, tmp_path):
    """Alex's press on the review's approval message, the review's channel answering with
    *channel*, through the review's bot and its change queue: every line the press or its change
    writes lands in the league's log channel."""
    interaction = await _on_the_queue(state, tmp_path)
    interaction.message.id = _APPROVAL_MESSAGE
    _in_channel(state, channel)
    return interaction


@pytest.mark.parametrize("kind, label, staged, named", _PRESSES)
async def test_every_press_of_the_penalty_review_writes_one_line(kind, label, staged, named, tmp_path):
    """Round 3's penalty review (Division 1) has the penalties given staged and one ABSENT
    pardon. Alex, a league manager, presses Remove #1 or Remove Pardon #1, No Penalties /
    Confirm with nothing staged (posting the approval question), "🗑️ Clear and proceed with no
    penalties", or Make Changes on the approval question. The press does what it does today,
    and exactly one line records it, naming Alex, the button, the review and what was removed
    or cleared."""
    state = _state(staged=[_penalty(s) for s in staged])
    state.staged_pardons = [_pardon(0)]
    state.approval_message_id = _APPROVAL_MESSAGE if kind == "approval" else None
    channel = MagicMock()
    channel.send = AsyncMock(return_value=MagicMock(id=_APPROVAL_MESSAGE))
    # The approval question Make Changes withdraws is a message the channel can delete, on its own
    # since the bot's member is not found there.
    channel.get_partial_message = MagicMock(return_value=MagicMock(delete=AsyncMock()))
    channel.guild.me = None
    interaction = await _pressed_by_alex(state, channel, tmp_path)
    if kind == "clear":
        # The confirmation Alex was answered with on pressing No Penalties / Confirm (#750).
        view = await _clear_asked(state, member_interaction(state.bot, user=interaction.user))
    else:
        view = _view(kind, state)
    button = next(item for item in view.children if getattr(item, "label", None) == label)

    with patch(
        "leaguebot.results.services.review.penalty_review_views._refresh_prompt", new=AsyncMock()
    ), patch(
        "leaguebot.results.services.review.penalty_review_views._shown", new=AsyncMock(return_value=DRIVER)
    ), patch(
        "leaguebot.results.services.review.review_state._shown", new=AsyncMock(return_value=DRIVER)
    ):
        await button.callback(interaction)
        await run_queue(state.bot)

    if label == "Remove #1":
        assert state.staged == []
    if label == "Remove Pardon #1":
        assert state.staged_pardons == []
    if kind == "clear" or label == "No Penalties / Confirm":
        assert state.staged == []
        channel.send.assert_awaited_once()
    (line,) = _lines(interaction)
    assert not line.startswith(("⛔", "↩️", "⌛")), line
    for fragment in ("`Alex` (<@77>)", label, "penalty review of round 3 (Division 1)", *named):
        assert fragment in line, (fragment, line)


async def test_no_penalties_with_the_channel_unreachable_is_answered_and_recorded(tmp_path):
    """Round 3's penalty review (Division 1) has nothing staged, and its submission channel
    (4455) can no longer be reached. Alex presses No Penalties / Confirm. No approval question
    is posted; Alex is told it could not be posted, and exactly one ⛔ line records the refusal,
    naming the button, the review, Alex and the channel. No success line is written."""
    state = _state(staged=[])
    state.submission_channel_id = 4455
    view = PenaltyReviewView(state)
    interaction = await _pressed_by_alex(state, None, tmp_path)

    with patch(
        "leaguebot.results.services.review.penalty_review_views._shown", new=AsyncMock(return_value=DRIVER)
    ):
        await _press(view, "no_penalties_btn", interaction)
        await run_queue(state.bot)

    assert state.approval_message_id is None
    assert "could not be posted" in _answered(interaction)
    (line,) = _lines(interaction)
    assert line.startswith(
        f"⛔ the “No Penalties / Confirm” button {_OF_THE_REVIEW} refused for `Alex` (<@77>) — "
    ), line
    assert "4455" in line, line


async def test_an_approval_message_discord_refuses_to_delete_is_still_the_one_withdrawn_on_retry(
    tmp_path,
):
    """In an amendment's review the approval message (880401) stands, and Discord refuses to
    delete it (403). Withdrawing it raises for the job to stop the round's lane on, and the review
    still holds the message's id, which an amendment keeps in memory alone, so a Retry withdraws
    the same message again instead of posting a second beside it."""
    state = _state(staged=[])
    state.is_amendment = True
    state.approval_message_id = _APPROVAL_MESSAGE
    message = MagicMock(delete=AsyncMock(side_effect=discord.Forbidden(MagicMock(), "no perms")))
    channel = MagicMock()
    channel.fetch_message = AsyncMock(return_value=message)
    await _pressed_by_alex(state, channel, tmp_path)

    with in_a_job():
        with pytest.raises(discord.Forbidden):
            await pw._take_down_approval(state)
        assert state.approval_message_id == _APPROVAL_MESSAGE
        message.delete = AsyncMock()
        await pw._take_down_approval(state)

    channel.fetch_message.assert_awaited_with(_APPROVAL_MESSAGE)
    message.delete.assert_awaited_once()
    assert state.approval_message_id is None


#: The first part of an approval question too long for one message, the buttons on the second,
#: `_APPROVAL_MESSAGE` (#722).
_EARLIER_APPROVAL_PART = 899


async def test_taking_down_a_split_approval_question_deletes_every_part_and_keeps_those_a_refusal_left(
    tmp_path,
):
    """In an amendment's review the approval question was too long for one message and stands in
    two parts (899, then 900 with the buttons). Withdrawing it deletes the first part, and Discord
    refuses to delete the second (403), which raises for the job to stop the round's lane on. The
    review then still holds the refused part, and that part alone: a Retry deletes it, without
    asking for the part already gone, and the review holds no approval question any more."""
    state = _state(staged=[])
    state.is_amendment = True
    state.approval_message_id = _APPROVAL_MESSAGE
    state.approval_message_ids = [_EARLIER_APPROVAL_PART, _APPROVAL_MESSAGE]
    earlier = MagicMock(delete=AsyncMock())
    refused = MagicMock(delete=AsyncMock(side_effect=discord.Forbidden(MagicMock(), "no perms")))
    parts = {_EARLIER_APPROVAL_PART: earlier, _APPROVAL_MESSAGE: refused}
    channel = MagicMock()
    channel.fetch_message = AsyncMock(side_effect=lambda message_id: parts[message_id])
    await _pressed_by_alex(state, channel, tmp_path)

    with in_a_job():
        with pytest.raises(discord.Forbidden):
            await pw._take_down_approval(state)
        earlier.delete.assert_awaited_once()
        assert state.approval_message_ids == [_APPROVAL_MESSAGE]
        assert state.approval_message_id == _APPROVAL_MESSAGE

        refused.delete = AsyncMock()
        channel.fetch_message.reset_mock()
        await pw._take_down_approval(state)

    channel.fetch_message.assert_awaited_once_with(_APPROVAL_MESSAGE)
    refused.delete.assert_awaited_once()
    earlier.delete.assert_awaited_once()
    assert state.approval_message_ids == []
    assert state.approval_message_id is None


# ---------------------------------------------------------------------------
# The clear confirmation's cancel and lapse are recorded (#482)
#
# The core specification's "The record of what changed": a cancel and a lapse each write one
# line naming the member, with, beneath it, that nothing was done from that confirmation and what
# to do next.
# ---------------------------------------------------------------------------

#: What the log says beneath the cancel or the lapse: nothing of how the staged list stands (#979).
_NOT_CLEARED = (
    "  Nothing was done from this confirmation. "
    "Press “No Penalties / Confirm” again if it is still needed."
)


def _assert_clear_abandoned(line: str, ending: str) -> None:
    """*line* is one cancel or lapse line of the clear confirmation of round 3's penalty review
    (Division 1), ending its first line with *ending*, and saying beneath that nothing was
    done from this confirmation and what to press again."""
    first, *detail = line.splitlines()
    assert first.startswith(("↩️ ", "⌛ ")), line
    assert "penalty review of round 3 (Division 1)" in first, line
    assert first.endswith(ending), line
    assert detail == [_NOT_CLEARED], line


@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_a_clear_confirmation_left_to_lapse_is_recorded():
    """Round 3's penalty review (Division 1) has two penalties staged. Alex presses No
    Penalties / Confirm and is asked whether to clear them, then answers nothing until the
    question lapses. Both penalties stay staged, the confirmation itself reads "⏱️ This
    confirmation lapsed. Nothing was done from it. Press “No Penalties / Confirm” again if it is
    still needed.", its buttons gone (#750), and exactly one lapse line records it,
    naming the review and Alex as the one who started it, with the same beneath it. The confirmation noted itself open on the queue as it was posted,
    naming Alex and the confirmation as its lapse line does, so that a stop while it stood would
    have the next start record the same lapse, "It lapsed when the bot stopped." beneath (#750)."""
    state = _state(staged=[_penalty(), _penalty(10)])
    interaction = _interaction()
    state.bot.output_router = state.router = interaction.client.output_router

    with _approval_step() as approval:
        asked = await _clear_asked(state, interaction)
        await asked.on_timeout()
    await settle_background()

    assert len(state.staged) == 2
    approval.assert_not_awaited()
    assert panel_closings(interaction.edit_original_response) == [CLEAR_LAPSED]
    (line,) = [call.args[0] for call in interaction.client.output_router.post_log.await_args_list]
    assert line.startswith("⌛ "), line
    _assert_clear_abandoned(line, "lapsed unconfirmed (started by `Alex` (<@77>))")
    assert lapses_at_next_start(state.queue.ask) == [f"{line}\n  It lapsed when the bot stopped."]


async def test_a_clear_confirmation_asked_again_replaces_the_older():
    """Round 3's penalty review holds one staged penalty. Alex presses No Penalties / Confirm,
    then Sam does, neither answering the question asked: Alex's closes in place saying a newer
    confirmation has replaced it, Sam's stays live, and the penalty stays staged (#922)."""
    from tests.support.change_queue import another_manager, assert_only_the_newer_stands

    state = _state(staged=[_penalty()])
    first, second = _interaction(), _interaction()
    second.user = another_manager()
    state.bot.output_router = state.router = first.client.output_router

    older, newer = await _clear_asked(state, first), await _clear_asked(state, second)
    await settle_background()

    assert_only_the_newer_stands(older, newer, first.edit_original_response)
    assert len(state.staged) == 1
