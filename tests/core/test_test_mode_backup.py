"""The gates on `/test-mode backup`, which are the whole of what makes it safe.

The commands copy and replace `bot.db` wholesale, and that file holds every server the bot
serves. Nothing in `backup_service` knows about servers or test mode — it moves files. So
the guarantee that a real league is never copied or rolled back lives *here*, in two
checks: the member holds Discord's Administrator permission, and the server is in test
mode. Test mode in turn refuses to switch on while a real driver stands in a live season,
which is what makes it a meaningful gate rather than a flag anybody can set.

A test that let one of these through would not fail loudly. It would let a command that
overwrites a league's history run on a league's history.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest


# Imported under another name: pytest tries to *collect* any class whose name
# begins with "Test", and warns that it cannot because the cog takes arguments.
from leaguebot.core.cogs.test_mode_cog import TestModeCog as Cog
from leaguebot.core.services.upkeep import backup_service as bs
from tests.support.change_queue import member
from tests.support.off_the_loop import Held, answered_while
from tests.support.scheduler import PausingScheduler
from tests.support.standstill import STOOD, FakeStandstill
from tests.support.undecorate import undecorate

SERVER_ID = 4400
#: The change queue's clock, well before the host's, so that a time read from the host shows.
NOW = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)
USER_ID = 99
#: The maintainer who ran `/test-mode backup restore`, handed to its confirmation as the member
#: it names.
MANAGER = member(USER_ID, "Manager")

STAGING = "♻️ Staging the restore…"
#: What the panel reads once the maintainer presses Keep it, the shared panel's kept line (#830).
NOTHING_DONE = "\u21a9\ufe0f Kept. Nothing was done from this confirmation."
LAPSED = (
    "⏱️ This confirmation lapsed. Nothing was done from it. "
    "Run `/test-mode backup restore` again if it is still needed."
)
#: What the log channel says beneath the cancel or the lapse.
BENEATH = (
    "  Nothing was done from this confirmation. "
    "Run `/test-mode backup restore` again if it is still needed."
)
#: The staged reply's sentence saying the bot now takes nothing until it is restarted (#826).
TAKES_NOTHING = (
    "Until it is restarted, the bot takes nothing: every command, button and form is refused, "
    "and no timed work runs."
)
#: What a failed staging that left nothing staged says became of the restore (#826).
CARRIES_ON = "Nothing was restored, and the bot carries on as before."
#: What a failed staging that left a staged file it could not remove says became of the restore,
#: and what to do next (#826).
STAYS_STILL = (
    "Nothing was restored, but a staged file could not be removed, so the bot takes nothing "
    "until it is restarted. Restart the bot: as it starts it discards the staged file, restores "
    "nothing and carries on as before."
)
#: Who a line the restore press writes names: the command, never the "♻️ Restore" button, as the
#: refusals of the command itself do, and the maintainer who pressed.
BY_THE_COMMAND = f"`/test-mode backup restore` %s for `Manager` (<@{USER_ID}>) — "
#: Why the bot could not stand still to stage the restore (#826).
NOT_STILL = (
    "a change in hand did not finish within a minute; nothing was restored, and the bot "
    "carries on."
)


def _database(path) -> None:
    db = sqlite3.connect(str(path))
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE seasons (id INTEGER PRIMARY KEY)")
        db.execute("INSERT INTO seasons (id) VALUES (1)")
        db.commit()
    finally:
        db.close()


@pytest.fixture
def live(tmp_path):
    """A league database and a scheduler database, as the bot would have."""
    db = tmp_path / "bot.db"
    jobs = tmp_path / "scheduler.db"
    _database(db)
    _database(jobs)
    return SimpleNamespace(db=db, jobs=jobs, dir=tmp_path)


def _cog(live, *, test_mode: bool = True):
    cog = Cog.__new__(Cog)
    cog.bot = MagicMock()
    cog.bot.db_path = str(live.db)
    cog.bot.config_service.get_server_config = AsyncMock(
        return_value=SimpleNamespace(test_mode_active=test_mode)
    )
    # A scheduler that reports where its jobs are and can be paused, as the real one can.
    cog.bot.scheduler_service = PausingScheduler(str(live.jobs))
    # A log channel that can be written to, as every command's success, refusal and failure
    # now writes a line there (#482).
    cog.bot.output_router.post_log = AsyncMock()
    # The restore's confirmation notes itself open and ended on the queue, as the bot's
    # bookkeeping (#750).
    cog.bot.change_queue.ask = AsyncMock(return_value=1)
    # What stands the bot still while a restore is staged (#826).
    cog.bot.standstill = FakeStandstill()
    return cog


def _interaction():
    """An interaction whose response knows whether it has been used, as Discord's does, so that
    a refusal answers by `response` until the interaction is answered or deferred (#482)."""
    state = {"done": False}

    async def _answer(*_args, **_kwargs):
        state["done"] = True

    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.user.id = USER_ID
    interaction.user.display_name = "Manager"
    interaction.response.is_done = MagicMock(side_effect=lambda: state["done"])
    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    # A press answered by editing the message its buttons are on, as a panel closes in place.
    interaction.response.edit_message = AsyncMock(side_effect=_answer)
    interaction.edit_original_response = AsyncMock()
    # The message a follow-up sends, which a panel posted with it is bound to and edits.
    interaction.followup.send = AsyncMock(return_value=MagicMock(edit=AsyncMock()))
    return interaction


def _recorded(cog, command: str):
    """An interaction by the maintainer from the bot, as `/<command>`, so that what it records
    reaches the bot's log channel and names the command."""
    interaction = _interaction()
    interaction.client = cog.bot
    interaction.command.qualified_name = command
    interaction.command._has_any_error_handlers = MagicMock(return_value=False)
    return interaction


async def _through_the_tree(command, cog, interaction) -> None:
    """Run the command's body as the bot's command tree does, handing whatever it raises to the
    tree's own failure handler."""
    from leaguebot.framework.utils.league_server import LeagueCommandTree

    try:
        await _body(command)(cog, interaction)
    except Exception as exc:  # noqa: BLE001 — what the tree is handed
        await LeagueCommandTree.on_error(MagicMock(), interaction, exc)


def _log_lines(cog) -> list[str]:
    """Every line written to the log channel."""
    return [call.args[0] for call in cog.bot.output_router.post_log.await_args_list]


def _body(command):
    """The command body, past whatever tier guard it wears."""
    return undecorate(command)


def _view(cog):
    """The confirmation `/test-mode backup restore` shows the maintainer who ran it, handed the
    member, the change queue and the router as the command hands them."""
    from leaguebot.core.cogs.test_mode_cog import _ConfirmRestoreView

    return _ConfirmRestoreView(
        cog=cog,
        member=MANAGER,
        change_queue=cog.bot.change_queue,
        output_router=cog.bot.output_router,
    )


def _closings(*edits) -> list[str]:
    """The texts the panel was closed with, its buttons taken away, through any of *edits*: the
    press's own response, or the edit the panel was bound to."""
    return [
        call.kwargs.get("content")
        for edit in edits
        for call in edit.await_args_list
        if "view" in call.kwargs and call.kwargs["view"] is None
    ]


async def _settle() -> None:
    """Let the work the panel started in the background run to its end."""
    import asyncio

    from leaguebot.framework.utils import background

    for _ in range(5):
        await asyncio.sleep(0)
        if background._running:
            await asyncio.gather(*list(background._running), return_exceptions=True)


def _reply(interaction) -> str:
    return "\n".join(
        str(call.args[0]) for call in interaction.followup.send.await_args_list if call.args
    )


# ── The test-mode gate ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "command",
    [Cog.backup_save, Cog.backup_lock, Cog.backup_restore,
     Cog.backup_status],
)
async def test_every_command_refuses_outside_test_mode(live, command):
    """The check that stands between this and a real league's history."""
    cog = _cog(live, test_mode=False)
    interaction = _interaction()

    await _body(command)(cog, interaction)

    assert "test mode" in _reply(interaction)
    assert not bs.backup_path(live.db).exists(), "a backup was taken outside test mode"
    assert not bs.staged_path(live.db).exists(), "a restore was staged outside test mode"


