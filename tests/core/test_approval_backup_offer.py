"""The backup question asked before a test-mode season is approved.

Issue #208. Approving a season arms the schedule, grants the roles and posts the lineups — a
laborious thing to build again. Under test mode the bot therefore offers to save the databases
first, so a maintainer rehearsing a season can get back to the moment before it started.

**The question is given what is left of the approval window, not a window of its own.** A review
stops describing its season five minutes after it is posted, and that is as true of a season
waiting on this question as of one waiting on the button. Leaving it unanswered therefore
*expires the approval* rather than holding it open — which is the whole reason the deadline is
carried into this method rather than a fresh timeout being started here.
`test_the_question_inherits_what_is_left_of_the_review` is what holds it, and a reader giving
the view its own sixty seconds would let a five-minute-old review approve a season it no longer
describes.

**Four answers, and two of them continue.** `save` takes the backup and proceeds; `skip`
proceeds without one; `cancel` and silence both stop the approval. Silence and cancel are
reported differently because they are different: one is a decision, the other is a review that
expired while nobody was looking. `skip` is also what a *failed* backup answers with — a backup
that cannot be taken does not refuse the season, because approving is what the manager came to
do and the failure has nothing to do with the season.

**A refusal says plainly that nothing was approved.** A maintainer who has just watched a
question time out needs to know the season is untouched rather than half-armed.

**Outside test mode there is nothing to ask.** The offer exists because a rehearsal is meant to
be undone; a real league approving a real season is not going to restore a database over it.
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.support.review_workflows import build_view, run_workflow

SERVER_ID = 13108

#: The question's view, where the approval's workflow posts it from.
_VIEW = "leaguebot.core.services.seasons.season_review_workflows.BackupBeforeApprovalView"

#: The question's text once each of its buttons is pressed, its buttons taken away.
SAVING = "💾 Saving the databases, then approving."
SKIPPING = "✅ Approving without saving."
CANCELLED = "❌ Cancelled. Nothing was approved or saved from this question."
#: The question's text once the review runs out while it goes unanswered.
EXPIRED = (
    "⏱️ This review expired while the backup question went unanswered. Nothing was approved from "
    "it. Run `/season placements-review` again if it is still needed."
)
#: What the log channel says beneath the question's cancel or its lapse.
NOT_APPROVED = (
    "Nothing was approved or saved from this question. "
    "Run `/season placements-review` again if it is still needed."
)


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


def _make_cog(*, test_mode: bool = True, config_missing: bool = False) -> SimpleNamespace:
    """A league's bot, held as the review's views hold it: the question runs with nothing of the
    season cog."""
    bot = MagicMock()
    bot.db_path = "/tmp/does-not-matter.db"
    bot.config_service = MagicMock()
    bot.config_service.get_league_server_id = AsyncMock(return_value=SERVER_ID)
    bot.config_service.get_server_config = AsyncMock(
        return_value=None if config_missing else SimpleNamespace(test_mode_active=test_mode)
    )
    # The log channel takes a line, as a real one does, so an outcome the approval or its
    # backup question records is not stopped by the test's own stand-in.
    bot.output_router.post_log = AsyncMock()
    # The time left is read from the queue's clock, here the host's.
    bot.change_queue.now = MagicMock(side_effect=lambda: datetime.now(timezone.utc))
    # The question notes itself open and ended on the queue, as the bot's bookkeeping (#750).
    bot.change_queue.ask = AsyncMock(return_value=1)
    return SimpleNamespace(bot=bot)


def _interaction():
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.user = MagicMock()
    interaction.user.id = 77
    interaction.user.display_name = "Alex"
    interaction.followup = MagicMock()
    # The message a follow-up sends, which the question posted with it is bound to and edits.
    interaction.followup.send = AsyncMock(return_value=MagicMock(edit=AsyncMock()))
    return interaction


def _replied(interaction) -> str:
    return "\n".join(
        str(call.args[0])
        for call in interaction.followup.send.await_args_list
        if call.args
    )


def _view_of(interaction):
    for call in interaction.followup.send.await_args_list:
        if "view" in call.kwargs:
            return call.kwargs["view"]
    return None


def _closings(*edits) -> list[str]:
    """The texts the question was closed with, its buttons taken away, through any of *edits*:
    a press's own response, or the edit the question was bound to."""
    return [
        call.kwargs.get("content")
        for edit in edits
        for call in edit.await_args_list
        if "view" in call.kwargs and call.kwargs["view"] is None
    ]


