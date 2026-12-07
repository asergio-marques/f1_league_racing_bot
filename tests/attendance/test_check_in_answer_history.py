"""How each driver answered a round's check-in, and when: the listing a league manager looks up
with `/attendance answers` (#725).

Every press of a check-in call's buttons is kept with the moment it was pressed, each change
beside the earlier ones, and a press refused at the lock or repeating the answer held is kept too,
marked as refused with its reason and the lock moment it was judged against (`check_in_answers`).
The reader (`check_in_answer_history.answer_history`) lists, for each driver of the round with an
entry, the answer standing and every entry in order, then the drivers who never answered. The
command answers the manager alone and records nothing, as any view does.

The reader's tests seed the kept presses directly, as the saves write them, so that they test the
listing and nothing else; the saves are pinned in `test_rsvp_button_handler.py`,
`test_check_in_answer_change.py` and `test_rsvp_bulk_set_modal.py`. Neither the reader nor the
command exists until #725 is built, so each is imported inside the tests that use it.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.attendance.cogs.attendance_cog import AttendanceCog
from leaguebot.core.models.season import SeasonStage
from leaguebot.core.services.seasons.season_service import round_by_number
from leaguebot.core.utils.channel_guard import CHANGES_NOTHING_ATTRIBUTE
from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.utils.messages import discord_ts
from tests.support.switches import answer_switch
from tests.support.undecorate import undecorate

#: Why every test here fails until #725 is built.
NOT_BUILT = "#725: no round's check-in answers can be looked up"

SEASON_ID = 1
DIVISION_ID = 11
ROUND_ID = 31
ROUND_NUMBER = 3
TRACK = "Monza"

#: Round 3 starts at 18:00 on 10 May 2026; with a six-hour deadline, check-in locks at noon.
START = datetime(2026, 5, 10, 18, 0, tzinfo=timezone.utc)
DEADLINE = START - timedelta(hours=6)

#: The drivers of the round: (profile id, Discord id, the name a test driver goes by).
GHOST = (1, "101", "Ghost Rider")
ALICE = (2, "102", None)
BRUNO = (3, "103", None)
RESERVE = (4, "104", None)
LATE_RESERVE = (5, "105", None)
NEVER = (6, "106", None)
#: A driver placed in the division after the call went out, who holds no record of the round.
PLACED_LATE = (7, "107", None)


def _at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 5, 10, hour, minute, tzinfo=timezone.utc)


async def _make_db(tmp_path) -> str:
    """Division Pro of the running season, with round 3 at Monza, and every driver above."""
    db_path = os.path.join(str(tmp_path), "answers.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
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
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, scheduled_at)"
            " VALUES (?, ?, ?, 'NORMAL', ?, ?)",
            (ROUND_ID, DIVISION_ID, ROUND_NUMBER, TRACK, START.isoformat()),
        )
        for profile_id, user_id, test_name in (
            GHOST, ALICE, BRUNO, RESERVE, LATE_RESERVE, NEVER, PLACED_LATE,
        ):
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state, is_test_driver,"
                " test_display_name) VALUES (?, ?, 'ASSIGNED', ?, ?)",
                (profile_id, user_id, int(test_name is not None), test_name),
            )
            await db.execute(
                "INSERT INTO driver_division_memberships (season_id, division_id,"
                " driver_profile_id) VALUES (?, ?, ?)",
                (SEASON_ID, DIVISION_ID, profile_id),
            )
        await db.commit()
    return db_path


async def _attendance(db_path: str, driver: tuple, status: str) -> None:
    """The record of round 3 the check-in call opened for *driver*, holding *status*."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id,"
            " rsvp_status) VALUES (?, ?, ?, ?)",
            (ROUND_ID, DIVISION_ID, driver[0], status),
        )
        await db.commit()


