"""Restore staging stands the bot still before it copies anything, and every way out that leaves
nothing staged lets the bot carry on (#826).

`stage_standing_still` is the whole order behind `/test-mode backup restore`'s confirmation: the
backup is checked first, then the bot stands still (waiting at most the limit for a change in
hand), then the live databases are copied and the restore staged. What the reply says of each
outcome is pinned in `test_test_mode_backup.py`; here, the order and what each outcome leaves.

The standstill is the double in `tests/support/standstill.py`; the databases and the backup are
real files, saved and staged by `backup_service` itself.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from leaguebot.core.services.upkeep import backup_service as bs
from tests.support.off_the_loop import Held, answered_while
from tests.support.standstill import PREPARING, STOOD, FakeStandstill

#: Why the tests pinning the standstill's reasons fail until #826's build gives them.
PREPARING_FIRST = (
    "#826: staging does not yet stand the bot still saying a restore is being prepared, and "
    "restate the reason once the bot is left still"
)


def _database(path: Path) -> None:
    db = sqlite3.connect(str(path))
    try:
        db.execute("CREATE TABLE marker (id INTEGER PRIMARY KEY)")
        db.execute("INSERT INTO marker (id) VALUES (1)")
        db.commit()
    finally:
        db.close()


@pytest.fixture
def saved(tmp_path):
    """A league database and a scheduler database with a backup of both saved beside them."""
    db = tmp_path / "bot.db"
    jobs = tmp_path / "scheduler.db"
    _database(db)
    _database(jobs)
    bs.save(db, jobs)
    return db, jobs


def _kind(outcome) -> str:
    return outcome.kind.name


def _nothing_staged(db: Path, jobs: Path) -> bool:
    return not bs.staged_path(db).exists() and not bs.staged_path(jobs).exists()


def _stage_one_file_then(db: Path, error: BaseException):
    """A staging that writes the staged league file and then stops on *error*, leaving the file
    for whoever undoes it."""

    def stage(_db, _jobs):
        Path(bs.staged_path(db)).write_bytes(Path(bs.backup_path(db)).read_bytes())
        raise error

    return stage


def _cannot_remove(monkeypatch, stuck: Path) -> None:
    """Make *stuck* impossible to remove, as a file another program holds open."""
    unlink = Path.unlink

    def refuse(self, *args, **kwargs):
        if self == stuck:
            raise PermissionError("the file is in use")
        return unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", refuse)


@pytest.mark.xfail(strict=True, reason=PREPARING_FIRST)
async def test_staging_stands_the_bot_still_before_the_pre_restore_copy(saved, monkeypatch):
    """The bot is stood still, with the 60-second limit and the reason that a restore is being
    prepared, before the live databases are copied aside, so the copy holds everything the restart
    replaces; the copy runs under that reason. The restore is staged, and the bot is left still: it
    is not resumed, and from then on every refusal says a restore is waiting."""
    from leaguebot.core.services.upkeep import restore_staging as rs

    db, jobs = saved
    standstill = FakeStandstill()
    copied_when_stood_still = []
    reason_while_copying = []
    stand_still = standstill.stand_still
    stage_restore = bs.stage_restore

    async def watching(reason, *, limit):
        copied_when_stood_still.append(bs.prerestore_path(db).exists())
        return await stand_still(reason, limit=limit)

    def copying(*args, **kwargs):
        reason_while_copying.append(standstill.reason)
        return stage_restore(*args, **kwargs)

    standstill.stand_still = watching
    monkeypatch.setattr(bs, "stage_restore", copying)

    outcome = await rs.stage_standing_still(standstill, db, jobs)

    assert rs.STANDSTILL_LIMIT_SECONDS == 60
    assert standstill.events == [("stand_still", PREPARING, 60), ("restate", STOOD)]
    assert copied_when_stood_still == [False]
    assert reason_while_copying == [PREPARING]
    assert bs.prerestore_path(db).is_file()
    assert bs.staged_path(db).is_file() and bs.staged_path(jobs).is_file()
    assert _kind(outcome) == "STAGED"
    assert standstill.active
    assert standstill.reason == STOOD


@pytest.mark.parametrize(
    "spoil, reason",
    [
        (
            lambda db, jobs: bs.backup_path(db).unlink(),
            "there is no saved backup to restore. Take one with `/test-mode backup save`.",
        ),
        (
            lambda db, jobs: bs.backup_path(db).write_bytes(b"not a database at all"),
            "the saved backup (bot.bkup.db) is not a readable database, so it will not be "
            "restored. Take a fresh one with `/test-mode backup save`.",
        ),
        (
            lambda db, jobs: bs.backup_path(jobs).write_bytes(b"not a database at all"),
            "the saved scheduler backup (scheduler.bkup.db) is not a readable database, so it "
            "will not be restored.",
        ),
    ],
    ids=["no backup", "unreadable backup", "unreadable scheduler backup"],
)
async def test_a_refused_check_never_stands_still(saved, spoil, reason):
    """A backup that is missing or unreadable is refused with the reason the maintainer can act
    on, before the bot is stood still: it never stops, and nothing is copied or staged."""
    from leaguebot.core.services.upkeep import restore_staging as rs

    db, jobs = saved
    spoil(db, jobs)
    standstill = FakeStandstill()

    outcome = await rs.stage_standing_still(standstill, db, jobs)

    assert _kind(outcome) == "REFUSED"
    assert outcome.reason == reason
    assert standstill.events == []
    assert not bs.prerestore_path(db).exists()
    assert _nothing_staged(db, jobs)


@pytest.mark.xfail(strict=True, reason=PREPARING_FIRST)
async def test_a_lapsed_wait_resumes_and_stages_nothing(saved):
    """A change in hand that does not finish within the limit, the bot meanwhile refusing because
    a restore is being prepared: the bot carries on, and nothing is copied or staged."""
    from leaguebot.core.services.upkeep import restore_staging as rs

    db, jobs = saved
    standstill = FakeStandstill(stands_still=False)

    outcome = await rs.stage_standing_still(standstill, db, jobs, limit=0.01)

    assert _kind(outcome) == "NOT_STILL"
    assert standstill.events == [("stand_still", PREPARING, 0.01), ("resume",)]
    assert not standstill.active
    assert not bs.prerestore_path(db).exists()
    assert _nothing_staged(db, jobs)


@pytest.mark.xfail(strict=True, reason=PREPARING_FIRST)
async def test_a_backup_error_from_staging_resumes(saved):
    """The backup is deleted by hand while the bot waits for the change in hand: staging refuses
    with its own reason, nothing is staged, and the bot carries on."""
    from leaguebot.core.services.upkeep import restore_staging as rs

    db, jobs = saved
    standstill = FakeStandstill()
    stand_still = standstill.stand_still

    async def deleted_meanwhile(reason, *, limit):
        bs.backup_path(db).unlink()
        return await stand_still(reason, limit=limit)

    standstill.stand_still = deleted_meanwhile

    outcome = await rs.stage_standing_still(standstill, db, jobs)

    assert _kind(outcome) == "REFUSED"
    assert outcome.reason == (
        "there is no saved backup to restore. Take one with `/test-mode backup save`."
    )
    assert standstill.events == [("stand_still", PREPARING, 60), ("resume",)]
    assert not standstill.active
    assert _nothing_staged(db, jobs)


@pytest.mark.xfail(strict=True, reason=PREPARING_FIRST)
async def test_a_fault_unstages_and_resumes(saved, monkeypatch):
    """A copy that fails after one staged file was written: the staged file is removed, nothing is
    restored, the bot carries on, and the outcome carries the fault for the failure reply."""
    from leaguebot.core.services.upkeep import restore_staging as rs

    db, jobs = saved
    fault = bs.BackupFault("scheduler.staged.db could not be written: the disk is full")
    monkeypatch.setattr(bs, "stage_restore", _stage_one_file_then(db, fault))
    standstill = FakeStandstill()

    outcome = await rs.stage_standing_still(standstill, db, jobs)

    assert _kind(outcome) == "FAILED_RESUMED"
    assert outcome.fault is fault
    assert standstill.events == [("stand_still", PREPARING, 60), ("resume",)]
    assert _nothing_staged(db, jobs)


@pytest.mark.xfail(strict=True, reason=PREPARING_FIRST)
async def test_a_fault_leaving_a_staged_file_stays_still(saved, monkeypatch):
    """A copy that fails, and a staged file that then cannot be removed: the bot stays still until
    it is restarted, every refusal from then on saying a restore is waiting, and the outcome
    carries the fault."""
    from leaguebot.core.services.upkeep import restore_staging as rs

    db, jobs = saved
    fault = bs.BackupFault("scheduler.staged.db could not be written: the disk is full")
    monkeypatch.setattr(bs, "stage_restore", _stage_one_file_then(db, fault))
    _cannot_remove(monkeypatch, bs.staged_path(db))
    standstill = FakeStandstill()

    outcome = await rs.stage_standing_still(standstill, db, jobs)

    assert _kind(outcome) == "FAILED_STILL"
    assert outcome.fault is fault
    assert standstill.events == [("stand_still", PREPARING, 60), ("restate", STOOD)]
    assert standstill.reason == STOOD
    assert bs.staged_path(db).exists()


@pytest.mark.xfail(strict=True, reason=PREPARING_FIRST)
@pytest.mark.parametrize("removable", [True, False], ids=["file removed", "file stuck"])
async def test_an_unexpected_error_cleans_up_then_re_raises(saved, monkeypatch, removable):
    """An error nobody foresaw, after one staged file was written: the staged file is removed and
    the bot carries on, or, where it cannot be removed, the bot stays still, every refusal from
    then on saying a restore is waiting; either way the error reaches the caller as it was
    raised."""
    from leaguebot.core.services.upkeep import restore_staging as rs

    db, jobs = saved
    monkeypatch.setattr(bs, "stage_restore", _stage_one_file_then(db, RuntimeError("boom")))
    if not removable:
        _cannot_remove(monkeypatch, bs.staged_path(db))
    standstill = FakeStandstill()

    with pytest.raises(RuntimeError, match="boom"):
        await rs.stage_standing_still(standstill, db, jobs)

    if removable:
        assert standstill.events == [("stand_still", PREPARING, 60), ("resume",)]
        assert _nothing_staged(db, jobs)
    else:
        assert standstill.events == [("stand_still", PREPARING, 60), ("restate", STOOD)]
        assert standstill.reason == STOOD
        assert bs.staged_path(db).exists()


async def test_staging_copies_off_the_main_loop(saved, monkeypatch):
    """The copies run in a worker thread, so the bot's loop goes on answering while a large
    database is copied: a coroutine on the loop releases the staging, which could not happen were
    the staging holding the loop."""
    from leaguebot.core.services.upkeep import restore_staging as rs

    db, jobs = saved
    held = Held(bs.stage_restore)
    monkeypatch.setattr(bs, "stage_restore", held)
    standstill = FakeStandstill()

    outcome = await answered_while(held, lambda: rs.stage_standing_still(standstill, db, jobs))

    assert _kind(outcome) == "STAGED"
    assert len(held.calls) == 1
    assert held.held_loop == 0
    assert bs.staged_path(db).is_file()