@pytest.mark.parametrize(
    "command",
    [Cog.backup_save, Cog.backup_lock, Cog.backup_restore,
     Cog.backup_status],
)
async def test_a_server_with_no_configuration_is_refused(live, command):
    """No row means the bot was never set up here, which is not test mode either: the flag
    cannot be read, and assuming test mode would be assuming the most dangerous of the two
    states."""
    cog = _cog(live)
    cog.bot.config_service.get_server_config = AsyncMock(return_value=None)
    interaction = _interaction()

    await _body(command)(cog, interaction)

    assert "test mode" in _reply(interaction)
    assert not bs.backup_path(live.db).exists()


async def test_the_flag_is_read_at_the_moment_of_the_command(live):
    """Not trusted from earlier: it can be turned off between one command and the next,
    and a restore is not run on a stale reading."""
    cog = _cog(live)
    await _body(Cog.backup_save)(cog, _interaction())

    cog.bot.config_service.get_server_config.assert_awaited()


def test_every_command_is_a_league_admins():
    """A restore replaces everything the bot holds, so it sits at the higher tier.

    The whole of test mode does, in fact — the core specification places it there and does
    not single backup out. These four are pinned separately all the same, because they are
    the ones where getting it wrong loses a league's database rather than a test driver.

    Asserted through the tier the guard records rather than by grepping the source for a
    decorator name. The names have already changed once, and a source grep reports a rename
    as a permission change while missing an actual one.
    """
    from leaguebot.core.utils.channel_guard import CHANNEL_EXEMPT_ATTRIBUTE, LEAGUE_ADMIN, TIER_ATTRIBUTE

    for command in (
        Cog.backup_save,
        Cog.backup_lock,
        Cog.backup_restore,
        Cog.backup_status,
    ):
        assert getattr(command.callback, TIER_ATTRIBUTE) == LEAGUE_ADMIN, command.name
        assert getattr(command.callback, CHANNEL_EXEMPT_ATTRIBUTE) is False, command.name