async def _settle() -> None:
    """Let the work the question started in the background run to its end."""
    from leaguebot.framework.utils import background

    for _ in range(5):
        await asyncio.sleep(0)
        if background._running:
            await asyncio.gather(*list(background._running), return_exceptions=True)


def _backup_state(*, exists: bool = True, locked: bool = False):
    return SimpleNamespace(
        exists=exists,
        locked=locked,
        locked_by="someone",
        readable=True,
        size_bytes=4096,
        taken_at=datetime.now(timezone.utc),
    )


def _answering(answer: str | None):
    """Patch the view so `wait()` returns immediately with *answer* already set."""

    class _View:
        def __init__(self, *, timeout=None, **_services):
            self.answer = answer
            self.timeout = timeout

        def bind(self, edit):
            """Bound to the question's message once it is posted, as the real view is."""

        async def wait(self):
            return None

    return patch(_VIEW, new=_View)


async def _offer(cog, interaction, *, minutes_left: float = 5, state=None, answer=None):
    deadline = datetime.now(timezone.utc) + timedelta(minutes=minutes_left)
    with patch(
        "leaguebot.core.services.upkeep.backup_service.state", return_value=state or _backup_state()
    ), _answering(answer):
        return await run_workflow(
            "offer_backup_before_approving", cog.bot, interaction, deadline=deadline
        )


async def _asked(cog, interaction, answer: str | None, *, press=None):
    """Put the real backup question on *interaction* with five minutes of the review left, and
    answer it: Cancel pressed by *press* where *answer* is "cancel", or, where it is None, left
    until the review runs out, as Discord times a view out. Returns whether the approval goes
    on."""
    deadline = datetime.now(timezone.utc) + timedelta(minutes=5)
    with patch(
        "leaguebot.core.services.upkeep.backup_service.state", return_value=_backup_state()
    ):
        offered = asyncio.ensure_future(run_workflow(
            "offer_backup_before_approving", cog.bot, interaction, deadline=deadline
        ))
        for _ in range(50):
            await asyncio.sleep(0)
            if _view_of(interaction) is not None:
                break
        view = _view_of(interaction)
        assert view is not None, "the question was never asked"
        if answer == "cancel":
            await _press(view, "cancel", press if press is not None else _button_interaction())
        else:
            await view.on_timeout()
        view.stop()
        proceed = await asyncio.wait_for(offered, 5)
    await _settle()
    return proceed


# ---------------------------------------------------------------------------
# When the question is asked at all
# ---------------------------------------------------------------------------


async def test_a_league_not_in_test_mode_is_not_asked():
    """The offer exists because a rehearsal is meant to be undone; a real league approving
    a real season is not going to restore a database over it."""
    cog = _make_cog(test_mode=False)
    interaction = _interaction()

    assert await _offer(cog, interaction) is True
    interaction.followup.send.assert_not_awaited()


async def test_a_server_with_no_configuration_is_not_asked():
    cog = _make_cog(config_missing=True)
    interaction = _interaction()

    assert await _offer(cog, interaction) is True
    assert _view_of(interaction) is None


async def test_a_test_mode_league_is_asked():
    cog = _make_cog(test_mode=True)
    interaction = _interaction()

    await _offer(cog, interaction, answer="skip")

    assert "Save the databases before approving" in _replied(interaction)


