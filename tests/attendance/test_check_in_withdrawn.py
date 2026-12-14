"""A mid-season attendance switch-off withdraws the check-in calls still standing (#801).

Switching attendance off mid-season replaces the live season's standing check-in calls with one
silent note per division, mentioning nobody, posted first; then each call, its last notice and its
reserve announcement are deleted, each from the channel it was posted in, the call's record
forgotten and its check-in written to the log channel. The switch-off asks the withdrawal as a
change of attendance's own (`CHECK_IN_WITHDRAWN`), whose steps run while attendance is off; a
deletion Discord refuses stops the queue, and a Discard names it for deletion by hand.

The league is `ongoing_league`'s with attendance on: season 3 being raced, Pro's round 3 with its
check-in call standing in Pro's check-in channel (603) as messages 7001 (the call), 7002 (its last
notice) and 7003 (its reserve announcement), Lewis having accepted and Max not answered; Am's
check-in channel is 703 and holds nothing. Each test runs `/module disable attendance` as a league
manager through the module cog's handler on the builder's bot, and runs the queue.
"""
from __future__ import annotations

from typing import Any

import pytest

from tests.support.change_queue import (
    change_rows,
    discard_job,
    run_queue,
    step_rows,
    stopped_job,
)
from tests.support.season_league import (
    AM,
    CALL_MESSAGES,
    DIVISIONS,
    PRO,
    SEASON_ID,
    ongoing_league,
    round_id,
    set_module_flag,
)

PRO_CHECKIN = DIVISIONS[PRO][3].checkin
AM_CHECKIN = DIVISIONS[AM][3].checkin
ROUND_3 = round_id(PRO, 3)

#: Pro's note, word for word.
PRO_NOTE = (
    "📢 **Check-in Closed: Pro**\n"
    "The attendance module has been switched off. The check-in calls posted here are no longer "
    "valid: there is nothing further to answer this season, and no further attendance points "
    "will be charged."
)

#: The head of round 3's check-in record, as the log channel shows it.
CHECKIN_HEAD = "check-in, Pro, Round 3 (Silverstone):"

#: The line a discarded take-down of round 3's call leaves in the log, its last notice (7002)
#: still standing, linked.
NOT_DONE = (
    "  not done: the check-in call of **Pro**, round 3: 1 message could not be deleted, "
    f"delete it by hand (https://discord.test/{PRO_CHECKIN}/7002)"
)

#: The switch-off's reply, as it reads with nothing standing.
DISABLED = "✅ Attendance module disabled."
#: The line the reply gains where a call stands.
REPLACED = (
    "The check-in calls still posted will be replaced by a note that they are no longer valid."
)


async def _switch_off(league: Any, *, run: bool = True) -> Any:
    """`/module disable attendance` as a league manager; the queue run to its end where *run*."""
    from leaguebot.core.cogs.module_cog import ModuleCog
    from tests.support.settings_league import interaction

    asked = interaction(league.bot, "module disable")
    await ModuleCog(league.bot)._disable_attendance(asked)
    if run:
        await run_queue(league.bot)
    return asked


async def _withdrawals(league: Any) -> list[dict[str, Any]]:
    """Every withdrawal asked of the queue, in order."""
    from leaguebot.attendance.services.check_in.check_in_withdrawn import CHECK_IN_WITHDRAWN

    return [row for row in await change_rows(league.db_path) if row["kind"] == CHECK_IN_WITHDRAWN]


async def _calls(league: Any) -> list[int]:
    """The round of every check-in call recorded, in order."""
    return [int(row["round_id"]) for row in await league.rows(
        "SELECT round_id FROM rsvp_embed_messages ORDER BY round_id")]


def _sends(league: Any, cid: int) -> list[Any]:
    return list(league.channel(cid).send.await_args_list)


def _text(send: Any) -> str:
    return str(send.args[0]) if send.args else str(send.kwargs.get("content", ""))


def _silent_and_unmentioned(send: Any) -> bool:
    mentions = send.kwargs.get("allowed_mentions")
    return (send.kwargs.get("silent") is True and mentions is not None
            and not mentions.everyone and not mentions.users and not mentions.roles)


