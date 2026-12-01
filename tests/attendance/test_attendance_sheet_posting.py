"""The attendance sheet's replacement ordering and the check-in deadline derivation.

Covers Constitution XIV.8 (produce before destroy) and XIV.7 (one derivation, living with the
data), and FR-045 / FR-026–FR-027 of
``specs/041-attendance-image-generation/spec.md``.

``post_attendance_sheet`` used to delete the previously posted sheet at the top of the function
and send its successor some ninety lines later, so a transient failure to post left the division
with **no** sheet at all. It now posts alone: it names the sheet it replaces, and the change
queue's job saves the new one's id and deletes the old one by a job after it (#439, slice 6), so
the ordering is pinned by the queued tests in ``tests/attendance/test_sheet_posting.py``.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import aiosqlite
import discord
import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.framework.models.change import StepFailedOnDiscord
from leaguebot.attendance.services.sheet import attendance_sheet
from leaguebot.attendance.services.check_in.attendance_config_service import derive_checkin_deadline
from leaguebot.attendance.services.sheet.attendance_sheet import post_attendance_sheet
from leaguebot.image.services.render.image_render_service import discard_attachment
from tests.support.change_queue import http_error, in_a_job


# ── The deadline derivation (T010/T011) ───────────────────────────────────


def test_the_deadline_is_the_round_start_less_the_configured_hours():
    start = datetime(2026, 8, 13, 20, 0, tzinfo=timezone.utc)
    assert derive_checkin_deadline(start, 6) == datetime(
        2026, 8, 13, 14, 0, tzinfo=timezone.utc
    )


def test_a_deadline_of_zero_hours_stands_at_the_rounds_own_start():
    """FR-026's stated case, needing no branch of its own."""
    start = datetime(2026, 8, 13, 20, 0, tzinfo=timezone.utc)
    assert derive_checkin_deadline(start, 0) == start


def test_the_deadline_crosses_a_day_boundary_correctly():
    start = datetime(2026, 8, 13, 2, 0, tzinfo=timezone.utc)
    assert derive_checkin_deadline(start, 5) == datetime(
        2026, 8, 12, 21, 0, tzinfo=timezone.utc
    )


# ── Fakes for the posting path ────────────────────────────────────────────


class _HTTPFailure(discord.HTTPException):
    """A Discord failure that needs no response object to construct."""

    def __init__(self):  # noqa: D107 — deliberately bypasses the base signature
        pass


class _FakeMessage:
    def __init__(self, message_id: int, journal: list[str]):
        self.id = message_id
        self._journal = journal

    async def delete(self):
        self._journal.append(f"delete:{self.id}")


class _FakeChannel:
    """Records the order in which the flow sends and deletes."""

    def __init__(self, journal: list[str], *, send_fails: bool = False):
        self.journal = journal
        self.send_fails = send_fails
        self.sent_content: str | None = None
        self.sent_file = None
        self._next_id = 5000

    async def send(self, content, file=None, allowed_mentions=None):
        if self.send_fails:
            self.journal.append("send:FAILED")
            raise _HTTPFailure()
        self._next_id += 1
        self.sent_content = content
        self.sent_file = file
        self.journal.append(f"send:{self._next_id}")
        return _FakeMessage(self._next_id, self.journal)

    async def fetch_message(self, message_id: int):
        self.journal.append(f"fetch:{message_id}")
        return _FakeMessage(message_id, self.journal)


class _FakeMember:
    def __init__(self, name: str):
        self.display_name = name


class _FakeGuild:
    def __init__(self, channel, members: dict[int, str]):
        self._channel = channel
        self._members = members
        self.id = 1

    def get_channel(self, _channel_id):
        return self._channel

    def get_member(self, user_id):
        name = self._members.get(int(user_id))
        return _FakeMember(name) if name else None

    async def fetch_member(self, user_id):
        """Discord's answer for anyone the server does not show: not found."""
        name = self._members.get(int(user_id))
        if name is None:
            raise http_error(discord.NotFound, status=404, text="Unknown Member")
        return _FakeMember(name)


def _fake_attachment(sentinel):
    """Stand in for a successfully drawn sheet without touching the render pipeline."""

    async def _attachment(*args, **kwargs):
        return sentinel

    return _attachment


@pytest.fixture
async def sheet_db(tmp_path):
    """Division 7 of an active season: round 3 not yet run and round 9 cancelled, thresholds
    of 10 and 20, and one driver — Discord user 111 — seated in Apex Racing with 4 attendance
    points after round 3."""
    path = str(tmp_path / "sheet.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await db.execute(
            "INSERT INTO seasons (id, start_date, status) VALUES (1, '2026-01-01', 'ACTIVE')"
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, mention_role_id) "
            "VALUES (7, 1, 'Division 1', 3001)"
        )
        await db.executemany(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at, status) VALUES (?, 7, ?, 'NORMAL', ?, ?, ?)",
            [
                (3, 3, "Silverstone Circuit", "2026-06-07T18:00:00+00:00", "NOT_RUN"),
                (9, 9, "Circuit Zandvoort", "2026-08-09T18:00:00+00:00", "CANCELLED"),
            ],
        )
        await db.execute(
            "INSERT INTO attendance_config (id, autoreserve_threshold, autosack_threshold) "
            "VALUES (1, 10, 20)"
        )
        await db.execute(
            "INSERT INTO team_instances (id, division_id, name, full_name) "
            "VALUES (100, 7, 'Apex', 'Apex Racing')"
        )
        await db.execute(
            "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
            "VALUES (1, '111', 'ASSIGNED')"
        )
        await db.execute(
            "INSERT INTO team_seats (id, team_instance_id, seat_number, driver_profile_id) "
            "VALUES (200, 100, 1, 1)"
        )
        await db.execute(
            "INSERT INTO driver_season_assignments "
            "(driver_profile_id, season_id, division_id, team_seat_id) VALUES (1, 1, 7, 200)"
        )
        await db.execute(
            "INSERT INTO driver_round_attendance "
            "(round_id, division_id, driver_profile_id, total_points_after) VALUES (3, 7, 1, 4)"
        )
        await db.commit()
    return path


async def _config(db_path, *, prior: str | None):
    async with get_connection(db_path) as db:
        await db.execute("DELETE FROM attendance_division_config")
        await db.execute(
            "INSERT INTO attendance_division_config "
            "(division_id, attendance_channel_id, attendance_message_id) VALUES (7, '900', ?)",
            (prior,),
        )
        await db.commit()


async def _stored_message_id(db_path) -> str | None:
    async with aiosqlite.connect(db_path) as db:
        cur = await db.execute(
            "SELECT attendance_message_id FROM attendance_division_config WHERE division_id = 7"
        )
        row = await cur.fetchone()
    return row[0] if row else None


# ── The replacement ordering (T012–T014) ──────────────────────────────────