async def test_the_question_says_what_approving_costs_to_redo():
    """A maintainer weighing the question needs to know what they would be rebuilding."""
    cog = _make_cog()
    interaction = _interaction()

    await _offer(cog, interaction, answer="skip")

    replied = _replied(interaction)
    assert "arms the schedule" in replied
    assert "laborious thing to build again" in replied


# ---------------------------------------------------------------------------
# The approval window
# ---------------------------------------------------------------------------


async def test_a_review_that_has_already_expired_asks_nothing():
    """There is no window left to answer in, so asking would be a question nobody could
    answer in time."""
    cog = _make_cog()
    interaction = _interaction()

    proceed = await _offer(cog, interaction, minutes_left=-1)

    assert proceed is False
    assert _view_of(interaction) is None
    assert "expired before the season could be approved" in _replied(interaction)


async def test_the_question_inherits_what_is_left_of_the_review():
    """Not a window of its own. A review stops describing its season five minutes after it
    is posted, and that is as true of one waiting on this question as of one waiting on the
    button — a fresh sixty seconds here would let a stale review approve a season it no
    longer describes."""
    cog = _make_cog()
    interaction = _interaction()
    captured: list[float] = []

    class _View:
        def __init__(self, *, timeout=None, **_services):
            captured.append(timeout)
            self.answer = "skip"

        def bind(self, edit):
            """Bound to the question's message once it is posted, as the real view is."""

        async def wait(self):
            return None

    deadline = datetime.now(timezone.utc) + timedelta(minutes=2)
    with patch("leaguebot.core.services.upkeep.backup_service.state", return_value=_backup_state()), patch(
        _VIEW, new=_View
    ):
        await run_workflow(
            "offer_backup_before_approving", cog.bot, interaction, deadline=deadline
        )

    assert captured
    assert 100 < captured[0] <= 120  # what remains of the two minutes, not a fresh window

    # The stand-in above only shows what the method hands the view. The real view must keep
    # that timeout, or an unanswered question would stay open for discord's default three
    # minutes after the review had run out.
    cog.bot.member.display_name = "Alex"
    assert build_view(
        "BackupBeforeApprovalView", cog.bot, timeout=captured[0]
    ).timeout == captured[0]


async def test_the_question_says_when_the_review_expires():
    """So a maintainer weighing it knows they are on a clock, whichever way they answer."""
    cog = _make_cog()
    interaction = _interaction()

    await _offer(cog, interaction, answer="skip")

    assert "expires" in _replied(interaction)


# ---------------------------------------------------------------------------
# What the standing backup is said to be
# ---------------------------------------------------------------------------


async def test_an_existing_backup_is_named_as_one_that_would_be_replaced():
    """Saying yes would overwrite it, which is a cost the maintainer may not want."""
    cog = _make_cog()
    interaction = _interaction()

    await _offer(cog, interaction, state=_backup_state(exists=True), answer="skip")

    assert "would be replaced" in _replied(interaction)


async def test_a_locked_backup_is_named_as_safe():
    """The lock is what a maintainer sets precisely so an afternoon's rehearsing cannot
    overwrite the save they care about."""
    cog = _make_cog()
    interaction = _interaction()

    await _offer(cog, interaction, state=_backup_state(locked=True), answer="skip")

    replied = _replied(interaction)
    assert "locked and will not be replaced" in replied


async def test_no_backup_yet_says_so():
    """Distinct from one that would be replaced — there is nothing to lose by saying yes."""
    cog = _make_cog()
    interaction = _interaction()

    await _offer(cog, interaction, state=_backup_state(exists=False), answer="skip")

    assert "Nothing is saved yet" in _replied(interaction)


# ---------------------------------------------------------------------------
# The three answers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("answer", ["save", "skip"])
async def test_a_decided_question_lets_the_approval_go_on(answer):
    """Both are decisions. Declining the backup is not the same as refusing to approve."""
    cog = _make_cog()

    assert await _offer(cog, _interaction(), answer=answer) is True


