"""Reviewing a season's staged points amendment, and the two chances to refuse it.

Issue #208. `/results amend review` was uncovered. It is the only command in `/results amend`
that a league *admin* runs rather than a manager, and the reason is in its own docstring:
approval overwrites the season's points entire and nothing undoes it, where everything else in
the group writes a modification store that `/results amend revert` discards.

**The ordering fault is shown in the panel, not saved for the press.** A manager asked to
approve a change should be able to see what is wrong with it while deciding, rather than press
Approve and be refused. The diff is the whole basis for the decision, and a staged table where
P2 is worth more than P1 is part of what the diff means.

**And it is asked again at the press.** The panel stays open for five minutes, so a staged table
can change between the diff being drawn and the button being pressed — in either direction. Both checks
exist for that reason, and `test_a_table_repaired_after_the_panel_was_drawn_is_approved` in
`tests/results/test_points_amendment_change.py` is the half that shows the second check is not
merely the first repeated.

**A refused approval changes nothing and says so.** The staged table survives, because the
manager's next step is to repair it — telling them it was discarded would send them to rebuild
work that is still there.

**Rejecting leaves amendment mode active.** Rejection is "not these changes", not "abandon the
amendment": the store and the mode both stand, and `/results amend revert` is the command that
discards them. Conflating the two would throw away an evening's staging on a misread button.

**Nor is it approved while a round is being amended** (#345, decided 2026-09-21). Approving
reposts every round of every division from the database, which holds an open amendment's
corrections before they are approved. Named in the panel and read again at the press, like the
other two refusals.

**Every outcome is recorded** (#482): posting the panel, a refusal with its reason, a rejection
as a cancel, and a panel left unanswered for five minutes as a lapse. Rejecting and lapsing
change nothing, and their lines say so and that the review can be run again.

**Approve asks the change queue** (#439, slice 3). The press hands the season's approval to the
queue through its own interaction, unanswered, and the queue's acknowledgement is its response.
Every check at the press, the approval itself, its replies and its lines are the change's, and
are pinned against the real queue in `tests/results/test_points_amendment_change.py`; this file
pins only that the panel asks, once and with what. So the second readings "asked again at the
press" above are the change's check, not the panel's.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from leaguebot.core.models.season import SeasonStage
from leaguebot.results.cogs.results_cog import ResultsCog
from tests.support.change_queue import lapses_at_next_start, panel_closings, settle_background
from tests.support.undecorate import undecorate
from tests.support.switches import answer_switch

SERVER_ID = 12108
SEASON_ID = 1
#: The panel's two buttons: its act, and the shared "Keep it" (#830).
APPROVE = "\U0001f4dd Approve the changes"
KEEP = "Keep it"
#: What the panel reads once Admin presses its act, or Keep it: the shared panel's lines (#830).
CONFIRMED = "\u2705 Confirmed. The outcome follows."
KEPT = "\u21a9\ufe0f Kept. Nothing was done from this confirmation."


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


def _make_cog(
    *,
    enabled: bool = True,
    season=SimpleNamespace(id=SEASON_ID, season_number=1, stage=SeasonStage.ONGOING),
) -> ResultsCog:
    bot = MagicMock()
    bot.config_service.get_league_server_id = AsyncMock(return_value=SERVER_ID)
    # Read by nothing the panel does: an in-memory name, so a press that still approved on the
    # spot would open no file on the host.
    bot.db_path = ":memory:"
    bot.module_service = MagicMock()
    answer_switch(bot.module_service, "results", enabled)
    bot.season_service = MagicMock()
    bot.season_service.get_setup_or_active_season = AsyncMock(return_value=season)
    bot.output_router = MagicMock()
    bot.output_router.post_log = AsyncMock(return_value=None)
    # The change queue the Approve button asks (#439, slice 3); what it then does is the queue's.
    # `approval_asks` records every change asked but the panel's own bookkeeping, its notes that
    # it opened and ended (#750), which the queue is asked for too.
    bot.change_queue = MagicMock()
    bot.approval_asks = AsyncMock(return_value=None)

    async def _ask(kind, *args, **kwargs):
        if str(kind).startswith("confirmation."):
            return 1
        return await bot.approval_asks(kind, *args, **kwargs)

    bot.change_queue.ask = AsyncMock(side_effect=_ask)
    # The league's server, on which the admin who ran the review (id 77) is Admin: a lapse
    # names who started it from their id alone.
    admin = SimpleNamespace(id=77, display_name="Admin")
    bot.get_guild = MagicMock(
        return_value=SimpleNamespace(get_member=lambda member_id: admin if member_id == 77 else None)
    )

    cog = ResultsCog.__new__(ResultsCog)
    cog.bot = bot
    return cog


def _interaction(cog: ResultsCog | None = None):
    """`/results amend review` run by the league admin Admin, answering as Discord's does:
    done once responded to or deferred. Given *cog*, a refusal's line reaches that cog's log.
    `pressed_by` is the interaction of the panel's button press, once `_review` makes one."""
    state = {"done": False}

    async def _answer(*_args, **_kwargs):
        state["done"] = True

    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.command.qualified_name = "results amend review"
    interaction.user = MagicMock()
    interaction.user.id = 77
    interaction.user.display_name = "Admin"
    interaction.client = MagicMock()
    if cog is not None:
        interaction.client.output_router = cog.bot.output_router
    interaction.response = MagicMock()
    interaction.response.is_done = MagicMock(side_effect=lambda: state["done"])
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.followup = MagicMock()
    # A follow-up sent with `wait=True` is a message the panel is bound to and closed through.
    interaction.followup.send = AsyncMock(return_value=MagicMock(edit=AsyncMock()))
    interaction.edit_original_response = AsyncMock()
    interaction.pressed_by = None
    return interaction


