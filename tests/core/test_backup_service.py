"""Saving and restoring the whole database.

The test that matters most is the WAL one. `bot.db` runs in WAL, so a committed
transaction sits in `bot.db-wal` until a checkpoint folds it in — and a backup taken with
a plain file copy would silently omit it, with nothing failing until someone restored and
found rounds missing. Every other test here guards a way the backup could be worse than
useless: a corrupt file restored over a working database, a half-written copy replacing a
good one, a restore that cannot be walked back.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
from datetime import datetime, timezone
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from leaguebot.core.services.upkeep import backup_service as bs

#: The time a lock is handed, as the command hands it the change queue's clock.
NOW = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)


def _database(path: Path, *, wal: bool = True, rows: int = 3) -> None:
    """A small database, in WAL by default, as the bot's own is.

    Every connection in this file is closed explicitly. A sqlite3 connection used as a
    context manager commits but does **not** close, and a WAL database with a live handle
    keeps `-wal` and `-shm` files beside it that Windows will not let anything rename over
    — so `with` here would fail the very operations under test, on the development machine
    only.
    """
    db = sqlite3.connect(str(path))
    try:
        if wal:
            db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE rounds (id INTEGER PRIMARY KEY, track TEXT)")
        db.executemany(
            "INSERT INTO rounds (track) VALUES (?)", [(f"track {n}",) for n in range(rows)]
        )
        db.commit()
    finally:
        db.close()


def _add_round(path: Path, track: str) -> None:
    """One more round, committed and the connection closed."""
    db = sqlite3.connect(str(path))
    try:
        db.execute("INSERT INTO rounds (track) VALUES (?)", (track,))
        db.commit()
    finally:
        db.close()


def _rows(path: Path) -> list[str]:
    """Closed explicitly: a sqlite3 connection used as a context manager commits but does
    not close, and a held handle stops the file being replaced on Windows."""
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return [r[0] for r in db.execute("SELECT track FROM rounds ORDER BY id")]
    finally:
        db.close()


def _rows_held(path: Path) -> int:
    """How many rows every table of *path* holds between them: a scheduler's jobs, here.

    Closed explicitly, as `_rows` is, so the file can be replaced after.
    """
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return sum(db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] for table in tables)
    finally:
        db.close()


# ── Naming ────────────────────────────────────────────────────────────────


def test_the_backup_sits_beside_the_database_it_copies(tmp_path):
    assert bs.backup_path(tmp_path / "bot.db").name == "bot.bkup.db"
    assert bs.backup_path(tmp_path / "scheduler.db").name == "scheduler.bkup.db"


# ── The WAL case ──────────────────────────────────────────────────────────


def test_a_committed_row_still_in_the_wal_is_backed_up(tmp_path):
    """The reason this module uses SQLite's backup API and not `shutil.copyfile`.

    The row below is committed but not checkpointed, so it lives in `bot.db-wal` and not
    in `bot.db`. A file copy would produce a backup missing it, and nothing would say so
    until a restore came up short.
    """
    live = tmp_path / "bot.db"
    _database(live)
    connection = sqlite3.connect(str(live))  # held open, so no checkpoint runs
    try:
        connection.execute("INSERT INTO rounds (track) VALUES ('written into the wal')")
        connection.commit()

        bs.snapshot_database(live, bs.backup_path(live))

        assert "written into the wal" in _rows(bs.backup_path(live))
    finally:
        connection.close()


def test_a_plain_file_copy_would_have_missed_it(tmp_path):
    """Pins the premise of the test above, so it cannot quietly stop meaning anything.

    If a `shutil.copyfile` ever *does* carry the row — WAL turned off, a checkpoint
    slipped in — then the test above is passing for a reason other than the one it claims.
    """
    import shutil

    live = tmp_path / "bot.db"
    _database(live)
    connection = sqlite3.connect(str(live))
    try:
        connection.execute("INSERT INTO rounds (track) VALUES ('written into the wal')")
        connection.commit()

        naive = tmp_path / "naive.db"
        shutil.copyfile(live, naive)

        assert "written into the wal" not in _rows(naive)
    finally:
        connection.close()


# ── Saving ────────────────────────────────────────────────────────────────


def test_save_copies_both_databases(tmp_path):
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live)
    _database(jobs, wal=False, rows=1)

    bs.save(live, jobs)

    assert bs.backup_path(live).is_file()
    assert bs.backup_path(jobs).is_file()


def test_a_missing_scheduler_database_is_not_a_fault(tmp_path):
    """A bot that has never scheduled anything has none, and is still worth backing up."""
    live = tmp_path / "bot.db"
    _database(live)

    bs.save(live, tmp_path / "scheduler.db")

    assert bs.backup_path(live).is_file()
    assert not bs.backup_path(tmp_path / "scheduler.db").exists()


def test_saving_a_database_that_is_not_there_is_refused(tmp_path):
    with pytest.raises(bs.BackupError, match="no database"):
        bs.save(tmp_path / "bot.db", tmp_path / "scheduler.db")


def test_a_failed_copy_leaves_the_previous_backup_standing(tmp_path):
    """Written to a `.part` and renamed: the one thing worse than no backup is a
    half-written one where a good one used to be."""
    live = tmp_path / "bot.db"
    _database(live, rows=1)
    bs.save(live, tmp_path / "scheduler.db")
    good = _rows(bs.backup_path(live))

    (tmp_path / "corrupt.db").write_bytes(b"not a database at all")
    with pytest.raises(bs.BackupError):
        bs.snapshot_database(tmp_path / "corrupt.db", bs.backup_path(live))

    assert _rows(bs.backup_path(live)) == good
    assert not bs.backup_path(live).with_name("bot.bkup.db.part").exists()


# ── A save replaces both backups or neither (#482, F2) ──────────────────────


def _saved_pair(tmp_path: Path) -> tuple[Path, Path]:
    """A league and a scheduler database, saved once, each with a round added since."""
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live, rows=1)
    _database(jobs, wal=False, rows=1)
    bs.save(live, jobs)
    _add_round(live, "since the save")
    _add_round(jobs, "since the save")
    return live, jobs


def _backups(tmp_path: Path) -> dict[str, bytes]:
    """Every backup file and temporary beside it, by name, with its contents."""
    return {p.name: p.read_bytes() for p in sorted(tmp_path.iterdir()) if ".bkup" in p.name}


class _OsWhoseSecondBackupRenameFails:
    """`os` for the backup module alone, whose rename onto the second of the two backups fails.

    Whichever backup is replaced first lands; the rename onto the other then fails, leaving the
    pair mismatched.
    """

    def __init__(self, *finals: Path) -> None:
        self._finals = {str(final) for final in finals}
        self._landed: list[str] = []

    def replace(self, source, target) -> None:
        if str(target) in self._finals:
            if self._landed:
                raise OSError("the disk is full")
            self._landed.append(str(target))
        os.replace(source, target)

    def __getattr__(self, name: str):
        return getattr(os, name)


def test_a_save_replaces_both_backups(tmp_path):
    live, jobs = _saved_pair(tmp_path)

    bs.save(live, jobs)

    # Read before the rows are: reading a backup in WAL leaves its own -wal and -shm beside it.
    assert set(_backups(tmp_path)) == {"bot.bkup.db", "scheduler.bkup.db"}
    assert "since the save" in _rows(bs.backup_path(live))
    assert "since the save" in _rows(bs.backup_path(jobs))


def test_a_save_whose_scheduler_copy_fails_leaves_the_previous_pair(tmp_path):
    """Neither backup is replaced until both copies are taken, so the previous pair stands, with
    no temporary left beside it, and the fault is one the caller may call harmless."""
    live, jobs = _saved_pair(tmp_path)
    before = _backups(tmp_path)
    jobs.write_bytes(b"not a database at all")

    with pytest.raises(bs.BackupError) as raised:
        bs.save(live, jobs)

    assert isinstance(raised.value, bs.BackupFault)
    assert _backups(tmp_path) == before


def test_a_save_whose_second_rename_fails_is_not_told_as_harmless(tmp_path, monkeypatch):
    """Once one backup is replaced the pair no longer matches, so the failure is neither a fault
    the save undid nor a refusal: it reaches the caller as an unexpected error, whose reply says
    the save may have been partly done."""
    live, jobs = _saved_pair(tmp_path)
    monkeypatch.setattr(
        bs, "os", _OsWhoseSecondBackupRenameFails(bs.backup_path(live), bs.backup_path(jobs))
    )

    with pytest.raises(Exception) as raised:
        bs.save(live, jobs)

    assert not isinstance(raised.value, bs.BackupError)


def test_a_save_with_no_scheduler_database_leaves_no_scheduler_backup(tmp_path):
    """The saved pair is the league backup and no scheduler backup (#482, F5): an earlier scheduler
    backup is never left paired with a newer league backup, for a restore to bring back jobs the
    league did not have when it was saved."""
    live, jobs = _saved_pair(tmp_path)
    jobs.unlink()

    bs.save(live, jobs)

    # Read before the rows are: reading a backup in WAL leaves its own -wal and -shm beside it.
    assert set(_backups(tmp_path)) == {"bot.bkup.db"}
    assert "since the save" in _rows(bs.backup_path(live))


def test_a_save_whose_two_databases_are_one_file_leaves_no_temporary(tmp_path):
    """Where the league and the scheduler share one file, the save's two copies are bound for the
    same backup: they are kept apart, so neither overwrites the other's temporary mid-save and
    none is left behind, and the backup stands with what was live."""
    live = tmp_path / "bot.db"
    _database(live, rows=1)
    bs.save(live, live)
    _add_round(live, "since the save")

    bs.save(live, live)

    # Read before the rows are: reading a backup in WAL leaves its own -wal and -shm beside it.
    assert set(_backups(tmp_path)) == {"bot.bkup.db"}
    assert "since the save" in _rows(bs.backup_path(live))


# ── A fault, told from a refusal ──────────────────────────────────────────


def _no_database(tmp_path: Path) -> None:
    bs.save(tmp_path / "bot.db", tmp_path / "scheduler.db")


def _a_copy_that_fails(tmp_path: Path) -> None:
    (tmp_path / "corrupt.db").write_bytes(b"not a database at all")
    bs.snapshot_database(tmp_path / "corrupt.db", tmp_path / "copy.bkup.db")


def _a_write_that_fails(tmp_path: Path, monkeypatch) -> None:
    def refuse(*_args, **_kwargs):
        raise OSError("the disk is full")

    # Replaced on this module alone, so nothing else in the run renames through it.
    monkeypatch.setattr(bs, "os", SimpleNamespace(replace=refuse))
    _database(tmp_path / "bot.db")
    bs.save(tmp_path / "bot.db", tmp_path / "scheduler.db")


@pytest.mark.parametrize(
    "fault",
    [
        pytest.param(
            lambda tmp_path, _monkeypatch: _no_database(tmp_path),
            id="no-database-to-copy",
        ),
        pytest.param(
            lambda tmp_path, _monkeypatch: _a_copy_that_fails(tmp_path),
            id="copy-fails",
        ),
        pytest.param(
            _a_write_that_fails,
            id="write-fails",
        ),
    ],
)
def test_a_copy_or_write_that_fails_is_a_fault(tmp_path, monkeypatch, fault):
    """A fault in the bot, not something the member can act on (#482): the cogs record it as a
    failure, never as a refusal, and their reply does not name it."""
    with pytest.raises(bs.BackupError) as raised:
        fault(tmp_path, monkeypatch)

    assert isinstance(raised.value, bs.BackupFault)


def _locked(tmp_path: Path) -> None:
    live = tmp_path / "bot.db"
    _database(live)
    bs.set_lock(live, who="Manager", now=NOW)
    bs.save(live, tmp_path / "scheduler.db")


def _none_saved(tmp_path: Path) -> None:
    _database(tmp_path / "bot.db")
    bs.stage_restore(tmp_path / "bot.db", tmp_path / "scheduler.db")


def _unreadable(tmp_path: Path) -> None:
    live = tmp_path / "bot.db"
    _database(live)
    bs.backup_path(live).write_bytes(b"not a database at all")
    bs.stage_restore(live, tmp_path / "scheduler.db")


def _scheduler_unreadable(tmp_path: Path) -> None:
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live)
    _database(jobs, wal=False, rows=1)
    bs.save(live, jobs)
    bs.backup_path(jobs).write_bytes(b"not a database at all")
    bs.stage_restore(live, jobs)


@pytest.mark.parametrize(
    "refusal",
    [
        pytest.param(_locked, id="locked"),
        pytest.param(_none_saved, id="none-saved"),
        pytest.param(_unreadable, id="unreadable"),
        pytest.param(_scheduler_unreadable, id="scheduler-unreadable"),
    ],
)
def test_what_the_member_can_act_on_is_a_plain_backup_error(tmp_path, refusal):
    """Locked, none saved and unreadable are refusals with a reason to act on, not faults (#482):
    the plain error, never its fault subclass."""
    with pytest.raises(bs.BackupError) as raised:
        refusal(tmp_path)

    assert type(raised.value) is bs.BackupError


# ── The lock ──────────────────────────────────────────────────────────────


def test_a_locked_backup_refuses_a_save(tmp_path):
    live = tmp_path / "bot.db"
    _database(live, rows=1)
    bs.save(live, tmp_path / "scheduler.db")
    before = _rows(bs.backup_path(live))
    bs.set_lock(live, who="Manager", now=NOW)

    _add_round(live, "should not reach the backup")
    with pytest.raises(bs.BackupError, match="locked"):
        bs.save(live, tmp_path / "scheduler.db")

    assert _rows(bs.backup_path(live)) == before


def test_the_lock_toggles(tmp_path):
    """Unlocking by deleting a file over SSH is a poor thing to ask of a manager who
    locked one by accident."""
    live = tmp_path / "bot.db"

    assert bs.set_lock(live, who="Manager", now=NOW) is True
    assert bs.is_locked(live)
    assert bs.set_lock(live, who="Manager", now=NOW) is False
    assert not bs.is_locked(live)


def test_the_lock_records_who_set_it(tmp_path):
    live = tmp_path / "bot.db"
    bs.set_lock(live, who="Sérgio", now=datetime(2026, 9, 7, tzinfo=timezone.utc))

    assert "Sérgio" in bs.locked_by(live)
    assert "2026-09-07" in bs.locked_by(live)


# ── Reading a backup back ─────────────────────────────────────────────────


def test_a_real_database_reads_as_readable(tmp_path):
    """And the check leaves nothing beside it: a backup is in WAL, and a read-only connection
    to it cannot checkpoint, so it would leave a `-wal` and `-shm` behind (#716)."""
    live = tmp_path / "bot.db"
    _database(live)

    assert bs.is_readable_database(live)

    assert not Path(f"{live}-wal").exists()
    assert not Path(f"{live}-shm").exists()


@pytest.mark.parametrize(
    "content", [b"", b"not a database at all", b"SQLite format 3\x00 truncated"]
)
def test_rubbish_does_not_read_as_a_database(tmp_path, content):
    path = tmp_path / "bot.bkup.db"
    path.write_bytes(content)

    assert not bs.is_readable_database(path)


def test_a_file_that_is_not_there_does_not_read_as_a_database(tmp_path):
    assert not bs.is_readable_database(tmp_path / "nowhere.db")


# ── Staging a restore ─────────────────────────────────────────────────────


def test_staging_leaves_the_live_database_untouched(tmp_path):
    """Nothing is swapped until startup, where nothing holds a connection."""
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live, rows=1)
    bs.save(live, jobs)
    _add_round(live, "live only")

    bs.stage_restore(live, jobs)

    assert "live only" in _rows(live), "the live database was replaced too early"
    assert bs.staged_path(live).is_file()


def test_staging_keeps_a_copy_of_what_was_live(tmp_path):
    """A restore nobody wanted is otherwise unrecoverable."""
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live, rows=1)
    bs.save(live, jobs)
    _add_round(live, "about to be replaced")

    bs.stage_restore(live, jobs)

    assert "about to be replaced" in _rows(bs.prerestore_path(live))


def test_restoring_without_a_backup_is_refused(tmp_path):
    live = tmp_path / "bot.db"
    _database(live)

    with pytest.raises(bs.BackupError, match="no saved backup"):
        bs.stage_restore(live, tmp_path / "scheduler.db")


def test_a_corrupt_backup_is_refused_before_anything_is_staged(tmp_path):
    """Learning the backup is unusable while the working database is still there."""
    live = tmp_path / "bot.db"
    _database(live)
    bs.backup_path(live).write_bytes(b"not a database at all")

    with pytest.raises(bs.BackupError, match="not a readable database"):
        bs.stage_restore(live, tmp_path / "scheduler.db")

    assert not bs.staged_path(live).exists()


def test_a_corrupt_scheduler_backup_is_refused_too(tmp_path):
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live)
    _database(jobs, wal=False, rows=1)
    bs.save(live, jobs)
    bs.backup_path(jobs).write_bytes(b"not a database at all")

    with pytest.raises(bs.BackupError, match="scheduler backup"):
        bs.stage_restore(live, jobs)

    assert not bs.staged_path(live).exists()


# ── Applying it at startup ────────────────────────────────────────────────


class _ShutilWhoseSchedulerStagingFails:
    """`shutil` for the backup module alone, whose copy onto the scheduler's staged name fails."""

    def __init__(self, jobs: Path) -> None:
        self._target = str(bs.staged_path(jobs))

    def copyfile(self, source, target, *args, **kwargs):
        if str(target) == self._target:
            raise OSError("the disk is full")
        return shutil.copyfile(source, target, *args, **kwargs)

    def __getattr__(self, name: str):
        return getattr(shutil, name)


@pytest.mark.parametrize(
    "earlier",
    [
        pytest.param(False, id="first-staging"),
        pytest.param(True, id="after-an-earlier-staging"),
    ],
)
def test_a_staging_whose_scheduler_copy_fails_stages_nothing(tmp_path, monkeypatch, earlier):
    """Otherwise the next start swaps the league database in without its scheduler (#482, F1).
    Both staged names go, even where an earlier staging still awaiting a restart wrote them, and
    the fault is one the restore confirmation may call "Nothing was restored."."""
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live, rows=1)
    _database(jobs, wal=False, rows=1)
    bs.save(live, jobs)
    _add_round(live, "live only")
    if earlier:
        bs.stage_restore(live, jobs)
    monkeypatch.setattr(bs, "shutil", _ShutilWhoseSchedulerStagingFails(jobs))

    with pytest.raises(bs.BackupError) as raised:
        bs.stage_restore(live, jobs)

    assert isinstance(raised.value, bs.BackupFault)
    assert not bs.staged_path(live).exists()
    assert not bs.staged_path(jobs).exists()
    assert bs.apply_staged_restore(live, jobs) is bs.StagedRestore.NOTHING
    assert "live only" in _rows(live)


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(bs.BackupFault("bot.prerestore.db could not be written"), id="backup-fault"),
        pytest.param(OSError("the disk is full"), id="os-error"),
        pytest.param(sqlite3.OperationalError("disk I/O error"), id="sqlite-error"),
    ],
)
def test_a_staging_whose_pre_restore_copy_fails_stages_nothing(tmp_path, monkeypatch, failure):
    """The copy of what is live is taken before anything is staged, and its failure is a fault
    like any other copy's: an earlier staging still awaiting a restart goes too, so the next
    start swaps nothing in (#482, F1)."""
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live, rows=1)
    _database(jobs, wal=False, rows=1)
    bs.save(live, jobs)
    _add_round(live, "live only")
    bs.stage_restore(live, jobs)

    def fail(*_args, **_kwargs):
        raise failure

    monkeypatch.setattr(bs, "snapshot_database", fail)

    with pytest.raises(bs.BackupError) as raised:
        bs.stage_restore(live, jobs)

    assert isinstance(raised.value, bs.BackupFault)
    assert not bs.staged_path(live).exists()
    assert not bs.staged_path(jobs).exists()
    assert bs.apply_staged_restore(live, jobs) is bs.StagedRestore.NOTHING
    assert "live only" in _rows(live)