async def _press(
    db_path: str,
    driver: tuple,
    answer: str,
    at: datetime,
    *,
    refused: str | None = None,
    judged_against: datetime | None = DEADLINE,
) -> None:
    """A press of *driver*'s on round 3's call kept as the save keeps it: recorded where *refused*
    is None, else refused for that reason, judged against *judged_against*."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO check_in_answers (attendance_id, answer, answered_at, refused,"
            " judged_against)"
            " SELECT id, ?, ?, ?, ? FROM driver_round_attendance"
            " WHERE round_id = ? AND division_id = ? AND driver_profile_id = ?",
            (
                answer, at.isoformat(), refused,
                None if judged_against is None else judged_against.isoformat(),
                ROUND_ID, DIVISION_ID, driver[0],
            ),
        )
        await db.commit()


async def _seed_the_round(db_path: str) -> None:
    """Round 3's check-in as it went:

    - Ghost Rider, a test driver, answered tentative at 10:00 and left it.
    - Alice answered tentative at 10:05, changed to declined at 10:10, and pressed accept at
      13:00, after the noon deadline, which was refused.
    - Bruno accepted at 10:15 and pressed accept again at 10:20, which changed nothing.
    - A reserve accepted at 10:25 and pressed decline at 13:05, refused as already accepted with
      the deadline passed.
    - A reserve who never answered in time pressed tentative at 18:05, after the round started:
      refused, judged against the start.
    - One driver never pressed at all.
    """
    for driver, status in (
        (GHOST, "TENTATIVE"), (ALICE, "DECLINED"), (BRUNO, "ACCEPTED"),
        (RESERVE, "ACCEPTED"), (LATE_RESERVE, "NO_RSVP"), (NEVER, "NO_RSVP"),
    ):
        await _attendance(db_path, driver, status)
    await _press(db_path, GHOST, "TENTATIVE", _at(10, 0))
    await _press(db_path, ALICE, "TENTATIVE", _at(10, 5))
    await _press(db_path, ALICE, "DECLINED", _at(10, 10))
    await _press(db_path, BRUNO, "ACCEPTED", _at(10, 15))
    await _press(db_path, BRUNO, "ACCEPTED", _at(10, 20), refused="UNCHANGED")
    await _press(db_path, RESERVE, "ACCEPTED", _at(10, 25))
    await _press(db_path, ALICE, "ACCEPTED", _at(13, 0), refused="LOCKED_AT_DEADLINE")
    await _press(db_path, RESERVE, "DECLINED", _at(13, 5), refused="LOCKED_ACCEPTED")
    await _press(
        db_path, LATE_RESERVE, "TENTATIVE", _at(18, 5),
        refused="LOCKED_AT_START", judged_against=START,
    )


async def _listing(db_path: str) -> str:
    from leaguebot.attendance.services.check_in.check_in_answer_history import answer_history

    round_row = await round_by_number(db_path, DIVISION_ID, ROUND_NUMBER)
    return await answer_history(
        db_path, SimpleNamespace(id=DIVISION_ID, name="Pro"), round_row
    )


def _mention(driver: tuple) -> str:
    return f"<@{driver[1]}>"


def _block(text: str, driver: tuple) -> list[str]:
    """The lines of *driver*'s one block of the listing, the blocks being joined by blank lines."""
    blocks = [b for b in text.split("\n\n") if _mention(driver) in b]
    assert len(blocks) == 1, f"{_mention(driver)} is in {len(blocks)} blocks:\n{text}"
    return blocks[0].split("\n")


def _line_at(lines: list[str], moment: datetime) -> tuple[int, str]:
    """The index and the text of the one line of *lines* naming *moment*."""
    found = [(i, line) for i, line in enumerate(lines) if discord_ts(moment, "f") in line]
    assert len(found) == 1, f"{discord_ts(moment, 'f')} is on {len(found)} lines: {lines}"
    return found[0]


def _never_answered(text: str) -> str:
    blocks = [b for b in text.split("\n\n") if "never answered" in b.lower()]
    assert len(blocks) == 1, text
    return blocks[0]