async def test_the_withdrawal_s_steps_run_while_attendance_is_off(tmp_path):
    """Pro's round 3 has its check-in call standing. Attendance is switched off and the queue
    runs: the withdrawal's steps run with the flag down rather than being dropped as not due, so
    its note is posted and the call's three messages deleted, and none of its steps is
    dropped."""
    league = await ongoing_league(tmp_path, attendance=True)

    await _switch_off(league)

    [withdrawal] = await _withdrawals(league)
    assert withdrawal["state"] == "DONE"
    steps = await step_rows(league.db_path, withdrawal["id"])
    assert steps and all(step["done_at"] for step in steps)
    assert not any((step["result"] or {}).get("dropped") for step in steps)
    assert [_text(send) for send in _sends(league, PRO_CHECKIN)] == [PRO_NOTE]
    assert not set(CALL_MESSAGES) & set(league.channel(PRO_CHECKIN).messages)


async def test_an_attendance_switch_off_replaces_each_standing_call_with_one_note_per_division(
    tmp_path,
):
    """Pro's round 3 has its check-in call, last notice and reserve announcement standing; Am has
    no call. Attendance is switched off and the queue runs: the reply gains the line that the
    check-in calls still posted will be replaced by a note; Pro's check-in channel is sent one
    note, silent and mentioning nobody, before anything is deleted; then the call, its last
    notice and its reserve announcement are each deleted from it, and the call's record is
    forgotten while Lewis's and Max's answers are kept. The log channel holds the switch-off's
    Success line, then the withdrawal's own line, "Check-in calls withdrawn", under the same
    member and command, with round 3's check-in (Lewis accepted, Max no answer) beneath it.
    Nothing is sent to Am's check-in channel. Pro's attendance sheet (6040), standing in Pro's
    attendance channel, is neither deleted nor sent again, and both of Pro's channels stay
    set."""
    from tests.support.change_queue import MEMBER_ID
    from tests.support.settings_league import last_said, log_lines

    league = await ongoing_league(tmp_path, attendance=True)
    sheet_channel = DIVISIONS[PRO][3].attendance
    await league.write(
        "UPDATE attendance_division_config SET attendance_message_id = '6040', "
        "attendance_message_channel_id = ? WHERE division_id = ?", str(sheet_channel), PRO)
    league.channel(sheet_channel).seed(6040, "Pro's attendance sheet")

    asked = await _switch_off(league)

    assert last_said(asked) == f"{DISABLED}\n{REPLACED}"

    assert await stopped_job(league.db_path) is None
    [note] = _sends(league, PRO_CHECKIN)
    assert _text(note) == PRO_NOTE
    assert _silent_and_unmentioned(note)
    events = [(kind, mid) for kind, cid, mid in league.events if cid == PRO_CHECKIN]
    assert events[0][0] == "send"
    assert sorted(mid for kind, mid in events[1:] if kind == "delete") == list(CALL_MESSAGES)
    assert not set(CALL_MESSAGES) & set(league.channel(PRO_CHECKIN).messages)
    assert await _calls(league) == []
    answers = await league.rows(
        "SELECT rsvp_status FROM driver_round_attendance WHERE round_id = ? "
        "ORDER BY driver_profile_id", ROUND_3)
    assert [row["rsvp_status"] for row in answers] == ["ACCEPTED", "NO_RSVP"]
    switch_lines = [line for line in await log_lines(league)
                    if "/module disable attendance" in line]
    assert [line.splitlines()[0] for line in switch_lines] == [
        f"Admin (`<@{MEMBER_ID}>`) | /module disable attendance | Success",
        f"Admin (`<@{MEMBER_ID}>`) | /module disable attendance | Check-in calls withdrawn",
    ]
    beneath = "\n".join(switch_lines[1].splitlines()[1:])
    assert CHECKIN_HEAD in beneath
    assert "<@101>" in beneath and "<@102>" in beneath
    assert _sends(league, AM_CHECKIN) == []
    assert 6040 in league.channel(sheet_channel).messages
    assert not [event for event in league.events if event[1] == sheet_channel]
    [channels] = await league.rows(
        "SELECT rsvp_channel_id, attendance_channel_id FROM attendance_division_config "
        "WHERE division_id = ?", PRO)
    assert channels == {"rsvp_channel_id": str(PRO_CHECKIN),
                        "attendance_channel_id": str(sheet_channel)}