def test_a_restore_with_no_scheduler_half_stages_an_empty_scheduler(tmp_path):
    """Otherwise the restored league meets whichever scheduler is live, with jobs it did not have
    when it was saved (#482, F5): an empty scheduler database is staged beside the league one, and
    the restart leaves the live scheduler holding no jobs. The two jobs it replaces are kept first,
    in the scheduler's pre-restore copy, so a restore nobody wanted can be walked back."""
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live, rows=1)
    bs.save(live, jobs)
    _database(jobs, wal=False, rows=2)

    bs.stage_restore(live, jobs)

    assert bs.is_readable_database(bs.prerestore_path(jobs))
    assert _rows_held(bs.prerestore_path(jobs)) == 2
    assert bs.staged_path(live).is_file()
    assert bs.is_readable_database(bs.staged_path(jobs))
    assert _rows_held(bs.staged_path(jobs)) == 0
    assert bs.apply_staged_restore(live, jobs) is bs.StagedRestore.APPLIED
    assert jobs.is_file()
    assert _rows_held(jobs) == 0


def test_the_staged_database_replaces_the_live_one(tmp_path):
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live, rows=1)
    bs.save(live, jobs)
    _add_round(live, "added after the backup")
    bs.stage_restore(live, jobs)
    side_files = [
        Path(f"{bs.staged_path(path)}{suffix}") for path in (live, jobs) for suffix in ("-wal", "-shm")
    ]
    for side_file in side_files:
        side_file.write_bytes(b"")

    assert bs.apply_staged_restore(live, jobs) is bs.StagedRestore.APPLIED

    assert "added after the backup" not in _rows(live)
    assert not bs.staged_path(live).exists()
    assert [path.name for path in side_files if path.exists()] == [], "nothing removes them later"