@pytest.mark.xfail(
    strict=True, reason="#979: the backup question's closing words still claim how things stand"
)
async def test_cancelling_stops_the_approval():
    """Cancel stops the approval, and the question itself says it was cancelled and that
    nothing was approved or saved from it, with no buttons left; no separate reply follows it
    (#750). Silence is said differently, as an expiry naming the way back
    (`test_a_backup_question_that_lapses_is_recorded`): one is a decision, the other a review
    that expired while nobody was looking, and a maintainer needs to know which happened."""
    cog = _make_cog()
    interaction = _interaction()
    press = _button_interaction()

    proceed = await _asked(cog, interaction, "cancel", press=press)

    assert proceed is False
    assert _closings(press.response.edit_message, interaction.followup.send.return_value.edit) == [
        CANCELLED
    ]
    assert "Nothing was approved" not in _replied(interaction)


# ---------------------------------------------------------------------------
# The view's own three buttons
# ---------------------------------------------------------------------------


def _button_interaction():
    """A press on the question, reading as Discord's does: not yet answered until it is
    deferred, replied to or its message edited, answered from then on."""
    interaction = MagicMock()
    interaction.user.display_name = "Alex"
    interaction.response = MagicMock()
    answered = {"done": False}

    async def _answer(*_args, **_kwargs):
        answered["done"] = True

    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    # A press answered by editing the message its buttons are on, as a panel closes in place.
    interaction.response.edit_message = AsyncMock(side_effect=_answer)
    interaction.response.is_done = MagicMock(side_effect=lambda: answered["done"])
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock()
    interaction.client.output_router.post_log = AsyncMock()
    return interaction


async def _view(cog=None, *, scheduler=None):
    """The backup question on *cog*'s bot, whose scheduler is *scheduler*, or by default one
    that can be paused and names a job store no test reads, as the bot always carries one."""
    from tests.support.scheduler import PausingScheduler

    cog = cog or _make_cog()
    cog.bot.scheduler_service = scheduler or PausingScheduler("/tmp/not-read-jobs.db")
    cog.bot.member.display_name = "Alex"
    return build_view("BackupBeforeApprovalView", cog.bot, timeout=60)


def _press(view, name, interaction):
    """A decorated button leaves the plain function on the class and a Button on the
    instance, so the body is reached through the class."""
    return getattr(type(view), name)(view, interaction, MagicMock())


async def test_the_scheduler_is_paused_for_the_copy():
    """Exactly as `/test-mode backup save` pauses it: the job store is written on the event
    loop, and a job added mid-copy tears."""
    from tests.support.scheduler import PausingScheduler

    scheduler = PausingScheduler("/tmp/not-read-jobs.db")
    view = await _view(scheduler=scheduler)
    during: list[list[str]] = []

    with patch("leaguebot.core.services.upkeep.backup_service.save") as save:
        save.side_effect = lambda *a, **k: during.append(list(scheduler.events))
        await _press(view, "save", _button_interaction())

    assert during == [["pause"]]
    assert scheduler.events == ["pause", "resume"]


async def test_a_paused_scheduler_is_resumed_even_when_the_copy_fails():
    """Otherwise a failed backup silently stops every scheduled session the league has."""
    from tests.support.scheduler import PausingScheduler

    scheduler = PausingScheduler("/tmp/not-read-jobs.db")
    view = await _view(scheduler=scheduler)

    from leaguebot.core.services.upkeep import backup_service

    with patch("leaguebot.core.services.upkeep.backup_service.save", side_effect=backup_service.BackupError("nope")):
        await _press(view, "save", _button_interaction())

    assert scheduler.events == ["pause", "resume"]