async def test_a_results_switch_off_withdraws_the_standing_calls_under_its_own_command(tmp_path):
    """Pro's round 3 has its check-in call standing, with attendance and results on. The league
    manager confirms `/module disable results`, which turns attendance off with it, and the queue
    runs: Pro's check-in channel is sent the note, the call's three messages are deleted from it
    and its record forgotten, and the log channel holds the withdrawal's own line, "Check-in
    calls withdrawn", under the same member and `/module disable results`, with round 3's
    check-in beneath it."""
    from leaguebot.core.cogs.module_cog import _ConfirmDisableResultsView
    from tests.support.change_queue import MEMBER_ID, member, member_interaction

    league = await ongoing_league(tmp_path, attendance=True)
    view = _ConfirmDisableResultsView(
        member=member(MEMBER_ID),
        change_queue=league.bot.change_queue,
        output_router=league.bot.output_router,
        cascade_attendance=True,
    )
    await type(view).confirm(view, member_interaction(league.bot), view.confirm)
    await run_queue(league.bot)

    assert [_text(send) for send in _sends(league, PRO_CHECKIN)] == [PRO_NOTE]
    assert not set(CALL_MESSAGES) & set(league.channel(PRO_CHECKIN).messages)
    assert await _calls(league) == []
    head = f"Admin (`<@{MEMBER_ID}>`) | /module disable results | Check-in calls withdrawn"
    [withdrawn] = [entry for entry in league.bot.log_channel.sent if entry.startswith(head)]
    assert withdrawn.splitlines()[0] == head
    assert CHECKIN_HEAD in withdrawn


async def test_an_attendance_switch_off_with_no_call_standing_posts_nothing(tmp_path):
    """Round 3's check-in call is no longer recorded, so no call stands in either division.
    Attendance is switched off and the queue runs: the reply has no word of a withdrawal, the
    withdrawal is asked, the log channel holds the switch-off's Success line alone, and nothing
    is sent to or deleted from either check-in channel."""
    from tests.support.change_queue import MEMBER_ID
    from tests.support.settings_league import last_said, log_lines

    league = await ongoing_league(tmp_path, attendance=True)
    await league.write("DELETE FROM rsvp_embed_messages")

    asked = await _switch_off(league)

    assert last_said(asked) == DISABLED
    assert await log_lines(league) == [
        f"Admin (`<@{MEMBER_ID}>`) | /module disable attendance | Success"]
    assert len(await _withdrawals(league)) == 1
    assert _sends(league, PRO_CHECKIN) == []
    assert _sends(league, AM_CHECKIN) == []
    assert not [event for event in league.events if event[1] in (PRO_CHECKIN, AM_CHECKIN)]


async def _earlier_season_call(league: Any) -> None:
    """Season 2 (id 6), completed, had a Pro of its own (division 61) whose round 1 (611) left
    its check-in call (7611) recorded in channel 603."""
    await league.write("INSERT INTO seasons (id, season_number, start_date, status, stage) "
                       "VALUES (6, 2, '2025-01-01', 'COMPLETED', 'COMPLETED')")
    await league.write("INSERT INTO divisions (id, season_id, name, mention_role_id, tier, status) "
                       "VALUES (61, 6, 'Pro', 901, 1, 'FINISHED')")
    await league.write("INSERT INTO rounds (id, division_id, round_number, format, track_name, "
                       "scheduled_at) VALUES (611, 61, 1, 'NORMAL', 'Silverstone', "
                       "'2025-03-01T14:00:00+00:00')")
    await league.write("INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, "
                       "channel_id, posted_at) VALUES (611, 61, '7611', ?, "
                       "'2025-02-25T12:00:00+00:00')", str(PRO_CHECKIN))
    league.channel(PRO_CHECKIN).seed(7611, "last season's check-in")