def _press_interaction(cog):
    """Admin (id 77) pressing a button of the panel: an interaction of its own, with its own
    token, answering as Discord's does and connected to *cog*'s log."""
    state = {"done": False}

    async def _answer(*_args, **_kwargs):
        state["done"] = True

    pressing = MagicMock()
    pressing.guild_id = SERVER_ID
    pressing.command = None
    pressing.user = MagicMock()
    pressing.user.id = 77
    pressing.user.display_name = "Admin"
    pressing.client = cog.bot
    pressing.response = MagicMock()
    pressing.response.is_done = MagicMock(side_effect=lambda: state["done"])
    pressing.response.send_message = AsyncMock(side_effect=_answer)
    pressing.response.defer = AsyncMock(side_effect=_answer)
    pressing.response.edit_message = AsyncMock(side_effect=_answer)
    pressing.followup = MagicMock()
    pressing.followup.send = AsyncMock()
    pressing.edit_original_response = AsyncMock()
    return pressing


def _said(interaction) -> list[str]:
    """Every message *interaction* sent, in order: its response, then its followups."""
    return [
        str(call.args[0] if call.args else call.kwargs.get("content", ""))
        for call in interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
    ]


def _replied(interaction) -> str:
    """What the admin was told: through the command, and through the press once there is one."""
    said = _said(interaction)
    if interaction.pressed_by is not None:
        said += _said(interaction.pressed_by)
    return "\n".join(said)


def _panel(interaction) -> str:
    for call in interaction.followup.send.await_args_list:
        if "view" in call.kwargs:
            return str(call.args[0])
    return ""