# ── Save ──────────────────────────────────────────────────────────────────


async def test_save_takes_a_backup_of_both_databases(live):
    cog = _cog(live)

    await _body(Cog.backup_save)(cog, _interaction())

    assert bs.backup_path(live.db).is_file()
    assert bs.backup_path(live.jobs).is_file()


async def test_save_pauses_the_scheduler_and_resumes_it(live):
    """APScheduler writes its job store on the event loop; a job added mid-copy would be
    caught half-written."""
    cog = _cog(live)

    await _body(Cog.backup_save)(cog, _interaction())

    assert cog.bot.scheduler_service.events == ["pause", "resume"]


async def test_a_save_copies_off_the_main_loop(live, monkeypatch):
    """The copy runs in a worker thread, so the bot goes on answering while a large database is
    copied: a coroutine on the loop releases the copy, which could not happen were the copy
    holding the loop. The scheduler is still paused around it."""
    cog = _cog(live)
    held = Held(bs.save)
    monkeypatch.setattr(bs, "save", held)

    await answered_while(held, lambda: _body(Cog.backup_save)(cog, _interaction()))

    assert len(held.calls) == 1
    assert held.held_loop == 0
    assert bs.backup_path(live.db).is_file()
    assert cog.bot.scheduler_service.events == ["pause", "resume"]


async def test_the_scheduler_is_resumed_even_when_the_save_fails(live):
    """A backup that leaves the bot's scheduler paused has broken the season to save it.

    A copy that fails is a fault in the bot, not something the maintainer can act on: the
    standard failure reply, stating that the previous backup is unchanged, and a failure line
    (#482)."""
    cog = _cog(live)
    live.db.unlink()  # nothing to copy
    interaction = _recorded(cog, "test-mode backup save")

    await _through_the_tree(Cog.backup_save, cog, interaction)

    assert cog.bot.scheduler_service.events == ["pause", "resume"]
    reply = _reply(interaction)
    assert reply.startswith("❌ `/test-mode backup save` stopped on a fault in the bot")
    assert "The previous backup is unchanged." in reply
    assert "partly done" not in reply
    [line] = _log_lines(cog)
    assert line.startswith(
        f"❌ `/test-mode backup save` failed for `Manager` (<@{USER_ID}>) — "
        "the bot hit an internal fault."
    )


