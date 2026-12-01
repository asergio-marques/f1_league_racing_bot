"""The backup offered between the last gate and the commit, under test mode.

Approving is where a test season becomes hard to repeat: the schedule is armed, the roles
granted, the lineups and calendars posted. So under test mode the approval pauses to offer
a save first — placed after every validation and before every write, which is the only
moment a backup is worth taking. Earlier it saves a season that may turn out unapprovable;
later, one already committed.

The rule with teeth is the timing. The question is given **what remains** of the approval
window rather than a window of its own, so a review whose question goes unanswered expires
exactly when it would have expired anyway. Anything else would let a manager hold a review
open indefinitely by not answering, and approve a season the report no longer describes.
`test_approval_backup_offer.py::test_the_question_inherits_what_is_left_of_the_review` pins it,
both what the approval hands the question and the real view keeping that timeout, and that
file holds the cases where no question is asked at all and the answers that let the
approval go on.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from tests.support.review_workflows import build_view, run_workflow
from tests.support.scheduler import PausingScheduler

SERVER_ID = 9100

NOT_YET = (
    "#750: the backup question is not yet a one-shot panel that says its cancel and its expiry "
    "in the question"
)


def _view_class():
    """The question's view, `season_review_workflows.BackupBeforeApprovalView`."""
    from leaguebot.core.services.seasons.season_review_workflows import BackupBeforeApprovalView

    return BackupBeforeApprovalView


async def _offer(cog, interaction, deadline):
    """Put the backup question, as the approval does after its last gate."""
    return await run_workflow(
        "offer_backup_before_approving", cog.bot, interaction, deadline=deadline
    )


def _cog(*, test_mode: bool = True, db_path: str = ":memory:"):
    cog = SimpleNamespace(bot=MagicMock())
    cog.bot.db_path = db_path
    cog.bot.config_service.get_server_config = AsyncMock(
        return_value=SimpleNamespace(test_mode_active=test_mode)
    )
    cog.bot.scheduler_service = PausingScheduler(db_path)
    # The time left is read from the queue's clock, here the host's.
    cog.bot.change_queue.now = MagicMock(side_effect=lambda: datetime.now(timezone.utc))
    # The log channel takes a line, as a real one does, so a save that records itself is not
    # stopped by the test's own stand-in.
    cog.bot.output_router.post_log = AsyncMock()
    # The question notes itself open and ended on the queue, as the bot's bookkeeping (#750).
    cog.bot.change_queue.ask = AsyncMock(return_value=1)
    return cog


def _interaction():
    """A press or an approval nothing has answered yet: deferring it, replying to it or editing
    the message its buttons are on answers it, as Discord's does."""
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    answered = {"done": False}

    async def _answer(*_args, **_kwargs):
        answered["done"] = True

    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    # A press answered by editing the message its buttons are on, as a panel closes in place.
    interaction.response.edit_message = AsyncMock(side_effect=_answer)
    interaction.response.is_done = MagicMock(side_effect=lambda: answered["done"])
    # The message a follow-up sends, which the question posted with it is bound to and edits.
    interaction.followup.send = AsyncMock(return_value=MagicMock(edit=AsyncMock()))
    interaction.client.output_router.post_log = AsyncMock()
    return interaction


def _closed_with(*edits) -> str:
    """The text the question was closed with, its buttons taken away, through any of *edits*:
    a press's own response, or the edit the question was bound to."""
    return "\n".join(
        str(call.kwargs.get("content"))
        for edit in edits
        for call in edit.await_args_list
        if "view" in call.kwargs and call.kwargs["view"] is None
    )


def _reply(interaction) -> str:
    return "\n".join(
        str(call.args[0]) for call in interaction.followup.send.await_args_list if call.args
    )


def _later(seconds: float) -> datetime:
    return datetime.now(timezone.utc) + timedelta(seconds=seconds)


# ── When the question is asked at all ─────────────────────────────────────