async def _review(
    cog,
    interaction,
    *,
    press: str | None = None,
    state=SimpleNamespace(amendment_active=True),
    diff: str = "P1: 25 → 26",
    panel_errors=None,
    panel_faults=None,
    reported=None,
    held=(None, None),
):
    """Run the command, answering the panel with *press* ("approve", its act button; "reject",
    its "Keep it"; or None).

    A press is the button's own callback, run with an interaction of its own
    (`interaction.pressed_by`); None is the panel left unanswered until it lapses, its
    `on_timeout` run. The panel is answered where the command waits on it, or once the command
    returns where it does not wait.

    *panel_faults* is what `approval_faults` reports while the panel is drawn — the
    channels the approval would have to post to (#187), reported as channel faults. *reported*,
    where given, is reported in their place: an `ApprovalFaults` of another kind (#513).

    *held* is the open round amendment the panel finds, if any (#345).

    Returns the stubs, "approve" being the queue's `ask` of every change but the panel's own
    bookkeeping, which the press awaits (#439).
    """
    interaction.client.output_router = cog.bot.output_router
    pressing = _press_interaction(cog)
    interaction.pressed_by = pressing
    answered = {"panel": False}
    original = discord.ui.View.wait

    def _posted_panel():
        for call in interaction.followup.send.await_args_list:
            if call.kwargs.get("view") is not None:
                return call.kwargs["view"]
        return None

    async def _answer_panel(view) -> bool:
        """Answer the panel; True where it lapsed, as `View.wait` says."""
        answered["panel"] = True
        if press is None:
            await view.on_timeout()
            return True
        # The act's button is the first, and "Keep it" (until #830, "❌ Reject") the second.
        await view.children[0 if press == "approve" else 1].callback(pressing)
        return False

    async def _wait(self):
        if answered["panel"] or self is not _posted_panel():
            return await original(self)
        return await _answer_panel(self)

    async def _approval_faults(*_args, **_kwargs):
        from leaguebot.results.services.points.points_amendment_faults import (
            ApprovalFaultKind,
            ApprovalFaults,
        )

        if reported is not None:
            return reported
        return ApprovalFaults(tuple(panel_faults or ()), ApprovalFaultKind.CHANNELS)

    discord.ui.View.wait = _wait  # type: ignore[assignment]
    try:
        with patch(
            "leaguebot.results.services.points.amendment_mode_service.get_amendment_state",
            new=AsyncMock(return_value=state),
        ), patch(
            # The staged changes as the season's store gives them, one line of them: what the
            # panel's diff is written from, and what it hands the approval as listed (#922).
            "leaguebot.results.services.points.amendment_mode_service.staged_points_changes_on",
            new=AsyncMock(return_value=SimpleNamespace(lines=lambda: (diff,))),
        ), patch(
            "leaguebot.results.services.points.amendment_mode_service.validate_modification_ordering",
            new=AsyncMock(return_value=panel_errors or []),
        ) as validate, patch(
            "leaguebot.results.services.points.amendment_mode_service.approval_faults",
            new=AsyncMock(side_effect=_approval_faults),
        ) as faults, patch(
            "leaguebot.results.services.points.amendment_mode_service.open_amendment_in_season",
            new=AsyncMock(side_effect=list(held)),
        ), patch(
            # Attendance's warning reads the season's divisions, which the in-memory name holds
            # none of; the warning itself is pinned in test_points_ordering_warnings.py (#722).
            "leaguebot.results.services.points.amendment_mode_service._sanction_warning_on",
            new=AsyncMock(return_value=[]),
        ), patch(
            # No approval of the season is in hand: the in-memory name holds no queue to read. The
            # refusal while one is, is pinned in test_points_amendment_change.py (#922).
            "leaguebot.results.services.points.points_amendment_change.in_hand",
            new=AsyncMock(return_value=[]),
        ):
            await undecorate(ResultsCog.amend_review)(cog, interaction)
            panel = _posted_panel()
            if panel is not None and not answered["panel"]:
                await _answer_panel(panel)
    finally:
        discord.ui.View.wait = original  # type: ignore[assignment]
    return {"approve": cog.bot.approval_asks, "validate": validate, "faults": faults}


def _logged_lines(cog) -> list[str]:
    return [str(call.args[0]) for call in cog.bot.output_router.post_log.await_args_list]


def _assert_refusal_recorded(cog, interaction) -> None:
    """Exactly one line records the refusal: the command, the admin, and the reply's first
    line as the reason (#482)."""
    reason = _replied(interaction).splitlines()[0].removeprefix("❌ ")
    cog.bot.output_router.post_log.assert_awaited_once_with(
        f"⛔ `/results amend review` refused for `Admin` (<@77>) — {reason}"
    )


# ---------------------------------------------------------------------------
# Getting as far as the panel
# ---------------------------------------------------------------------------