async def test_a_save_whose_scheduler_copy_fails_says_the_previous_backup_is_unchanged(live):
    """Neither backup is replaced until both copies are taken, so a scheduler copy that fails
    leaves the previous pair standing, and the reply may say so (#482, special case 11)."""
    cog = _cog(live)
    await _body(Cog.backup_save)(cog, _interaction())
    league_backup = bs.backup_path(live.db).read_bytes()
    cog.bot.output_router.post_log = AsyncMock()
    live.jobs.write_bytes(b"not a database at all")
    interaction = _recorded(cog, "test-mode backup save")

    await _through_the_tree(Cog.backup_save, cog, interaction)

    reply = _reply(interaction)
    assert reply.startswith("❌ `/test-mode backup save` stopped on a fault in the bot")
    assert "The previous backup is unchanged." in reply
    assert "not a database" not in reply
    [line] = _log_lines(cog)
    assert line.startswith(
        f"❌ `/test-mode backup save` failed for `Manager` (<@{USER_ID}>) — "
        "the bot hit an internal fault."
    )
    assert bs.backup_path(live.db).read_bytes() == league_backup
    assert cog.bot.scheduler_service.events == ["pause", "resume"] * 2


async def test_a_save_that_fails_unexpectedly_reaches_the_failure_line(live, monkeypatch):
    """A fault the save did not undo — here the second backup cannot be written once the first
    has been replaced — reaches the tree's failure handler: the standard reply saying the save
    may have been partly done, never "The log channel has the detail" nor the error itself, one
    failure line, and the scheduler still resumed (#482, special case 11)."""
    from leaguebot.framework.utils.interaction_errors import failure_reply

    def fail(*_args, **_kwargs):
        raise OSError("the disk is full")

    monkeypatch.setattr(bs, "save", fail)
    cog = _cog(live)
    interaction = _recorded(cog, "test-mode backup save")

    await _through_the_tree(Cog.backup_save, cog, interaction)

    reply = _reply(interaction)
    assert reply == failure_reply("`/test-mode backup save`")
    assert "The log channel has the detail" not in reply
    assert "the disk is full" not in reply
    [line] = _log_lines(cog)
    assert line.startswith(
        f"❌ `/test-mode backup save` failed for `Manager` (<@{USER_ID}>) — "
        "the bot hit an internal fault."
    )
    assert cog.bot.scheduler_service.events == ["pause", "resume"]


async def test_a_save_is_recorded(live):
    """A save changes what a restore brings back, so it is recorded (#482). Its line gives the
    backup's size in words, as the reply does: "size: N KB" (#803)."""
    cog = _cog(live)
    interaction = _recorded(cog, "test-mode backup save")

    await _body(Cog.backup_save)(cog, interaction)

    [line] = _log_lines(cog)
    kb = bs.state(str(live.db)).size_bytes // 1024
    assert line == (
        f"`Manager` (<@{USER_ID}>) | /test-mode backup save | Success\n  size: {kb} KB"
    )


async def test_a_locked_backup_refuses_the_save(live):
    cog = _cog(live)
    await _body(Cog.backup_save)(cog, _interaction())
    bs.set_lock(live.db, who="Manager", now=NOW)
    interaction = _interaction()

    await _body(Cog.backup_save)(cog, interaction)

    assert "locked" in _reply(interaction)


# ── Lock ──────────────────────────────────────────────────────────────────


async def test_lock_toggles_and_says_which_way(live):
    """The lock is stamped with the change queue's clock, the bot's clock, not the host's, and
    names who set it in code."""
    cog = _cog(live)
    cog.bot.change_queue.now = MagicMock(return_value=NOW)
    await _body(Cog.backup_save)(cog, _interaction())

    first = _interaction()
    await _body(Cog.backup_lock)(cog, first)
    assert "Locked" in _reply(first)
    assert bs.locked_by(live.db) == f"locked by `Manager` at {NOW.isoformat(timespec='seconds')}"

    second = _interaction()
    await _body(Cog.backup_lock)(cog, second)
    assert "Unlocked" in _reply(second)