def test_nothing_staged_changes_nothing(tmp_path):
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live, rows=2)

    assert bs.apply_staged_restore(live, jobs) is bs.StagedRestore.NOTHING
    assert len(_rows(live)) == 2


def test_the_replaced_database_s_wal_goes_with_it(tmp_path):
    """A stale `-wal` is not merely useless beside a different database: SQLite would try
    to recover it into the file it now sits next to."""
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live, rows=1)
    bs.save(live, jobs)
    bs.stage_restore(live, jobs)
    Path(f"{live}-wal").write_bytes(b"stale wal")
    Path(f"{live}-shm").write_bytes(b"stale shm")

    bs.apply_staged_restore(live, jobs)

    assert not Path(f"{live}-wal").exists()
    assert not Path(f"{live}-shm").exists()


def test_a_stray_wal_beside_the_staged_file_is_never_replayed_into_it(tmp_path):
    """A `-wal` beside the staged file belongs to no write of its own: staging copies the main
    file alone. It goes before the staged file is first opened read-write, or SQLite would
    replay another database's uncheckpointed writes into the restored one."""
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live, rows=1)
    bs.save(live, jobs)
    bs.stage_restore(live, jobs)
    staged = bs.staged_path(live)

    other = tmp_path / "other.db"
    writer = sqlite3.connect(str(other))
    try:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("CREATE TABLE rounds (id INTEGER PRIMARY KEY, track TEXT)")
        writer.executemany(
            "INSERT INTO rounds (track) VALUES (?)", [(f"stray {n}",) for n in range(50)]
        )
        writer.commit()
        stray_wal = Path(f"{other}-wal").read_bytes()
    finally:
        writer.close()
    assert stray_wal, "the other database's writes must still be in its -wal"
    Path(f"{staged}-wal").write_bytes(stray_wal)

    assert bs.apply_staged_restore(live, jobs) is bs.StagedRestore.APPLIED

    tracks = _rows(live)
    assert tracks == ["track 0"]
    assert not any(track.startswith("stray") for track in tracks)