async def test_the_panel_shows_the_staged_changes():
    """The diff is the whole basis for the decision — an admin approving a blank panel is
    approving whatever happens to be staged. The panel is the bot's shared confirm-or-keep
    panel whose press asks the queue (`AskOnConfirmView`), with "📝 Approve the changes" and
    "Keep it" (#830); its question asks to approve and says that Keep it leaves the changes
    staged, naming no button the panel lacks (#830)."""
    from leaguebot.framework.services.posting.one_shot_view import AskOnConfirmView

    cog = _make_cog()
    interaction = _interaction()

    await _review(cog, interaction, diff="P1: 25 → 26", press="reject")

    panel = _panel(interaction)
    assert "P1: 25 → 26" in panel
    assert panel.endswith(
        "Approve these changes? **Keep it** leaves them staged, with amendment mode still on."
    )
    assert "reject" not in panel
    view = next(
        call.kwargs["view"] for call in interaction.followup.send.await_args_list
        if call.kwargs.get("view") is not None
    )
    assert isinstance(view, AskOnConfirmView)
    assert [button.label for button in view.children] == [APPROVE, KEEP]


async def test_a_server_with_no_season_is_refused():
    """The refusal is recorded (#482)."""
    cog = _make_cog(season=None)
    interaction = _interaction(cog)

    stubs = await _review(cog, interaction)

    # The refusal names the archive rule (issue #224): a server whose only season is
    # completed or cancelled reaches this same branch, because the command now asks for
    # the *live* season and an archived one is never returned.
    assert "there is none" in _replied(interaction)
    assert "archive" in _replied(interaction)
    stubs["approve"].assert_not_awaited()
    _assert_refusal_recorded(cog, interaction)


@pytest.mark.parametrize(
    "state",
    [
        pytest.param(SimpleNamespace(amendment_active=False), id="inactive"),
        pytest.param(None, id="no_state_row"),
    ],
)
async def test_a_season_not_in_amendment_mode_is_refused(state):
    """There is no modification store to review; `/results amend toggle` is what opens one,
    and approving against an inactive mode would write nothing while reporting success. No
    state row at all, as against a row saying inactive, gets the same answer, and the `None`
    would otherwise be read for an attribute. The refusal is recorded (#482)."""
    cog = _make_cog()
    interaction = _interaction(cog)

    stubs = await _review(cog, interaction, state=state)

    assert _replied(interaction) == "❌ Amendment mode is not active."
    stubs["approve"].assert_not_awaited()
    _assert_refusal_recorded(cog, interaction)


async def test_the_command_is_refused_while_the_module_is_off():
    """Refused before it defers, as today; the refusal is recorded (#482)."""
    cog = _make_cog(enabled=False)
    interaction = _interaction(cog)

    stubs = await _review(cog, interaction)

    assert _replied(interaction) == (
        "❌ The Results & Standings module is not enabled on this server."
    )
    interaction.response.defer.assert_not_awaited()
    stubs["approve"].assert_not_awaited()
    _assert_refusal_recorded(cog, interaction)


async def test_the_command_defers_before_reading():
    """Reading the store and building a diff is more than a three-second job on a full
    season."""
    cog = _make_cog()
    interaction = _interaction()

    await _review(cog, interaction, press="reject")

    interaction.response.defer.assert_awaited_once()


# ---------------------------------------------------------------------------
# The ordering fault, shown before the decision
# ---------------------------------------------------------------------------


async def test_an_out_of_order_table_is_named_in_the_panel():
    """So an admin can see what is wrong with it while deciding, rather than press Approve
    and be refused."""
    cog = _make_cog()
    interaction = _interaction()

    await _review(
        cog,
        interaction,
        panel_errors=["Feature Race: P2 (26) is worth more than P1 (25)"],
        press="reject",
    )

    panel = _panel(interaction)
    assert "cannot be approved" in panel
    assert "P2 (26) is worth more than P1 (25)" in panel


async def test_the_panel_says_how_to_repair_it():
    """An admin shown a fault with no next step reverts the whole amendment, which throws
    away every correct change staged alongside the broken one."""
    cog = _make_cog()
    interaction = _interaction()

    await _review(cog, interaction, panel_errors=["P2 beats P1"], press="reject")

    panel = _panel(interaction)
    assert "lower position cannot be worth as much" in panel
    assert "/results amend revert" in panel