@pytest.mark.asyncio
async def test_exactly_one_send_site_is_exercised_and_nothing_is_deleted(sheet_db):
    """The sheet is sent once; the one it replaces is deleted by the job after the post
    (`standing_posts`), never by the posting itself, and the posting saves no id."""
    await _config(sheet_db, prior="4242")
    journal: list[str] = []
    channel = _FakeChannel(journal)
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job():
        await post_attendance_sheet(None, guild, sheet_db, round_id=3, division_id=7)

    assert len([e for e in journal if e.startswith("send:")]) == 1
    assert not [e for e in journal if e.startswith("delete:")], journal
    assert await _stored_message_id(sheet_db) == "4242"


@pytest.mark.asyncio
async def test_a_failed_post_leaves_the_previous_sheet_standing(sheet_db):
    """The whole point of the ordering: a failure costs the league nothing it had. The refused
    send raises, for the queue to stop on."""
    await _config(sheet_db, prior="4242")
    journal: list[str] = []
    channel = _FakeChannel(journal, send_fails=True)
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with pytest.raises(StepFailedOnDiscord):
        with in_a_job():
            await post_attendance_sheet(None, guild, sheet_db, round_id=3, division_id=7)

    assert not any(e.startswith("delete:") for e in journal), journal
    assert await _stored_message_id(sheet_db) == "4242"


@pytest.mark.asyncio
async def test_the_replacements_id_is_returned(sheet_db):
    """The new sheet's id, its channel and the sheet it replaces are given back for the job to
    save; the posting writes nothing. An ordinary sheet still takes the slot: the occasion that
    predates the enum is untouched by it."""
    await _config(sheet_db, prior="4242")
    journal: list[str] = []
    channel = _FakeChannel(journal)
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job():
        posted = await post_attendance_sheet(None, guild, sheet_db, round_id=3, division_id=7)

    assert int(posted.message_id) == 5001
    assert int(posted.channel_id) == 900
    assert posted.takes_slot is True
    assert posted.previous == "4242"
    assert await _stored_message_id(sheet_db) == "4242"


@pytest.mark.asyncio
async def test_a_first_posting_deletes_nothing(sheet_db):
    await _config(sheet_db, prior=None)
    journal: list[str] = []
    channel = _FakeChannel(journal)
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job():
        posted = await post_attendance_sheet(None, guild, sheet_db, round_id=3, division_id=7)

    assert not any(e.startswith("delete:") for e in journal)
    assert posted.previous is None
    assert await _stored_message_id(sheet_db) is None


# ── The text is unchanged by the reorder (T014) ───────────────────────────


@pytest.mark.asyncio
async def test_the_composed_sheet_text_is_unchanged_by_the_reorder(sheet_db):
    """The reorder changed **when** the message is sent, never what it says. The fallback loses
    nothing: with no picture, the text says it all."""
    await _config(sheet_db, prior=None)
    channel = _FakeChannel([])
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job():
        await post_attendance_sheet(None, guild, sheet_db, round_id=3, division_id=7)

    assert channel.sent_content == (
        "**Attendance Standings**\n"
        "\n"
        "<@111> — 4 attendance points\n"
        "\n"
        "Drivers who reach 10 points will be moved to reserve.\n"
        "Drivers who reach 20 points will be removed from all driving roles in all divisions."
    )
    assert channel.sent_file is None


_MARK = {"AUTORESERVE": " *(Moved to Reserve)*", "AUTOSACK": " *(Sacked)*", None: ""}


async def _standing(db_path, *, sanctions, seat: str) -> None:
    """Driver 111's season so far, for the sheet after round 3 of Division 1.

    *sanctions* are the ``(kind, where)`` pairs recorded against the driver: ``where`` is round 2
    of Division 1 (``"D1"``), round 2 of Division 2 of the same season (``"D2"``), or round 2 of
    a division of the season before (``"earlier season"``). *seat* is the seat the driver holds
    now: ``"D1 full-time"`` (Apex Racing, as the fixture seats them), ``"D1 reserve"``,
    ``"D1 unconfirmed"`` (Apex Racing, on a placement not yet confirmed), ``"D2 full-time"`` or
    ``"none"``.
    """
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO seasons (id, start_date, status) VALUES (2, '2025-01-01', 'FINISHED')"
        )
        await db.executemany(
            "INSERT INTO divisions (id, season_id, name, mention_role_id) VALUES (?, ?, ?, ?)",
            [(8, 1, "Division 2", 3002), (90, 2, "Division 1", 3090)],
        )
        await db.executemany(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at, status) VALUES (?, ?, 2, 'NORMAL', 'Imola', ?, 'FINAL')",
            [
                (2, 7, "2026-05-24T18:00:00+00:00"),
                (22, 8, "2026-05-25T18:00:00+00:00"),
                (92, 90, "2025-05-24T18:00:00+00:00"),
            ],
        )
        await db.executemany(
            "INSERT INTO team_instances (id, division_id, name, full_name, is_reserve) "
            "VALUES (?, ?, ?, ?, ?)",
            [(101, 7, "Reserve", "Reserve", 1), (110, 8, "Bolt", "Bolt Racing", 0)],
        )
        await db.executemany(
            "INSERT INTO team_seats (id, team_instance_id, seat_number) VALUES (?, ?, 1)",
            [(201, 101), (210, 110)],
        )
        await db.execute("UPDATE team_seats SET driver_profile_id = NULL WHERE id = 200")
        await db.execute("DELETE FROM driver_season_assignments WHERE driver_profile_id = 1")
        placed = {
            "D1 full-time": (7, 200, 1),
            "D1 reserve": (7, 201, 1),
            "D1 unconfirmed": (7, 200, 0),
            "D2 full-time": (8, 210, 1),
            "none": None,
        }[seat]
        if placed is not None:
            division_id, seat_id, committed = placed
            await db.execute(
                "UPDATE team_seats SET driver_profile_id = 1 WHERE id = ?", (seat_id,)
            )
            await db.execute(
                "INSERT INTO driver_season_assignments "
                "(driver_profile_id, season_id, division_id, team_seat_id, committed) "
                "VALUES (1, 1, ?, ?, ?)",
                (division_id, seat_id, committed),
            )
        round_of = {"D1": (2, 7), "D2": (22, 8), "earlier season": (92, 90)}
        for kind, where in sanctions:
            round_id, division_id = round_of[where]
            await db.execute(
                "INSERT INTO driver_round_attendance "
                "(round_id, division_id, driver_profile_id, total_points_after, sanction) "
                "VALUES (?, ?, 1, 3, ?)",
                (round_id, division_id, kind),
            )
        await db.commit()


async def _line_of_111(db_path, occasion_name: str = "AFTER_ROUND") -> str:
    """Post Division 1's sheet after round 3, with no sanction handed to it, and give back the
    line it carries for driver 111."""
    await _config(db_path, prior=None)
    channel = _FakeChannel([])
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job():
        await post_attendance_sheet(
            None, guild, db_path, round_id=3, division_id=7, occasion=_occasion(occasion_name),
        )

    return next(line for line in channel.sent_content.splitlines() if line.startswith("<@111>"))


