"""When a failed job is tried again, when its notice is due and when admins are mentioned (#1206).

`Tries` holds nothing and reads no database: it answers from the kind of the failure, the kind of
the failure before it, and the time. That the queue keeps to it, and what a restart does, are in the
queue's own tests.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

_NO_TRIES = "#1206: the schedule of the tries does not yet depend on the kind of failure"

NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)


def _tries() -> Any:
    from leaguebot.framework.services.queue.tries import Tries

    return Tries()


def _kind(name: str | None) -> Any:
    from leaguebot.framework.models.fault import FaultKind

    return None if name is None else FaultKind[name]


@pytest.mark.xfail(strict=True, reason=_NO_TRIES)
@pytest.mark.parametrize("before, kind, minutes", [
    pytest.param(None, "LEAGUE_TO_FIX", 1, id="for the league, the first time"),
    pytest.param("LEAGUE_TO_FIX", "LEAGUE_TO_FIX", 5, id="for the league, again"),
    pytest.param(None, "TEMPORARY", 1, id="temporary, the first time"),
    pytest.param("TEMPORARY", "TEMPORARY", 5, id="temporary, again"),
    pytest.param("TEMPORARY", "LEAGUE_TO_FIX", 5, id="temporary, then for the league"),
    pytest.param(None, "BOT_FAULT", 1, id="a bug, the first time"),
    pytest.param("BOT_FAULT", "BOT_FAULT", None, id="a bug, again"),
    pytest.param("TEMPORARY", "BOT_FAULT", 1, id="temporary, then a bug"),
    pytest.param("BOT_FAULT", "TEMPORARY", 5, id="a bug, then temporary"),
])
def test_the_next_try_falls_after_one_minute_then_every_five_and_a_bug_is_tried_once_more(
    before, kind, minutes,
):
    """A job fails now, having failed before with *before* or not at all. It is tried again a minute
    after its first failure, then five minutes after each; a bug in the bot is tried once more, and
    then not again."""
    due = _tries().next_try(_kind(kind), before=_kind(before), now=NOW)

    assert due == (None if minutes is None else NOW + timedelta(minutes=minutes))


@pytest.mark.xfail(strict=True, reason=_NO_TRIES)
@pytest.mark.parametrize("before, kind, due", [
    pytest.param(None, "LEAGUE_TO_FIX", True, id="for the league"),
    pytest.param(None, "BOT_FAULT", True, id="a bug"),
    pytest.param(None, "TEMPORARY", False, id="temporary, the first time"),
    pytest.param("TEMPORARY", "TEMPORARY", True, id="temporary, the second try failing too"),
    pytest.param("TEMPORARY", "LEAGUE_TO_FIX", True, id="temporary, then for the league"),
])
def test_the_notice_is_due_at_once_save_for_a_short_temporary_fault(before, kind, due):
    """A failure for the league to fix, or a bug, is told at once; a temporary one only once the
    second try has failed too, so that a short network fault says nothing."""
    assert _tries().notice_due(_kind(kind), before=_kind(before)) is due


@pytest.mark.xfail(strict=True, reason=_NO_TRIES)
@pytest.mark.parametrize("kind, minutes, mentioned, due", [
    pytest.param("LEAGUE_TO_FIX", 0, False, True, id="for the league, at once"),
    pytest.param("BOT_FAULT", 0, False, True, id="a bug, at once"),
    pytest.param("TEMPORARY", 59, False, False, id="temporary, 59 minutes on"),
    pytest.param("TEMPORARY", 60, False, True, id="temporary, an hour on"),
    pytest.param("LEAGUE_TO_FIX", 6, False, True, id="temporary until now, and now for the league"),
    pytest.param("LEAGUE_TO_FIX", 90, True, False, id="for the league, already mentioned"),
    pytest.param("TEMPORARY", 90, True, False, id="temporary, already mentioned"),
])
def test_the_admins_are_mentioned_once_at_once_or_after_an_hour_of_a_temporary_fault(
    kind, minutes, mentioned, due,
):
    """A job has been failing for *minutes*, and the league admins have been mentioned for it or
    not. They are mentioned at once where it is theirs to fix or a bug, one that was temporary until
    then included, after an hour where it is temporary, and once in all."""
    asked = _tries().mention_due(
        _kind(kind), failing_since=NOW - timedelta(minutes=minutes), now=NOW, mentioned=mentioned,
    )

    assert asked is due