async def test_a_backup_that_cannot_be_taken_still_approves():
    """The manager asked for a convenience and is told it was not available; approving is
    what they actually came to do, and making them run the review again for a reason that
    has nothing to do with the season is the worse answer."""
    view = await _view()
    interaction = _button_interaction()

    from leaguebot.core.services.upkeep import backup_service

    with patch(
        "leaguebot.core.services.upkeep.backup_service.save", side_effect=backup_service.BackupError("no room")
    ):
        await _press(view, "save", interaction)

    assert view.answer == "skip"
    assert "no room" in str(interaction.followup.send.await_args.args[0])


async def test_approving_without_saving_asks_for_no_backup():
    view = await _view()

    with patch("leaguebot.core.services.upkeep.backup_service.save") as save:
        await _press(view, "skip", _button_interaction())

    save.assert_not_called()
    assert view.answer == "skip"


async def test_cancelling_is_distinguishable_from_declining_the_backup():
    """They read alike on the screen and mean opposite things: one approves the season
    without a backup, the other approves nothing at all."""
    declined = await _view()
    cancelled = await _view()

    await _press(declined, "skip", _button_interaction())
    await _press(cancelled, "cancel", _button_interaction())

    assert declined.answer != cancelled.answer
    assert cancelled.answer == "cancel"


@pytest.mark.parametrize(("name", "said"), [
    ("save", SAVING),
    ("skip", SKIPPING),
    pytest.param("cancel", CANCELLED, marks=pytest.mark.xfail(
        strict=True, reason="#979: the backup question's closing words still claim how things stand")),
], ids=["save", "skip", "cancel"])
async def test_every_button_closes_the_panel(name, said):
    """A view left running holds the approval open past the answer it already has: each
    button stops it, and the question itself says what was answered, with no buttons left
    (#750)."""
    view = await _view()
    interaction = _button_interaction()

    with patch("leaguebot.core.services.upkeep.backup_service.save"):
        await _press(view, name, interaction)
    await _settle()

    assert view.is_finished()
    assert _closings(interaction.response.edit_message) == [said]


async def test_silence_leaves_no_answer():
    """Which is how the caller tells an expired review from a deliberate decision."""
    view = await _view()

    assert view.answer is None


# ---------------------------------------------------------------------------
# What the log channel holds for the question (#482)
# ---------------------------------------------------------------------------
#
# The core specification's "The record of what changed": a confirmation cancelled or left to
# lapse is recorded, naming the member, saying that nothing was done from that confirmation and
# what to do next; a refusal is one line naming the member and why; a failure is recorded as every
# failure is. Alex (id 77) is the league manager approving the season, under test mode.

def _recording_cog() -> SimpleNamespace:
    """A test-mode league whose bot keeps every log line and finds Alex on its server by id."""
    cog = _make_cog()
    cog.bot.output_router.post_log = AsyncMock()
    alex = MagicMock()
    alex.id = 77
    alex.display_name = "Alex"
    guild = MagicMock()
    guild.get_member = MagicMock(side_effect=lambda uid: alex if uid == 77 else None)
    cog.bot.get_guild = MagicMock(return_value=guild)
    from tests.support.scheduler import PausingScheduler

    cog.bot.scheduler_service = PausingScheduler("/tmp/not-read-jobs.db")
    return cog


def _alex_approving(cog):
    """Alex's press of ✅ Approve, already deferred, as the backup question is asked from it."""
    interaction = _interaction()
    interaction.user.display_name = "Alex"
    interaction.client = cog.bot
    interaction.response.is_done = MagicMock(return_value=True)
    return interaction


def _alex_pressing(cog):
    """Alex's press of a button on the backup question, reading as Discord's does: not yet
    answered until the button defers, answered from then on."""
    interaction = _button_interaction()
    interaction.user = MagicMock()
    interaction.user.id = 77
    interaction.user.display_name = "Alex"
    interaction.client = cog.bot
    answered = {"done": False}

    async def _defer(*_args, **_kwargs):
        answered["done"] = True

    interaction.response.defer = AsyncMock(side_effect=_defer)
    interaction.response.is_done = MagicMock(side_effect=lambda: answered["done"])
    interaction.response.send_message = AsyncMock()
    # A press answered by editing the message its buttons are on, as a panel closes in place.
    interaction.response.edit_message = AsyncMock(side_effect=_defer)
    return interaction