async def test_locking_and_unlocking_are_recorded(live):
    """Each press of the toggle is recorded, saying which way it went (#482)."""
    cog = _cog(live)
    await _body(Cog.backup_save)(cog, _interaction())
    cog.bot.output_router.post_log = AsyncMock()

    await _body(Cog.backup_lock)(cog, _recorded(cog, "test-mode backup lock"))
    await _body(Cog.backup_lock)(cog, _recorded(cog, "test-mode backup lock"))

    locked, unlocked = _log_lines(cog)
    for line in (locked, unlocked):
        assert line.startswith(f"`Manager` (<@{USER_ID}>) | /test-mode backup lock | Success")
    assert "locked" in locked.lower() and "unlocked" not in locked.lower()
    assert "unlocked" in unlocked.lower()


async def test_locking_nothing_is_refused(live):
    cog = _cog(live)
    interaction = _interaction()

    await _body(Cog.backup_lock)(cog, interaction)

    assert "no saved backup" in _reply(interaction)
    assert not bs.is_locked(live.db)


# ── Status ────────────────────────────────────────────────────────────────


async def test_status_with_no_backup_says_so(live):
    cog = _cog(live)
    interaction = _interaction()

    await _body(Cog.backup_status)(cog, interaction)

    assert "no saved backup" in _reply(interaction)
    assert "/test-mode backup save" in _reply(interaction)


async def test_status_reports_an_unreadable_backup(live):
    """Without this a manager learns their backup is rubbish at the restore."""
    cog = _cog(live)
    bs.backup_path(live.db).write_bytes(b"not a database at all")
    interaction = _interaction()

    await _body(Cog.backup_status)(cog, interaction)

    assert "cannot be restored" in _reply(interaction)


# ── Restore ───────────────────────────────────────────────────────────────


@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_restore_asks_before_it_does_anything(live):
    """One word from `/test-mode backup save`, and it replaces everything the bot holds. The
    confirmation is offered in a follow-up sent as a message the panel is bound to, so that, left
    for its two minutes, the panel itself says it lapsed and nothing was done from it, with no
    buttons left (#750). It is the bot's shared confirm-or-keep panel whose press does the work itself
    (`ConfirmOrKeepView`), with "♻️ Restore" and "Keep it" (#830)."""
    cog = _cog(live)
    await _body(Cog.backup_save)(cog, _interaction())
    interaction = _interaction()

    await _body(Cog.backup_restore)(cog, interaction)

    offer = interaction.followup.send.await_args
    assert offer.kwargs.get("view") is not None
    assert not bs.staged_path(live.db).exists(), "staged before it was confirmed"
    assert offer.kwargs.get("wait") is True
    from leaguebot.framework.services.posting.one_shot_view import ConfirmOrKeepView

    view = offer.kwargs["view"]
    assert isinstance(view, ConfirmOrKeepView)
    assert (view.confirm.label, view.cancel.label) == ("\u267b\ufe0f Restore", "Keep it")
    await offer.kwargs["view"].on_timeout()
    await _settle()
    assert _closings(interaction.followup.send.return_value.edit) == [LAPSED]


async def test_restore_without_a_backup_is_refused(live):
    cog = _cog(live)
    interaction = _interaction()

    await _body(Cog.backup_restore)(cog, interaction)

    assert "no saved backup to restore" in _reply(interaction)
    assert "/test-mode backup save" in _reply(interaction)
    assert cog.bot.standstill.events == [], "a refused restore never stands the bot still"


async def test_restore_of_an_unreadable_backup_is_refused(live):
    cog = _cog(live)
    bs.backup_path(live.db).write_bytes(b"not a database at all")
    interaction = _interaction()

    await _body(Cog.backup_restore)(cog, interaction)

    assert "not a readable database" in _reply(interaction)
    assert not bs.staged_path(live.db).exists()
    assert cog.bot.standstill.events == [], "a refused restore never stands the bot still"