def _staged_pair_beside_a_live_pair(tmp_path: Path) -> tuple[Path, Path]:
    """A league database of two rounds and a scheduler of two jobs saved, a round and a job added
    to each since, and the saved pair staged: the live pair now holds three of each, the staged
    pair two."""
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live, rows=2)
    _database(jobs, wal=False, rows=2)
    bs.save(live, jobs)
    _add_round(live, "live only")
    _add_round(jobs, "live only")
    bs.stage_restore(live, jobs)
    return live, jobs


def _abandoned_in(caplog) -> bool:
    """Whether the host's log says, at warning or above, that the restore was abandoned."""
    return any(
        record.levelno >= logging.WARNING and "abandoned" in record.getMessage()
        for record in caplog.records
    )


def test_a_staged_file_that_is_corrupt_is_discarded_not_applied(tmp_path, caplog):
    """The last line before a corrupt file replaces a working database, and "both databases or
    neither": a corrupt staged league file beside a good staged scheduler file discards both, so the
    live scheduler is not swapped for one that belongs to the backup, and the start records the
    restore abandoned in the host's log and says so, for the line the log channel gets."""
    live, jobs = _staged_pair_beside_a_live_pair(tmp_path)
    bs.staged_path(live).write_bytes(b"not a database at all")
    side_files = [Path(f"{bs.staged_path(live)}{suffix}") for suffix in ("-wal", "-shm")]
    for side_file in side_files:
        side_file.write_bytes(b"")

    with caplog.at_level(logging.INFO, logger=bs.__name__):
        outcome = bs.apply_staged_restore(live, jobs)

    assert len(_rows(live)) == 3, "a corrupt staged file replaced the live database"
    assert _rows_held(jobs) == 3, "the staged scheduler was swapped in without its league"
    assert not bs.staged_path(live).exists(), "it would be retried on every restart"
    assert not bs.staged_path(jobs).exists(), "it would be swapped in alone at the next start"
    assert not any(side_file.exists() for side_file in side_files), "its side files go with it"
    assert _abandoned_in(caplog)
    assert outcome is bs.StagedRestore.ABANDONED