@pytest.mark.parametrize("occasion_name", ["AFTER_ROUND", "SEASON_FINAL"])
@pytest.mark.parametrize("kind,seat", [
    ("AUTORESERVE", "D1 reserve"),
    ("AUTOSACK", "none"),
], ids=["moved-to-reserve", "sacked"])
@pytest.mark.asyncio
async def test_a_recorded_sanction_is_marked_by_its_kind_on_a_later_sheet(
    sheet_db, kind, seat, occasion_name
):
    """Driver 111 was moved to Reserve (now in Division 1's reserve team), or sacked (now in no
    seat), at round 2. Division 1's sheet after round 3, and its final sheet, are handed no
    sanction and still mark the driver by the kind of sanction, in the text the reorder left
    unchanged."""
    await _standing(sheet_db, sanctions=[(kind, "D1")], seat=seat)

    assert await _line_of_111(sheet_db, occasion_name) == (
        "<@111> — 4 attendance points" + _MARK[kind]
    )


@pytest.mark.parametrize("kind,seat,mark", [
    ("AUTORESERVE", "D1 full-time", None),
    ("AUTOSACK", "D1 reserve", None),
    ("AUTORESERVE", "D2 full-time", "AUTORESERVE"),
    ("AUTOSACK", "D2 full-time", "AUTOSACK"),
    ("AUTOSACK", "D1 unconfirmed", "AUTOSACK"),
], ids=[
    "moved-to-reserve-now-full-time",
    "sacked-now-in-the-reserve-team",
    "moved-to-reserve-seated-only-in-another-division",
    "sacked-seated-only-in-another-division",
    "sacked-seated-on-an-unconfirmed-placement",
])
@pytest.mark.asyncio
async def test_a_mark_drops_once_the_driver_is_reseated_in_the_division(sheet_db, kind, seat, mark):
    """Driver 111 was sanctioned in Division 1 at round 2 and holds *seat* now. A full-time seat
    in Division 1 clears "Moved to Reserve"; any seat in Division 1, its reserve team's included,
    clears "Sacked"; a seat in another division, or one held on a placement not yet confirmed,
    clears nothing."""
    await _standing(sheet_db, sanctions=[(kind, "D1")], seat=seat)

    assert await _line_of_111(sheet_db) == "<@111> — 4 attendance points" + _MARK[mark]


@pytest.mark.parametrize("sanctions,seat,mark", [
    ([("AUTORESERVE", "D1"), ("AUTOSACK", "D2")], "none", "AUTOSACK"),
    ([("AUTORESERVE", "D2")], "D1 reserve", None),
    ([("AUTOSACK", "earlier season")], "none", None),
], ids=[
    "moved-to-reserve-here-then-sacked-through-another-division",
    "moved-to-reserve-in-another-division",
    "sacked-in-an-earlier-season",
])
@pytest.mark.asyncio
async def test_a_sack_through_another_division_marks_the_driver_but_a_move_to_reserve_there_does_not(
    sheet_db, sanctions, seat, mark
):
    """Division 1's sheet after round 3 marks a sack recorded in any division of its season,
    and Sacked wins over Moved to Reserve; a move to Reserve in another division, or a sack in
    another season, marks nothing here."""
    await _standing(sheet_db, sanctions=sanctions, seat=seat)

    assert await _line_of_111(sheet_db) == "<@111> — 4 attendance points" + _MARK[mark]


_UNSEATED_NOT_DRAWN = "#713: a driver holding no confirmed seat is not yet drawn as Unseated"