# ---------------------------------------------------------------------------
# The listing
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
async def test_the_listing_shows_every_driver_s_answers_in_order_with_their_times(tmp_path):
    """Round 3 of Pro as `_seed_the_round` has it. The listing names the round; gives each driver
    with an entry one block, in the order of their first entry, headed by their name and the
    answer standing, with every press beneath it in order, each at its moment to the minute and
    with its answer; marks a refused press with its reason, and a press refused at a lock with the
    deadline it was judged against too, which a recorded answer does not show; names a test driver
    by the name they go by; and lists the driver who never pressed under "Never answered"."""
    db_path = await _make_db(tmp_path)
    await _seed_the_round(db_path)

    text = await _listing(db_path)

    assert "Pro" in text and f"Round {ROUND_NUMBER} ({TRACK})" in text
    order = [text.index(_mention(d)) for d in (GHOST, ALICE, BRUNO, RESERVE, LATE_RESERVE)]
    assert order == sorted(order)

    ghost = _block(text, GHOST)
    assert "Ghost Rider" in ghost[0] and "tentative" in ghost[0].lower()
    assert "tentative" in _line_at(ghost, _at(10, 0))[1].lower()
    assert "refused" not in "\n".join(ghost)
    # A recorded answer is not shown with the deadline it was judged against.
    assert discord_ts(DEADLINE, "f") not in "\n".join(ghost)

    alice = _block(text, ALICE)
    assert "declined" in alice[0].lower()
    assert "accepted" not in alice[0].lower() and "tentative" not in alice[0].lower()
    first, first_line = _line_at(alice, _at(10, 5))
    second, second_line = _line_at(alice, _at(10, 10))
    late, late_line = _line_at(alice, _at(13, 0))
    assert 0 < first < second < late
    assert "tentative" in first_line.lower() and "refused" not in first_line
    assert "declined" in second_line.lower() and "refused" not in second_line
    assert "accepted" in late_line.lower()
    assert "refused: the deadline had passed" in late_line
    assert discord_ts(DEADLINE, "f") in late_line
    assert "\n".join(alice).count(discord_ts(DEADLINE, "f")) == 1

    bruno = _block(text, BRUNO)
    assert "accepted" in bruno[0].lower()
    first, first_line = _line_at(bruno, _at(10, 15))
    again, again_line = _line_at(bruno, _at(10, 20))
    assert 0 < first < again
    assert "accepted" in first_line.lower() and "refused" not in first_line
    assert discord_ts(DEADLINE, "f") not in first_line
    assert "accepted" in again_line.lower()
    assert "refused: already their answer" in again_line

    reserve = _block(text, RESERVE)
    assert "accepted" in reserve[0].lower() and "declined" not in reserve[0].lower()
    first, first_line = _line_at(reserve, _at(10, 25))
    late, late_line = _line_at(reserve, _at(13, 5))
    assert 0 < first < late
    assert "accepted" in first_line.lower() and "refused" not in first_line
    assert "declined" in late_line.lower()
    assert "refused: already accepted and the deadline had passed" in late_line
    assert discord_ts(DEADLINE, "f") in late_line
    assert "\n".join(reserve).count(discord_ts(DEADLINE, "f")) == 1

    assert _mention(NEVER) in _never_answered(text)
    for driver in (GHOST, ALICE, BRUNO, RESERVE, LATE_RESERVE):
        assert _mention(driver) not in _never_answered(text)


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
async def test_a_driver_whose_every_press_was_refused_shows_them_with_no_answer_standing(tmp_path):
    """A reserve who never answered in time pressed tentative five minutes after round 3 started,
    and was refused. Their block shows the press, marked "refused: the round had started" with the
    start it was judged against, and "no answer" standing; they are not listed under "Never
    answered", which keeps to the driver who pressed nothing."""
    db_path = await _make_db(tmp_path)
    await _seed_the_round(db_path)

    text = await _listing(db_path)

    late = _block(text, LATE_RESERVE)
    assert "no answer" in late[0].lower()
    _, line = _line_at(late, _at(18, 5))
    assert "tentative" in line.lower()
    assert "refused: the round had started" in line
    assert discord_ts(START, "f") in line
    assert _mention(LATE_RESERVE) not in _never_answered(text)


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
async def test_a_round_whose_call_was_never_posted_says_no_check_in_was_recorded(tmp_path):
    """Round 3 holds no attendance record at all: its call was never posted, or was given up and
    its answers cleared. The listing says no check-in was recorded for it, and lists nobody."""
    db_path = await _make_db(tmp_path)

    text = await _listing(db_path)

    assert "no check-in was recorded" in text.lower()
    assert "<@" not in text


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
async def test_a_driver_holding_no_record_of_the_round_is_not_listed(tmp_path):
    """A driver placed in Pro after round 3's call went out holds no record of the round, and so
    no entry either: the listing names them neither among the drivers nor under "Never
    answered"."""
    db_path = await _make_db(tmp_path)
    await _seed_the_round(db_path)

    text = await _listing(db_path)

    assert _mention(PLACED_LATE) not in text