@pytest.mark.parametrize("left", [pytest.param("league", id="league-only"),
                                  pytest.param("scheduler", id="scheduler-only")])
def test_a_lone_staged_file_is_discarded_and_the_restore_abandoned(tmp_path, caplog, left):
    """A start finding one staged file without the other, as a stop between the two renames of a
    start before it would leave, swaps nothing in: the lone file is discarded, both live databases
    are left as they are, the host's log records the restore abandoned, and the start is told so,
    for the line the log channel gets as the bot comes up."""
    live, jobs = _staged_pair_beside_a_live_pair(tmp_path)
    gone = jobs if left == "league" else live
    bs.staged_path(gone).unlink()

    with caplog.at_level(logging.INFO, logger=bs.__name__):
        outcome = bs.apply_staged_restore(live, jobs)

    assert _rows(live) == ["track 0", "track 1", "live only"]
    assert _rows_held(jobs) == 3
    assert not bs.staged_path(live).exists()
    assert not bs.staged_path(jobs).exists()
    assert _abandoned_in(caplog)
    assert outcome is bs.StagedRestore.ABANDONED


def _pending_lines(path: Path) -> list[str]:
    """The log lines *path* keeps for retry, in the order they were kept. Closed explicitly, as
    `_rows` is."""
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return [r[0] for r in db.execute("SELECT content FROM pending_messages ORDER BY id")]
    finally:
        db.close()