@pytest.mark.parametrize("kind,seat,team", [
    pytest.param("AUTORESERVE", "D1 reserve", "Reserve", id="moved-to-reserve"),
    pytest.param(
        "AUTOSACK", "none", "Unseated", id="sacked",
        marks=pytest.mark.xfail(strict=True, reason=_UNSEATED_NOT_DRAWN),
    ),
    pytest.param(
        "AUTOSACK", "D1 unconfirmed", "Unseated", id="sacked-seated-on-an-unconfirmed-placement",
        marks=pytest.mark.xfail(strict=True, reason=_UNSEATED_NOT_DRAWN),
    ),
])
@pytest.mark.asyncio
async def test_the_text_and_the_picture_mark_a_sanction_in_the_same_words(
    sheet_db, monkeypatch, kind, seat, team
):
    """Driver 111 was moved to Reserve, or sacked, in Division 1 at round 2, and now sits in the
    reserve team, in no seat, or in Apex Racing on a placement not yet confirmed. Division 1's
    sheet after round 3 is posted with the images module on: the text's mark and the picture's
    read the same words, the image module's label for the kind (image spec, Attendance: the sheet
    re-presents the values the textual sheet shows), and the picture's row reads the reserve team
    for the driver in it and Unseated for a driver holding no seat, a placement not yet confirmed
    being no seat (core spec, "a driver whose placement is not yet committed shall stand outside
    it")."""
    from types import SimpleNamespace

    from leaguebot.core.services.drivers import driver_names
    from leaguebot.image.models.attendance_drawing import SANCTION_ANNOTATIONS

    async def _empty(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(driver_names, "read_driver_nationalities", _empty)
    await _standing(sheet_db, sanctions=[(kind, "D1")], seat=seat)
    await _config(sheet_db, prior=None)
    channel = _FakeChannel([])
    guild = _FakeGuild(channel, {111: "Ayrton"})
    drawing = _drawing_that_draws_nothing("none")

    with in_a_job():
        await post_attendance_sheet(
            SimpleNamespace(db_path=sheet_db), guild, sheet_db, round_id=3, division_id=7,
            drawing=drawing,
        )

    line = next(line for line in channel.sent_content.splitlines() if line.startswith("<@111>"))
    [sheet], _asked = drawing.draw_attendance_sheet.await_args
    [entry] = sheet.entries
    assert entry.sanction == SANCTION_ANNOTATIONS[kind]
    assert line.endswith(f" *({entry.sanction})*")
    assert entry.team_name == team


@pytest.mark.asyncio
async def test_with_a_graphic_the_message_carries_the_heading_alone(sheet_db, monkeypatch):
    """FR-043 / XIV.16: the graphic replaces the table, it does not decorate it.

    Posting the full textual body beside the attachment would tell a league everything twice
    and ping every driver from a message whose point is the picture — and the graphic draws
    names precisely so that it carries no mention.
    """
    monkeypatch.setattr(
        attendance_sheet, "_sheet_attachment", _fake_attachment(object())
    )
    await _config(sheet_db, prior=None)
    channel = _FakeChannel([])
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job():
        await post_attendance_sheet(None, guild, sheet_db, round_id=3, division_id=7)

    assert channel.sent_content == "**Attendance Standings**"
    assert channel.sent_file is not None
    assert "<@111>" not in channel.sent_content
    assert "attendance point" not in channel.sent_content


@pytest.mark.asyncio
async def test_a_cancelled_round_posts_nothing_and_generates_nothing(sheet_db):
    """FR-047: a cancelled round distributes no points and produces no sheet.

    The guard stands here as well as upstream so that no graphic is ever generated for a
    posting that will not happen (XIV.8 — no posting, no graphic).
    """
    await _config(sheet_db, prior="4242")
    journal: list[str] = []
    channel = _FakeChannel(journal)
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job():
        await post_attendance_sheet(None, guild, sheet_db, round_id=9, division_id=7)

    assert journal == []
    assert await _stored_message_id(sheet_db) == "4242"


@pytest.mark.asyncio
async def test_no_channel_configured_posts_nothing_and_deletes_nothing(sheet_db):
    """FR-046: where the division has no attendance channel set, nothing is posted or deleted,
    and the sheet's job is stopped naming the command that sets the channel, rather than
    completing having posted nothing (#439, slice 6b, fault 5)."""
    async with get_connection(sheet_db) as db:
        await db.execute("DELETE FROM attendance_division_config")
        await db.execute(
            "INSERT INTO attendance_division_config (division_id, attendance_message_id) "
            "VALUES (7, '4242')"
        )
        await db.commit()

    journal: list[str] = []
    channel = _FakeChannel(journal)
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job(), pytest.raises(StepFailedOnDiscord, match="/attendance channel attendance"):
        await post_attendance_sheet(None, guild, sheet_db, round_id=3, division_id=7)

    assert journal == []


@pytest.mark.asyncio
async def test_a_missing_channel_is_reported_by_the_divisions_name(sheet_db):
    """Where the division has no attendance channel set, the stop names the division as the
    league knows it, and the command that sets the channel, and carries no database number
    (#439, slice 6b, fault 5)."""
    async with get_connection(sheet_db) as db:
        await db.execute("UPDATE divisions SET name = 'Pro' WHERE id = 7")
        await db.execute("DELETE FROM attendance_division_config")
        await db.commit()

    journal: list[str] = []
    guild = _FakeGuild(_FakeChannel(journal), {111: "Ayrton"})

    with in_a_job(), pytest.raises(StepFailedOnDiscord) as stopped:
        await post_attendance_sheet(None, guild, sheet_db, round_id=3, division_id=7)

    message = str(stopped.value)
    assert message.startswith("**Pro** has no attendance channel set: ")
    assert "`/attendance channel attendance`" in message
    assert "7" not in message
    assert journal == []


# ── What the sheet says (FR-017–FR-019) ──────────────────────────────────


async def _seat(
    db_path, *, profile_id: int, user_id: str, seat: int, total: int, team: int = 100
) -> None:
    """Seat another driver in the team *team* (Apex Racing unless said) with *total* attendance
    points after round 3."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
            "VALUES (?, ?, 'ASSIGNED')",
            (profile_id, user_id),
        )
        cursor = await db.execute(
            "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
            "VALUES (?, ?, ?)",
            (team, seat, profile_id),
        )
        await db.execute(
            "INSERT INTO driver_season_assignments "
            "(driver_profile_id, season_id, division_id, team_seat_id) VALUES (?, 1, 7, ?)",
            (profile_id, cursor.lastrowid),
        )
        await db.execute(
            "INSERT INTO driver_round_attendance "
            "(round_id, division_id, driver_profile_id, total_points_after) VALUES (3, 7, ?, ?)",
            (profile_id, total),
        )
        await db.commit()


@pytest.mark.asyncio
async def test_the_sheet_lists_the_most_points_first_then_by_name(sheet_db, monkeypatch):
    """FR-017/FR-018. Division 1's sheet after round 3, the images module on: Mike (222) on 5,
    and 111 and 333 level on 3, so the name decides between them. The name is the one the sheet
    draws (Aaron for 111, Zoe for 333), not the one the server's member cache shows (Zebra and
    Alpha), which sorts the other way, nor the Discord id; the text and the picture list them in
    the same order (image spec, Attendance, Resolution of the data to be placed)."""
    from types import SimpleNamespace

    from leaguebot.core.services.drivers import driver_names

    async def _names(*_args, **_kwargs):
        return {111: "Aaron", 222: "Mike", 333: "Zoe"}

    async def _empty(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(driver_names, "read_driver_names", _names)
    monkeypatch.setattr(driver_names, "read_driver_nationalities", _empty)
    await _config(sheet_db, prior=None)
    async with get_connection(sheet_db) as db:
        await db.execute("UPDATE driver_round_attendance SET total_points_after = 3")
        await db.commit()
    await _seat(sheet_db, profile_id=2, user_id="222", seat=2, total=5)
    await _seat(sheet_db, profile_id=3, user_id="333", seat=3, total=3)
    channel = _FakeChannel([])
    guild = _FakeGuild(channel, {111: "Zebra", 222: "Mike", 333: "Alpha"})
    drawing = _drawing_that_draws_nothing("none")

    with in_a_job():
        await post_attendance_sheet(
            SimpleNamespace(db_path=sheet_db), guild, sheet_db, round_id=3, division_id=7,
            drawing=drawing,
        )

    listed = [
        line.split(" ")[0]
        for line in channel.sent_content.splitlines()
        if line.startswith("<@")
    ]
    assert listed == ["<@222>", "<@111>", "<@333>"]
    [sheet], _asked = drawing.draw_attendance_sheet.await_args
    assert [entry.driver_name for entry in sheet.entries] == ["Mike", "Aaron", "Zoe"]


@pytest.mark.parametrize("occasion_name", ["AFTER_ROUND", "SEASON_FINAL"])
@pytest.mark.asyncio
async def test_drivers_level_on_points_are_ordered_by_the_standings_final_tiebreak(
    sheet_db, monkeypatch, occasion_name
):
    """Division 1's sheet after round 3, and its final sheet, the images module on. Mike (222,
    Apex Racing) is on 5. Level on 3: two drivers both named Zoe (333 and 666, Apex Racing), Aaron
    (111, Vortex GP), Rex (444, in the reserve team, named Reserve) and Sam (555, sacked earlier,
    holding no seat). Ties are ordered as the standings' final tiebreak orders them (attendance
    spec, Updating attendance sheets): by team, a named team before the reserve team and the
    reserve team before no seat, then by name, then by identifier. Vortex GP sorts after Reserve
    by name, so Aaron before Rex shows the reserve team ranked after every named team. The text
    lists 222, 333, 666, 111, 444, 555, and the picture draws its rows in the same order."""
    from types import SimpleNamespace

    from leaguebot.core.services.drivers import driver_names

    async def _names(*_args, **_kwargs):
        return {111: "Aaron", 222: "Mike", 333: "Zoe", 444: "Rex", 555: "Sam", 666: "Zoe"}

    async def _empty(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(driver_names, "read_driver_names", _names)
    monkeypatch.setattr(driver_names, "read_driver_nationalities", _empty)
    await _config(sheet_db, prior=None)
    async with get_connection(sheet_db) as db:
        await db.executemany(
            "INSERT INTO team_instances (id, division_id, name, full_name, is_reserve) "
            "VALUES (?, 7, ?, ?, ?)",
            [(101, "Vortex", "Vortex GP", 0), (102, "Reserve", "Reserve", 1)],
        )
        # Aaron (111) drives for Vortex GP, on 3.
        await db.execute("UPDATE team_seats SET team_instance_id = 101 WHERE id = 200")
        await db.execute("UPDATE driver_round_attendance SET total_points_after = 3")
        await db.commit()
    await _seat(sheet_db, profile_id=2, user_id="222", seat=2, total=5)
    await _seat(sheet_db, profile_id=3, user_id="333", seat=3, total=3)
    await _seat(sheet_db, profile_id=6, user_id="666", seat=4, total=3)
    await _seat(sheet_db, profile_id=4, user_id="444", seat=1, total=3, team=102)
    async with get_connection(sheet_db) as db:
        # Sam (555) was sacked after scoring round 3: a record and no seat.
        await db.execute(
            "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
            "VALUES (5, '555', 'NOT_SIGNED_UP')"
        )
        await db.execute(
            "INSERT INTO driver_round_attendance "
            "(round_id, division_id, driver_profile_id, total_points_after) VALUES (3, 7, 5, 3)"
        )
        await db.commit()
    channel = _FakeChannel([])
    guild = _FakeGuild(
        channel,
        {111: "Aaron", 222: "Mike", 333: "Zoe", 444: "Rex", 555: "Sam", 666: "Zoe"},
    )
    drawing = _drawing_that_draws_nothing("none")

    with in_a_job():
        await post_attendance_sheet(
            SimpleNamespace(db_path=sheet_db), guild, sheet_db, round_id=3, division_id=7,
            occasion=_occasion(occasion_name), drawing=drawing,
        )

    listed = [
        line.split(" ")[0]
        for line in channel.sent_content.splitlines()
        if line.startswith("<@")
    ]
    assert listed == ["<@222>", "<@333>", "<@666>", "<@111>", "<@444>", "<@555>"]
    [sheet], _asked = drawing.draw_attendance_sheet.await_args
    assert [entry.driver_name for entry in sheet.entries] == [
        "Mike", "Zoe", "Zoe", "Aaron", "Rex", "Sam",
    ]


@pytest.mark.parametrize(
    "occasion_name,zulu_left",
    [
        pytest.param("AFTER_ROUND", False, id="two-fake-drivers-after-a-round"),
        pytest.param("SEASON_OPENING", False, id="two-fake-drivers-on-the-opening-sheet"),
        pytest.param("SEASON_FINAL", False, id="two-fake-drivers-on-the-final-sheet"),
        pytest.param("AFTER_ROUND", True, id="a-driver-who-left-after-a-round"),
    ],
)
@pytest.mark.asyncio
async def test_a_driver_off_the_server_is_ordered_by_the_name_the_bot_holds(
    sheet_db, occasion_name, zulu_left
):
    """Division 1's textual sheet, with neither of its two drivers on the server: Alpha (333), a
    fake driver, and Zulu (111), seated in the same team and level with Alpha on 4 points. Zulu
    is a fake driver too, or a real driver who has left the server, named by their signup. The
    sheet lists Alpha before Zulu, by the name the bot holds for each (image spec, "The name of a
    person"), and not by account number, which sorts the other way (111 sorts before both 333 and
    "Alpha"): on the opening sheet, within a team, and after a round and on the final sheet,
    among drivers level on points."""
    from types import SimpleNamespace

    from leaguebot.core.models.driver_names import SignupName, SignupNames
    from leaguebot.framework.utils.hooks import AwaitedHook

    await _config(sheet_db, prior=None)
    await _seat(sheet_db, profile_id=3, user_id="333", seat=2, total=4)
    async with get_connection(sheet_db) as db:
        await db.execute(
            "UPDATE driver_profiles SET is_test_driver = 1, test_display_name = 'Alpha' "
            "WHERE id = 3"
        )
        if not zulu_left:
            await db.execute(
                "UPDATE driver_profiles SET is_test_driver = 1, test_display_name = 'Zulu' "
                "WHERE id = 1"
            )
        await db.commit()

    names_read = AwaitedHook()
    if zulu_left:

        async def _signups(_profile_ids, _season_id):
            return SignupNames(
                drivers={1: SignupName(name="Zulu", username=None, nationality=None)},
                nationality_collected=True,
            )

        names_read.subscribe(_signups)
    channel = _FakeChannel([])
    guild = _FakeGuild(channel, {})

    with in_a_job():
        await post_attendance_sheet(
            SimpleNamespace(db_path=sheet_db), guild, sheet_db, round_id=3, division_id=7,
            occasion=_occasion(occasion_name), as_text=True, driver_names_read=names_read,
        )

    listed = [
        line.split(" ")[0]
        for line in channel.sent_content.splitlines()
        if line.startswith("<@")
    ]
    assert listed == ["<@333>", "<@111>"]


@pytest.mark.parametrize("images_on", [False, True], ids=["text-only", "images-on"])
@pytest.mark.asyncio
async def test_a_name_read_that_fails_stops_the_sheet_for_retry(sheet_db, images_on):
    """Owner, 2026-11-25: a failure of the read of drivers' names (a database error, a module's
    code crashing) stops the sheet's job for Retry, as the standings do. Division 1's sheet after
    round 3, its last sheet (message 4242) standing in the channel, and the signup module's
    answer to the name read crashing; the league draws no picture, or draws one. The failure is
    raised for the queue to stop on, nothing is sent, and the sheet in the channel stays the
    division's."""
    from types import SimpleNamespace

    from leaguebot.framework.utils.hooks import AwaitedHook

    async def _crashing(_profile_ids, _season_id):
        raise RuntimeError("signup crashed")

    names_read = AwaitedHook()
    names_read.subscribe(_crashing)
    await _config(sheet_db, prior="4242")
    journal: list[str] = []
    channel = _FakeChannel(journal)
    guild = _FakeGuild(channel, {111: "Ayrton"})
    picture = (
        {"drawing": _drawing_that_draws_nothing("none")} if images_on else {"as_text": True}
    )

    with in_a_job(), pytest.raises(RuntimeError, match="signup crashed"):
        await post_attendance_sheet(
            SimpleNamespace(db_path=sheet_db), guild, sheet_db, round_id=3, division_id=7,
            driver_names_read=names_read, **picture,
        )

    assert not [entry for entry in journal if entry.startswith(("send:", "delete:"))], journal
    assert await _stored_message_id(sheet_db) == "4242"


