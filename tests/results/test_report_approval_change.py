"""Approving a round's reports through the change queue: `results.reports.approve` (#439, slice 2).

`results/services/review/report_approval_change.py` carries stage one of a round's penalty review as a
change: `names` resolves the drivers' display names, `apply` saves everything the approval writes
in one save (the penalties and their records, the points, the round's attendance, the standings
snapshots of this round and every later one, and the status), then the republication under
"Post-Race Penalty Results", the take-down of the prompt and the approval message, one
`announce_verdict` per penalty, the appeals prompt, the attendance sheet and the sanction jobs, and
`close`, which writes `Penalty review approved`.

These tests drive the real change types the builder registers (`register_change_types`) on a real
queue, on a database built by the migrations, with "now" pinned. The approval is asked for as the
review's Approve control asks it: `bot.change_queue.ask("results.reports.approve", payload, ...)`,
the payload carrying the staged penalties and pardons as plain data (`to_payload`).

The league, its fake channels and the attendance hook's double are `tests.support.review_league`'s.

What `test_repost_subsequent_standings.py::test_the_snapshots_are_recomputed_first` pinned is held
here by `test_the_snapshots_of_this_round_and_every_later_one_are_saved_with_the_penalties`.
"""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.attendance.services.hooks.attendance_after_review import (
    AttendanceAfterReview,
    sanction_card_texts,
)
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import StepFailedOnDiscord
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review.penalty_service import StagedPenalty
from tests.support.change_queue import (
    MEMBER_ID,
    acknowledgement,
    discard_job,
    http_error,
    member_interaction,
    restart_queue,
    retry_job,
    run_queue,
    set_user,
    step_rows,
    stopped_job,
    tier_member,
    updated_reply,
)
from tests.support.mentions import NOBODY, notified
from tests.support.review_league import (
    a_round_to_come,
    attendance_after_review_of,
    APPROVAL,
    AMEND_CHANNEL,
    DIVISION_ID,
    HEADING,
    LATER_ROUND_ID,
    LIAM,
    LIAM_PROFILE,
    MARCO,
    MARCO_PROFILE,
    NOW,
    OLD_RESULTS,
    OTHER_DIVISION_ID,
    PROMPT,
    RESULTS_CHANNEL,
    ROUND_ID,
    SEASON_ID,
    SUBMISSION_CHANNEL,
    VERDICTS_CHANNEL,
    ReviewLeague,
    a_test_driver,
    appeals_prompts,
    as_read,
    audited,
    block_queue,
    candidate,
    changes_of,
    is_appeals_prompt,
    liam_on_pole,
    one,
    pardon,
    penalty,
    penalty_records,
    points_fail,
    points_for_the_places,
    race_rows,
    review_league,
    round_status,
    run_until_done,
    stopped_at,
    verdict_headings,
)
from tests.results.test_review_open_change import _refuse_the_job
from tests.support.teams import reserve_team_has_a_role

KIND = "results.reports.approve"

_NOT_IN_WORDS = pytest.mark.xfail(
    strict=True, reason="#1149: the log line of a round's reports approved is not in words",
)
_NOT_AUDITED = pytest.mark.xfail(
    strict=True, reason="#1149: the approval of a round's reports is not audited",
)


def _payload(*, staged: Any = None, pardons: Any = (), prompt: int = PROMPT,
             approval: int | None = None) -> dict[str, Any]:
    staged = [penalty(LIAM), penalty(MARCO)] if staged is None else staged
    return {
        "round_id": ROUND_ID,
        "division_id": DIVISION_ID,
        "staged": [penalty.to_payload() for penalty in staged],
        "pardons": [pardon.to_payload() for pardon in pardons],
        "prompt_message_id": prompt,
        "approval_message_id": approval,
    }


async def _approve(league: ReviewLeague, **payload: Any) -> Any:
    """Press Approve on round 3's review as the league manager Alex; the queue is not yet run.
    Gives Alex's interaction."""
    interaction = member_interaction(
        league.bot, user=tier_member("manager", display_name="Alex", name="Alex#0001"),
    )
    await league.bot.change_queue.ask(
        KIND, _payload(**payload), interaction=interaction,
        what="✅ Approve on round 3's penalty review",
    )
    return interaction


# ---------------------------------------------------------------------------
# Defect 7: a stop part-way through
# ---------------------------------------------------------------------------


async def test_a_stop_after_the_penalties_are_saved_finishes_the_approval_on_restart(tmp_path):
    league = await review_league(tmp_path, attendance=True)
    await _approve(league)
    await run_until_done(league, "apply")

    await restart_queue(league.bot)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    records = await penalty_records(league.db_path)
    assert len(records) == 2
    announced = {int(record["announcement_message_id"]) for record in records}
    assert len(announced) == 2
    sent = league.sent_to(VERDICTS_CHANNEL)
    assert verdict_headings(league) == sent[:1]
    assert sorted(sent[1:]) == sorted(announced)
    assert len(league.attendance._calls("record_on")) == 1
    assert len(appeals_prompts(league)) == 1
    assert await round_status(league.db_path) == "AWAITING_APPEAL_VERDICTS"


async def test_a_stop_before_the_save_leaves_nothing_applied_and_the_approval_runs_whole_on_restart(
    tmp_path,
):
    league = await review_league(tmp_path)
    await _approve(league)
    await run_until_done(league, "names")

    assert await penalty_records(league.db_path) == []
    assert (await race_rows(league.db_path))[LIAM]["postrace_time_penalties_ms"] == 0
    assert await round_status(league.db_path) == "AWAITING_REPORT_VERDICTS"

    await restart_queue(league.bot)
    await run_queue(league.bot)

    assert len(await penalty_records(league.db_path)) == 2
    race = await race_rows(league.db_path)
    assert race[LIAM]["postrace_time_penalties_ms"] == 5000
    assert race[MARCO]["postrace_time_penalties_ms"] == 5000
    assert await round_status(league.db_path) == "AWAITING_APPEAL_VERDICTS"


async def test_a_stop_part_way_through_the_reposts_finishes_them_and_announces_each_verdict_once(
    tmp_path,
):
    league = await review_league(tmp_path)
    await _approve(league)
    await run_until_done(league, "post_session_results")

    await restart_queue(league.bot)
    await run_queue(league.bot)

    results = league.sent_to(RESULTS_CHANNEL)
    assert len(results) == 1
    assert set(league.channel(RESULTS_CHANNEL).messages) == set(results)
    sent = league.sent_to(VERDICTS_CHANNEL)
    assert verdict_headings(league) == sent[:1]
    assert len(sent) == 3
    assert (await race_rows(league.db_path))[LIAM]["postrace_time_penalties_ms"] == 5000


async def test_a_penalty_approval_posts_one_banner_across_its_verdicts_and_its_sanctions(
    tmp_path,
):
    """[RES-VER-009]: one heading per approval, heading the attendance
    sanctions as it heads the verdicts. Each later job reads the heading back from its row, so a
    restart between two verdicts posts no second one."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    await _approve(league)
    await run_until_done(league, "announce_verdict")

    await restart_queue(league.bot)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    sent = league.sent_to(VERDICTS_CHANNEL)
    assert verdict_headings(league) == sent[:1]
    assert len(sent) == 3
    assert league.attendance._calls("announce_sanction") == [("announce_sanction", MARCO_PROFILE)]
    banners = await one(
        league.db_path, "SELECT COUNT(*) FROM verdict_banner_messages WHERE round_id = ?",
        ROUND_ID,
    )
    assert banners == 1
    assert await one(
        league.db_path, "SELECT message_id FROM verdict_banner_messages WHERE round_id = ?",
        ROUND_ID,
    ) == str(sent[0])


async def test_a_restart_between_the_attendance_sheet_and_the_sanctions_posts_one_sheet_and_sanctions_each_once(
    tmp_path,
):
    """Liam and Marco are each over the autoreserve threshold in Pro. The approval stops just
    after Pro's attendance sheet is posted, before either sanction, and the bot restarts. Once
    the queue runs, the sheet before the sanctions is not posted again: Pro's sheet is posted
    twice in all, once before the sanctions and once after them, and each driver is sanctioned
    and announced once."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(LIAM_PROFILE, LIAM),
                                    candidate(MARCO_PROFILE, MARCO)]
    await _approve(league)
    await run_until_done(league, "attendance_sheet")
    assert league.attendance._calls("apply_sanction") == []

    await restart_queue(league.bot)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert [call[1] for call in league.attendance._calls("post_sheet")] == [
        DIVISION_ID, DIVISION_ID,
    ]
    assert league.attendance._calls("apply_sanction") == [
        ("apply_sanction", LIAM_PROFILE), ("apply_sanction", MARCO_PROFILE),
    ]
    assert sorted(league.attendance._calls("announce_sanction")) == [
        ("announce_sanction", LIAM_PROFILE), ("announce_sanction", MARCO_PROFILE),
    ]