def _logged(cog) -> list[str]:
    return [call.args[0] for call in cog.bot.output_router.post_log.await_args_list]


@pytest.mark.xfail(
    strict=True, reason="#979: the backup question's closing words still claim how things stand"
)
async def test_cancelling_the_backup_question_is_recorded():
    """Alex approves a test-mode season, is asked about a backup, and presses ❌ Cancel.

    Nothing is approved, as today, and the log gets one cancel line naming Alex, saying
    beneath it that nothing was approved or saved from this question and what to do next.
    """
    cog = _recording_cog()
    interaction = _alex_approving(cog)

    assert await _asked(cog, interaction, "cancel", press=_alex_pressing(cog)) is False

    lines = _logged(cog)
    assert len(lines) == 1, lines
    head, *beneath = lines[0].splitlines()
    assert head.startswith("↩️ "), head
    assert "/season placements-review" in head, head
    assert head.endswith("cancelled by `Alex` (<@77>)"), head
    detail = " ".join(text.strip() for text in beneath)
    assert detail == NOT_APPROVED


@pytest.mark.parametrize(
    "minutes_left,said,recorded",
    [
        pytest.param(
            5,
            "expired while the backup question went unanswered",
            NOT_APPROVED,
            id="unanswered",
            marks=pytest.mark.xfail(
                strict=True,
                reason="#979: the backup question's closing words still claim how things stand",
            ),
        ),
        pytest.param(
            -1,
            "⏱️ This review expired before the season could be approved. "
            "Run `/season placements-review` again. **Nothing has been approved.**",
            "This review expired before the season could be approved. "
            "Run `/season placements-review` again. Nothing has been approved.",
            id="expired_before_asked",
        ),
    ],
)
async def test_a_backup_question_that_lapses_is_recorded(minutes_left, said, recorded):
    """Alex approves a test-mode season and the review runs out: either the backup question is
    left unanswered until the review's five minutes are up, or they were already up before it
    could be asked. The review is stale by then, so holding it open would approve a season the
    report no longer describes.

    Nothing is approved, as today, and the log gets one lapse line naming Alex as the member who
    started the approval. A question left unanswered says its expiry in itself, posted as a
    message it is bound to, with no buttons left and no reply beside it (#750), and beneath its
    line the log says that nothing was approved or saved from it (#979); a review that ran out
    before the question was asked is told so in a reply, whose own words go beneath its line.
    """
    cog = _recording_cog()
    interaction = _alex_approving(cog)

    if minutes_left > 0:
        assert await _asked(cog, interaction, None) is False
        offer = next(
            call for call in interaction.followup.send.await_args_list if "view" in call.kwargs
        )
        assert offer.kwargs.get("wait") is True
        assert _closings(interaction.followup.send.return_value.edit) == [EXPIRED]
        assert said not in _replied(interaction)
    else:
        assert await _offer(cog, interaction, minutes_left=minutes_left, answer="save") is False
        assert _replied(interaction) == said
    lines = _logged(cog)
    assert len(lines) == 1, lines
    head, *beneath = lines[0].splitlines()
    assert head.startswith("⌛ "), head
    assert "/season placements-review" in head, head
    assert head.endswith("lapsed unconfirmed (started by `Alex` (<@77>))"), head
    detail = " ".join(text.strip() for text in beneath)
    assert detail == recorded