@pytest.mark.parametrize(
    "autoreserve,autosack,footer",
    [
        (5, 10, [
            "Drivers who reach 5 points will be moved to reserve.",
            "Drivers who reach 10 points will be removed from all driving roles in all divisions.",
        ]),
        (0, 10, [
            "Drivers who reach 10 points will be removed from all driving roles in all divisions.",
        ]),
        (5, None, ["Drivers who reach 5 points will be moved to reserve."]),
        (0, 0, []),
    ],
)
@pytest.mark.asyncio
async def test_the_footer_names_only_the_thresholds_in_force(
    sheet_db, autoreserve, autosack, footer
):
    """FR-019: a threshold of nought or none is switched off, and the sheet does not warn of
    a sanction that cannot happen."""
    await _config(sheet_db, prior=None)
    async with get_connection(sheet_db) as db:
        await db.execute(
            "UPDATE attendance_config SET autoreserve_threshold = ?, autosack_threshold = ?",
            (autoreserve, autosack),
        )
        await db.commit()
    channel = _FakeChannel([])
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job():
        await post_attendance_sheet(None, guild, sheet_db, round_id=3, division_id=7)

    lines = channel.sent_content.splitlines()
    assert [line for line in lines if line.startswith("Drivers who reach")] == footer
    assert lines[-1] == (footer[-1] if footer else "<@111> — 4 attendance points")