async def test_every_ordering_fault_is_listed():
    """Not the first: an admin repairing one at a time through four panels is four chances
    to give up and revert."""
    cog = _make_cog()
    interaction = _interaction()

    await _review(
        cog, interaction, panel_errors=["P2 beats P1", "P5 beats P4"], press="reject"
    )

    panel = _panel(interaction)
    assert "P2 beats P1" in panel
    assert "P5 beats P4" in panel


async def test_a_sound_table_earns_no_warning():
    """The warning has to mean something; one on every panel would be read past."""
    cog = _make_cog()
    interaction = _interaction()

    await _review(cog, interaction, panel_errors=[], press="reject")

    assert "cannot be approved" not in _panel(interaction)


async def test_the_panel_does_not_refuse_the_button():
    """The fault is shown, not enforced here — an admin may still press Approve, and the
    change's check, when the queue is asked, is what actually stops it."""
    cog = _make_cog()
    interaction = _interaction()

    stubs = await _review(
        cog,
        interaction,
        panel_errors=["P2 beats P1"],
        press="approve",
    )

    stubs["approve"].assert_awaited_once()


# ---------------------------------------------------------------------------
# Approving
# ---------------------------------------------------------------------------


async def test_approving_asks_the_queue_for_the_season_s_approval():
    """One ask, of the points approval's kind, naming the season by id and number and the staged
    changes the panel listed, so that nothing else is approved (#922), through
    the press of "📝 Approve the changes" and under the command's name. The panel itself reads
    "✅ Confirmed. The outcome follows.", with no buttons left (#750, #830)."""
    from leaguebot.results.services.points.points_amendment_change import KIND

    cog = _make_cog()
    interaction = _interaction()

    stubs = await _review(cog, interaction, press="approve")

    stubs["approve"].assert_awaited_once()
    call = stubs["approve"].await_args
    kind, payload = call.args
    assert kind == KIND
    assert {**payload, "listed": list(payload.get("listed", []))} == {
        "season_id": SEASON_ID, "season_number": 1, "listed": ["P1: 25 → 26"],
    }
    assert call.kwargs["interaction"] is interaction.pressed_by
    assert call.kwargs["what"] == "`/results amend review`"
    assert panel_closings(interaction.pressed_by.response.edit_message) == [CONFIRMED]


# ---------------------------------------------------------------------------
# Rejecting, and walking away
# ---------------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_rejecting_leaves_amendment_mode_active():
    """Rejection, now "Keep it", is "not these changes", not "abandon the amendment" —
    conflating the two would throw away an evening's staging on a misread button. The panel
    itself reads "↩️ Kept. Nothing was done from this confirmation.", with no
    buttons left and no separate message sent (#750, #830)."""
    cog = _make_cog()
    interaction = _interaction()

    await _review(cog, interaction, press="reject")

    assert panel_closings(interaction.pressed_by.response.edit_message) == [KEPT]
    assert "Kept." not in _replied(interaction)


#: What the lapsed panel reads, and what the log says beneath its cancel or lapse (#979).
_REVIEW_LAPSED = (
    "⏱️ This confirmation lapsed. Nothing was done from it. "
    "Run `/results amend review` again if it is still needed."
)
_NOTHING_DONE = (
    "Nothing was done from this confirmation. "
    "Run `/results amend review` again if it is still needed."
)


@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_a_rejection_is_recorded_as_a_cancel():
    """Nothing was done from the review, and the line says so and what to do next, claiming
    nothing of how the amendment stands (#482, #979)."""
    cog = _make_cog()

    stubs = await _review(cog, _interaction(), press="reject")

    stubs["approve"].assert_not_awaited()
    lines = _logged_lines(cog)
    assert [line for line in lines if line.startswith("↩️")] == [
        f"↩️ `/results amend review` cancelled by `Admin` (<@77>)\n  {_NOTHING_DONE}"
    ]
    assert not any(line.startswith(("⛔", "⌛")) for line in lines)