async def test_confirming_stages_the_restore_and_says_to_restart(live):
    """The panel says the restore is being staged, with no buttons left, and the staged reply
    follows it (#750). The bot is stood still before anything is staged, and left still once it
    is, every refusal from then on saying a restore is waiting; the reply says it now takes
    nothing until it is restarted (#826)."""
    cog = _cog(live)
    await _body(Cog.backup_save)(cog, _interaction())
    view = _view(cog)
    interaction = _interaction()

    await view.confirm.callback(interaction)
    await _settle()

    assert _closings(interaction.response.edit_message) == [STAGING]
    assert view.is_finished()
    assert bs.staged_path(live.db).is_file()
    assert "Restart the bot" in _reply(interaction)
    assert "reload Discord (Ctrl+R on desktop) before using the `/driver` and `/signup` commands" in (
        _reply(interaction)
    )
    assert TAKES_NOTHING in _reply(interaction)
    assert [event[0] for event in cog.bot.standstill.events] == ["stand_still", "restate"]
    assert cog.bot.standstill.reason == STOOD


async def test_only_the_requester_may_confirm(live):
    """Another member's press of "♻️ Restore" stages nothing, is refused with "⛔ Not your
    action.", and the refusal is recorded naming the command and the member, as the shared
    confirm-or-keep panel names them (#482, #830)."""
    cog = _cog(live)
    await _body(Cog.backup_save)(cog, _interaction())
    cog.bot.output_router.post_log = AsyncMock()
    view = _view(cog)
    interaction = _interaction()
    interaction.client = cog.bot
    interaction.user.id = USER_ID + 1
    interaction.user.display_name = "Other"

    await view.confirm.callback(interaction)

    assert not bs.staged_path(live.db).exists()
    interaction.response.send_message.assert_awaited_once_with(
        "⛔ Not your action.", ephemeral=True
    )
    assert _log_lines(cog) == [
        f"⛔ `/test-mode backup restore` refused for `Other` (<@{USER_ID + 1}>) — Not your action."
    ]


@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_cancelling_changes_nothing(live):
    """Keep it stages nothing, and is recorded, saying beneath it that nothing was done from this
    confirmation and what to do next (#482, #979). The panel itself reads "↩️ Kept. Nothing was done
    from this confirmation.", with no buttons left, and no separate reply is sent (#750, #830)."""
    cog = _cog(live)
    await _body(Cog.backup_save)(cog, _interaction())
    cog.bot.output_router.post_log = AsyncMock()
    view = _view(cog)
    interaction = _interaction()
    interaction.client = cog.bot

    await view.cancel.callback(interaction)
    await _settle()

    assert not bs.staged_path(live.db).exists()
    assert _closings(interaction.response.edit_message) == [NOTHING_DONE]
    interaction.response.send_message.assert_not_awaited()
    assert view.is_finished()
    lines = _log_lines(cog)
    assert len(lines) == 1
    first, *beneath = lines[0].splitlines()
    assert first == f"↩️ `/test-mode backup restore` cancelled by `Manager` (<@{USER_ID}>)"
    assert beneath == [BENEATH]


@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_a_restore_confirmation_left_unanswered_is_recorded_as_lapsed(live):
    """A lapse is recorded as started by the maintainer, saying beneath that nothing was done
    from it and what to run again (#482, #979). The panel itself says the same, with no buttons
    left (#750)."""
    cog = _cog(live)
    await _body(Cog.backup_save)(cog, _interaction())
    cog.bot.output_router.post_log = AsyncMock()
    view = _view(cog)
    edit = AsyncMock()
    view.bind(edit)

    await view.on_timeout()
    await _settle()

    assert not bs.staged_path(live.db).exists()
    assert _closings(edit) == [LAPSED]
    [line] = _log_lines(cog)
    first, *beneath = line.splitlines()
    assert first.startswith("⌛ `/test-mode backup restore` lapsed unconfirmed (started by ")
    assert f"<@{USER_ID}>" in first
    assert beneath == [BENEATH]