# ── The sheet graphic does not outlive its posting attempt ────────────────


def _sheet_artifact(tmp_path):
    directory = tmp_path / "f1bot_render_attendance"
    directory.mkdir()
    png = directory / "attendance_template.png"
    png.write_bytes(b"\x89PNG")
    return png


def _real_attachment(png):
    """A `discord.File` over *png*, as `_sheet_attachment` builds for real."""
    import discord

    async def _attachment(*_args, **_kwargs):
        return discord.File(str(png), filename="attendance.png")

    return _attachment


#: The image module's drawing, through which a picture is discarded: its discard alone, which is
#: the render's own.
DRAWING = MagicMock(discard_attachment=discard_attachment)


@pytest.mark.asyncio
async def test_the_sheet_graphic_is_gone_once_it_has_posted(
    sheet_db, monkeypatch, tmp_path
):
    png = _sheet_artifact(tmp_path)
    monkeypatch.setattr(attendance_sheet, "_sheet_attachment", _real_attachment(png))
    await _config(sheet_db, prior=None)
    channel = _FakeChannel([])
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job():
        await post_attendance_sheet(
                None, guild, sheet_db, round_id=3, division_id=7, drawing=DRAWING
            )

    assert channel.sent_file is not None, "the sheet still posts as a graphic"
    assert not png.exists()
    assert not png.parent.exists()


@pytest.mark.asyncio
async def test_the_sheet_graphic_is_gone_when_the_send_fails(
    sheet_db, monkeypatch, tmp_path
):
    """The refused send raises, and the job's next try posts the text; the picture is never
    kept for it (XIV.8, FR-060)."""
    png = _sheet_artifact(tmp_path)
    monkeypatch.setattr(attendance_sheet, "_sheet_attachment", _real_attachment(png))
    await _config(sheet_db, prior="4242")
    channel = _FakeChannel([], send_fails=True)
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with pytest.raises(StepFailedOnDiscord):
        with in_a_job():
            await post_attendance_sheet(
                None, guild, sheet_db, round_id=3, division_id=7, drawing=DRAWING
            )

    assert not png.exists(), "a failed upload must not strand the sheet"


# ── The season's two boundaries ───────────────────────────────────────────
#
# The opening sheet takes the division's one live slot, so round one replaces it in the
# ordinary way. The final sheet does not: it stands beside the last round's, which is the
# one deliberate exception to the one-sheet rule. See `leaguebot.core.models.classification_occasion`.


def _occasion(name):
    from leaguebot.core.models.classification_occasion import ClassificationOccasion

    return getattr(ClassificationOccasion, name)


@pytest.mark.asyncio
async def test_the_opening_sheet_takes_the_live_slot(sheet_db):
    """Round one then replaces it, so the division never holds two sheets. The posting says
    the sheet takes the slot and names the one it replaces; the job saves and deletes."""
    await _config(sheet_db, prior="4242")
    journal: list[str] = []
    channel = _FakeChannel(journal)
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job():
        posted = await post_attendance_sheet(
            None, guild, sheet_db, round_id=3, division_id=7,
            occasion=_occasion("SEASON_OPENING"),
        )

    assert posted.takes_slot is True
    assert posted.previous == "4242"
    assert not [entry for entry in journal if entry.startswith("delete:")]
    assert await _stored_message_id(sheet_db) == "4242"


@pytest.mark.asyncio
async def test_the_final_sheet_stands_beside_the_last_rounds(sheet_db):
    """It claims no slot and deletes nothing — nothing may ever replace the last word."""
    await _config(sheet_db, prior="4242")
    journal: list[str] = []
    channel = _FakeChannel(journal)
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job():
        await post_attendance_sheet(
            None, guild, sheet_db, round_id=3, division_id=7,
            occasion=_occasion("SEASON_FINAL"),
        )

    assert await _stored_message_id(sheet_db) == "4242", "the slot must be left as it was"
    assert not [entry for entry in journal if entry.startswith("delete:")]
    assert [entry for entry in journal if entry.startswith("send:")]


@pytest.mark.asyncio
@pytest.mark.parametrize("occasion_name", ["SEASON_OPENING", "SEASON_FINAL"])
async def test_a_boundary_graphic_carries_no_message_text(sheet_db, occasion_name, monkeypatch):
    """The phrase is drawn on the sheet, so a heading above it would say it twice."""
    from leaguebot.attendance.services.sheet import attendance_sheet

    await _config(sheet_db, prior=None)
    channel = _FakeChannel([])
    guild = _FakeGuild(channel, {111: "Ayrton"})
    monkeypatch.setattr(
        attendance_sheet, "_sheet_attachment", _fake_attachment(object())
    )

    with in_a_job():
        await post_attendance_sheet(
            None, guild, sheet_db, round_id=3, division_id=7,
            occasion=_occasion(occasion_name),
        )

    assert channel.sent_content is None
    assert channel.sent_file is not None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "occasion_name,phrase",
    [("SEASON_OPENING", "Opening Classification"), ("SEASON_FINAL", "Final Classification")],
)
async def test_the_textual_fallback_is_headed_by_the_phrase(sheet_db, occasion_name, phrase):
    """A bare table of names and numbers says nothing about what it is a table of."""
    await _config(sheet_db, prior=None)
    channel = _FakeChannel([])
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job():
        await post_attendance_sheet(
            None, guild, sheet_db, round_id=3, division_id=7,
            occasion=_occasion(occasion_name),
        )

    assert channel.sent_file is None, "no bot in scope, so this is the textual sheet"
    assert channel.sent_content.startswith(f"**Attendance — {phrase}**")