@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_a_panel_nobody_answers_changes_nothing():
    """The panel lapses after five minutes (#482): the panel itself, a follow-up sent as a
    message it is bound to, reads "⏱️ This confirmation lapsed. Nothing was done from it. Run
    `/results amend review` again if it is still needed.", with no buttons left (#750), and one lapse line names who ran it — neither approved nor
    rejected, the amendment left as it was. The panel noted itself open on the queue as it was
    posted, naming Admin and the review as its lapse line does, so that a stop while it stood
    would have the next start record the same lapse, "It lapsed when the bot stopped." beneath
    (#750)."""
    cog = _make_cog()
    interaction = _interaction()

    stubs = await _review(cog, interaction, press=None)
    await settle_background()

    panel_call = next(
        call for call in interaction.followup.send.await_args_list if "view" in call.kwargs
    )
    assert panel_call.kwargs["view"].timeout == 300
    assert panel_call.kwargs.get("wait") is True
    stubs["approve"].assert_not_awaited()
    assert "rejected" not in _replied(interaction)
    message = interaction.followup.send.return_value
    assert panel_closings(message.edit) == [_REVIEW_LAPSED]
    assert panel_closings(interaction.edit_original_response) == []
    lines = _logged_lines(cog)
    (lapse,) = [line for line in lines if line.startswith("⌛")]
    assert lapse == (
        f"⌛ `/results amend review` lapsed unconfirmed (started by `Admin` (<@77>))"
        f"\n  {_NOTHING_DONE}"
    )
    assert not any(line.startswith(("⛔", "↩️")) for line in lines)
    assert lapses_at_next_start(cog.bot.change_queue.ask) == [
        f"{lapse}\n  It lapsed when the bot stopped."
    ]


async def test_posting_the_panel_writes_one_line_naming_who_ran_it():
    """A later cancel or lapse line reads against it (#482)."""
    cog = _make_cog()

    await _review(cog, _interaction(), press="reject")

    posted = [
        line
        for line in _logged_lines(cog)
        if line.startswith("`Admin` (<@77>) | /results amend review")
    ]
    assert len(posted) == 1
    assert "Success" not in posted[0]


async def test_a_press_is_answered_through_its_own_interaction():
    """The command's token can run out long before the approval finishes (D1): the queue is
    handed the press, its response already spent closing the panel in place (#750), so its
    acknowledgement follows the press, and the command's spent token is never used after the
    panel."""
    cog = _make_cog()
    interaction = _interaction()

    async def _spent_after_the_panel(*_args, **kwargs):
        if "view" in kwargs:
            return MagicMock(edit=AsyncMock())
        raise discord.NotFound(MagicMock(status=404, reason="Not Found"), "Unknown Webhook")

    interaction.followup.send = AsyncMock(side_effect=_spent_after_the_panel)
    answered_when_asked: list[bool] = []

    async def _ask(*_args, **kwargs):
        answered_when_asked.append(kwargs["interaction"].response.is_done())

    cog.bot.approval_asks = AsyncMock(side_effect=_ask)

    stubs = await _review(cog, interaction, press="approve")

    stubs["approve"].assert_awaited_once()
    assert stubs["approve"].await_args.kwargs["interaction"] is interaction.pressed_by
    assert answered_when_asked == [True]
    assert interaction.followup.send.await_count == 1, "the spent token was used again"


# ---------------------------------------------------------------------------
# An amendment that could not be published is refused entire (#187)
#
# Either everything succeeds or everything fails. The approval used to overwrite the
# season's points, discover afterwards that it could not repost them, swallow that into
# the host's log file, and tell the manager the championship had been republished.
# ---------------------------------------------------------------------------

CHANNEL_FAULT = "**Alpha** — the standings channel (id 502) is not in the server."


async def test_the_panel_names_a_channel_that_has_gone_missing():
    """The fault is shown while the decision is being taken, as the ordering's is."""
    cog = _make_cog()
    interaction = _interaction()

    await _review(cog, interaction, panel_faults=[CHANNEL_FAULT])

    panel = _panel(interaction)
    assert "could not" in panel and "published" in panel
    assert CHANNEL_FAULT in panel


async def test_the_panel_says_which_command_repairs_the_channel():
    """A refusal that does not say what to do next sends a manager hunting."""
    cog = _make_cog()
    interaction = _interaction()

    await _review(cog, interaction, panel_faults=[CHANNEL_FAULT])

    panel = _panel(interaction)
    assert "/results channel standings" in panel
    assert "/results amend review" in panel