async def test_a_staging_fault_says_nothing_was_restored(live, monkeypatch):
    """A staging stopped by a copy that failed removes what it staged, so it undid itself: the
    standard failure reply states that nothing was restored and the bot carries on as before,
    never the error, and a failure line is written (#482, special case 10). The bot, stood still
    for the staging, is resumed (#826)."""
    cog = _cog(live)
    await _body(Cog.backup_save)(cog, _interaction())
    cog.bot.output_router.post_log = AsyncMock()

    def fail(*_args, **_kwargs):
        raise bs.BackupFault("scheduler.staged.db could not be written: the disk is full")

    monkeypatch.setattr(bs, "stage_restore", fail)
    view = _view(cog)
    interaction = _recorded(cog, "test-mode backup restore")

    await view.confirm.callback(interaction)

    reply = _reply(interaction)
    assert reply.startswith("❌ ") and "stopped on a fault in the bot" in reply
    assert CARRIES_ON in reply
    assert "partly done" not in reply
    assert "the disk is full" not in reply
    [line] = _log_lines(cog)
    assert line.startswith(f"❌ {BY_THE_COMMAND % 'failed'}the bot hit an internal fault.")
    assert "the disk is full" not in line
    assert [event[0] for event in cog.bot.standstill.events] == ["stand_still", "resume"]


async def test_the_reply_when_the_bot_could_not_stand_still(live):
    """A change in hand that does not finish within the minute: nothing is copied or staged, the
    bot carries on, and the press is refused saying so, the refusal recorded as one line."""
    cog = _cog(live)
    await _body(Cog.backup_save)(cog, _interaction())
    cog.bot.output_router.post_log = AsyncMock()
    cog.bot.standstill = FakeStandstill(stands_still=False)
    view = _view(cog)
    interaction = _recorded(cog, "test-mode backup restore")

    await view.confirm.callback(interaction)
    await _settle()

    assert _reply(interaction) == f"⛔ {NOT_STILL}"
    assert not bs.staged_path(live.db).exists()
    assert not bs.prerestore_path(live.db).exists()
    assert [event[0] for event in cog.bot.standstill.events] == ["stand_still", "resume"]
    [line] = _log_lines(cog)
    assert line == f"⛔ {BY_THE_COMMAND % 'refused'}{NOT_STILL}"