def _keep_line(path: Path, content: str) -> None:
    """A log line kept in *path* for retry, as one that could not be posted is kept."""
    db = sqlite3.connect(str(path))
    try:
        db.execute(
            "INSERT INTO pending_messages (channel_id, content, failure_reason, enqueued_at) "
            "VALUES (3, ?, 'Discord was unreachable', '2026-03-01T12:00:00+00:00')",
            (content,),
        )
        db.commit()
    finally:
        db.close()


def _deliver_lines(path: Path) -> None:
    """Every log line *path* keeps for retry, delivered and so no longer kept."""
    db = sqlite3.connect(str(path))
    try:
        db.execute("DELETE FROM pending_messages")
        db.commit()
    finally:
        db.close()


async def test_log_lines_kept_for_retry_are_carried_across_the_swap(tmp_path):
    """A line kept for retry when the backup was saved, delivered since, and another kept since and
    still waiting: after the restore the bot keeps the second alone. The live file's kept lines
    replace the staged file's, so the line waiting is not lost and the one delivered is not posted
    twice."""
    from leaguebot.framework.db.database import run_migrations

    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    await run_migrations(str(live))
    _database(jobs, wal=False, rows=1)
    _keep_line(live, "kept when the backup was saved")
    bs.save(live, jobs)
    _deliver_lines(live)
    _keep_line(live, "kept after the restore was staged")
    bs.stage_restore(live, jobs)

    bs.apply_staged_restore(live, jobs)

    assert _pending_lines(live) == ["kept after the restore was staged"]