async def test_the_panel_says_nothing_would_be_changed():
    """The whole point of refusing before the write is that nothing is lost."""
    cog = _make_cog()
    interaction = _interaction()

    await _review(cog, interaction, panel_faults=[CHANNEL_FAULT])

    assert "nothing would" in _panel(interaction).lower()


async def test_the_panel_names_both_faults_when_both_apply():
    """Two refusals, two repairs — a panel showing one would send the manager back twice.

    The two checks are independent and the panel is where they meet: the ordering is the
    staged table's own fault and the channels are the server's, and a manager who repaired
    only the one the panel mentioned would press Approve and be refused again for the
    other. At the press they cannot both be reported — an exception carries one refusal —
    so the panel is the only surface that can name both, which is what this pins.
    """
    cog = _make_cog()
    interaction = _interaction()

    await _review(
        cog,
        interaction,
        panel_errors=["Config '100%' Feature Race: position 1 (10 pts) < position 2 (25 pts)"],
        panel_faults=[CHANNEL_FAULT],
    )

    panel = _panel(interaction)
    assert "the points would be out of order" in panel
    assert "position 1 (10 pts) < position 2 (25 pts)" in panel
    assert "could not" in panel and "published" in panel
    assert CHANNEL_FAULT in panel


REACH_FAULT = (
    "The bot is not in this server, so nothing can be reposted. "
    "Check that it is still a member and try again."
)


@pytest.mark.parametrize("kind", ["REACH", "SEASON"], ids=["bot-not-in-server", "season-unread"])
async def test_the_panel_names_no_channel_command_for_a_fault_that_is_not_a_channel(kind):
    """The panel is drawn while the approval is refused for a fault that is not a channel's: the
    bot is no longer in the league's server, or the season cannot be read. No channel command
    would mend either, so the panel names none. The server fault is shown with its own next step,
    and the panel says nothing would be changed; the season's is shown under a heading of its
    own, "Nothing would be changed." beneath it, with no publishing heading and no bullet."""
    from leaguebot.results.services.points.points_amendment_faults import (
        ApprovalFaultKind,
        ApprovalFaults,
    )

    cog = _make_cog()
    interaction = _interaction()
    line = REACH_FAULT if kind == "REACH" else "The season could not be read."

    await _review(cog, interaction, reported=ApprovalFaults((line,), ApprovalFaultKind[kind]))

    panel = _panel(interaction)
    assert "Repair the channels" not in panel
    if kind == "REACH":
        assert REACH_FAULT in panel
        assert "nothing would" in panel.lower()
        assert "/results channel" not in panel
    else:
        assert "the season could not be read" in panel
        assert "Nothing would be changed." in panel
        assert panel.lower().count("nothing would be changed") == 1
        assert "Approving rescores" not in panel
        assert "could not be published" not in panel
        assert "- " not in panel


async def test_a_sound_season_earns_no_channel_warning():
    """The guard against crying wolf at a correctly configured league."""
    cog = _make_cog()
    interaction = _interaction()

    await _review(cog, interaction)

    assert "could not be published" not in _panel(interaction)


async def test_the_channels_are_checked_again_at_the_press():
    """The panel stays open for five minutes, so a channel can be deleted between the diff
    being drawn and the button being pressed. The change reads them again for that reason."""
    cog = _make_cog()
    interaction = _interaction()

    stubs = await _review(cog, interaction, press="approve")

    # Once for the panel; the second reading is the change's check, when the queue is asked.
    stubs["faults"].assert_awaited_once()
    stubs["approve"].assert_awaited_once()


# ---------------------------------------------------------------------------
# Not while a round is being amended (#345)
# ---------------------------------------------------------------------------

AMENDING = {"round_number": 2, "division_name": "Pro", "channel_id": 8200}


async def test_the_panel_names_a_round_being_amended():
    cog = _make_cog()
    interaction = _interaction()

    await _review(cog, interaction, press="reject", held=(AMENDING,))

    panel = _panel(interaction)
    assert "cannot be approved yet" in panel
    assert "Round 2 of **Pro** is being amended in <#8200>" in panel


async def test_an_amendment_finished_after_the_panel_was_drawn_does_not_refuse():
    cog = _make_cog()

    stubs = await _review(cog, _interaction(), press="approve", held=(AMENDING, None))

    stubs["approve"].assert_awaited_once()