# ---------------------------------------------------------------------------
# /attendance answers
# ---------------------------------------------------------------------------


def _cog(db_path: str, *, attendance: bool = True, stage=SeasonStage.ONGOING) -> AttendanceCog:
    """The attendance cog on a bot reading *db_path*, the module switched as *attendance* says,
    and the running season, Pro its one division, at *stage*, or none where *stage* is None."""
    bot = MagicMock()
    bot.db_path = db_path
    answer_switch(bot.module_service, "attendance", attendance)
    season = None if stage is None else SimpleNamespace(id=SEASON_ID, stage=stage)
    bot.season_service.get_confirmed_season = AsyncMock(return_value=season)
    bot.season_service.get_divisions = AsyncMock(
        return_value=[SimpleNamespace(id=DIVISION_ID, name="Pro")]
    )
    bot.output_router.post_log = AsyncMock()
    bot.change_queue.ask = AsyncMock()
    return AttendanceCog(bot)


def _interaction(cog: AttendanceCog) -> MagicMock:
    interaction = MagicMock()
    interaction.client = cog.bot
    interaction.user.id = 77
    interaction.user.display_name = "Manager"
    interaction.command = SimpleNamespace(qualified_name="attendance answers")
    interaction.response.send_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.response.is_done = MagicMock(
        side_effect=lambda: bool(
            interaction.response.defer.await_count
            or interaction.response.send_message.await_count
        )
    )
    interaction.followup.send = AsyncMock()
    return interaction


async def _answers(cog: AttendanceCog, interaction, division: str = "Pro", round: int = 3):
    await undecorate(AttendanceCog.answers)(cog, interaction, division, round)


def _sent(interaction) -> list:
    """Every message the command answered with, by response and by follow-up, in order."""
    return (
        interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
    )