@pytest.mark.asyncio
async def test_a_cancelled_round_does_not_stop_a_boundary_sheet(sheet_db):
    """No round is the subject of it, so no round's cancellation bears on it.

    Round 9 is CANCELLED in the fixture, and an ordinary sheet for it posts nothing.
    """
    await _config(sheet_db, prior=None)
    channel = _FakeChannel([])
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job():
        await post_attendance_sheet(None, guild, sheet_db, round_id=9, division_id=7)
    assert channel.sent_content is None, "an ordinary sheet skips a cancelled round"

    with in_a_job():
        await post_attendance_sheet(
            None, guild, sheet_db, round_id=9, division_id=7,
            occasion=_occasion("SEASON_FINAL"),
        )
    assert channel.sent_content is not None


@pytest.mark.asyncio
async def test_the_opening_sheet_reads_the_seats_rather_than_the_attendance_record(sheet_db):
    """Nobody has attended anything yet, so the record it usually reads holds nothing.

    Driver 111 has an attendance row for round 3 worth 4 points. The opening sheet must
    show them on zero, drawn from their seat rather than from that row.
    """
    await _config(sheet_db, prior=None)
    channel = _FakeChannel([])
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job():
        await post_attendance_sheet(
            None, guild, sheet_db, round_id=3, division_id=7,
            occasion=_occasion("SEASON_OPENING"),
        )

    assert "0 attendance points" in channel.sent_content
    assert "4 attendance points" not in channel.sent_content


# ── A graphic's fallback told as a line of its job (architecture.md, place 6) ─


def _drawing_that_draws_nothing(fault: str):
    """The image drawing of a league that draws the sheet and draws nothing of it: the sheet goes
    out as text, and the drawing raises where *fault* is "drawing". A fault raised is worded as
    the image module's own drawing words it (`ImageDrawing.drawing_fault`)."""
    from types import SimpleNamespace

    def _drawing_fault(error: BaseException) -> str:
        from leaguebot.image.services.render.image_drawing import ImageDrawing

        return ImageDrawing.drawing_fault(error)

    async def _draw(*_args, **_kwargs):
        if fault == "drawing":
            raise RuntimeError("template unreadable")
        return None, ()

    return SimpleNamespace(
        attendance_wanted=AsyncMock(return_value=True),
        draw_attendance_sheet=AsyncMock(side_effect=_draw),
        discard_attachment=discard_attachment,
        drawing_fault=_drawing_fault,
    )


@pytest.mark.parametrize("fault", [
    pytest.param("drawing"),
    pytest.param("drawing at the final"),
    pytest.param("track registry"),
    pytest.param("round unreadable"),
    "none",
])
@pytest.mark.asyncio
async def test_a_sheet_whose_graphic_falls_back_is_told_as_a_line_of_its_job(
    sheet_db, monkeypatch, fault
):
    """Division 1's sheet after round 3 of season 3, the images module on. (drawing) the graphic's
    drawing raises; (drawing at the final) so it does for the sheet at the season's end, whose line
    names the occasion in place of the round; (track registry) the track registry cannot be read; (round unreadable) the
    round, and with it its season, cannot be read from the database; (none) nothing fails. The
    sheet posts each time, and the job's result and lines carry one line naming the sheet as its
    notices name it, by season 3, Division 1 and round 3, and what the graphic fell back from, and
    none where nothing failed; a round that cannot be read costs the line its season alone. Each
    fault here is a fault in the bot, and its line names it by its kind alone, never in the words
    it was raised with."""
    from types import SimpleNamespace

    from leaguebot.core.services.rounds import calendar_post_service
    from leaguebot.core.services.drivers import driver_names

    async def _empty(*_args, **_kwargs):
        return {}

    async def _unreadable(*_args, **_kwargs):
        raise RuntimeError(f"{fault} unreadable")

    monkeypatch.setattr(driver_names, "read_driver_names", _empty)
    monkeypatch.setattr(driver_names, "read_driver_nationalities", _empty)
    if fault == "track registry":
        monkeypatch.setattr(calendar_post_service, "tracks_by_name", _unreadable)
    if fault == "round unreadable":
        async def _round_unreadable(*_args, **_kwargs):
            raise aiosqlite.OperationalError("round unreadable")

        monkeypatch.setattr(attendance_sheet, "_round_facts", _round_unreadable)
    async with get_connection(sheet_db) as db:
        await db.execute("UPDATE seasons SET season_number = 3 WHERE id = 1")
        await db.commit()
    await _config(sheet_db, prior=None)
    channel = _FakeChannel([])
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job():
        posted = await post_attendance_sheet(
            SimpleNamespace(db_path=sheet_db), guild, sheet_db, round_id=3, division_id=7,
            drawing=_drawing_that_draws_nothing(
                "drawing" if fault == "drawing at the final" else fault
            ),
            occasion=_occasion(
                "SEASON_FINAL" if fault == "drawing at the final" else "AFTER_ROUND"
            ),
        )

    assert posted is not None and channel.sent_content is not None
    internal = "the bot hit an internal fault"
    expected = {
        "drawing at the final": [
            f"the graphic could not be drawn, so the sheet is posted as text: {internal}"
        ],
        "drawing": [
            f"the graphic could not be drawn, so the sheet is posted as text: {internal}"
        ],
        "track registry": [
            "the track registry could not be read, so the round headings are drawn without their "
            f"flags: {internal}"
        ],
        "round unreadable": [
            "the graphic could not be drawn, so the sheet is posted as text: "
            "the bot could not read or write its database"
        ],
        "none": [],
    }[fault]
    named = {
        "round unreadable": "**Division 1** — attendance after round 3",
        "drawing at the final": "Season 3 **Division 1** — attendance, Final Classification",
    }.get(fault, "Season 3 **Division 1** — attendance after round 3")
    lines = [f"{named}: {clause}" for clause in expected]
    result = attendance_sheet.sheet_result(posted)
    assert list(posted.faults) == lines
    assert result.get("faults", []) == lines
    assert list(attendance_sheet.sheet_lines(result)) == lines
    assert not [line for line in lines if "unreadable" in line], lines