async def test_a_backup_saved_before_approving_writes_its_own_line():
    """Alex presses 💾 Save, then approve, and the backup is written.

    He is told it was saved and how to restore it, as today — a save nobody knows how to undo
    is not the safety net it was offered as — and the log gets a success line of its own for the
    backup, so the record holds it whatever the approval then does.
    """
    cog = _recording_cog()
    view = await _view(cog)
    interaction = _alex_pressing(cog)

    with patch("leaguebot.core.services.upkeep.backup_service.save") as save:
        await _press(view, "save", interaction)

    save.assert_called_once()
    assert view.answer == "save"
    assert "/test-mode backup restore" in str(interaction.followup.send.await_args.args[0])
    lines = _logged(cog)
    assert len(lines) == 1, lines
    head = lines[0].splitlines()[0]
    assert head.startswith("`Alex` (<@77>) | "), head
    assert head.endswith("/season placements-review backup | Success"), head


async def test_a_save_that_outlasts_the_question_s_window_still_approves():
    """Alex presses 💾 Save, then approve with half a second of the review left, and the copy runs
    on past it. The save was his answer, so the window running out mid-copy neither stops the
    question nor records it as lapsed: once the copy is over, the approval goes on (#750)."""
    from discord.ui.view import ViewStore

    cog = _recording_cog()
    interaction = _alex_approving(cog)
    press = _alex_pressing(cog)
    window = 0.5
    posted = interaction.followup.send.return_value

    async def _send(*_args, **kwargs):
        # Registered as discord.py registers a view sent with its message, which starts its timer.
        if "view" in kwargs:
            ViewStore(MagicMock()).add_view(kwargs["view"], message_id=1)
        return posted

    async def _post_log(*_args, **_kwargs):
        await asyncio.sleep(0.05)  # a real log channel waits on Discord

    def _copy(*_args, **_kwargs):
        time.sleep(window * 2)  # the copy holds the bot until the window is over

    interaction.followup.send.side_effect = _send
    cog.bot.output_router.post_log.side_effect = _post_log
    deadline = datetime.now(timezone.utc) + timedelta(seconds=window)
    with patch(
        "leaguebot.core.services.upkeep.backup_service.state", return_value=_backup_state()
    ), patch("leaguebot.core.services.upkeep.backup_service.save", side_effect=_copy):
        offered = asyncio.ensure_future(run_workflow(
            "offer_backup_before_approving", cog.bot, interaction, deadline=deadline
        ))
        for _ in range(50):
            await asyncio.sleep(0)
            if _view_of(interaction) is not None:
                break
        view = _view_of(interaction)
        assert view is not None, "the question was never asked"
        await _press(view, "save", press)
        proceed = await asyncio.wait_for(offered, 5)
    await _settle()

    assert proceed is True
    assert view.answer == "save"
    assert not any("lapsed" in line for line in _logged(cog))
    assert EXPIRED not in _closings(press.response.edit_message, posted.edit)


async def test_a_backup_refused_is_recorded_with_its_reason():
    """Alex presses 💾 Save, then approve, but the backup cannot be taken for a reason the bot
    is not at fault for (here: 'the saved backup is locked').

    He gets today's reply word for word and the approval goes on; the log gets one refusal line
    naming Alex and the save button, with the reason.
    """
    from leaguebot.core.services.upkeep import backup_service

    cog = _recording_cog()
    view = await _view(cog)
    interaction = _alex_pressing(cog)

    with patch(
        "leaguebot.core.services.upkeep.backup_service.save",
        side_effect=backup_service.BackupError("the saved backup is locked"),
    ):
        await _press(view, "save", interaction)

    assert view.answer == "skip"
    assert interaction.followup.send.await_args.args[0] == (
        "⚠️ The backup was not taken — the saved backup is locked\nApproving the season anyway."
    )
    lines = _logged(cog)
    assert len(lines) == 1, lines
    refused, _, reason = lines[0].partition(" refused for `Alex` (<@77>) — ")
    assert refused.startswith("⛔ "), lines[0]
    assert "Save, then approve" in refused, lines[0]
    assert reason == "the saved backup is locked"