async def test_the_question_is_asked_under_test_mode(monkeypatch):
    cog = _cog()
    interaction = _interaction()
    view_class = _view_class()
    monkeypatch.setattr(view_class, "wait", AsyncMock())

    # The view is answered "skip" the moment it is constructed, standing in for a press.
    original_init = view_class.__init__

    def _answered(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        self.answer = "skip"

    monkeypatch.setattr(view_class, "__init__", _answered)

    assert await _offer(cog, interaction, _later(300)) is True
    assert "Save the databases" in _reply(interaction)


# ── The window, which the question shares rather than extends ─────────────


async def test_an_already_expired_window_approves_nothing():
    """The review ran out between the button and this point."""
    cog = _cog()
    interaction = _interaction()

    assert await _offer(cog, interaction, _later(-1)) is False
    assert "Nothing has been approved" in _reply(interaction)


@pytest.mark.xfail(strict=True, reason=NOT_YET)
async def test_silence_expires_the_approval(monkeypatch):
    """`answer` stays None on a timeout, which is how silence is told from a spoken no. The
    question itself says the review expired and nothing has been approved (#750)."""
    cog = _cog()
    interaction = _interaction()

    async def _lapses(self):
        # As Discord times a view out: its time is up, and nobody pressed.
        await self.on_timeout()
        self.stop()

    monkeypatch.setattr(_view_class(), "wait", _lapses)

    assert await _offer(cog, interaction, _later(300)) is False
    said = _closed_with(interaction.followup.send.return_value.edit)
    assert "expired" in said
    assert "Nothing has been approved" in said


# ── The answers ───────────────────────────────────────────────────────────


async def _cancelled(cog, monkeypatch):
    """Put the question, and press its Cancel as it waits. Returns whether the approval goes on,
    the approval's interaction and the press."""
    interaction = _interaction()
    press = _interaction()

    async def _pressed(self):
        await type(self).cancel(self, press, MagicMock())

    monkeypatch.setattr(_view_class(), "wait", _pressed)
    result = await _offer(cog, interaction, _later(300))
    return result, interaction, press


@pytest.mark.xfail(strict=True, reason=NOT_YET)
async def test_cancelling_approves_nothing(monkeypatch):
    """The question itself says nothing has been approved (#750)."""
    result, interaction, press = await _cancelled(_cog(), monkeypatch)

    assert result is False
    said = _closed_with(press.response.edit_message, interaction.followup.send.return_value.edit)
    assert "Nothing has been approved" in said


# ── The view itself ───────────────────────────────────────────────────────


def _view(cog, timeout: float = 300):
    return build_view("BackupBeforeApprovalView", cog.bot, timeout=timeout)


async def test_the_view_offers_three_answers():
    """Save, don't, and stop — a manager who realises something is wrong at this point
    must not have to approve the season to escape the question."""
    import discord

    buttons = [c for c in _view(_cog()).children if isinstance(c, discord.ui.Button)]

    assert len(buttons) == 3


async def test_saving_takes_a_backup(tmp_path):
    import sqlite3

    from leaguebot.core.services.upkeep import backup_service

    live = tmp_path / "bot.db"
    connection = sqlite3.connect(str(live))
    try:
        connection.execute("CREATE TABLE seasons (id INTEGER PRIMARY KEY)")
        connection.commit()
    finally:
        connection.close()

    view = _view(_cog(db_path=str(live)))
    await type(view).save(view, _interaction(), MagicMock())

    assert backup_service.backup_path(live).is_file()
    assert view.answer == "save"


async def test_a_backup_that_cannot_be_taken_does_not_refuse_the_season(tmp_path):
    """The manager asked for a convenience. Making them run the review again because it
    was unavailable would be a refusal for a reason that has nothing to do with the season.
    """
    view = _view(_cog(db_path=str(tmp_path / "nothing-here.db")))
    interaction = _interaction()

    await type(view).save(view, interaction, MagicMock())

    assert view.answer == "skip", "a failed backup stopped the approval"
    assert "anyway" in _reply(interaction)


async def test_the_scheduler_is_resumed_after_a_failed_save(tmp_path):
    cog = _cog(db_path=str(tmp_path / "nothing-here.db"))
    view = _view(cog)

    await type(view).save(view, _interaction(), MagicMock())

    assert cog.bot.scheduler_service.events == ["pause", "resume"]