def test_unstage_removes_both_staged_files(tmp_path, monkeypatch):
    """A staging that failed after the bot stood still is undone: both staged files and their side
    files go, and `unstage` says nothing is left staged; asked again with nothing staged it says the
    same. Where a staged file cannot be removed it says so rather than raising, for the bot then
    stays still until it is restarted."""
    live, jobs = _staged_pair_beside_a_live_pair(tmp_path)
    side_files = [
        Path(f"{bs.staged_path(path)}{suffix}") for path in (live, jobs) for suffix in ("-wal", "-shm")
    ]
    for side_file in side_files:
        side_file.write_bytes(b"")

    assert bs.unstage(live, jobs) is True
    assert not bs.staged_path(live).exists()
    assert not bs.staged_path(jobs).exists()
    assert [path.name for path in side_files if path.exists()] == []
    assert bs.unstage(live, jobs) is True

    bs.stage_restore(live, jobs)
    stuck = bs.staged_path(jobs)
    unlink = Path.unlink

    def refuse_one(self, *args, **kwargs):
        if self == stuck:
            raise PermissionError("the file is in use")
        return unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", refuse_one)

    assert bs.unstage(live, jobs) is False
    assert stuck.exists()
    assert not bs.staged_path(live).exists(), "every file that can go goes"
    assert _rows(live) == ["track 0", "track 1", "live only"], "the live database is untouched"


# ── Status ────────────────────────────────────────────────────────────────


def test_status_with_no_backup(tmp_path):
    reported = bs.state(tmp_path / "bot.db")

    assert reported.exists is False
    assert reported.locked is False


def test_status_reports_a_saved_backup(tmp_path):
    live = tmp_path / "bot.db"
    _database(live)
    bs.save(live, tmp_path / "scheduler.db")

    reported = bs.state(live)

    assert reported.exists and reported.readable
    assert reported.size_bytes > 0
    assert reported.taken_at is not None


def test_status_reports_a_corrupt_backup_as_unreadable(tmp_path):
    """Without this, a manager learns their backup is rubbish at the restore."""
    live = tmp_path / "bot.db"
    _database(live)
    bs.backup_path(live).write_bytes(b"not a database at all")

    reported = bs.state(live)

    assert reported.exists and not reported.readable


def test_status_reports_the_lock(tmp_path):
    live = tmp_path / "bot.db"
    _database(live)
    bs.save(live, tmp_path / "scheduler.db")
    bs.set_lock(live, who="Manager", now=NOW)

    reported = bs.state(live)

    assert reported.locked
    assert "Manager" in reported.locked_by


# ── The round trip, against a database the bot would recognise ────────────


def test_a_real_migrated_database_survives_the_round_trip(tmp_path):
    """End to end on the real schema, not the toy table the rest of this file uses.

    Migrations, WAL, a row written and left in the write-ahead log, saved, staged and
    swapped — the sequence a manager actually performs, and the one that would expose an
    incompatibility between the backup API and whatever the schema has grown into.
    """
    import asyncio

    from leaguebot.framework.db.database import run_migrations

    live = tmp_path / "bot.db"
    jobs = tmp_path / "scheduler.db"
    asyncio.run(run_migrations(str(live)))

    held = sqlite3.connect(str(live))  # held open, so the write stays in the WAL
    try:
        held.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (4242, 1, 2, 3)"
        )
        held.commit()
        bs.save(live, jobs)
    finally:
        held.close()

    bs.stage_restore(live, jobs)
    assert bs.apply_staged_restore(live, jobs) is bs.StagedRestore.APPLIED

    restored = sqlite3.connect(f"file:{live}?mode=ro", uri=True)
    try:
        row = restored.execute(
            "SELECT server_id FROM server_configs WHERE server_id = 4242"
        ).fetchone()
    finally:
        restored.close()
    assert row is not None, "the restored database lost a committed row"


# ── Discarding ────────────────────────────────────────────────────────────


def test_discard_deletes_both_backups_and_the_lock(tmp_path):
    """A saved state belongs to its test season: nothing restores it once test mode is off."""
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live)
    _database(jobs, wal=False, rows=1)
    bs.save(live, jobs)
    bs.set_lock(live, who="Manager", now=NOW)
    side_files = [
        Path(f"{bs.backup_path(path)}{suffix}") for path in (live, jobs) for suffix in ("-wal", "-shm")
    ]
    for side_file in side_files:
        side_file.write_bytes(b"left by an earlier reader")

    assert bs.discard(live, jobs) is True

    assert not bs.backup_path(live).exists()
    assert not bs.backup_path(jobs).exists()
    assert not bs.lock_path(live).exists()
    assert [path.name for path in side_files if path.exists()] == [], "the backups' side files go too"
    assert live.is_file(), "the live database is untouched"