async def test_only_the_live_season_s_calls_are_withdrawn(tmp_path):
    """Pro's round 3 has its check-in call standing, and a completed earlier season's round left
    its call (7611) recorded. Attendance is switched off and the queue runs: round 3's call is
    taken down and its record forgotten, while 7611 and its record are left alone."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _earlier_season_call(league)

    await _switch_off(league)

    assert await _withdrawals(league)
    assert not set(CALL_MESSAGES) & set(league.channel(PRO_CHECKIN).messages)
    assert 7611 in league.channel(PRO_CHECKIN).messages
    assert ("delete", PRO_CHECKIN, 7611) not in league.events
    assert await _calls(league) == [611]


@pytest.mark.xfail(
    strict=True, reason="#637: a discarded call take-down is named by ids, as message(s)"
)
@pytest.mark.parametrize("refused, not_done", [
    pytest.param((7002,), NOT_DONE, id="one left"),
    pytest.param((7001, 7002), (
        "  not done: the check-in call of **Pro**, round 3: 2 messages could not be deleted, "
        f"delete them by hand (https://discord.test/{PRO_CHECKIN}/7001, "
        f"https://discord.test/{PRO_CHECKIN}/7002)"
    ), id="two left"),
])
async def test_a_call_deletion_refused_at_a_switch_off_stops_the_queue_and_a_discard_names_it(
    tmp_path, refused, not_done,
):
    """Discord refuses to delete round 3's last notice (7002). Attendance is switched off and
    the queue runs: the note is posted, then the queue stops at the call's `take_down_call` job,
    the last notice and the call's record kept. A league admin discards it: posted after the
    discard, the log reads, word for word, "  not done: the check-in call of **Pro**, round 3: 1
    message could not be deleted, delete it by hand (<link to 7002>)", and no line names the
    check-in call as not notified; round 3's check-in is in the log too. Where Discord refuses
    the call (7001) as well, both are kept and the line reads "2 messages could not be deleted,
    delete them by hand (<link to 7001>, <link to 7002>)"."""
    league = await ongoing_league(tmp_path, attendance=True)
    league.undeletable.update(refused)

    await _switch_off(league)

    stopped = await stopped_job(league.db_path)
    assert stopped is not None, "the queue did not stop at the refused deletion"
    assert stopped["name"] == "take_down_call"
    assert [_text(send) for send in _sends(league, PRO_CHECKIN)] == [PRO_NOTE]
    assert set(refused) <= set(league.channel(PRO_CHECKIN).messages)
    assert await _calls(league) == [ROUND_3]

    stopped_at = len(league.bot.log_channel.sent)
    await discard_job(league.bot)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert set(refused) <= set(league.channel(PRO_CHECKIN).messages)
    after_discard = "\n".join(league.bot.log_channel.sent[stopped_at:]).splitlines()
    assert not_done in after_discard, after_discard
    assert not [line for line in after_discard
                if "not notified" in line and "check-in call" in line], after_discard
    assert CHECKIN_HEAD in league.log()


@pytest.mark.parametrize("undone", [
    pytest.param("attendance on", id="attendance switched back on"),
    pytest.param("season over", id="no season live"),
])
async def test_a_withdrawal_run_after_attendance_came_back_on_is_not_due(tmp_path, undone):
    """Pro's round 3 has its check-in call standing. Attendance is switched off and the queue run
    only until the withdrawal is asked; before it runs, attendance is switched back on, or the
    season is no longer live. The withdrawal is then dropped as not due: no note is sent, and
    the call's three messages and its record stand."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _switch_off(league, run=False)
    for _ in range(50):
        if await _withdrawals(league):
            break
        await run_queue(league.bot, steps=1)
    [withdrawal] = await _withdrawals(league)
    assert withdrawal["state"] == "QUEUED"

    if undone == "attendance on":
        await set_module_flag(league.db_path, "attendance", True)
    else:
        await league.write("UPDATE seasons SET status = 'COMPLETED', stage = 'COMPLETED' "
                           "WHERE id = ?", SEASON_ID)
    await run_queue(league.bot)

    [withdrawal] = await _withdrawals(league)
    assert withdrawal["state"] == "DROPPED"
    assert _sends(league, PRO_CHECKIN) == []
    assert set(CALL_MESSAGES) <= set(league.channel(PRO_CHECKIN).messages)
    assert await _calls(league) == [ROUND_3]


async def test_a_division_with_no_check_in_channel_set_has_its_calls_deleted_with_no_note_named_in_the_log(
    tmp_path,
):
    """Round 3's check-in call stands in 603, and Pro's check-in channel has since been unset.
    Attendance is switched off and the queue runs: no note is sent, the call's three messages are
    still deleted from 603, where they were posted, and its record forgotten, and the log names
    Pro and the command that sets its check-in channel, `/attendance channel rsvp`."""
    league = await ongoing_league(tmp_path, attendance=True)
    await league.write(
        "UPDATE attendance_division_config SET rsvp_channel_id = NULL WHERE division_id = ?", PRO)

    await _switch_off(league)

    assert await stopped_job(league.db_path) is None
    assert _sends(league, PRO_CHECKIN) == []
    for message in CALL_MESSAGES:
        assert ("delete", PRO_CHECKIN, message) in league.events
    assert await _calls(league) == []
    log = league.log()
    assert "**Pro**" in log and "`/attendance channel rsvp`" in log