@pytest.mark.parametrize("fault", ["backup_fault", "unexpected_error"])
async def test_a_backup_stopped_by_a_fault_is_recorded_and_the_approval_goes_on(fault):
    """Alex presses 💾 Save, then approve, and the copy stops on a fault in the bot.

    He gets the standard failure reply saying the backup was not taken and the season is being
    approved anyway, never the fault's own text — a manager cannot act on a traceback, and the
    season is not the thing that went wrong; the approval goes on; and the log gets one failure
    line naming Alex and the save button. The reply's outcome is the core specification's
    "Saving a season before its placements are confirmed": "The manager shall be told that it was
    not taken and the confirmation shall continue".
    """
    from leaguebot.core.services.upkeep import backup_service

    error = (
        backup_service.BackupFault("bot.db could not be copied: disk full")
        if fault == "backup_fault"
        else OSError("truncated")
    )
    cog = _recording_cog()
    view = await _view(cog)
    interaction = _alex_pressing(cog)

    with patch("leaguebot.core.services.upkeep.backup_service.save", side_effect=error):
        await _press(view, "save", interaction)

    assert view.answer == "skip"
    replied = str(interaction.followup.send.await_args.args[0])
    assert replied.startswith("❌ ") and "stopped on a fault in the bot" in replied, replied
    assert "not taken" in replied and "anyway" in replied, replied
    assert "may have been partly done" not in replied, replied
    assert str(error) not in replied
    lines = _logged(cog)
    assert len(lines) == 1, lines
    assert lines[0].startswith("❌ "), lines[0]
    assert "Save, then approve" in lines[0], lines[0]
    assert "failed for `Alex` (<@77>) — the bot hit an internal fault." in lines[0], lines[0]
    assert type(error).__name__ not in lines[0], lines[0]


async def test_a_backup_question_asked_again_for_the_season_replaces_the_older_and_approves_nothing():
    """Alex approves test-mode season 7 and is asked about a backup; before it is answered, Sam's
    approval of the same season asks it again. Alex's question closes in place saying a newer
    confirmation has replaced it, his approval stops there with nothing saved and no answer
    given, and the log names both members and the backup question of `/season
    placements-review`. Sam's question stays live (#922)."""
    from tests.support.change_queue import REPLACED_PANEL

    cog = _recording_cog()
    # What the approval hands the question beside the bot's services: the season it is of.
    cog.bot.season_id = 7
    first, second = _alex_approving(cog), _alex_approving(cog)
    second.user = MagicMock(id=78, display_name="Sam")
    deadline = datetime.now(timezone.utc) + timedelta(minutes=5)
    with patch(
        "leaguebot.core.services.upkeep.backup_service.state", return_value=_backup_state()
    ), patch("leaguebot.core.services.upkeep.backup_service.save") as saved:
        approvals = []
        for interaction in (first, second):
            approvals.append(asyncio.ensure_future(run_workflow(
                "offer_backup_before_approving", cog.bot, interaction, deadline=deadline
            )))
            for _ in range(20):
                await asyncio.sleep(0)
        await _settle()
        older, newer = _view_of(first), _view_of(second)
        try:
            assert _closings(first.followup.send.return_value.edit) == [REPLACED_PANEL]
            assert await asyncio.wait_for(approvals[0], 5) is False
            assert older.answer is None
            assert not newer.is_finished() and not approvals[1].done()
        finally:
            for view in (older, newer):
                view.stop()
            await asyncio.wait(approvals, timeout=5)
    await _settle()

    saved.assert_not_called()
    [line] = _logged(cog)
    head, *beneath = line.splitlines()
    assert head.startswith("↪️ "), head
    assert "backup question" in head and "/season placements-review" in head, head
    assert head.endswith("was replaced by a newer one from `Sam` (<@78>)"), head
    assert "`Alex` (<@77>)" in head, head
    assert [text.strip() for text in beneath] == ["Nothing was done from the older one."]