@pytest.mark.parametrize(
    "error",
    [
        bs.BackupFault("scheduler.staged.db could not be written: the disk is full"),
        RuntimeError("the disk is full"),
    ],
    ids=["a copy fault", "an unexpected error"],
)
async def test_the_reply_when_a_staged_file_could_not_be_removed(live, monkeypatch, error):
    """A staging that stops, by a copy that failed or an error nobody foresaw, with a staged file
    that then cannot be removed: the bot stays still, every refusal from then on saying a restore
    is waiting, and the standard failure reply says nothing was restored, that the bot takes
    nothing until it is restarted, and to restart it, never the error. A failure line is
    written."""
    cog = _cog(live)
    await _body(Cog.backup_save)(cog, _interaction())
    cog.bot.output_router.post_log = AsyncMock()

    def fail(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(bs, "stage_restore", fail)
    monkeypatch.setattr(bs, "unstage", lambda *_args, **_kwargs: False, raising=False)
    view = _view(cog)
    interaction = _recorded(cog, "test-mode backup restore")

    await view.confirm.callback(interaction)

    reply = _reply(interaction)
    assert reply.startswith("❌ ") and "stopped on a fault in the bot" in reply
    assert STAYS_STILL in reply
    assert "partly done" not in reply
    assert "the disk is full" not in reply
    assert [event[0] for event in cog.bot.standstill.events] == ["stand_still", "restate"]
    assert cog.bot.standstill.reason == STOOD
    [line] = _log_lines(cog)
    assert line.startswith(f"❌ {BY_THE_COMMAND % 'failed'}the bot hit an internal fault.")


async def test_a_backup_found_unreadable_at_the_confirmation_is_refused_and_recorded(live):
    """A scheduler backup that is not a readable database is something the maintainer can act
    on, so the press is refused with today's reason and the refusal recorded (#482). The panel
    refused the press itself, so it says in place what became of it, with no buttons left, and
    stops (#750)."""
    cog = _cog(live)
    await _body(Cog.backup_save)(cog, _interaction())
    cog.bot.output_router.post_log = AsyncMock()
    bs.backup_path(live.jobs).write_bytes(b"not a database at all")
    view = _view(cog)
    edit = AsyncMock()
    view.bind(edit)
    interaction = _recorded(cog, "test-mode backup restore")

    await view.confirm.callback(interaction)
    await _settle()

    reason = (
        "the saved scheduler backup (scheduler.bkup.db) is not a readable database, so it "
        "will not be restored."
    )
    assert _reply(interaction) == f"⛔ {reason}"
    assert not bs.staged_path(live.db).exists()
    [line] = _log_lines(cog)
    assert line == f"⛔ {BY_THE_COMMAND % 'refused'}{reason}"
    [closed] = _closings(interaction.response.edit_message, edit)
    assert closed
    assert view.is_finished()


async def test_an_unexpected_staging_error_undone_says_the_bot_carries_on(live, monkeypatch):
    """An error nobody foresaw stops the staging, and the staging is undone: nothing is left
    staged and the bot, stood still for it, carries on. The restore undid itself, so the reply
    says, in place of "may have been partly done", that nothing was restored and the bot carries
    on as before, never the error, and a failure line is written (#482, special case 10; #826).
    Where a staged file cannot be removed, the reply is pinned in
    `test_the_reply_when_a_staged_file_could_not_be_removed`."""
    cog = _cog(live)
    await _body(Cog.backup_save)(cog, _interaction())
    cog.bot.output_router.post_log = AsyncMock()

    def fail(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(bs, "stage_restore", fail)
    view = _view(cog)
    interaction = _recorded(cog, "test-mode backup restore")

    await view.confirm.callback(interaction)

    reply = _reply(interaction)
    assert reply.startswith("❌ ")
    assert CARRIES_ON in reply
    assert "partly done" not in reply
    assert "boom" not in reply
    assert not bs.staged_path(live.db).exists()
    assert not bs.staged_path(live.jobs).exists()
    assert not cog.bot.standstill.active
    [line] = _log_lines(cog)
    assert line.startswith(f"❌ {BY_THE_COMMAND % 'failed'}the bot hit an internal fault.")


async def test_a_staged_restore_is_recorded(live):
    """Staging a restore decides what the bot comes back on, so it is recorded (#482)."""
    cog = _cog(live)
    await _body(Cog.backup_save)(cog, _interaction())
    cog.bot.output_router.post_log = AsyncMock()
    view = _view(cog)
    interaction = _recorded(cog, "test-mode backup restore")

    await view.confirm.callback(interaction)

    assert bs.staged_path(live.db).is_file()
    [line] = _log_lines(cog)
    assert line.startswith(f"`Manager` (<@{USER_ID}>) | ")
    assert "restore" in line.lower() and "staged" in line.lower()


# ── Where the scheduler's database is ─────────────────────────────────────


async def test_the_jobstore_path_is_asked_of_the_scheduler(live):
    """Rather than guessed, so a `SCHEDULER_DB_PATH` that moved it is still backed up: the
    scheduler keeps its jobs in another folder than the league's database, and a save backs up
    the job store it names there."""
    moved = live.dir / "elsewhere" / "jobs.db"
    moved.parent.mkdir()
    _database(moved)
    cog = _cog(live)
    cog.bot.scheduler_service = PausingScheduler(str(moved))

    await _body(Cog.backup_save)(cog, _interaction())

    assert bs.backup_path(moved).is_file()


async def test_a_restore_asked_again_replaces_the_older_panel(live):
    """A backup is saved. The maintainer runs `/test-mode backup restore`, then Sam does,
    neither answering: the maintainer's panel closes in place saying a newer confirmation has
    replaced it, and Sam's stays live, nothing being restored (#922)."""
    from tests.support.change_queue import another_manager, assert_only_the_newer_stands

    cog = _cog(live)
    await _body(Cog.backup_save)(cog, _interaction())
    ran = [_interaction(), _interaction()]
    ran[1].user = another_manager()
    for interaction in ran:
        await _body(Cog.backup_restore)(cog, interaction)
    await _settle()

    older, newer = (i.followup.send.await_args.kwargs["view"] for i in ran)
    assert_only_the_newer_stands(older, newer, ran[0].followup.send.return_value.edit)
    assert not bs.staged_path(live.db).exists()