async def test_a_restart_between_two_sanctions_applies_each_once(tmp_path):
    """Liam and Marco are each over the autoreserve threshold in Pro. The approval stops just
    after Liam's sanction is applied, before Marco's, and the bot restarts. Once the queue runs,
    Liam is not sanctioned again, Marco is sanctioned once, and each is announced once."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(LIAM_PROFILE, LIAM),
                                    candidate(MARCO_PROFILE, MARCO)]
    await _approve(league)
    await run_until_done(league, "apply_sanction")
    assert league.attendance._calls("apply_sanction") == [("apply_sanction", LIAM_PROFILE)]

    await restart_queue(league.bot)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert league.attendance._calls("apply_sanction") == [
        ("apply_sanction", LIAM_PROFILE), ("apply_sanction", MARCO_PROFILE),
    ]
    assert sorted(league.attendance._calls("announce_sanction")) == [
        ("announce_sanction", LIAM_PROFILE), ("announce_sanction", MARCO_PROFILE),
    ]


async def test_an_approval_announcing_no_verdict_posts_no_heading(tmp_path):
    """[RES-VER-009]: a heading is posted only where a verdict follows it."""
    league = await review_league(tmp_path)
    await _approve(league, staged=[], pardons=[pardon()])
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert league.sent_to(VERDICTS_CHANNEL) == []
    assert await one(
        league.db_path, "SELECT COUNT(*) FROM verdict_banner_messages WHERE round_id = ?",
        ROUND_ID,
    ) == 0


@_NOT_AUDITED
async def test_penalties_and_attendance_are_saved_in_one_save(tmp_path):
    """Attendance cannot be recorded when Alex approves round 3's reports: the queue stops at the
    save, and no penalty, no status and no audit entry of the approval is saved. Once it can,
    Retry saves the penalties, the attendance and one audit entry [RES-LOG-012]."""
    league = await review_league(tmp_path, attendance=True)
    async with get_connection(league.db_path) as db:
        columns = [row["name"] for row in await (
            await db.execute("PRAGMA table_info(round_submission_channels)")
        ).fetchall()]
    assert "staged_penalties" not in columns

    league.attendance.record_fails = RuntimeError("the attendance could not be recorded")
    await _approve(league)
    await run_queue(league.bot)

    assert await stopped_at(league) == "apply"
    assert await penalty_records(league.db_path) == []
    assert (await race_rows(league.db_path))[LIAM]["postrace_time_penalties_ms"] == 0
    assert await round_status(league.db_path) == "AWAITING_REPORT_VERDICTS"
    assert await audited(league.db_path, "PENALTY_REVIEW_APPROVED") == []

    league.attendance.record_fails = None
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert len(await penalty_records(league.db_path)) == 2
    assert await one(league.db_path, "SELECT COUNT(*) FROM attendance_recorded") == 1
    assert len(await audited(league.db_path, "PENALTY_REVIEW_APPROVED")) == 1


async def test_the_snapshots_of_this_round_and_every_later_one_are_saved_with_the_penalties(
    tmp_path,
):
    league = await review_league(tmp_path)
    async with get_connection(league.db_path) as db:
        # The Feature Race's "Standard" scale, so the penalty really moves the points:
        # without one, the points are left as seeded (25 to Liam, 18 to Marco).
        await db.executemany(
            "INSERT INTO season_points_entries (season_id, config_name, session_type, "
            "position, points) VALUES (?, 'Standard', 'FEATURE_RACE', ?, ?)",
            [(SEASON_ID, 1, 25), (SEASON_ID, 2, 18)],
        )
        await db.commit()
    await _approve(league, staged=[penalty(LIAM, seconds=30)])
    await run_until_done(league, "apply")

    async with get_connection(league.db_path) as db:
        cursor = await db.execute(
            "SELECT round_id, driver_user_id, standing_position FROM driver_standings_snapshots "
            "ORDER BY round_id, standing_position"
        )
        rows = [tuple(row) for row in await cursor.fetchall()]
    for round_id in (ROUND_ID, LATER_ROUND_ID):
        leaders = [driver for rid, driver, position in rows if rid == round_id and position == 1]
        assert leaders == [MARCO], f"round {round_id}'s standings were not recomputed in the save"


# ---------------------------------------------------------------------------
# Defect 3: points that cannot be recalculated
# ---------------------------------------------------------------------------


async def test_a_session_whose_points_cannot_be_recalculated_stops_the_queue_and_changes_nothing(
    tmp_path,
):
    league = await review_league(tmp_path)
    with points_fail():
        await _approve(league)
        await run_queue(league.bot)

    assert await stopped_at(league) == "apply"
    assert await penalty_records(league.db_path) == []
    race = await race_rows(league.db_path)
    assert race[LIAM]["postrace_time_penalties_ms"] == 0
    assert race[LIAM]["points_awarded"] == 25
    assert await round_status(league.db_path) == "AWAITING_REPORT_VERDICTS"
    assert league.sent_to(RESULTS_CHANNEL) == []


async def test_a_discarded_apply_says_nothing_was_changed_and_the_review_is_still_open(tmp_path):
    league = await review_league(tmp_path)
    with points_fail():
        interaction = await _approve(league)
        await run_queue(league.bot)
    await discard_job(league.bot)

    reply = updated_reply(interaction)
    assert "Nothing was changed" in reply
    assert await penalty_records(league.db_path) == []
    assert await round_status(league.db_path) == "AWAITING_REPORT_VERDICTS"
    assert await one(
        league.db_path, "SELECT in_penalty_review FROM round_submission_channels"
    ) == 1


async def test_a_session_with_no_points_configuration_is_skipped_not_failed(tmp_path):
    league = await review_league(tmp_path, config_name=None)
    with points_fail() as scored:
        await _approve(league)
        await run_queue(league.bot)

    assert await stopped_at(league) is None
    scored.assert_not_awaited()
    race = await race_rows(league.db_path)
    assert race[LIAM]["postrace_time_penalties_ms"] == 5000
    assert race[LIAM]["points_awarded"] == 25
    assert await round_status(league.db_path) == "AWAITING_APPEAL_VERDICTS"


# ---------------------------------------------------------------------------
# Defect 4: the attendance sheet
# ---------------------------------------------------------------------------


async def test_an_attendance_sheet_discord_refuses_stops_the_queue_and_is_retried(tmp_path):
    league = await review_league(tmp_path, attendance=True)
    league.attendance.sheet_fails = [StepFailedOnDiscord("Missing Access")]
    interaction = await _approve(league)
    await run_queue(league.bot)

    assert await stopped_at(league) == "attendance_sheet"
    notice = league.log()
    assert "attendance" in notice.lower() and "Pro" in notice, (
        "the stop notice does not name the sheet and its division"
    )
    assert "/attendance sync" not in notice, "sync was named while the bot still tries the sheet"
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    sheets = league.attendance._calls("post_sheet")
    assert [call[1] for call in sheets] == [DIVISION_ID, DIVISION_ID]
    assert sheets[-1][2] is True, "the retry did not post the sheet as text"
    assert "✅" in updated_reply(interaction)


@_NOT_IN_WORDS
async def test_a_discarded_sheet_is_named_with_attendance_sync_and_the_sanctions_still_run(
    tmp_path,
):
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    league.attendance.sheet_fails = [StepFailedOnDiscord("Missing Access")]
    interaction = await _approve(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "attendance_sheet"
    assert league.attendance._calls("apply_sanction") == [], (
        "a sanction ran while the sheet in front of it was stopped"
    )

    await discard_job(league.bot)

    assert await stopped_at(league) is None
    assert ("apply_sanction", MARCO_PROFILE) in league.attendance.calls
    told = (
        "⚠️ The attendance sheet of Pro was not posted. Repair the cause, then run "
        "`/attendance sync division:Pro round:4`."
    )
    log = league.log()
    assert told in updated_reply(interaction).splitlines()
    assert told in log[log.index("Penalty review approved | Incomplete"):]


async def test_the_sheet_is_not_put_on_the_old_retry_queue(tmp_path):
    league = await review_league(tmp_path, attendance=True)
    league.attendance.sheet_fails = [StepFailedOnDiscord("Missing Access")]
    await _approve(league)
    await run_queue(league.bot)

    assert await stopped_at(league) == "attendance_sheet"
    assert await one(league.db_path, "SELECT COUNT(*) FROM pending_messages") == 0


@pytest.mark.parametrize("sheet_channel, posted_in", [
    pytest.param(707, None, id="channel kept"),
    pytest.param(708, 707, id="channel moved"),
])
async def test_the_sheet_after_a_review_replaces_the_old_one_by_a_delete_job(
    tmp_path, sheet_channel, posted_in,
):
    """Attendance is on, with its real hook (the placement service and the lineup poster
    doubles: no sanction is owed). Pro's sheet 8805 stands in channel 707, recorded as the live
    one. Pro's attendance channel is still 707, or has moved to 708 with 8805 recorded as posted
    in 707. Alex approves round 3's reports: the `attendance_sheet` job posts the new sheet in
    Pro's attendance channel and its save records it, the old one still standing; then a
    `delete_message` job of the review deletes the old sheet from 707, where it stands."""
    from leaguebot.attendance.services.hooks.attendance_after_review import AttendanceAfterReview
    from tests.support.review_league import channel

    old_channel, old_sheet = 707, 8805
    placement = MagicMock()
    for name in ("sack_driver", "move_driver"):
        setattr(placement, name, AsyncMock(return_value=None))
    lineups = MagicMock()
    lineups.refresh_lineup = AsyncMock(return_value=None)
    league = await review_league(
        tmp_path, attendance=True,
        attendance_hook=lambda bot, _db_path: AttendanceAfterReview(
            bot, placement, lineups=lineups),
    )
    for cid in {old_channel, sheet_channel}:
        league.channels[cid] = channel(cid, league.events)
        league.channels[cid].guild = league.guild
    league.channel(old_channel).seed(old_sheet, "Pro's attendance sheet")
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO attendance_division_config (division_id, attendance_channel_id, "
            "attendance_message_ids) VALUES (?, ?, ?)",
            (DIVISION_ID, str(sheet_channel), json.dumps([old_sheet])),
        )
        if posted_in is not None:
            await db.execute(
                "UPDATE attendance_division_config SET attendance_message_channel_id = ? "
                "WHERE division_id = ?", (str(posted_in), DIVISION_ID),
            )
        await db.commit()

    await _approve(league, staged=[penalty(LIAM)])
    await run_until_done(league, "attendance_sheet")

    [new] = league.sent_to(sheet_channel)
    assert old_sheet in league.channel(old_channel).messages, "the old sheet went too soon"
    assert await one(
        league.db_path,
        "SELECT attendance_message_ids FROM attendance_division_config WHERE division_id = ?",
        DIVISION_ID,
    ) == json.dumps([new])

    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert [event for event in league.events if event[1] in (old_channel, sheet_channel)] == [
        ("send", sheet_channel, new), ("delete", old_channel, old_sheet),
    ]
    deletes = [row for row in await step_rows(league.db_path) if row["name"] == "delete_message"
               and str(old_sheet) in (row["payload"] or "")]
    assert len(deletes) == 1


# ---------------------------------------------------------------------------
# Defect 11: a repost Discord refuses
# ---------------------------------------------------------------------------


async def test_a_repost_discord_refuses_is_retried_and_the_approval_finishes_once_it_lands(
    tmp_path,
):
    league = await review_league(tmp_path)
    league.channel(RESULTS_CHANNEL).send_fails = http_error(text="Discord is down")
    interaction = await _approve(league)
    await run_queue(league.bot)

    assert await stopped_at(league) == "post_session_results"
    assert OLD_RESULTS in league.channel(RESULTS_CHANNEL).messages

    league.channel(RESULTS_CHANNEL).send_fails = None
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert len(league.sent_to(RESULTS_CHANNEL)) == 1
    assert OLD_RESULTS not in league.channel(RESULTS_CHANNEL).messages
    assert (await changes_of(league.db_path, KIND))[0]["state"] == "DONE"
    assert "Round 3's reports are approved" in updated_reply(interaction)


#: The words of the one render notice round 3's republished Feature Race picture is drawn with.
SESSION_NOTICE = "Font7 was unavailable, so a substitute was drawn"


async def test_the_approval_s_reply_names_the_session_picture_drawn_with_notices(tmp_path):
    """Images on and the results picture's template sound: the league manager Alex presses
    Approve on round 3's penalty review, and the republished Feature Race picture draws as a PNG
    with one font substituted. The notice reaches the log channel once, in a block opening with
    Alex and the press ("| ✅ Approve on round 3's penalty review |"), then "Image render notices
    — <picture>:" and the notice grouped beneath "Font substituted", naming its field. The reply
    says the reports are approved and ends in one "Image notices" section listing the picture
    under the name its log line gives it, linked to the log channel's message holding it, and the
    notice beneath, once (owner decision 2026-11-24; [IMG-PST-025],
    #550; issue #635)."""
    from leaguebot.image.models.image_module import RenderNotice
    from tests.results.test_rounds_sync_change import _results_drawn

    league = await review_league(tmp_path)
    stack, render = _results_drawn(league, tmp_path)
    render.return_value.notices = [RenderNotice(
        image_type="results_race_template", notice_kind="FONT_SUBSTITUTED",
        field_id="driver_name_1", detail=SESSION_NOTICE,
    )]
    with stack:
        interaction = await _approve(league)
        await run_queue(league.bot)

    assert await stopped_at(league) is None
    told = updated_reply(interaction)
    assert "✅ Round 3's reports are approved" in told, told
    assert told.count("⚠️ **Image notices**") == 1, told
    held = [(n, line) for n, line in enumerate(league.bot.log_channel.sent, 1)
            if SESSION_NOTICE in line]
    assert len(held) == 1, league.bot.log_channel.sent
    n, line = held[0]
    opening = (f"`Alex` (`<@{MEMBER_ID}>`) | ✅ Approve on round 3's penalty review | "
               "Image render notices — ")
    assert line.startswith(opening), line
    label, grouped = line.removeprefix(opening).split(":\n", 1)
    assert grouped.splitlines()[:2] == [
        "Font substituted",
        f"- `driver_name_1` — {SESSION_NOTICE}",
    ], line
    assert f"**{label}** ([see them in the log](https://discord.test/{n}))" in told, told
    assert told.count(SESSION_NOTICE) == 1, told


# ---------------------------------------------------------------------------
# Discards
# ---------------------------------------------------------------------------


@_NOT_IN_WORDS
async def test_a_discarded_verdict_is_named_incomplete_and_the_manager_is_told_to_post_it(
    tmp_path,
):
    league = await review_league(tmp_path)
    # The heading over the verdicts goes out, so that the verdict is the job that stops.
    league.channel(VERDICTS_CHANNEL).fail_when = lambda content, _kwargs: content != HEADING
    interaction = await _approve(league, staged=[penalty(LIAM)])
    await run_queue(league.bot)
    assert await stopped_at(league) == "announce_verdict"

    await discard_job(league.bot)

    assert await stopped_at(league) is None
    assert "Penalty review approved | Incomplete" in league.log()
    reply = updated_reply(interaction)
    assert "Liam" in reply or f"<@{LIAM}>" in reply
    assert "verdict" in reply.lower()
    assert "post" in reply.lower()
    assert (await penalty_records(league.db_path))[0]["announcement_message_id"] is None




@pytest.mark.parametrize("split", [
    pytest.param(False, id="one-message"),
    pytest.param(True, id="several-parts"),
])
async def test_a_discarded_apply_reopens_the_review_with_a_fresh_prompt(tmp_path, split):
    """The approval's apply is discarded: nothing is changed, and the review is opened again with
    a fresh prompt in place of the dead one. Where the dead prompt was too long for one message
    and was posted in two parts, the buttons on the second, both parts are taken down (#722),
    though the press carries only the part with the buttons."""
    league = await review_league(tmp_path)
    if split:
        async with get_connection(league.db_path) as db:
            await db.execute("UPDATE round_submission_channels SET prompt_message_ids = ?",
                             (f"[{EARLIER_PROMPT_PART}, {PROMPT}]",))
            await db.commit()
        league.channel(SUBMISSION_CHANNEL).seed(EARLIER_PROMPT_PART, "penalty review, part 1")
    with points_fail():
        interaction = await _approve(league)
        await run_queue(league.bot)
    await discard_job(league.bot)
    await run_queue(league.bot)

    reopened = await changes_of(league.db_path, "results.review.open")
    assert len(reopened) == 1
    assert reopened[0]["origin"] == "BOT"
    assert PROMPT not in league.channel(SUBMISSION_CHANNEL).messages
    assert EARLIER_PROMPT_PART not in league.channel(SUBMISSION_CHANNEL).messages
    fresh = await one(league.db_path, "SELECT prompt_message_id FROM round_submission_channels")
    assert fresh != PROMPT and fresh in league.channel(SUBMISSION_CHANNEL).messages
    reply = updated_reply(interaction)
    assert "Nothing was changed" in reply
    assert "Approve" in reply

    await _approve(league, prompt=fresh)
    await run_queue(league.bot)
    assert await round_status(league.db_path) == "AWAITING_APPEAL_VERDICTS"
    assert len(await penalty_records(league.db_path)) == 2


async def test_a_discarded_appeals_prompt_is_posted_again_at_once(tmp_path):
    league = await review_league(tmp_path)
    league.channel(SUBMISSION_CHANNEL).fail_when = is_appeals_prompt
    await _approve(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "post_appeals_prompt"

    league.channel(SUBMISSION_CHANNEL).fail_when = None
    await discard_job(league.bot)
    await run_queue(league.bot)

    assert len(await changes_of(league.db_path, "results.appeals.open")) == 1
    prompts = appeals_prompts(league)
    assert len(prompts) == 1
    assert await one(
        league.db_path, "SELECT appeals_prompt_message_id FROM round_submission_channels"
    ) == prompts[0]


@pytest.mark.parametrize("case, follows", [
    pytest.param(
        "approved", "round 3 in **Pro** could be left waiting for its appeals with no prompt, "
        "never final, until the bot restarts", id="approved", marks=_NOT_IN_WORDS,
    ),
    pytest.param(
        "apply discarded", "round 3 in **Pro** could be left in its penalty review with no "
        "prompt, never final, until the bot restarts", id="apply discarded",
    ),
])
async def test_the_approval_s_closing_job_cannot_be_discarded(tmp_path, case, follows):
    """Alex approves round 3's reports in Pro. Either the approval goes through, or its save
    fails and a league admin discards it. Then the save of the approval's last job, which
    records it and asks for the next prompt, fails and stops the queue at `close`. A league
    admin's Discard on it is refused, saying, where the approval went through, that round 3 in
    Pro could be left waiting for its appeals with no prompt, and, where it was discarded, that
    it could be left in its penalty review with no prompt, never final, until the bot restarts.
    The queue stays stopped there and no prompt is asked for. Once the fault is lifted, a Retry
    finishes it: the appeals prompt is posted and the approval logged, or the penalty review is
    opened again."""
    league = await review_league(tmp_path)
    await _refuse_the_job(league.db_path, KIND, True)
    if case == "approved":
        await _approve(league)
        await run_queue(league.bot)
    else:
        with points_fail():
            await _approve(league)
            await run_queue(league.bot)
        assert await stopped_at(league) == "apply"
        await discard_job(league.bot)
    stopped = await stopped_job(league.db_path, "league")
    assert stopped is not None and stopped["name"] == "close"

    refused = await discard_job(league.bot)

    assert acknowledgement(refused) == (
        f"⛔ This job can't be discarded: without it {follows}. Fix what stopped it and press "
        "**Retry**."
    )
    assert (await stopped_job(league.db_path, "league"))["id"] == stopped["id"]
    assert appeals_prompts(league) == []
    assert await changes_of(league.db_path, "results.review.open") == []

    await _refuse_the_job(league.db_path, KIND, False)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    if case == "approved":
        assert len(appeals_prompts(league)) == 1
        assert "Penalty review approved | Success" in league.log()
    else:
        assert len(await changes_of(league.db_path, "results.review.open")) == 1


@_NOT_IN_WORDS
async def test_a_discarded_batch_notice_is_named_and_the_republication_goes_ahead(tmp_path):
    league = await review_league(tmp_path)
    league.channel(SUBMISSION_CHANNEL).fail_when = (
        lambda content, _kwargs: "Updating" in content
    )
    interaction = await _approve(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "post_batch_notice"

    await discard_job(league.bot)

    assert await stopped_at(league) is None, "the notice's take-down stopped the queue"
    assert len(league.sent_to(RESULTS_CHANNEL)) == 1
    assert OLD_RESULTS not in league.channel(RESULTS_CHANNEL).messages
    assert "notice" in updated_reply(interaction).lower()
    assert "Penalty review approved | Incomplete" in league.log()


# ---------------------------------------------------------------------------
# Sanctions, one job per driver
# ---------------------------------------------------------------------------


async def test_each_driver_over_a_threshold_is_sanctioned_and_announced_in_jobs_of_their_own(
    tmp_path,
):
    """Liam and Marco are each owed an autoreserve in Pro. Alex approves round 3's reports: each
    driver's sanction is saved, their roles changed and their card posted, each a job of its own,
    and Pro's lineup is posted once."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(LIAM_PROFILE, LIAM),
                                    candidate(MARCO_PROFILE, MARCO)]
    await _approve(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    steps = await step_rows(league.db_path)
    assert len([row for row in steps if row["name"] == "apply_sanction"]) == 2
    assert len([row for row in steps if row["name"] == "announce_sanction"]) == 2
    assert [c for c in league.attendance.calls if c[0] == "apply_sanction"] == [
        ("apply_sanction", LIAM_PROFILE), ("apply_sanction", MARCO_PROFILE),
    ]
    assert len(league.attendance._calls("announce_sanction")) == 2
    assert league.attendance._calls("refresh_lineup") == [("refresh_lineup", DIVISION_ID)]
    assert len([row for row in steps if row["name"] == "sanction_roles"]) == 2
    assert league.attendance.role_changes == [
        (LIAM_PROFILE, [5502], [5503]), (MARCO_PROFILE, [5502], [5503]),
    ]


#: The jobs that post the round's tables again: the "Updating" notice, the results and the
#: standings, and the notice's take-down.
_TABLE_JOBS = ("post_batch_notice", "post_session_results", "post_standings",
               "delete_batch_notice")


async def test_an_approval_posts_its_tables_after_its_verdicts_and_the_sanctions_they_trigger(
    tmp_path,
):
    """[RES-REV-096] The verdicts first, then the attendance sheet, each
    sanction and the lineups and sheets it changes, then the results and standings, so that they
    show the seats as the sanctions leave them, and the appeals prompt last. Marco is owed an
    autoreserve in Pro. Alex approves round 3's reports, a penalty each for Liam and Marco: both
    verdicts go before Pro's first sheet, and every job posting the tables comes after Marco's
    sanction, Pro's lineup and the sheet drawn after the sanction. The verdicts channel reads the
    heading, the two verdicts, then Marco's card, and the appeals prompt follows the tables."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    _cards_posted_for_real(league)
    await _approve(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    steps = await step_rows(league.db_path)
    tables = [i for i, row in enumerate(steps) if row["name"] in _TABLE_JOBS]
    verdicts = _named(steps, "announce_verdict")
    sheets = _named(steps, "attendance_sheet")
    [sanction] = _named(steps, "apply_sanction", MARCO_PROFILE)
    [lineup] = _named(steps, "refresh_lineup")
    assert tables and len(verdicts) == 2 and len(sheets) == 2
    assert max(verdicts) < min(sheets)
    assert max(sanction, lineup, *sheets) < min(tables), [row["name"] for row in steps]

    channel = league.channel(VERDICTS_CHANNEL)
    sent = league.sent_to(VERDICTS_CHANNEL)
    assert len(sent) == 4
    assert verdict_headings(league) == sent[:1]
    assert all("Corner cutting" in str(channel.messages[mid].content or "") for mid in sent[1:3])
    assert "Corner cutting" not in str(channel.messages[sent[3]].content or "")
    [prompt] = appeals_prompts(league)
    posted = [event for event in league.events if event[0] == "send"]
    assert posted[-1] == ("send", SUBMISSION_CHANNEL, prompt), posted


#: Round 4's banner, heading its own verdicts in the verdicts channel since it went final.
LATER_BANNER = 8970


async def test_an_approval_whose_cascade_reaches_a_later_round_heads_its_sanction_cards_with_one_banner(
    tmp_path,
):
    """Round 3's reports are approved while round 4 is already final, its verdicts standing
    under a banner of its own. The attendance cascade carries the totals to round 4, where Marco
    is over a threshold, but his sanction follows round 3's verdicts: its card goes beneath the
    banner posted for them, and round 4's banner is left as it was. The double's announcement
    posts the card as the real hook does, through `announce_sanction`, beneath the banner of the
    round it is handed."""
    from leaguebot.results.services.review import verdict_announcement_service

    league = await review_league(tmp_path, attendance=True)
    league.channel(VERDICTS_CHANNEL).seed(LATER_BANNER, "**Season 1 Pro Round 4**")
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO verdict_banner_messages (round_id, channel_id, message_id, posted_at) "
            "VALUES (?, ?, ?, '2026-02-08T21:00:00+00:00')",
            (LATER_ROUND_ID, str(VERDICTS_CHANNEL), str(LATER_BANNER)),
        )
        await db.commit()
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    headed_by: list[int] = []
    recorded = league.attendance.announce_sanction

    async def _announce(round_id: int, division_id: int, owed: dict[str, Any], *,
                        as_text: bool) -> None:
        headed_by.append(round_id)
        await recorded(round_id, division_id, owed, as_text=as_text)
        await verdict_announcement_service.announce_sanction(
            league.bot, AwaitedHook(), league.db_path, round_id, owed["driver_user_id"],
            "Marco",
            *sanction_card_texts(
                owed["sanction"], f"<@{owed['driver_user_id']}> (Marco)", 10
            ), drawing=league.bot.image_drawing, as_text=as_text,
        )

    league.attendance.announce_sanction = _announce
    await _approve(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert headed_by == [ROUND_ID]
    sent = league.sent_to(VERDICTS_CHANNEL)
    assert verdict_headings(league) == sent[:1]
    assert len(sent) == 4, "the two verdicts and the card follow one banner, and no other is posted"
    assert LATER_BANNER in league.channel(VERDICTS_CHANNEL).messages
    banners = await one(
        league.db_path, "SELECT COUNT(*) FROM verdict_banner_messages WHERE round_id = ?",
        ROUND_ID,
    )
    assert banners == 1
    assert await one(
        league.db_path,
        "SELECT heads_sanctions FROM verdict_banner_messages WHERE message_id = ?",
        str(sent[0]),
    ) == 1
    assert await one(
        league.db_path,
        "SELECT heads_sanctions FROM verdict_banner_messages WHERE message_id = ?",
        str(LATER_BANNER),
    ) == 0


def _cards_posted_for_real(league: ReviewLeague) -> None:
    """Make the double's announcement post the card as the real hook does, through
    `announce_sanction`, beneath the banner of the round it is handed, giving back the messages it
    was announced in, and post nothing while attendance is off."""
    from leaguebot.results.services.review import verdict_announcement_service

    recorded = league.attendance.announce_sanction

    async def _announce(round_id: int, division_id: int, owed: dict[str, Any], *,
                        as_text: bool) -> Any:
        await recorded(round_id, division_id, owed, as_text=as_text)
        if not league.attendance_on:
            return None
        return await verdict_announcement_service.announce_sanction(
            league.bot, AwaitedHook(), league.db_path, round_id, owed["driver_user_id"], None,
            *sanction_card_texts(
                owed["sanction"], f"<@{owed['driver_user_id']}>", 10
            ), drawing=league.bot.image_drawing, as_text=as_text,
        )

    league.attendance.announce_sanction = _announce


@_NOT_IN_WORDS
async def test_a_sanction_card_s_own_heading_discord_refuses_stops_the_queue_until_discarded(
    tmp_path,
):
    """A clean round: no penalty applied, so no verdict and no heading over verdicts, but Liam
    and Marco are over a threshold. Their cards are headed by a job of its own, planned once the
    first sanction applies, and where the verdicts channel refuses the written heading the queue
    stops there, no card posted ahead of it (owner, 2026-10-06, "Yes, it stops too"). Once a
    league admin discards it, both cards go out beneath none, no second heading is tried, and the
    reply and the approval's line name the heading as not posted."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(LIAM_PROFILE, LIAM),
                                    candidate(MARCO_PROFILE, MARCO)]
    _cards_posted_for_real(league)
    league.channel(VERDICTS_CHANNEL).fail_when = lambda content, _kwargs: content == HEADING
    interaction = await _approve(league, staged=[])
    await run_queue(league.bot)

    assert await stopped_at(league) == "announce_heading"
    assert LIAM_PROFILE in league.attendance.applied
    assert league.sent_to(VERDICTS_CHANNEL) == []
    assert league.attendance._calls("announce_sanction") == []

    # The channel would take the heading now, so a build that tried it again behind the
    # discarded job would show here.
    league.channel(VERDICTS_CHANNEL).fail_when = None
    await discard_job(league.bot)

    assert await stopped_at(league) is None
    assert verdict_headings(league) == []
    cards = league.sent_to(VERDICTS_CHANNEL)
    assert len(cards) == 2
    assert f"<@{LIAM}>" in (league.channel(VERDICTS_CHANNEL).messages[cards[0]].content or "")
    assert f"<@{MARCO}>" in (league.channel(VERDICTS_CHANNEL).messages[cards[1]].content or "")
    steps = await step_rows(league.db_path)
    assert len([row for row in steps if row["name"] == "announce_heading"]) == 1
    assert await one(league.db_path, "SELECT COUNT(*) FROM verdict_banner_messages") == 0
    reply = updated_reply(interaction)
    assert "heading" in reply.lower() and "not posted" in reply.lower(), (
        "the reply does not name the heading that was not posted"
    )
    log = league.log()
    approved = log[log.index("Penalty review approved | Incomplete"):]
    assert "heading" in approved and "not posted" in approved


async def test_a_sanction_card_s_own_heading_is_posted_once_and_recorded(tmp_path):
    """A clean round with two drivers over a threshold: one heading goes up, ahead of both
    cards, and is recorded as heading the round's sanctions, so a replay keeps it."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(LIAM_PROFILE, LIAM),
                                    candidate(MARCO_PROFILE, MARCO)]
    _cards_posted_for_real(league)
    await _approve(league, staged=[])
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    sent = league.sent_to(VERDICTS_CHANNEL)
    assert verdict_headings(league) == sent[:1]
    assert len(sent) == 3, "one heading over the two cards, and no other is posted"
    steps = await step_rows(league.db_path)
    assert len([row for row in steps if row["name"] == "announce_heading"]) == 1
    assert await one(
        league.db_path,
        "SELECT COUNT(*) FROM verdict_banner_messages WHERE round_id = ? AND message_id = ? "
        "AND heads_sanctions = 1",
        ROUND_ID, str(sent[0]),
    ) == 1
    assert await one(league.db_path, "SELECT COUNT(*) FROM verdict_banner_messages") == 1


async def test_a_sanction_card_after_a_discarded_verdicts_heading_stands_beneath_none(tmp_path):
    """This approval announces verdicts, and their heading is discarded: the verdicts go out
    beneath none. Marco's sanction then applies, and its card goes out beneath none too, as the
    verdicts do: one heading per approval, so a discarded one is not raised again over the cards.
    No second heading is planned, and none is posted."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    _cards_posted_for_real(league)
    league.channel(VERDICTS_CHANNEL).fail_when = lambda content, _kwargs: content == HEADING
    await _approve(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "announce_heading"

    # The channel would take a heading now, so a build that planned one over the cards shows.
    league.channel(VERDICTS_CHANNEL).fail_when = None
    await discard_job(league.bot)

    assert await stopped_at(league) is None
    assert MARCO_PROFILE in league.attendance.applied
    assert league.attendance._calls("announce_sanction") == [("announce_sanction", MARCO_PROFILE)]
    assert verdict_headings(league) == []
    assert len(league.sent_to(VERDICTS_CHANNEL)) == 3, "two verdicts and the card, no heading"
    steps = await step_rows(league.db_path)
    assert len([row for row in steps if row["name"] == "announce_heading"]) == 1
    assert await one(league.db_path, "SELECT COUNT(*) FROM verdict_banner_messages") == 0


def _named(steps: list[dict[str, Any]], name: str, profile: int | None = None) -> list[int]:
    """The places in *steps* of each job called *name*, of *profile*'s candidate where given."""
    import json

    return [
        index for index, row in enumerate(steps)
        if row["name"] == name and (
            profile is None
            or json.loads(row["payload"]).get("candidate", {}).get("driver_profile_id") == profile
        )
    ]


async def test_a_sanction_card_s_heading_is_planned_by_the_first_sanction_that_applies(tmp_path):
    """A clean round, Liam and Marco over a threshold. Liam's sanction does not apply and is
    discarded; Marco's applies. The one heading is planned by Marco's `apply_sanction`, after it and
    ahead of his card, not when the sanctions are planned: a heading planned there would stand
    ahead of a sanction that might never apply."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(LIAM_PROFILE, LIAM),
                                    candidate(MARCO_PROFILE, MARCO)]
    league.attendance.apply_fails = {LIAM_PROFILE: ValueError("Pro has no reserve team")}
    _cards_posted_for_real(league)
    await _approve(league, staged=[])
    await run_queue(league.bot)
    assert await stopped_at(league) == "apply_sanction"
    assert _named(await step_rows(league.db_path), "announce_heading") == [], (
        "a heading was planned before any sanction applied"
    )

    await discard_job(league.bot)

    assert await stopped_at(league) is None
    steps = await step_rows(league.db_path)
    [heading] = _named(steps, "announce_heading")
    [applied] = _named(steps, "apply_sanction", MARCO_PROFILE)
    [card] = _named(steps, "announce_sanction", MARCO_PROFILE)
    assert applied < heading < card
    sent = league.sent_to(VERDICTS_CHANNEL)
    assert verdict_headings(league) == sent[:1]
    assert len(sent) == 2, "the heading and Marco's card"


async def test_no_sanction_card_heading_is_planned_where_no_sanction_applies(tmp_path):
    """A clean round, Liam and Marco over a threshold. Liam's sanction does not apply and is
    discarded, and Marco's is dropped, `/attendance sync` having sanctioned him meanwhile. No
    sanction of this approval applied, so no card follows and no heading is planned."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(LIAM_PROFILE, LIAM),
                                    candidate(MARCO_PROFILE, MARCO)]
    league.attendance.apply_fails = {LIAM_PROFILE: ValueError("Pro has no reserve team")}
    _cards_posted_for_real(league)
    await _approve(league, staged=[])
    await run_queue(league.bot)
    assert await stopped_at(league) == "apply_sanction"

    league.attendance.applied.add(MARCO_PROFILE)  # `/attendance sync` sanctioned Marco meanwhile
    await discard_job(league.bot)

    assert await stopped_at(league) is None
    steps = await step_rows(league.db_path)
    [max_apply] = _named(steps, "apply_sanction", MARCO_PROFILE)
    assert (steps[max_apply]["result"] or {}).get("dropped") is True
    assert _named(steps, "announce_heading") == []
    assert league.sent_to(VERDICTS_CHANNEL) == []


async def test_a_sanction_card_s_heading_retried_after_attendance_is_turned_off_is_dropped(
    tmp_path,
):
    """A clean round with Marco over a threshold: his sanction applies and its heading is planned,
    but the verdicts channel has been deleted and the heading stops the queue. While it is
    stopped, a league admin turns attendance off, which the queue does not carry, and then the
    channel is set again. On Retry the heading is no longer due, since the card it would head is
    attendance's and attendance posts nothing while it is off: it is dropped, and nothing is
    posted in the verdicts channel, so no heading stands over no card."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    _cards_posted_for_real(league)
    verdicts = league.channels.pop(VERDICTS_CHANNEL)
    await _approve(league, staged=[])
    await run_queue(league.bot)
    assert await stopped_at(league) == "announce_heading"
    assert MARCO_PROFILE in league.attendance.applied

    await league.switch_attendance(False)
    league.channels[VERDICTS_CHANNEL] = verdicts
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert league.sent_to(VERDICTS_CHANNEL) == [], "a heading was posted over no card"
    [heading] = [row for row in await step_rows(league.db_path)
                 if row["name"] == "announce_heading"]
    assert heading["done_at"] is not None
    assert (heading["result"] or {}).get("dropped") is True
    assert await one(league.db_path, "SELECT COUNT(*) FROM verdict_banner_messages") == 0


def _apply_ctx(league: ReviewLeague) -> Any:
    """A job's context for Marco's autoreserve in Pro, on a round with no banner recorded."""
    ctx = MagicMock()
    ctx.db_path = league.db_path
    ctx.steps = ()
    ctx.tries = 0
    ctx.step_payload = {"round_id": ROUND_ID, "division_id": DIVISION_ID, "division": "Pro",
                        "candidate": candidate(MARCO_PROFILE, MARCO),
                        "hint": "Repair the cause, then run `/attendance sync`."}
    return ctx


@pytest.mark.parametrize("applied, then", [
    (None, []),
    ({"line": "ATTENDANCE_AUTORESERVE | x",
      "roles": {"user_id": MARCO, "revoke": [5502], "grant": [5503]}},
     ["sanction_roles", "announce_heading"]),
    ({"line": "ATTENDANCE_AUTORESERVE | x", "roles": None}, ["announce_heading"]),
])
async def test_a_sanction_the_hook_did_not_apply_plans_no_heading(tmp_path, applied, then):
    """Marco's autoreserve is saved on the save the queue opens. The hook answers
    `apply_sanction_on` with None only where attendance is off and nothing was applied: no role
    job and no card follow, so the job plans nothing. Where it applied, on a clean round with no
    banner recorded, the job plans the role change the hook named, then the heading over the
    cards; a sanction naming no roles (a test driver's) plans the heading alone."""
    from leaguebot.framework.models.change import StepKind
    from leaguebot.results.services.review import review_verdicts
    from tests.support.review_league import NOW

    league = await review_league(tmp_path, attendance=True)
    hook = MagicMock()
    hook.apply_sanction_on = AsyncMock(return_value=applied)
    step = review_verdicts.verdict_steps(lambda: NOW, hook, MagicMock())[review_verdicts.APPLY_SANCTION]
    assert step.kind is StepKind.SAVE, "the sanction is not applied on the queue's save"

    async with get_connection(league.db_path) as db:
        result = await step.run(db, _apply_ctx(league))

    assert [planned.name for planned in result.then] == then


async def test_a_fault_working_out_the_cards_heading_rolls_the_sanction_back(
    tmp_path, monkeypatch,
):
    """Marco's autoreserve is saved on the save the queue opens, the hook writing it on that save,
    and reading the round's banners for the cards' heading then fails. The job fails having
    committed nothing, so the save is rolled back whole and the sanction is not applied: on Retry
    it is still owed, and its card is not lost."""
    from leaguebot.framework.models.change import StepKind
    from leaguebot.results.services.review import review_verdicts
    from leaguebot.results.services.review import verdict_announcement_service
    from tests.support.review_league import NOW

    league = await review_league(tmp_path, attendance=True)
    async with get_connection(league.db_path) as db:
        await db.execute("CREATE TABLE sanction_written (driver_profile_id INTEGER)")
        await db.commit()

    async def _apply_on(db: Any, _round_id: int, _division_id: int,
                        owed: dict[str, Any], *, now: Any) -> dict[str, Any]:
        await db.execute("INSERT INTO sanction_written VALUES (?)", (owed["driver_profile_id"],))
        return {"line": "ATTENDANCE_AUTORESERVE | x", "roles": None}

    async def _unreadable(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("database is locked")

    for module, name in ((verdict_announcement_service, "_banners_of_on"),
                         (review_verdicts, "_sanction_heading_on")):
        monkeypatch.setattr(module, name, _unreadable, raising=False)
    hook = MagicMock()
    hook.apply_sanction_on = AsyncMock(side_effect=_apply_on)
    hook.sync_hint = AsyncMock(return_value="Repair the cause, then run `/attendance sync`.")
    step = review_verdicts.verdict_steps(lambda: NOW, hook, MagicMock())[review_verdicts.APPLY_SANCTION]
    assert step.kind is StepKind.SAVE, "the sanction is not applied on the queue's save"

    async with get_connection(league.db_path) as db:
        with pytest.raises(Exception):
            await step.run(db, _apply_ctx(league))
        await db.rollback()

    assert await one(league.db_path, "SELECT COUNT(*) FROM sanction_written") == 0


#: What a league admin is told where the job working out who is owed a sanction was discarded,
#: after round 3's reports were approved with round 4 already final: the sync named is round 3's,
#: the round the approval concerns, and not round 4's, the division's last round, at which a sync
#: applies nothing (#722).
SANCTIONS_PLAN_DISCARDED = (
    "⚠️ The attendance sanctions of Pro were not worked out, so none was applied. Repair the "
    "cause, then run `/attendance sync division:Pro round:3`."
)


async def test_a_failed_sanctions_plan_keeps_the_sync_hint_for_its_discard(tmp_path):
    """A fault reading which drivers are owed a sanction fails the `plan_sanctions` job as the
    sheet's and a sanction's do: the failure keeps the hook's `attendance sync` hint on its kept
    result, for the line a Discard writes, and the fault stays its cause, which the stop notice
    names by its type."""
    from leaguebot.results.services.review import review_verdicts

    league = await review_league(tmp_path, attendance=True)
    hook = MagicMock()
    fault = RuntimeError("database is locked")
    hook.sanction_candidates = AsyncMock(side_effect=fault)
    hook.sync_hint = AsyncMock(
        return_value="Repair the cause, then run `/attendance sync division:Pro round:3`."
    )
    ctx = MagicMock()
    ctx.db_path = league.db_path
    ctx.steps = ()
    ctx.step_payload = {"round_id": ROUND_ID, "division_id": DIVISION_ID, "division": "Pro"}

    with pytest.raises(StepFailedOnDiscord) as raised:
        await review_verdicts._plan_sanctions(ctx, hook)

    assert raised.value.result["hint"] == (
        "Repair the cause, then run `/attendance sync division:Pro round:3`."
    )
    assert raised.value.__cause__ is fault


@_NOT_IN_WORDS
async def test_a_discarded_sanctions_plan_makes_the_penalty_approval_incomplete_naming_attendance_sync(
    tmp_path,
):
    """A league admin discards the job working out which drivers of Pro are owed an attendance
    sanction, after round 3's reports were approved with attendance on, round 4, the division's
    last round, being already final. No sanction was weighed, so the approval is `Incomplete`, its
    reply and log line naming the sanctions not worked out and the `attendance sync` command that
    finishes them, never `Success`
    [ATT-SAN-049, ATT-SAN-048]. The command names round 3, the round approved, and not round 4, at which a
    sync applies nothing (#722)."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    league.attendance.candidates_fail = RuntimeError("database is locked")
    interaction = await _approve(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "plan_sanctions"

    await discard_job(league.bot)

    assert await stopped_at(league) is None
    assert league.attendance._calls("apply_sanction") == []
    reply = updated_reply(interaction)
    assert SANCTIONS_PLAN_DISCARDED in reply
    log = league.log()
    assert "Penalty review approved | Incomplete" in log
    assert "Penalty review approved | Success" not in log
    approved = log[log.index("Penalty review approved | Incomplete"):]
    assert SANCTIONS_PLAN_DISCARDED in approved


async def test_a_sanction_that_does_not_apply_stops_the_queue(tmp_path):
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    league.attendance.apply_fails = {MARCO_PROFILE: ValueError("Pro has no reserve team")}
    await _approve(league)
    await run_queue(league.bot)

    assert await stopped_at(league) == "apply_sanction"
    assert league.attendance._calls("announce_sanction") == []
    notice = league.log()
    assert str(MARCO) in notice, "the stop notice does not name the driver"
    assert "reserve" in notice.lower(), "the stop notice does not name the sanction"
    assert "/attendance sync" not in notice, (
        "sync was named while the bot still tries the sanction"
    )


async def test_a_discarded_sanction_is_named_with_attendance_sync_and_the_others_go_ahead(
    tmp_path,
):
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(LIAM_PROFILE, LIAM),
                                    candidate(MARCO_PROFILE, MARCO)]
    league.attendance.apply_fails = {LIAM_PROFILE: ValueError("Pro has no reserve team")}
    interaction = await _approve(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "apply_sanction"

    await discard_job(league.bot)

    assert await stopped_at(league) is None
    assert MARCO_PROFILE in league.attendance.applied
    assert LIAM_PROFILE not in league.attendance.applied
    reply = updated_reply(interaction)
    assert "Liam" in reply or f"<@{LIAM}>" in reply
    assert "/attendance sync" in reply
    assert "/attendance sync" in league.log()


async def test_a_retried_sanction_run_applies_only_what_is_owed(tmp_path):
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(LIAM_PROFILE, LIAM),
                                    candidate(MARCO_PROFILE, MARCO)]
    league.attendance.apply_fails = {MARCO_PROFILE: ValueError("Discord refused the role change")}
    await _approve(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "apply_sanction"

    league.attendance.applied.add(MARCO_PROFILE)  # `/attendance sync` sanctioned Marco meanwhile
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    applied = [c[1] for c in league.attendance.calls if c[0] == "apply_sanction"]
    assert applied == [LIAM_PROFILE, MARCO_PROFILE], "a sanction no longer owed was applied again"


# ---------------------------------------------------------------------------
# A sanction's check, save and roles, each a job (#439, Part C)
# ---------------------------------------------------------------------------


async def test_a_sanction_s_roles_are_a_job_of_their_own_between_its_save_and_its_card(tmp_path):
    """Marco is owed an autoreserve in Pro. Alex approves round 3's reports: Marco's sanction is saved
    by one job, his roles are changed by the next (his team's role taken, the Reserve team's
    given), and only then is his card posted [ATT-SAN-031, ATT-SAN-038]."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    await _approve(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    steps = await step_rows(league.db_path)
    [saved] = _named(steps, "apply_sanction", MARCO_PROFILE)
    [roles] = _named(steps, "sanction_roles", MARCO_PROFILE)
    [card] = _named(steps, "announce_sanction", MARCO_PROFILE)
    assert saved < roles < card
    assert league.attendance.role_changes == [(MARCO_PROFILE, [5502], [5503])]


async def test_a_role_change_discord_refuses_stops_the_queue_with_the_sanction_saved_and_its_card_waiting(
    tmp_path,
):
    """Marco is owed an autoreserve in Pro, and Discord refuses his role change. The queue stops at
    the role job, named in its notice; his sanction stands saved and his card is not posted. A
    league manager presses Retry: his roles are changed and his card posted, and he is
    sanctioned once."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    league.attendance.roles_fails = {
        MARCO_PROFILE: StepFailedOnDiscord("Discord refused the role change"),
    }
    await _approve(league)
    await run_queue(league.bot)

    assert await stopped_at(league) == "sanction_roles"
    assert league.attendance._calls("apply_sanction") == [("apply_sanction", MARCO_PROFILE)]
    assert league.attendance._calls("announce_sanction") == []
    # The log channel wraps every mention in code, so that it names without notifying.
    assert f"changing `<@{MARCO}>`'s roles for their autoreserve in **Pro**" in league.log()

    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert league.attendance.role_changes == [(MARCO_PROFILE, [5502], [5503])] * 2
    assert league.attendance._calls("apply_sanction") == [("apply_sanction", MARCO_PROFILE)]
    assert league.attendance._calls("announce_sanction") == [("announce_sanction", MARCO_PROFILE)]


#: What the reply and the log name for each sanction whose role job a league admin discarded.
ROLES_NOT_TAKEN = (
    f"⚠️ The autosack of <@{LIAM}> was applied but their roles were not taken back. "
    "Take <@&5501> and <@&5502> from them by hand."
)
ROLES_NOT_CHANGED = (
    f"⚠️ The autoreserve of <@{MARCO}> was applied but their roles were not changed. "
    "Take <@&5502> from them and give them <@&5503> by hand."
)
#: The same, as the log channel writes them: every mention wrapped in code, naming without
#: notifying. A reply is not rewritten, and keeps them bare.
ROLES_NOT_TAKEN_LOGGED = (
    f"⚠️ The autosack of `<@{LIAM}>` was applied but their roles were not taken back. "
    "Take `<@&5501>` and `<@&5502>` from them by hand."
)
ROLES_NOT_CHANGED_LOGGED = (
    f"⚠️ The autoreserve of `<@{MARCO}>` was applied but their roles were not changed. "
    "Take `<@&5502>` from them and give them `<@&5503>` by hand."
)


async def test_a_discarded_role_change_names_the_roles_to_change_by_hand_and_the_card_still_posts(
    tmp_path,
):
    """Liam is owed an autosack and Marco an autoreserve in Pro, and Discord refuses both role
    changes. A league admin discards each role job as it stops the queue. Both sanctions stand,
    both cards are posted, and the reply and the log name, for each driver, the roles to take or
    give by hand, as role mentions: bare in the reply, wrapped in code in the log."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(LIAM_PROFILE, LIAM, "AUTOSACK"),
                                    candidate(MARCO_PROFILE, MARCO)]
    refused = StepFailedOnDiscord("Discord refused the role change")
    league.attendance.roles_fails = {LIAM_PROFILE: refused, MARCO_PROFILE: refused}
    interaction = await _approve(league)
    await run_queue(league.bot)
    stops = []
    for _ in range(2):
        assert await stopped_at(league) == "sanction_roles"
        stops.append([line for line in league.bot.log_channel.sent
                      if "The queue is stopped at job #" in line][-1])
        await discard_job(league.bot)

    assert any(f"taking back `<@{LIAM}>`'s roles for their autosack" in stop for stop in stops), (
        "the stop on Liam's role job does not name it"
    )
    assert await stopped_at(league) is None
    assert sorted(league.attendance._calls("announce_sanction")) == [
        ("announce_sanction", LIAM_PROFILE), ("announce_sanction", MARCO_PROFILE),
    ]
    reply = updated_reply(interaction)
    for line in (ROLES_NOT_TAKEN, ROLES_NOT_CHANGED):
        assert line in reply
    for line in (ROLES_NOT_TAKEN_LOGGED, ROLES_NOT_CHANGED_LOGGED):
        assert line in league.log()


async def test_an_autoreserve_is_checked_before_it_is_saved(tmp_path):
    """Liam is owed an autosack and Marco an autoreserve in Pro. Alex approves round 3's reports:
    Marco's move to the Reserve team is checked by a job of its own ahead of the job that saves it;
    Liam's autosack has no check."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(LIAM_PROFILE, LIAM, "AUTOSACK"),
                                    candidate(MARCO_PROFILE, MARCO)]
    await _approve(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    steps = await step_rows(league.db_path)
    [checked] = _named(steps, "check_sanction", MARCO_PROFILE)
    [saved] = _named(steps, "apply_sanction", MARCO_PROFILE)
    assert checked < saved
    assert _named(steps, "check_sanction", LIAM_PROFILE) == []
    assert league.attendance.checks == [MARCO_PROFILE]


async def test_a_discarded_check_leaves_the_autoreserve_unapplied_and_named_with_attendance_sync(
    tmp_path,
):
    """Marco is owed an autoreserve in Pro on the approval of round 3's reports, round 4, the
    division's last round, being already final; its check finds Pro has no Reserve team, stopping
    the queue at the check. A league admin discards it: Marco is not sanctioned, no role is changed
    and no card posted, and the reply and the log say his autoreserve was not applied, naming
    `/attendance sync division:Pro round:3`, the round approved, and not round 4, at which a sync
    applies nothing (#722)."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    league.attendance.check_fails = {
        MARCO_PROFILE: StepFailedOnDiscord("Pro has no Reserve team"),
    }
    interaction = await _approve(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "check_sanction"

    await discard_job(league.bot)

    assert await stopped_at(league) is None
    assert league.attendance._calls("apply_sanction") == []
    assert league.attendance.role_changes == []
    assert league.attendance._calls("announce_sanction") == []
    reply = updated_reply(interaction)
    assert f"The autoreserve of <@{MARCO}> was not applied" in reply
    assert "`/attendance sync division:Pro round:3`" in reply
    # The log channel wraps the mention in code, so that it names without notifying.
    assert f"The autoreserve of `<@{MARCO}>` was not applied" in league.log()
    assert "`/attendance sync division:Pro round:3`" in league.log()


async def test_a_test_driver_s_sanction_plans_no_role_job(tmp_path):
    """Marco, a test driver with no roles to change, is owed an autoreserve in Pro. Alex approves
    round 3's reports: his sanction is saved and his card posted, and no role job is planned."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    league.attendance.no_roles = {MARCO_PROFILE}
    await _approve(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    steps = await step_rows(league.db_path)
    assert _named(steps, "check_sanction", MARCO_PROFILE), "the autoreserve was not checked"
    assert _named(steps, "sanction_roles", MARCO_PROFILE) == []
    assert league.attendance.role_changes == []
    assert league.attendance._calls("announce_sanction") == [("announce_sanction", MARCO_PROFILE)]


async def test_a_restart_between_a_sanction_s_save_and_its_roles_changes_the_roles_from_the_job(
    tmp_path,
):
    """Marco is owed an autoreserve in Pro. The approval stops just after his sanction is saved,
    before his roles are changed, and the bot restarts. Once the queue runs, his roles are changed
    from the role job, as the save named them, his card is posted once and he is not sanctioned
    again."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    await _approve(league)
    await run_until_done(league, "apply_sanction")
    assert _named(await step_rows(league.db_path), "sanction_roles", MARCO_PROFILE), (
        "the save planned no role job"
    )
    assert league.attendance.role_changes == []

    await restart_queue(league.bot)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert league.attendance.role_changes == [(MARCO_PROFILE, [5502], [5503])]
    assert league.attendance._calls("apply_sanction") == [("apply_sanction", MARCO_PROFILE)]
    assert league.attendance._calls("announce_sanction") == [("announce_sanction", MARCO_PROFILE)]


#: Round 5 of the other division (Am), final, where its attendance totals were last recorded.
OTHER_ROUND_ID = 25


@pytest.mark.parametrize("case", [
    "scored",
    "discarded",
    "unscored",
])
async def test_a_sacked_driver_s_other_division_sheet_is_posted_again_as_a_job(tmp_path, case):
    """Marco, over the autosack threshold, also sat in division 12 (Am); Liam is owed an
    autoreserve in Pro alone. Pro's sheet is posted before the sanctions and again after them,
    and Am's is posted again once Marco is sacked, drawn as at Am's own latest scored round
    (round 5), not at the round the sack was decided at, whose number means nothing there.

    Where Marco's sack is discarded, Am's sheet is not posted: its only change was his, though
    Liam's sanction applied and Pro's sheet is posted again. Where Am has no scored round of its
    own, it has no sheet yet, so none is planned: two sheets, not three (owner, 2026-10-06)."""
    league = await review_league(tmp_path, attendance=True)
    if case != "unscored":
        async with get_connection(league.db_path) as db:
            await db.execute(
                "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, "
                "track_name, status) VALUES (?, ?, 5, '2026-03-01T18:00:00+00:00', 'NORMAL', "
                "'Monza', 'FINAL')",
                (OTHER_ROUND_ID, OTHER_DIVISION_ID),
            )
            await db.execute(
                "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
                "rsvp_status, attended, total_points_after, seat_kind) VALUES (?, ?, ?, 'ACCEPTED', 1, 4, 'FULL_TIME')",
                (OTHER_ROUND_ID, OTHER_DIVISION_ID, MARCO_PROFILE),
            )
            await db.commit()
    league.attendance.candidates = [
        candidate(LIAM_PROFILE, LIAM),
        candidate(MARCO_PROFILE, MARCO, "AUTOSACK", other_divisions=(OTHER_DIVISION_ID,)),
    ]
    if case == "discarded":
        league.attendance.apply_fails = {MARCO_PROFILE: ValueError("Discord refused the sack")}
    drawn: list[tuple[int, int]] = []
    recorded = league.attendance.post_sheet

    async def _post_sheet(round_id: int, division_id: int, *, as_text: bool) -> None:
        drawn.append((division_id, round_id))
        await recorded(round_id, division_id, as_text=as_text)

    league.attendance.post_sheet = _post_sheet
    await _approve(league)
    await run_queue(league.bot)
    if case == "discarded":
        assert await stopped_at(league) == "apply_sanction"
        await discard_job(league.bot)

    assert await stopped_at(league) is None
    sheets = [row for row in await step_rows(league.db_path) if row["name"] == "attendance_sheet"]
    divisions = [division for division, _round in drawn]
    assert divisions[0] == DIVISION_ID
    if case == "scored":
        assert len(sheets) == 3
        assert sorted(divisions[1:]) == sorted([DIVISION_ID, OTHER_DIVISION_ID])
        assert (OTHER_DIVISION_ID, OTHER_ROUND_ID) in drawn
    elif case == "discarded":
        assert divisions == [DIVISION_ID, DIVISION_ID]
    else:
        assert len(sheets) == 2
        assert divisions == [DIVISION_ID, DIVISION_ID]


async def test_another_division_s_sheet_round_is_asked_of_attendance(tmp_path):
    """Marco, over the autosack threshold, also sat in division 12 (Am), whose round 5 is final but
    holds no recorded attendance total in the database. Attendance's share of the review answers
    that Am's latest scored round is round 5. Approving the reports asks attendance once, for
    Am, and Am's sheet is posted again as at round 5."""
    league = await review_league(tmp_path, attendance=True)
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, "
            "track_name, status) VALUES (?, ?, 5, '2026-03-01T18:00:00+00:00', 'NORMAL', "
            "'Monza', 'FINAL')",
            (OTHER_ROUND_ID, OTHER_DIVISION_ID),
        )
        await db.commit()
    league.attendance.candidates = [
        candidate(MARCO_PROFILE, MARCO, "AUTOSACK", other_divisions=(OTHER_DIVISION_ID,)),
    ]
    league.attendance.latest_scored_round = AsyncMock(return_value=OTHER_ROUND_ID)
    drawn: list[tuple[int, int]] = []
    recorded = league.attendance.post_sheet

    async def _post_sheet(round_id: int, division_id: int, *, as_text: bool) -> None:
        drawn.append((division_id, round_id))
        await recorded(round_id, division_id, as_text=as_text)

    league.attendance.post_sheet = _post_sheet
    await _approve(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    league.attendance.latest_scored_round.assert_awaited_once_with(OTHER_DIVISION_ID)
    assert (OTHER_DIVISION_ID, OTHER_ROUND_ID) in drawn


@_NOT_IN_WORDS
async def test_a_discarded_sanction_announcement_names_the_driver_as_applied_but_not_announced(
    tmp_path,
):
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    league.attendance.announce_fails = {
        MARCO_PROFILE: StepFailedOnDiscord("Missing Access"),
    }
    interaction = await _approve(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "announce_sanction"

    await discard_job(league.bot)

    assert await stopped_at(league) is None
    assert MARCO_PROFILE in league.attendance.applied, "the sanction itself was undone"
    reply = updated_reply(interaction)
    assert "Marco" in reply or f"<@{MARCO}>" in reply
    assert "applied" in reply.lower()
    assert "not announced" in reply.lower()
    assert "Penalty review approved | Incomplete" in league.log()


@_NOT_IN_WORDS
async def test_a_discarded_lineup_refresh_says_it_is_posted_with_the_next_change_to_the_drivers(
    tmp_path,
):
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    league.attendance.lineup_fails = [StepFailedOnDiscord("Missing Access")]
    interaction = await _approve(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "refresh_lineup"

    await discard_job(league.bot)

    assert await stopped_at(league) is None
    assert MARCO_PROFILE in league.attendance.applied
    told = (
        "⚠️ The lineup of Pro was not posted. It is posted with the next change to that division's "
        "drivers."
    )
    log = league.log()
    assert told in updated_reply(interaction).splitlines()
    assert told in log[log.index("Penalty review approved | Incomplete"):]


async def test_a_lineup_refused_after_a_sanction_is_retried_as_text(tmp_path):
    """Marco is owed an autoreserve; Discord refuses Pro's lineup once. The queue stops at
    `refresh_lineup`, and Retry asks for the lineup as text, as any job tried again does
    [ARC-PST-013]."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    league.attendance.lineup_fails = [StepFailedOnDiscord("Missing Access")]
    await _approve(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "refresh_lineup"

    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert league.attendance.lineup_as_text == [False, True]


async def _liam_owed_an_autoreserve(league: ReviewLeague) -> None:
    """Division 11 sets an autoreserve threshold of one point and has a Reserve team with a free
    seat, the Reserve team holding a role. Liam, in the seat of team 3001, raced round 4, the last final round and so where the
    division's totals stand, without an RSVP, which puts him on the threshold. Round 5 is still
    to run, so round 4 is not the division's last round."""
    await reserve_team_has_a_role(league.db_path)
    await a_round_to_come(league.db_path)
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE attendance_config SET autoreserve_threshold = 1")
        seat = await db.execute(
            "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
            "VALUES (3001, 1, ?)",
            (LIAM_PROFILE,),
        )
        await db.execute(
            "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
            "team_seat_id) VALUES (?, 1, ?, ?)",
            (LIAM_PROFILE, DIVISION_ID, seat.lastrowid),
        )
        reserve = await db.execute(
            "INSERT INTO team_instances (division_id, name, full_name, max_seats, is_reserve) "
            "VALUES (?, 'Reserve', 'Reserve', 2, 1)",
            (DIVISION_ID,),
        )
        await db.execute(
            "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, 1)",
            (reserve.lastrowid,),
        )
        await db.execute(
            "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
            "rsvp_status, attended, seat_kind) VALUES (?, ?, ?, 'NO_RSVP', 1, 'FULL_TIME')",
            (LATER_ROUND_ID, DIVISION_ID, LIAM_PROFILE),
        )
        await db.commit()


async def test_a_sanction_posts_each_lineup_it_touches_once(tmp_path):
    """Attendance is on, with its real hook and the real placement service (roles not the
    subject, so granted and revoked by doubles). Liam is owed an autoreserve in Pro, whose old
    lineup 9099 stands in 9098, the channel it was posted in. Alex approves round 3's reports:
    Liam is moved to Pro's Reserve team, and Pro's lineup is posted once, by the review's own
    job, not by the move as well (core spec: "posted once"); one `delete_message` job then
    deletes 9099 from 9098."""
    from leaguebot.attendance.services.hooks.attendance_after_review import AttendanceAfterReview
    from leaguebot.core.services.drivers.lineup_posting import LineupPosted, LineupPoster
    from leaguebot.core.services.drivers.placement_service import PlacementService
    from leaguebot.core.services.drivers.team_role_service import TeamRoleService
    from tests.support.review_league import channel

    posters: list[Any] = []

    def _hook(bot: Any, db_path: str) -> Any:
        roles = TeamRoleService(db_path)
        roles.grant_roles = AsyncMock()
        roles.revoke_roles = AsyncMock()
        poster = LineupPoster(db_path)
        posters.append(poster)
        # Pro has no lineup channel of its own here: the post is stood in for, as one posted.
        poster._refresh_lineup_post = AsyncMock(return_value=LineupPosted(
            message_id=9100, channel_id=9101, previous=9099, previous_channel=9098,
            division_name="Pro", form="text",
        ))
        placement = PlacementService(db_path, roles=roles)
        return AttendanceAfterReview(bot, placement, roles=roles, lineups=poster)

    league = await review_league(tmp_path, attendance=True, attendance_hook=_hook)
    await _liam_owed_an_autoreserve(league)
    # Pro's attendance channel is set, as a missing one now stops the queue at the sheet.
    league.channels[707] = channel(707, league.events)
    league.channels[707].guild = league.guild
    # Pro's old lineup stands in the channel it was posted in.
    league.channels[9098] = channel(9098, league.events)
    league.channels[9098].guild = league.guild
    league.channel(9098).seed(9099, "Pro's lineup")
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO attendance_division_config (division_id, attendance_channel_id) "
            "VALUES (?, ?)",
            (DIVISION_ID, "707"),
        )
        await db.commit()
    set_user(league.bot, MagicMock(id=9000))
    league.bot.user.__str__.return_value = "LeagueBot"

    await _approve(league, staged=[penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert await one(
        league.db_path,
        "SELECT ti.is_reserve FROM driver_season_assignments dsa "
        "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
        "JOIN team_instances ti ON ti.id = ts.team_instance_id "
        "WHERE dsa.driver_profile_id = ?", LIAM_PROFILE,
    ) == 1, "Liam was not moved to the Reserve team"
    [poster] = posters
    posted = [call.args[1] for call in poster._refresh_lineup_post.await_args_list]
    assert posted == [DIVISION_ID]
    deletes = [row for row in await step_rows(league.db_path) if row["name"] == "delete_message"
               and "9099" in (row["payload"] or "")]
    assert len(deletes) == 1
    assert [event for event in league.events if event[1] == 9098] == [("delete", 9098, 9099)]


async def test_a_round_approved_after_a_later_one_counts_in_the_later_round_s_total(tmp_path):
    """Attendance is on, with its real hook and the real placement service. Pro's autoreserve
    threshold is two points and each penalty one. Round 4 is already final and round 5 still to
    run; Liam raced round 3 and round 4 without an RSVP, a point each. Alex approves round 3's
    reports after round 4: round 4's stored total for Liam counts round 3's point as well as
    its own, two, and so Liam, whom round 3 takes to the limit before the division's last
    round, is moved to Pro's Reserve team."""
    from leaguebot.attendance.services.hooks.attendance_after_review import AttendanceAfterReview
    from leaguebot.core.services.drivers.lineup_posting import LineupPosted, LineupPoster
    from leaguebot.core.services.drivers.placement_service import PlacementService
    from leaguebot.core.services.drivers.team_role_service import TeamRoleService
    from tests.support.review_league import channel

    def _hook(bot: Any, db_path: str) -> Any:
        roles = TeamRoleService(db_path)
        roles.grant_roles = AsyncMock()
        roles.revoke_roles = AsyncMock()
        poster = LineupPoster(db_path)
        poster._refresh_lineup_post = AsyncMock(return_value=LineupPosted(
            message_id=9100, channel_id=9101, previous=None, previous_channel=None,
            division_name="Pro", form="text",
        ))
        placement = PlacementService(db_path, roles=roles)
        return AttendanceAfterReview(bot, placement, roles=roles, lineups=poster)

    league = await review_league(tmp_path, attendance=True, attendance_hook=_hook)
    await _liam_owed_an_autoreserve(league)
    league.channels[707] = channel(707, league.events)
    league.channels[707].guild = league.guild
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE attendance_config SET autoreserve_threshold = 2")
        await db.execute(
            "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
            "rsvp_status, attended, seat_kind) VALUES (?, ?, ?, 'NO_RSVP', 1, 'FULL_TIME')",
            (ROUND_ID, DIVISION_ID, LIAM_PROFILE),
        )
        await db.execute(
            "INSERT INTO attendance_division_config (division_id, attendance_channel_id) "
            "VALUES (?, ?)",
            (DIVISION_ID, "707"),
        )
        await db.commit()
    set_user(league.bot, MagicMock(id=9000))
    league.bot.user.__str__.return_value = "LeagueBot"

    await _approve(league, staged=[penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert await one(
        league.db_path,
        "SELECT total_points_after FROM driver_round_attendance "
        "WHERE round_id = ? AND driver_profile_id = ?", LATER_ROUND_ID, LIAM_PROFILE,
    ) == 2, "round 4's total left out round 3's point"
    assert await one(
        league.db_path,
        "SELECT ti.is_reserve FROM driver_season_assignments dsa "
        "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
        "JOIN team_instances ti ON ti.id = ts.team_instance_id "
        "WHERE dsa.driver_profile_id = ?", LIAM_PROFILE,
    ) == 1, "Liam was not moved to the Reserve team"


@pytest.mark.parametrize("case", [
    "applied",
    "discarded",
])
async def test_an_autosack_s_other_division_has_its_lineup_posted_as_a_job(tmp_path, case):
    """Marco, over the autosack threshold, also sat in division 12 (Am). Once his sack applies, his
    division's and team's roles are taken back by a job of its own, and the review posts the
    lineup of Pro and of Am, each as a job of its own, since the sack itself no longer posts them.
    Where his sack is discarded, nothing changed in either division: no role is changed and
    neither lineup is posted."""
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [
        candidate(MARCO_PROFILE, MARCO, "AUTOSACK", other_divisions=(OTHER_DIVISION_ID,)),
    ]
    if case == "discarded":
        league.attendance.apply_fails = {MARCO_PROFILE: ValueError("Discord refused the sack")}
    await _approve(league)
    await run_queue(league.bot)
    if case == "discarded":
        assert await stopped_at(league) == "apply_sanction"
        await discard_job(league.bot)

    assert await stopped_at(league) is None
    lineups = [row for row in await step_rows(league.db_path) if row["name"] == "refresh_lineup"]
    if case == "applied":
        assert league.attendance._calls("refresh_lineup") == [
            ("refresh_lineup", DIVISION_ID), ("refresh_lineup", OTHER_DIVISION_ID),
        ]
        assert len(lineups) == 2
        assert league.attendance.role_changes == [(MARCO_PROFILE, [5501, 5502], [])]
    else:
        assert league.attendance._calls("refresh_lineup") == []
        assert league.attendance.role_changes == []


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------


async def test_a_second_approval_while_the_first_is_queued_is_refused(tmp_path):
    from leaguebot.results.services.review.review_state import _BEING_APPROVED

    league = await review_league(tmp_path)
    await _approve(league)
    second = await _approve(league)

    assert acknowledgement(second) == _BEING_APPROVED
    assert len(await changes_of(league.db_path, KIND)) == 1


async def test_a_second_approval_while_the_first_is_running_is_refused(tmp_path):
    from leaguebot.results.services.review.review_state import _BEING_APPROVED

    league = await review_league(tmp_path)
    await _approve(league)
    await run_until_done(league, "names")
    second = await _approve(league)

    assert acknowledgement(second) == _BEING_APPROVED
    await run_queue(league.bot)
    assert len(await penalty_records(league.db_path)) == 2


async def test_a_second_approval_while_the_first_is_stopped_is_refused(tmp_path):
    from leaguebot.results.services.review.review_state import _BEING_APPROVED

    league = await review_league(tmp_path)
    with points_fail():
        await _approve(league)
        await run_queue(league.bot)
        assert await stopped_at(league) == "apply"
        second = await _approve(league)

    assert acknowledgement(second) == _BEING_APPROVED
    assert len(await changes_of(league.db_path, KIND)) == 1


async def test_every_review_control_refuses_while_the_approval_is_in_hand(tmp_path):
    from leaguebot.results.services.review.review_state import (
        _BEING_APPROVED,
        PenaltyReviewState,
        _review_moved_on,
    )

    league = await review_league(tmp_path)
    state = PenaltyReviewState(
        round_id=ROUND_ID, division_id=DIVISION_ID, submission_channel_id=SUBMISSION_CHANNEL,
        session_types_present=[SessionType.FEATURE_RACE], db_path=league.db_path,
        bot=league.bot,
        queue=league.bot.change_queue, server_config=league.bot.config_service.get_server_config, router=league.bot.output_router, attendance=attendance_after_review_of(league.db_path), prompt_message_id=PROMPT, round_number=3, division_name="Pro",
    )
    assert await _review_moved_on(state) is None

    with points_fail():
        await _approve(league)
        assert await _review_moved_on(state) == _BEING_APPROVED
        await run_queue(league.bot)
    assert await stopped_at(league) == "apply"
    assert await _review_moved_on(state) == _BEING_APPROVED


async def test_an_approval_of_a_review_moved_on_is_refused_when_it_runs(tmp_path):
    league = await review_league(tmp_path)
    holder = await block_queue(league)
    interaction = await _approve(league)
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE round_submission_channels SET prompt_message_id = 8950")
        await db.commit()

    holder["fail"] = False
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert (await changes_of(league.db_path, KIND))[0]["state"] == "REFUSED"
    assert await penalty_records(league.db_path) == []
    assert await round_status(league.db_path) == "AWAITING_REPORT_VERDICTS"
    assert "replaced by a newer one" in updated_reply(interaction)


@_NOT_IN_WORDS
async def test_a_reply_with_only_pardons_names_them_and_one_with_nothing_staged_says_so(tmp_path):
    """Alex approves round 3's reports with one pardon staged and no penalty: the reply names the
    pardon and counts no penalty. In another league he approves them with nothing staged: the
    reply says so, and the log line says that no penalty was applied and lists no driver
    [RES-LOG-008]."""
    league = await review_league(tmp_path, attendance=True)
    pardoned = await _approve(league, staged=[], pardons=[pardon()])
    await run_queue(league.bot)

    reply = updated_reply(pardoned)
    assert "Round 3's reports are approved (Pro)" in reply
    assert "pardon" in reply.lower()
    assert "0 penalties" not in reply

    (tmp_path / "nothing").mkdir()
    other = await review_league(tmp_path / "nothing")
    nothing = await _approve(other, staged=[])
    await run_queue(other.bot)

    reply = updated_reply(nothing)
    assert "Round 3's reports are approved (Pro)" in reply
    assert "0 penalties" not in reply
    assert "nothing" in reply.lower() or "no penalties" in reply.lower()
    assert _the_line(other) == (
        f"`Alex` (<@{MEMBER_ID}>) | Penalty review approved | Success\n"
        "  round: 3 (Pro)\n"
        "  penalties applied: none"
    )


async def test_an_approval_queued_while_the_division_is_being_amended_is_refused_when_it_runs(
    tmp_path,
):
    league = await review_league(tmp_path)
    holder = await block_queue(league)
    interaction = await _approve(league)
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO round_amend_channels (round_id, channel_id, session_types, created_at, "
            "expires_at) VALUES (?, ?, '[\"FEATURE_RACE\"]', '2026-10-05T11:55:00+00:00', "
            "'2026-10-05T12:25:00+00:00')",
            (LATER_ROUND_ID, AMEND_CHANNEL),
        )
        await db.commit()

    holder["fail"] = False
    await retry_job(league.bot)

    assert (await changes_of(league.db_path, KIND))[0]["state"] == "REFUSED"
    assert await penalty_records(league.db_path) == []
    assert await round_status(league.db_path) == "AWAITING_REPORT_VERDICTS"
    assert "being amended" in updated_reply(interaction)


# ---------------------------------------------------------------------------
# What the manager and the log see
# ---------------------------------------------------------------------------


async def test_the_manager_is_told_the_approval_is_under_way_and_then_its_outcome(tmp_path):
    league = await review_league(tmp_path)
    interaction = await _approve(league)

    first = acknowledgement(interaction)
    assert first.startswith("⏳")
    assert "job #" in first

    await run_queue(league.bot)
    reply = updated_reply(interaction)
    assert "✅ Round 3's reports are approved (Pro): 2 penalties applied." in reply
    assert "appeals review is posted below" in reply


def _the_line(league: ReviewLeague) -> str:
    """The one line logged of the approval, as a league reads it."""
    [line] = [line for line in league.bot.log_channel.sent if "Penalty review approved" in line]
    return as_read(line)


@_NOT_IN_WORDS
async def test_the_approval_s_line_is_in_words(tmp_path):
    """Liam is on pole for round 3, on 3 points, and won its race, Marco second. Alex approves the
    round's reports with 5 seconds staged on Liam and 2 on Marco, which puts Marco first. The one
    log line names Alex, the round and its division; each penalty, with its driver, session,
    sanction, description and justification; then each driver sanctioned, with their championship
    points and, in each session of the round they have a result in, their position and points,
    before and after [RES-LOG-008]. It holds no raw data, code name, field name or stored code
    [RES-LOG-011]."""
    league = await review_league(tmp_path)
    await points_for_the_places(league.db_path)
    await liam_on_pole(league.db_path)
    await _approve(league, staged=[penalty(LIAM), penalty(MARCO, seconds=2)])
    await run_queue(league.bot)

    assert _the_line(league) == (
        f"`Alex` (<@{MEMBER_ID}>) | Penalty review approved | Success\n"
        "  round: 3 (Pro)\n"
        "  penalties applied: 2\n"
        f"    <@{LIAM}> — Race: 5 seconds added\n"
        "      description: Corner cutting\n"
        "      justification: Turn 4, lap 12\n"
        f"    <@{MARCO}> — Race: 2 seconds added\n"
        "      description: Corner cutting\n"
        "      justification: Turn 4, lap 12\n"
        "  drivers sanctioned, before → after:\n"
        f"    <@{LIAM}>: 28 → 21 points in the championship\n"
        "      Qualifying: P1, 3 points → P1, 3 points\n"
        "      Race: P1, 25 points → P2, 18 points\n"
        f"    <@{MARCO}>: 18 → 25 points in the championship\n"
        "      Race: P2, 18 points → P1, 25 points"
    )


def _no_further_action(driver: int) -> StagedPenalty:
    return StagedPenalty(
        driver_user_id=driver, session_type=SessionType.FEATURE_RACE, penalty_type="NFA",
        penalty_seconds=None, description="Contact at Stowe", justification="A racing incident",
    )


@_NOT_IN_WORDS
async def test_a_finding_of_no_further_action_is_counted_apart_and_its_driver_not_listed_as_sanctioned(
    tmp_path,
):
    """Alex approves round 3's reports with 5 seconds staged on Liam and a finding of no further
    action on Marco. The log line counts one penalty applied and one finding of no further action,
    listed with its reasons under its own count, and lists Liam alone among the drivers
    sanctioned [RES-LOG-008, RES-CON-019]."""
    league = await review_league(tmp_path)
    await _approve(league, staged=[penalty(LIAM), _no_further_action(MARCO)])
    await run_queue(league.bot)

    applied, sanctioned = _the_line(league).split("  drivers sanctioned, before → after:\n")
    assert applied.endswith(
        "  penalties applied: 1\n"
        f"    <@{LIAM}> — Race: 5 seconds added\n"
        "      description: Corner cutting\n"
        "      justification: Turn 4, lap 12\n"
        "  findings of no further action: 1\n"
        f"    <@{MARCO}> — Race: No further action\n"
        "      description: Contact at Stowe\n"
        "      justification: A racing incident\n"
    ), applied
    assert f"<@{LIAM}>" in sanctioned and f"<@{MARCO}>" not in sanctioned, sanctioned


@_NOT_IN_WORDS
async def test_an_approval_s_line_names_a_test_driver_by_test_name_beside_the_mention(tmp_path):
    """Liam is a driver test mode created, by the test name Liam Lavoie; Marco is a real one. Alex
    approves round 3's reports with a penalty staged on each. The log line gives Liam's test name
    beside his mention both where the penalty is listed and where the driver sanctioned is, and
    Marco's mention alone [COR-TST-051]."""
    league = await review_league(tmp_path)
    await a_test_driver(league.db_path, LIAM_PROFILE, "Liam Lavoie")
    await _approve(league)
    await run_queue(league.bot)

    line = _the_line(league)
    assert f"    <@{LIAM}> (Liam Lavoie) — Race: 5 seconds added\n" in line, line
    assert f"    <@{LIAM}> (Liam Lavoie): " in line, line
    assert f"    <@{MARCO}> — Race: 5 seconds added\n" in line, line
    assert f"    <@{MARCO}>: " in line, line


# ---------------------------------------------------------------------------
# What the audit keeps (#1149)
# ---------------------------------------------------------------------------


def _real_attendance(bot: Any, _db_path: str) -> Any:
    """Attendance's own hook, whose save of the approval writes the pardons in earnest."""
    return AttendanceAfterReview(bot, None)


async def _marco_never_answered(league: ReviewLeague) -> None:
    """Marco's attendance record of round 3, the one `pardon` is staged against: no answer to the
    check-in."""
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO driver_round_attendance (id, round_id, division_id, driver_profile_id, "
            "rsvp_status, attended, seat_kind) VALUES (41, ?, ?, ?, 'NO_RSVP', 1, 'FULL_TIME')",
            (ROUND_ID, DIVISION_ID, MARCO_PROFILE),
        )
        await db.commit()


def _holds(kept: dict[str, Any], **expected: Any) -> bool:
    """*kept*, a record of the audit, holds each of *expected*, an account read as text."""
    return all(str(kept[key]) == str(value) for key, value in expected.items())


@_NOT_AUDITED
async def test_the_reports_approval_is_audited(tmp_path):
    """Attendance is on. Alex approves round 3's reports with 5 seconds staged on Liam, the winner,
    a finding of no further action on Marco, and a pardon for Marco's unanswered check-in, granted
    by a manager (77). As soon as the save that applies them is made, the audit holds one entry
    for it, by Alex, in Pro: the round and its state before and after; each decision with its
    driver, session, sanction, description and justification, and that Alex gave it and when; the
    pardon, with its driver, justification and who granted it; and Liam alone, as the one driver
    sanctioned, first on 25 points before and second on 18 after [RES-LOG-012, RES-LOG-013]."""
    league = await review_league(tmp_path, attendance=True, attendance_hook=_real_attendance)
    await points_for_the_places(league.db_path)
    await _marco_never_answered(league)
    await _approve(league, staged=[penalty(LIAM), _no_further_action(MARCO)], pardons=[pardon()])
    await run_until_done(league, "apply")

    [entry] = await audited(league.db_path, "PENALTY_REVIEW_APPROVED")
    assert (entry["actor_id"], entry["division_id"]) == (MEMBER_ID, DIVISION_ID)
    assert "Alex" in entry["actor_name"]
    old, new = entry["old_value"], entry["new_value"]
    assert _holds(new, round_id=ROUND_ID, round_number=3)
    assert (old["status"], new["status"]) == ("AWAITING_REPORT_VERDICTS", "AWAITING_APPEAL_VERDICTS")
    given, cleared = new["decisions"]
    assert _holds(
        given, driver_user_id=LIAM, session_type="FEATURE_RACE", penalty_type="TIME",
        penalty_seconds=5, description="Corner cutting", justification="Turn 4, lap 12",
        decided_by=MEMBER_ID, decided_at=NOW.isoformat(),
    ), given
    assert _holds(
        cleared, driver_user_id=MARCO, session_type="FEATURE_RACE", penalty_type="NFA",
        description="Contact at Stowe", justification="A racing incident", decided_by=MEMBER_ID,
    ), cleared
    [granted] = new["pardons"]
    assert _holds(
        granted, discord_user_id=MARCO, pardon_type="NO_RSVP",
        justification="Told us in advance", granted_by=77,
    ), granted
    for drivers, position, points in (
        (old["affected_drivers"], 1, 25), (new["affected_drivers"], 2, 18),
    ):
        [liam] = drivers
        assert _holds(liam, driver_user_id=LIAM, total_points=points), liam
        [race] = liam["sessions"]
        assert _holds(race, session_type="FEATURE_RACE", finishing_position=position,
                      session_points=points), race


@_NOT_AUDITED
async def test_pardons_not_written_with_attendance_off_are_not_audited(tmp_path):
    """A pardon for Marco was staged while attendance was on, and attendance has since been
    switched off. Alex approves round 3's reports with that pardon and no penalty: the pardon is
    not written, and the audit's one entry holds no pardon and no decision."""
    league = await review_league(tmp_path, attendance=False, attendance_hook=_real_attendance)
    await _marco_never_answered(league)
    await _approve(league, staged=[], pardons=[pardon()])
    await run_until_done(league, "apply")

    assert await one(league.db_path, "SELECT COUNT(*) FROM attendance_pardons") == 0
    [entry] = await audited(league.db_path, "PENALTY_REVIEW_APPROVED")
    assert entry["new_value"]["decisions"] == []
    assert entry["new_value"]["pardons"] == []


#: The earlier parts of a prompt and of an approval question each too long for one message, the
#: parts carrying the buttons being `PROMPT` and `APPROVAL` (#722).
EARLIER_PROMPT_PART, EARLIER_APPROVAL_PART = 8890, 8891


@pytest.mark.parametrize("split", [
    pytest.param(False, id="one-message-each"),
    pytest.param(True, id="several-parts-each"),
])
async def test_the_prompt_and_approval_message_are_taken_down_after_the_reposts(tmp_path, split):
    """Approving the reports takes the review's prompt and its approval question down, after the
    reposts. Where each was too long for one message and was posted in two parts, the buttons on
    the second, every part of both is taken down (#722), though the press carries only the parts
    with the buttons. Those four parts, posted just now in the round's submission channel, where
    the bot manages messages, are taken down by one `delete_message` job, in one bulk request
    naming the four (#637)."""
    import json

    league = await review_league(tmp_path)
    submission = league.channel(SUBMISSION_CHANNEL)
    prompt, approval = PROMPT, APPROVAL
    if split:
        del submission.messages[PROMPT], submission.messages[APPROVAL]
        earlier_prompt, prompt, earlier_approval, approval = (
            submission.seed(EARLIER_PROMPT_PART, "penalty review, part 1", at=NOW),
            submission.seed(PROMPT, "penalty review", at=NOW),
            submission.seed(EARLIER_APPROVAL_PART, "approve, part 1", at=NOW),
            submission.seed(APPROVAL, "approve these penalties?", at=NOW),
        )
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE round_submission_channels SET prompt_message_id = ?, "
                         "approval_message_id = ?", (prompt, approval))
        if split:
            await db.execute(
                "UPDATE round_submission_channels SET prompt_message_ids = ?, "
                "approval_message_ids = ?",
                (f"[{earlier_prompt}, {prompt}]", f"[{earlier_approval}, {approval}]"),
            )
        await db.commit()
    parts = [prompt, approval]
    if split:
        parts += [earlier_prompt, earlier_approval]
    await _approve(league, prompt=prompt, approval=approval)
    await run_queue(league.bot)

    assert not [part for part in parts if part in submission.messages]
    events = league.events
    posted = events.index(("send", RESULTS_CHANNEL, league.sent_to(RESULTS_CHANNEL)[0]))
    for part in parts:
        assert events.index(("delete", SUBMISSION_CHANNEL, part)) > posted
    if split:
        deletes = [json.loads(row["payload"]) for row in await step_rows(league.db_path)
                   if row["name"] == "delete_message"
                   and json.loads(row["payload"])["channel_id"] == SUBMISSION_CHANNEL]
        assert [sorted(job["message_ids"]) for job in deletes] == [sorted(parts)]
        assert [sorted(call) for call in submission.bulk_calls] == [sorted(parts)]


async def test_the_appeals_prompt_id_is_saved(tmp_path):
    league = await review_league(tmp_path)
    await _approve(league)
    await run_queue(league.bot)

    prompts = appeals_prompts(league)
    assert len(prompts) == 1
    assert await one(
        league.db_path, "SELECT appeals_prompt_message_id FROM round_submission_channels"
    ) == prompts[0]


async def test_attendance_switched_off_before_its_jobs_drops_them(tmp_path):
    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    interaction = await _approve(league)
    await run_until_done(league, "apply")
    assert len(league.attendance._calls("record_on")) == 1

    await league.switch_attendance(False)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert league.attendance._calls("post_sheet") == []
    assert league.attendance._calls("apply_sanction") == []
    assert (await changes_of(league.db_path, KIND))[0]["state"] == "DONE"
    assert "✅" in updated_reply(interaction)


async def test_the_save_awaits_nothing_but_its_connection(tmp_path):
    league = await review_league(tmp_path)
    await _approve(league)
    await run_until_done(league, "names")

    names = [row for row in await step_rows(league.db_path) if row["name"] == "names"][0]
    assert "Liam" in str(names["result"]) and "Marco" in str(names["result"])

    asked = AssertionError("the save asked Discord for a name")
    league.guild.get_member = MagicMock(side_effect=asked)
    league.guild.fetch_member = AsyncMock(side_effect=asked)
    await run_until_done(league, "apply")

    assert await stopped_at(league) is None
    assert len(await penalty_records(league.db_path)) == 2


# ---------------------------------------------------------------------------
# The appeals prompt through the round's lane (#439, slice 6b, C44b)
# ---------------------------------------------------------------------------


async def test_the_appeals_prompt_is_posted_on_the_round_s_lane(tmp_path):
    """Round 3's reports are approved by Alex while Discord refuses the appeals prompt. The
    approval finishes on the league lane, the round moved on to its appeals; round 3's lane, not
    the league's, stops at the appeals prompt's post. Retry on the round's lane posts it, notifying
    nobody, and saves its id."""
    lane = f"channel:{SUBMISSION_CHANNEL}"
    league = await review_league(tmp_path)
    league.channel(SUBMISSION_CHANNEL).fail_when = is_appeals_prompt

    await _approve(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path, "league") is None
    stopped = await stopped_job(league.db_path, lane)
    assert stopped is not None
    [approval] = await changes_of(league.db_path, KIND)
    assert approval["state"] == "DONE"
    assert stopped["change_id"] != approval["id"]
    assert await round_status(league.db_path) == "AWAITING_APPEAL_VERDICTS"
    assert appeals_prompts(league) == []

    league.channel(SUBMISSION_CHANNEL).fail_when = None
    await retry_job(league.bot, lane=lane)

    assert await stopped_job(league.db_path) is None
    [prompt] = appeals_prompts(league)
    sent = [call for call in league.channel(SUBMISSION_CHANNEL).send.await_args_list
            if type(call.kwargs.get("view")).__name__ == "AppealsReviewView"]
    assert len(sent) == 2  # the prompt refused, then the prompt
    assert all(notified(call.kwargs.get("allowed_mentions")) == NOBODY for call in sent)
    assert await one(
        league.db_path, "SELECT appeals_prompt_message_id FROM round_submission_channels"
    ) == prompt


# ---------------------------------------------------------------------------
# Approve waits for the staging (#439, slice 6b, C56a; decision 26)
# ---------------------------------------------------------------------------

async def test_approve_is_refused_while_a_staging_is_in_hand(tmp_path):
    """Round 3's lane is stopped, so the penalty for Liam Alex has just added is still waiting
    to be shown on the prompt. Alex presses Approve on the review: it is refused at the press,
    telling him a change to the review is still being shown and to press Approve once it appears;
    nothing is applied and round 3 still awaits its report verdicts."""
    from tests.results.test_review_stage_change import LANE, _add_penalty, _alex, _state

    league = await review_league(tmp_path)
    await block_queue(league, lane=LANE)
    await _add_penalty(_state(league), _alex(league))

    interaction = await _approve(league)
    await run_queue(league.bot)

    # Refused at the press, so no change of the approval's is saved at all.
    assert await changes_of(league.db_path, KIND) == []
    said = acknowledgement(interaction) + updated_reply(interaction)
    assert "still being shown" in said
    assert await penalty_records(league.db_path) == []
    assert await round_status(league.db_path) == "AWAITING_REPORT_VERDICTS"


async def test_an_approve_on_the_prompt_goes_through_after_a_discarded_withdrawal(tmp_path):
    """Alex staged a penalty after No Penalties / Confirm had posted approval message 8901, so
    the review's state forgot it; Discord refused taking 8901 down and an admin discarded that,
    leaving the row naming 8901. Alex presses Approve on the prompt, which carries no approval
    message: no newer one stands, so it is not refused as replaced, and the reports are approved."""
    league = await review_league(tmp_path)
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE round_submission_channels SET approval_message_id = ?",
                         (APPROVAL,))
        await db.commit()

    interaction = await _approve(league, staged=[], approval=None)
    await run_queue(league.bot)

    [approval] = await changes_of(league.db_path, KIND)
    assert approval["state"] != "REFUSED"
    assert "replaced by a newer one" not in updated_reply(interaction)
    assert await round_status(league.db_path) == "AWAITING_APPEAL_VERDICTS"


async def test_an_approval_whose_message_was_replaced_is_refused_as_it_runs(tmp_path):
    """Alex presses Approve on round 3's approval message 8901 while the league lane is stopped,
    so his approval waits. Before it runs, the review's approval message is replaced (the row now
    names 8960). When the stop clears his approval is refused: nothing applied, round 3 still in
    its report stage, and his answer says why."""
    league = await review_league(tmp_path)
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE round_submission_channels SET approval_message_id = ?",
                         (APPROVAL,))
        await db.commit()
    holder = await block_queue(league)
    interaction = await _approve(league, staged=[], approval=APPROVAL)
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE round_submission_channels SET approval_message_id = 8960")
        await db.commit()

    holder["fail"] = False
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    [approval] = await changes_of(league.db_path, KIND)
    assert approval["state"] == "REFUSED"
    assert await penalty_records(league.db_path) == []
    assert await round_status(league.db_path) == "AWAITING_REPORT_VERDICTS"
    assert updated_reply(interaction) != ""


async def test_a_sanction_card_posted_but_not_recorded_stands_once_after_a_retry(tmp_path):
    """Marco is over the sack line when Alex approves round 3's reports. His sanction's card is
    posted in the verdicts channel, saving that it was posted fails once, as a fault of the
    database would, and the queue stops at the card. Retried, one card stands: the first try's is
    taken down before it is posted again."""
    import dataclasses

    from leaguebot.results.services.review import verdict_announcement_service

    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    recorded = league.attendance.announce_sanction

    async def _announce(round_id: int, division_id: int, owed: dict[str, Any], *,
                        as_text: bool) -> Any:
        await recorded(round_id, division_id, owed, as_text=as_text)
        return await verdict_announcement_service.announce_sanction(
            league.bot, AwaitedHook(), league.db_path, round_id, owed["driver_user_id"],
            "Marco",
            *sanction_card_texts(
                owed["sanction"], f"<@{owed['driver_user_id']}> (Marco)", 10
            ), drawing=league.bot.image_drawing, as_text=as_text,
        )

    league.attendance.announce_sanction = _announce
    queue = league.bot.change_queue
    change_type = queue._type(KIND)
    failed: list[bool] = []

    async def _record_fails_once(db: Any, ctx: Any, result: Any) -> None:
        if not failed:
            failed.append(True)
            raise RuntimeError("disk I/O error")

    queue.register(dataclasses.replace(change_type, steps={
        **change_type.steps,
        "announce_sanction": dataclasses.replace(
            change_type.steps["announce_sanction"], record=_record_fails_once,
        ),
    }))
    _, _, justification = sanction_card_texts("AUTORESERVE", f"<@{MARCO}> (Marco)", 10)

    def cards() -> list[str]:
        return [message.content
                for message in league.channel(VERDICTS_CHANNEL).messages.values()
                if message.content.endswith(justification)]

    await _approve(league)
    await run_queue(league.bot)

    assert await stopped_at(league) == "announce_sanction"
    assert len(cards()) == 1

    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert len(cards()) == 1