def _content(call) -> str:
    return str(call.args[0]) if call.args else str(call.kwargs.get("content", ""))


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
@pytest.mark.parametrize(
    "stage, cancelled",
    [
        (SeasonStage.ONGOING, False),
        (SeasonStage.PENDING_COMPLETION, False),
        (SeasonStage.ONGOING, True),
    ],
    ids=["ongoing", "pending-completion", "round-cancelled"],
)
async def test_answers_replies_to_the_manager_alone_and_records_nothing(
    tmp_path, stage, cancelled
):
    """A league manager runs `/attendance answers Pro 3` while the season is ongoing, again once it
    is pending completion, and again with round 3 cancelled after its presses were kept, whose
    answers are kept with it. The listing of round 3 is the reply, Alice's answers with their
    times included, every part of it seen by the manager alone; nothing is written to the log
    channel and nothing is asked of the change queue. The command is marked as one that changes
    nothing, so that a guard's refusal of it is not recorded either."""
    db_path = await _make_db(tmp_path)
    await _seed_the_round(db_path)
    if cancelled:
        async with get_connection(db_path) as db:
            await db.execute("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", (ROUND_ID,))
            await db.commit()
    cog = _cog(db_path, stage=stage)
    interaction = _interaction(cog)

    await _answers(cog, interaction)

    sent = _sent(interaction)
    assert sent and all(call.kwargs.get("ephemeral") is True for call in sent)
    replied = "\n".join(_content(call) for call in sent)
    assert _mention(ALICE) in replied
    assert discord_ts(_at(10, 5), "f") in replied and discord_ts(_at(10, 10), "f") in replied
    cog.bot.output_router.post_log.assert_not_awaited()
    cog.bot.change_queue.ask.assert_not_awaited()
    assert getattr(AttendanceCog.answers.callback, CHANGES_NOTHING_ATTRIBUTE, False) is True


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
async def test_a_long_listing_is_split_between_drivers(tmp_path):
    """Round 3 of Pro has forty drivers, each of whom answered tentative, then accepted, then
    declined, then accepted again. `/attendance answers Pro 3` answers in several messages, each
    at most 2,000 characters and seen by the manager alone, and never splits a driver's block: each
    driver, and each of their four presses, is in exactly one message, the same one."""
    db_path = await _make_db(tmp_path)
    drivers = [(100 + n, str(900_000_000_000_000_000 + n), None) for n in range(40)]
    async with get_connection(db_path) as db:
        for profile_id, user_id, _ in drivers:
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state)"
                " VALUES (?, ?, 'ASSIGNED')",
                (profile_id, user_id),
            )
        await db.commit()
    presses = [
        ("TENTATIVE", timedelta(minutes=0)), ("ACCEPTED", timedelta(minutes=1)),
        ("DECLINED", timedelta(minutes=2)), ("ACCEPTED", timedelta(minutes=3)),
    ]
    for n, driver in enumerate(drivers):
        await _attendance(db_path, driver, "ACCEPTED")
        for answer, offset in presses:
            await _press(db_path, driver, answer, _at(8) + timedelta(minutes=5 * n) + offset)
    cog = _cog(db_path)
    interaction = _interaction(cog)

    await _answers(cog, interaction)

    parts = [_content(call) for call in _sent(interaction)]
    assert len(parts) > 1
    assert all(len(part) <= 2000 for part in parts)
    assert all(call.kwargs.get("ephemeral") is True for call in _sent(interaction))
    for n, driver in enumerate(drivers):
        holding = [part for part in parts if _mention(driver) in part]
        assert len(holding) == 1, _mention(driver)
        for _, offset in presses:
            moment = discord_ts(_at(8) + timedelta(minutes=5 * n) + offset, "f")
            assert moment in holding[0], (_mention(driver), moment)


#: Each refusal of `/attendance answers`: how the bot stands, what the manager names, and a piece
#: of the reply that says why, where its words are settled.
REFUSALS = [
    pytest.param({"attendance": False}, "Pro", 3, "not enabled", id="module-off"),
    pytest.param({"stage": None}, "Pro", 3, None, id="no-running-season"),
    pytest.param({}, "Rookies", 3, "Rookies", id="unknown-division"),
    pytest.param({}, "Pro", 99, "99", id="unknown-round"),
]


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
@pytest.mark.parametrize("bot_state, division, round_number, says", REFUSALS)
async def test_answers_refuses_to_the_manager_alone_and_records_nothing(
    tmp_path, bot_state, division, round_number, says
):
    """`/attendance answers` while attendance is off, with no running season, for a division the
    season has not got, or for a round Pro has not got: one reply, seen by the manager alone,
    saying why and listing nobody; nothing is written to the log channel and nothing is asked of
    the change queue."""
    db_path = await _make_db(tmp_path)
    await _seed_the_round(db_path)
    cog = _cog(db_path, **bot_state)
    interaction = _interaction(cog)

    await _answers(cog, interaction, division, round_number)

    sent = _sent(interaction)
    assert len(sent) == 1 and sent[0].kwargs.get("ephemeral") is True
    reply = _content(sent[0])
    assert reply and "<@" not in reply
    if says is not None:
        assert says in reply
    cog.bot.output_router.post_log.assert_not_awaited()
    cog.bot.change_queue.ask.assert_not_awaited()