@pytest.mark.xfail(
    strict=True,
    reason="#713: the sheet's picture still reads the placements a second time, apart from the "
    "seats its rows were read from",
)
@pytest.mark.asyncio
async def test_the_sheet_reads_the_placements_once_for_names_and_shorthands(
    sheet_db, monkeypatch
):
    """Division 1's sheet after round 3, the images module on, the division's seats stubbed to give
    driver 111 a confirmed seat in Ferrari (shorthand FER) once and to fail if read again, and the
    placements read apart from the seats stubbed to fail. The sheet reads the seats once, for its
    rows and its picture alike, draws driver 111 under Ferrari with the FER badge, and its job
    carries no fault line."""
    from types import SimpleNamespace

    from leaguebot.core.models.team import SeatHolder
    from leaguebot.core.services.drivers.team_service import TeamService
    from leaguebot.core.services.drivers import driver_names
    from leaguebot.image.models import attendance_drawing

    reads: list[int] = []
    drawn: dict = {}

    async def _holders(_db, division_id):
        reads.append(division_id)
        if len(reads) > 1:
            raise RuntimeError("seats read a second time")
        return [SeatHolder(
            profile_id=1, discord_user_id=111, team_name="Ferrari", team_key="FER",
            is_reserve=False,
        )]

    async def _placed(*_args, **_kwargs):
        raise RuntimeError("placements read apart from the seats")

    def _resolve(**kwargs):
        drawn.update(kwargs)
        return SimpleNamespace()

    async def _empty(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(TeamService, "seat_holders_on", _holders)
    monkeypatch.setattr(TeamService, "placed_drivers_on", _placed)
    monkeypatch.setattr(attendance_drawing, "resolve_drawing", _resolve)
    monkeypatch.setattr(driver_names, "read_driver_names", _empty)
    monkeypatch.setattr(driver_names, "read_driver_nationalities", _empty)
    await _config(sheet_db, prior=None)
    channel = _FakeChannel([])
    guild = _FakeGuild(channel, {111: "Ayrton"})

    with in_a_job():
        posted = await post_attendance_sheet(
            SimpleNamespace(db_path=sheet_db), guild, sheet_db, round_id=3, division_id=7,
            drawing=_drawing_that_draws_nothing("none"),
        )

    assert posted is not None and channel.sent_content is not None
    assert reads == [7]
    assert drawn["team_names"] == {111: "Ferrari"}
    assert drawn["team_keys"] == {111: "FER"}
    assert list(posted.faults) == []


# ── What the sheet is named and drawn for (image spec, Attendance) ───────────


@pytest.mark.parametrize("occasion_name,track,named,grand_prix", [
    ("AFTER_ROUND", "Silverstone Circuit",
     "Season 3 Division 1 — attendance after round 3", "British Grand Prix"),
    ("AFTER_ROUND", None,
     "Season 3 Division 1 — attendance after round 3", "Mystery Grand Prix"),
    ("AFTER_ROUND", "Nowhere Ring",
     "Season 3 Division 1 — attendance after round 3", None),
    ("SEASON_OPENING", "Silverstone Circuit",
     "Season 3 Division 1 — attendance, Opening Classification", None),
    ("SEASON_FINAL", "Silverstone Circuit",
     "Season 3 Division 1 — attendance, Final Classification", None),
], ids=["after round 3 at Silverstone", "after a mystery round 3", "after round 3 at a track "
        "the registry does not hold", "opening", "final"])
@pytest.mark.asyncio
async def test_the_sheet_is_drawn_and_named_for_its_season_division_and_occasion(
    sheet_db, monkeypatch, occasion_name, track, named, grand_prix
):
    """Division 1 of season 3, of tier 2, its sheet drawn with the images module on: after round 3
    at Silverstone, after round 3 run as a mystery round, after round 3 at a track the registry
    does not hold, at the season's opening, or at its end. The sheet is drawn with its season and
    its tier, and with its grand prix where it stands after a round: the registry's for
    Silverstone, "Mystery Grand Prix" for the mystery round, and none for the unknown track or at
    a season boundary (image spec, Attendance and "A round of the mystery format"). The drawing is
    asked to name the sheet, in the log's notices and fault lines, by the season, the division
    and the occasion (image spec, render notices)."""
    from types import SimpleNamespace

    from leaguebot.core.services.drivers import driver_names

    async def _empty(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(driver_names, "read_driver_names", _empty)
    monkeypatch.setattr(driver_names, "read_driver_nationalities", _empty)
    async with get_connection(sheet_db) as db:
        await db.execute("UPDATE seasons SET season_number = 3 WHERE id = 1")
        await db.execute("UPDATE divisions SET tier = 2 WHERE id = 7")
        await db.execute(
            "UPDATE rounds SET format = ?, track_name = ? WHERE id = 3",
            ("NORMAL" if track else "MYSTERY", track),
        )
        await db.commit()
    await _config(sheet_db, prior=None)
    channel = _FakeChannel([])
    guild = _FakeGuild(channel, {111: "Ayrton"})
    drawing = _drawing_that_draws_nothing("none")

    with in_a_job():
        await post_attendance_sheet(
            SimpleNamespace(db_path=sheet_db), guild, sheet_db, round_id=3, division_id=7,
            occasion=_occasion(occasion_name), drawing=drawing,
        )

    [sheet], asked = drawing.draw_attendance_sheet.await_args
    assert asked["what"] == named
    assert (sheet.season_number, sheet.division_tier, sheet.race_name) == ("3", "2", grand_prix)


@pytest.mark.asyncio
async def test_the_opening_sheet_and_its_picture_list_drivers_by_team_then_name(
    sheet_db, monkeypatch
):
    """Division 1's opening sheet, the images module on: Zane (111) seated in Apex Racing and
    Aaron (222) in Bravo GP, both on nought. The text lists Zane before Aaron, team first, and the
    picture draws its rows in that same order rather than by name (attendance spec, Updating
    attendance sheets; image spec, Attendance, Generation and posting)."""
    from types import SimpleNamespace

    from leaguebot.core.services.drivers import driver_names

    async def _names(*_args, **_kwargs):
        return {111: "Zane", 222: "Aaron"}

    async def _empty(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(driver_names, "read_driver_names", _names)
    monkeypatch.setattr(driver_names, "read_driver_nationalities", _empty)
    async with get_connection(sheet_db) as db:
        await db.execute(
            "INSERT INTO team_instances (id, division_id, name, full_name) "
            "VALUES (101, 7, 'Bravo', 'Bravo GP')"
        )
        await db.commit()
    await _seat(sheet_db, profile_id=2, user_id="222", seat=1, total=0, team=101)
    await _config(sheet_db, prior=None)
    channel = _FakeChannel([])
    guild = _FakeGuild(channel, {111: "Zane", 222: "Aaron"})
    drawing = _drawing_that_draws_nothing("none")

    with in_a_job():
        await post_attendance_sheet(
            SimpleNamespace(db_path=sheet_db), guild, sheet_db, round_id=3, division_id=7,
            occasion=_occasion("SEASON_OPENING"), drawing=drawing,
        )

    listed = [
        line.split(" ")[0]
        for line in channel.sent_content.splitlines()
        if line.startswith("<@")
    ]
    assert listed == ["<@111>", "<@222>"]
    [sheet], _asked = drawing.draw_attendance_sheet.await_args
    assert [entry.driver_name for entry in sheet.entries] == ["Zane", "Aaron"]