@pytest.mark.parametrize("stray_side_files", [False, True], ids=["bare", "stray side files"])
def test_discard_with_nothing_saved_says_so(tmp_path, stray_side_files):
    """Nothing was saved: the discard says there was nothing, and raises nothing, so a Retry
    after a part-done discard finishes quietly. Side files a backup left behind are not a
    saved state, so they go without the discard saying one was there."""
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live)
    side_files = [Path(f"{bs.backup_path(live)}{suffix}") for suffix in ("-wal", "-shm")]
    if stray_side_files:
        for side_file in side_files:
            side_file.write_bytes(b"left by an earlier reader")

    assert bs.discard(live, jobs) is False

    assert not any(side_file.exists() for side_file in side_files)


def test_discard_leaves_a_pre_restore_copy_alone(tmp_path):
    """That copy is the way back from a restore nobody wanted, not the saved state."""
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live)
    bs.save(live, jobs)
    bs.prerestore_path(live).write_bytes(b"kept")

    bs.discard(live, jobs)

    assert bs.prerestore_path(live).read_bytes() == b"kept"


# The discard is a job on the change queue, and a job that fails must say so: it still tries every
# file, then raises the fault it met, so the queue stops at it and a Retry finishes what is left.


def test_a_raising_discard_raises_after_trying_every_file(tmp_path, monkeypatch):
    """The saved state, its scheduler half and the lock are all there, and the saved state
    cannot be deleted. The other two go all the same, and the fault is raised."""
    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    _database(live)
    _database(jobs, wal=False, rows=1)
    bs.save(live, jobs)
    bs.set_lock(live, who="Manager", now=NOW)
    stuck = bs.backup_path(live)
    unlink = Path.unlink

    def _refusing(self, *args, **kwargs):
        if self == Path(stuck):
            raise PermissionError("in use")
        return unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", _refusing)

    with pytest.raises(OSError, match="in use"):
        bs.discard(live, jobs)

    assert Path(stuck).exists()
    assert not bs.backup_path(jobs).exists()
    assert not bs.lock_path(live).exists()


async def test_a_restored_state_brings_back_no_queue(tmp_path):
    """A change saved with the state, stopped on a failed job, is not carried out again on a server
    whose messages it no longer knows: the staged file's queue is emptied before the swap."""
    from leaguebot.framework.db.database import run_migrations

    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    await run_migrations(str(live))
    _database(jobs, wal=False, rows=1)
    db = sqlite3.connect(str(live))
    try:
        for state in ("RUNNING", "QUEUED", "DONE"):
            cursor = db.execute(
                "INSERT INTO queued_changes (kind, dedup_key, origin, state, what) "
                "VALUES ('module.off:results', 'k', 'MEMBER', ?, '`/module disable results`')",
                (state,),
            )
            db.execute(
                "INSERT INTO queued_change_steps (change_id, position, name) VALUES (?, 0, 's')",
                (cursor.lastrowid,),
            )
        db.commit()
    finally:
        db.close()
    bs.save(live, jobs)
    bs.stage_restore(live, jobs)

    assert bs.apply_staged_restore(live, jobs) is bs.StagedRestore.APPLIED

    db = sqlite3.connect(str(live))
    try:
        counts = (
            db.execute("SELECT COUNT(*) FROM queued_changes").fetchone()[0],
            db.execute("SELECT COUNT(*) FROM queued_change_steps").fetchone()[0],
        )
    finally:
        db.close()
    assert counts == (0, 0)


@pytest.mark.xfail(strict=True, reason="#1206: no table holds the stop notices or what is ending")
async def test_a_restored_state_brings_back_no_stop_notice_and_nothing_being_ended(tmp_path):
    """A state is saved while a queue is stopped, its notice up, and a season is being ended. The
    restored state has neither the notice nor the mark of the ending, whose jobs are gone."""
    from leaguebot.framework.db.database import run_migrations

    live, jobs = tmp_path / "bot.db", tmp_path / "scheduler.db"
    await run_migrations(str(live))
    _database(jobs, wal=False, rows=1)
    db = sqlite3.connect(str(live))
    try:
        db.execute("INSERT INTO stop_notices (name, channel_id, message_id, words) "
                   "VALUES ('queue:division:1', 101, 9001, 'stopped')")
        db.execute("INSERT INTO ending_marks (name, words) VALUES ('season:1', 'It is ending.')")
        db.commit()
    finally:
        db.close()
    bs.save(live, jobs)
    bs.stage_restore(live, jobs)

    assert bs.apply_staged_restore(live, jobs) is bs.StagedRestore.APPLIED

    db = sqlite3.connect(str(live))
    try:
        assert db.execute("SELECT COUNT(*) FROM stop_notices").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM ending_marks").fetchone() == (0,)
    finally:
        db.close()
