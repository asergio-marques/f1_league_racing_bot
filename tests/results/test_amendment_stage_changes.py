"""Approving an amendment's report stage and its appeals stage through the change queue (#439,
slice 2).

`results/services/round_amendment/amendment_stage_changes.py` carries the two stages of `/results rounds amend`
after its classification stage as changes:

- `results.amendment.reports.approve`: `apply`, one save (the superseded announcements noted, the
  amended sessions' verdict records cleared, the approved reports applied and the points
  recalculated, `round_amend_channels.reports_approved_at` set while the amendment is still
  unclaimed), the take-down of the stage's prompt and approval message, the amendment's appeals
  prompt, and `close`, writing `Amendment's reports approved | Recorded`;
- `results.amendment.appeals.approve`: `names`, then `apply`, one save (the upheld appeals, the
  points, the pardons, the former drivers, the cascade of standings snapshots, the attendance
  recalculation, the release and the amend row's `closed_at`), then the division's replay between
  the batch notices, the superseded announcements' take-downs, the amendment channel's deletion and
  `close`, writing `Round amended`.

Nothing is undone because a stage's job failed: it stops the queue and is retried ("Retry like any
job"). While a stage's job is in hand, stopped included, the amendment neither lapses nor can be
cancelled, and restart recovery leaves it alone; once a league admin discards it, the next sweep
undoes an amendment past its half-hour ("Leave it while stuck").

The league is `tests.support.review_league`'s, round 3 already FINAL and its submission channel
closed, with an amendment of its Feature Race open in its own channel: stage one written (its
snapshot taken) and the report stage's prompt and approval message standing. A stage is asked for
as its Approve control asks it, `bot.change_queue.ask(kind, payload, ...)`, the staged reports,
corrections and pardons carried as plain data (`to_payload`).
"""

from __future__ import annotations

import logging
import re

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, patch

import discord

import pytest

from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.attendance.services.hooks.attendance_after_review import sanction_card_texts
from leaguebot.framework.db.database import get_connection
from leaguebot.results.services.publishing.results_post_service import set_standings_message_id_on
from tests.results.test_appeals_approval_change import _reply_errors, _told
from tests.results.test_report_approval_change import (
    _holds,
    _marco_never_answered,
    _real_attendance,
)
from tests.results.test_review_stage_change import (
    LIAM_NOW,
    TEST_LIAM,
    _logged,
    _name_liam,
    _refusals,
)
from tests.support.change_queue import (
    MEMBER_ID,
    acknowledgement,
    another_manager,
    discard_job,
    http_error,
    member_interaction,
    queued_log_lines,
    reply_lost,
    restart_queue,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
    tier_member,
    updated_reply,
)
from tests.support.season_league import picker_rows, plant_picker
from tests.support.session_posts import record_session_post
from tests.support.review_league import (
    attendance_after_review_of,
    AMEND_CHANNEL,
    DIVISION_ID,
    HEADING,
    LATER_ROUND_ID,
    LIAM,
    LIAM_PROFILE,
    MARCO,
    MARCO_PROFILE,
    NOW,
    OTHER_DIVISION_ID,
    OLD_RESULTS,
    RESULTS_CHANNEL,
    ROUND_ID,
    STANDINGS_CHANNEL,
    VERDICTS_CHANNEL,
    ReviewLeague,
    a_test_driver,
    amend_stage_one,
    as_read,
    audited,
    block_queue,
    candidate,
    changes_of,
    is_appeals_prompt,
    one,
    penalty,
    penalty_records,
    points_fail,
    points_for_the_places,
    race_rows,
    review_league,
    stopped_at,
    verdict_headings,
)


#: Only the half-hour lapse's log line says this: the amendment's stages were not approved in time.
LAPSED = "were not approved in time"

_NOT_IN_WORDS = pytest.mark.xfail(
    strict=True, reason="#1149: the log lines of an amendment are not in words",
)
_NAMES_NO_RESULT = pytest.mark.xfail(
    strict=True, reason="#1149: an amendment's last log line does not name the results it changed",
)
_NOT_AUDITED = pytest.mark.xfail(
    strict=True, reason="#1149: an approved amendment is not audited",
)

REPORTS = "results.amendment.reports.approve"
APPEALS = "results.amendment.appeals.approve"

#: The amendment's half-hour, from "now" as the queue's clock gives it.
DEADLINE = (NOW + timedelta(minutes=30)).isoformat()
#: The report stage's prompt and approval message, and the appeals stage's prompt, in the
#: amendment channel.
AMEND_PROMPT = 8950
AMEND_APPROVAL = 8951
AMEND_APPEALS_PROMPT = 8952
#: The verdict announcement the amendment supersedes, standing in the verdicts channel.
OLD_VERDICT = 8960


async def _amend_league(
    tmp_path: Any, *, deadline: str = DEADLINE, reports_approved: bool = False,
    attendance: bool = False, season_stage: str | None = None, attendance_hook: Any = None,
) -> ReviewLeague:
    """Round 3 of Pro, FINAL, under an amendment of its Feature Race opened by member 77 in the
    amendment channel. Stage one is written (its snapshot taken), the half-hour runs to
    *deadline*, and the report stage's prompt and approval message stand.

    Liam's report from the round's review has been announced as `OLD_VERDICT` in the verdicts
    channel, which the amendment noted for taking down; Marco holds an earlier report of his own.
    Where *reports_approved*, the report stage is already approved: Liam's report written back
    without its announcement, and the appeals stage's prompt standing instead. *attendance_hook*
    is `review_league`'s."""
    league = await review_league(
        tmp_path, attendance=attendance, round_status="FINAL", attendance_hook=attendance_hook,
    )
    superseded = [{"anchor": OLD_VERDICT, "chunks": None, "channel_id": VERDICTS_CHANNEL,
                   "driver_user_id": LIAM}]
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE round_submission_channels SET closed = 1, in_penalty_review = 0"
        )
        await db.execute(
            "INSERT INTO round_amend_channels (round_id, channel_id, session_types, created_at, "
            "pre_amendment_state, expires_at, superseded_announcements, started_by, "
            "reports_approved_at) VALUES (?, ?, '[\"FEATURE_RACE\"]', ?, ?, ?, ?, 77, ?)",
            (ROUND_ID, AMEND_CHANNEL, NOW.isoformat(),
             json.dumps({"sessions": [], "profiles_before": []}), deadline,
             json.dumps(superseded), NOW.isoformat() if reports_approved else None),
        )
        cursor = await db.execute(
            "SELECT driver_user_id, id FROM race_session_results"
        )
        rows = {row["driver_user_id"]: row["id"] for row in await cursor.fetchall()}
        for driver in ((LIAM, MARCO) if reports_approved else (MARCO,)):
            await db.execute(
                "INSERT INTO penalty_records (race_result_id, penalty_type, time_seconds, "
                "description, justification, applied_by, applied_at) "
                "VALUES (?, 'TIME', 5, 'Corner cutting', 'Turn 4, lap 12', '77', ?)",
                (rows[driver], NOW.isoformat()),
            )
        if season_stage is not None:
            await db.execute("UPDATE seasons SET stage = ?", (season_stage,))
        await db.commit()
    amend = league.channel(AMEND_CHANNEL)
    if reports_approved:
        amend.seed(AMEND_APPEALS_PROMPT, "the amendment's appeals")
    else:
        amend.seed(AMEND_PROMPT, "the amendment's reports")
        amend.seed(AMEND_APPROVAL, "approve these reports?")
    league.channel(VERDICTS_CHANNEL).seed(OLD_VERDICT, "Liam: 5 seconds")
    return league


def _manager(league: ReviewLeague, by: Any = None) -> Any:
    """An interaction of the league manager Alex's, or of the member *by*."""
    return member_interaction(
        league.bot, user=by or tier_member("manager", display_name="Alex", name="Alex#0001"),
    )


async def _approve_reports(league: ReviewLeague, *, staged: Any = None, appeals: Any = ()) -> Any:
    """Press Approve on the amendment's report stage as the league manager Alex, with Liam's
    5-second report kept (or *staged*) and the upheld *appeals* the sessions already carry; the
    queue is not yet run. Gives Alex's interaction."""
    staged = [penalty(LIAM)] if staged is None else staged
    interaction = _manager(league)
    await league.bot.change_queue.ask(
        REPORTS,
        {
            "round_id": ROUND_ID,
            "division_id": DIVISION_ID,
            "session_types": ["FEATURE_RACE"],
            "staged": [report.to_payload() for report in staged],
            "appeals": [appeal.to_payload() for appeal in appeals],
            "pardons": [],
            "prompt_message_id": AMEND_PROMPT,
            "approval_message_id": AMEND_APPROVAL,
        },
        interaction=interaction,
        what="✅ Approve on round 3's amendment reports",
    )
    return interaction


async def _approve_appeals(league: ReviewLeague, *, pressed_in: int | None = None,
                           staged: Any = (), by: Any = None) -> Any:
    """Press Approve on the amendment's appeals stage as Alex, or as the member *by*, with no
    correction staged, or *staged*, and no pardon kept; the queue is not yet run. Gives the
    presser's interaction, answered in the interaction channel, or in the channel *pressed_in*
    where given (the amendment channel, as the stage's buttons stand there)."""
    interaction = _manager(league, by)
    if pressed_in is not None:
        interaction.channel_id = pressed_in
    await league.bot.change_queue.ask(
        APPEALS,
        {
            "round_id": ROUND_ID,
            "division_id": DIVISION_ID,
            "session_types": ["FEATURE_RACE"],
            "staged": [correction.to_payload() for correction in staged],
            "pardons": [],
            "appeals_prompt_message_id": AMEND_APPEALS_PROMPT,
        },
        interaction=interaction,
        what="✅ Approve on round 3's amendment appeals",
    )
    return interaction


async def _run_until_done(league: ReviewLeague, kind: str, job: str) -> None:
    """Run the queue one job at a time until *job* of the last change of *kind* is done."""
    for _ in range(40):
        change = (await changes_of(league.db_path, kind))[-1]
        rows = [row for row in await step_rows(league.db_path, change["id"])
                if row["name"] == job]
        if rows and rows[0]["done_at"] is not None:
            return
        await run_queue(league.bot, steps=1)
    raise AssertionError(f"{job} was never done")


async def _amend_row(league: ReviewLeague) -> dict[str, Any] | None:
    async with get_connection(league.db_path) as db:
        row = await (await db.execute(
            "SELECT * FROM round_amend_channels WHERE round_id = ?", (ROUND_ID,)
        )).fetchone()
    return None if row is None else dict(row)


def _amend_appeals_prompts(league: ReviewLeague) -> list[int]:
    return [
        mid for mid, message in league.channel(AMEND_CHANNEL).messages.items()
        if type(message.view).__name__ == "AppealsReviewView"
    ]


def _amend_channel_deleted(league: ReviewLeague) -> bool:
    return ("delete_channel", AMEND_CHANNEL, AMEND_CHANNEL) in league.events


async def _record_drivers(league: ReviewLeague) -> list[int]:
    async with get_connection(league.db_path) as db:
        cursor = await db.execute(
            "SELECT r.driver_user_id FROM penalty_records p "
            "JOIN race_session_results r ON r.id = p.race_result_id ORDER BY r.driver_user_id"
        )
        return [row["driver_user_id"] for row in await cursor.fetchall()]


def _clock(league: ReviewLeague) -> Any:
    return getattr(league.bot, "_change_queue_test_setup").clock


async def _sweep(league: ReviewLeague, *, after: timedelta) -> int:
    from leaguebot.results.services.round_amendment.amendment_writes import sweep_expired_amendments

    asked = await sweep_expired_amendments(league.bot.db_path, queue=league.bot.change_queue, now=NOW + after)
    # The sweep asks the queue for each lapse (#439 6b), which the queue then carries out.
    await run_queue(league.bot)
    return asked


# ---------------------------------------------------------------------------
# The report stage
# ---------------------------------------------------------------------------


async def test_the_report_stage_is_approved_once_across_a_restart(tmp_path):
    league = await _amend_league(tmp_path)
    await _approve_reports(league)
    await _run_until_done(league, REPORTS, "apply")

    await restart_queue(league.bot)
    await run_queue(league.bot)
    again = await _approve_reports(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert (await _amend_row(league))["reports_approved_at"] is not None
    assert await _record_drivers(league) == [LIAM]
    assert (await race_rows(league.db_path))[LIAM]["postrace_time_penalties_ms"] == 5000
    assert len(_amend_appeals_prompts(league)) == 1
    assert "already approved" in acknowledgement(again)


@_NOT_IN_WORDS
async def test_the_report_stage_writes_the_reports_the_manager_approved(tmp_path):
    league = await _amend_league(tmp_path)
    await _approve_reports(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert await _record_drivers(league) == [LIAM]
    assert (await race_rows(league.db_path))[LIAM]["postrace_time_penalties_ms"] == 5000
    assert (await _amend_row(league))["reports_approved_at"] is not None
    assert (await _amend_row(league))["expires_at"] == DEADLINE
    messages = league.channel(AMEND_CHANNEL).messages
    assert AMEND_PROMPT not in messages and AMEND_APPROVAL not in messages
    assert len(_amend_appeals_prompts(league)) == 1
    for published in (RESULTS_CHANNEL, STANDINGS_CHANNEL, VERDICTS_CHANNEL):
        assert league.sent_to(published) == []
    assert "Amendment's reports approved | Recorded" in league.log()


async def test_a_report_stage_whose_points_cannot_be_recalculated_writes_nothing_and_stays_open(
    tmp_path,
):
    league = await _amend_league(tmp_path)
    with points_fail():
        await _approve_reports(league)
        await run_queue(league.bot)

    assert await stopped_at(league) == "apply"
    assert await _record_drivers(league) == [MARCO]
    assert (await race_rows(league.db_path))[LIAM]["postrace_time_penalties_ms"] == 0
    row = await _amend_row(league)
    assert row["reports_approved_at"] is None
    assert row["pre_amendment_state"] is not None
    assert row["expires_at"] == DEADLINE
    assert AMEND_PROMPT in league.channel(AMEND_CHANNEL).messages
    assert not _amend_channel_deleted(league)


async def test_a_discarded_report_stage_apply_leaves_its_prompt_to_approve_again(tmp_path):
    league = await _amend_league(tmp_path)
    with points_fail():
        first = await _approve_reports(league)
        await run_queue(league.bot)
    await discard_job(league.bot)

    messages = league.channel(AMEND_CHANNEL).messages
    assert AMEND_PROMPT in messages and AMEND_APPROVAL in messages
    assert "Approve" in updated_reply(first)

    await _approve_reports(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert (await _amend_row(league))["reports_approved_at"] is not None
    assert AMEND_PROMPT not in league.channel(AMEND_CHANNEL).messages


@_NOT_IN_WORDS
async def test_a_discarded_amendment_appeals_prompt_says_so_in_the_reply(tmp_path):
    """The amendment's appeals prompt is the amendment's lane's, yet Alex's reply to the approval,
    still open to update, hears of its discard; the log channel carries the warning too."""
    league = await _amend_league(tmp_path)
    league.channel(AMEND_CHANNEL).fail_when = is_appeals_prompt
    interaction = await _approve_reports(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "post_appeals_prompt"

    await discard_job(league.bot)

    reply = updated_reply(interaction)
    assert "⚠️" in reply
    assert "appeals" in reply.lower()
    assert "/results rounds amend" in reply
    log = league.log()
    assert "Amendment's reports approved | Incomplete" in log
    line = log[log.index("Amendment's reports approved | Incomplete"):]
    assert "⚠️" in line
    assert "appeals" in line.lower()
    assert "/results rounds amend" in line
    assert _amend_appeals_prompts(league) == []


@_NOT_IN_WORDS
async def test_a_discarded_stage_prompt_is_headed_by_the_stage_it_followed(tmp_path):
    """Round 3's amendment has its corrected results entered, and Discord refuses its report
    stage's prompt, which a league admin discards. The log line that says so is headed "Amended
    results entered | Incomplete", the stage behind it, not the approval of reports nobody has
    been shown, and names round 3 of Pro and `/results rounds amend`. The appeals stage's prompt
    is pinned by test_a_discarded_amendment_appeals_prompt_says_so_in_the_reply."""
    league = await _amend_league(tmp_path)
    league.channel(AMEND_CHANNEL).fail_when = (
        lambda _content, kwargs: type(kwargs.get("view")).__name__ == "PenaltyReviewView"
    )
    await league.bot.change_queue.ask(
        "results.amend.prompt",
        {
            "stage": "reports", "round_id": ROUND_ID, "division_id": DIVISION_ID,
            "channel_id": AMEND_CHANNEL, "session_types": ["FEATURE_RACE"],
            "round_number": 3, "division_name": "Pro",
        },
        interaction=_manager(league),
        what="the stage-two prompt of round 3's amendment",
    )
    await run_queue(league.bot)
    assert await stopped_at(league) == "post_reports_prompt"

    await discard_job(league.bot)

    [line] = [line for line in league.bot.log_channel.sent if "| Incomplete" in line]
    assert as_read(line).startswith(
        f"`Alex` (<@{MEMBER_ID}>) | Amended results entered | Incomplete\n  round: 3 (Pro)\n"
    ), line
    assert "/results rounds amend" in line


async def test_a_stage_prompt_is_posted_on_the_amendment_s_lane(tmp_path):
    """Round 3 is under an amendment in channel 705, its report stage awaiting approval, and
    Discord refuses the amendment's appeals prompt. Alex approves the report stage: the approval
    finishes on the league lane, its stage recorded; the amendment's lane, not the league's, stops
    at the appeals prompt's post. Retry on the amendment's lane posts it, still listing the upheld
    appeal the race already carried, 5 seconds off Liam's time (#946)."""
    lane = f"channel:{AMEND_CHANNEL}"
    league = await _amend_league(tmp_path)
    league.channel(AMEND_CHANNEL).fail_when = is_appeals_prompt

    await _approve_reports(league, appeals=[penalty(LIAM, -5)])
    await run_queue(league.bot)

    assert await stopped_job(league.db_path, "league") is None
    stopped = await stopped_job(league.db_path, lane)
    assert stopped is not None
    [approval] = await changes_of(league.db_path, REPORTS)
    assert approval["state"] == "DONE"
    assert stopped["change_id"] != approval["id"]
    assert (await _amend_row(league))["reports_approved_at"] is not None
    assert _amend_appeals_prompts(league) == []

    league.channel(AMEND_CHANNEL).fail_when = None
    await retry_job(league.bot, lane=lane)

    assert await stopped_job(league.db_path) is None
    [prompt] = _amend_appeals_prompts(league)
    posted = league.channel(AMEND_CHANNEL).messages[prompt]
    assert posted.view.state.staged_appeals == [penalty(LIAM, -5)]


@pytest.mark.parametrize("round_format, is_sprint", [
    pytest.param("NORMAL", False, id="normal"),
    pytest.param("SPRINT", True, id="sprint"),
])
@pytest.mark.parametrize("stage, view", [
    pytest.param("reports", "PenaltyReviewView", id="report-stage"),
    pytest.param("appeals", "AppealsReviewView", id="appeals-stage"),
])
async def test_each_amendment_stage_s_prompt_knows_whether_the_round_is_a_sprint(
    tmp_path, stage, view, round_format, is_sprint,
):
    """Round 3 of Pro, a round of *round_format*, is under an amendment. Its report stage's
    prompt is posted, or Alex approves the report stage and its appeals stage's prompt is posted:
    the review's state behind the prompt's buttons says whether the round is a sprint, which is
    how its sessions are named, "Feature Race" on a sprint round and "Race" on a normal one
    (#720)."""
    league = await _amend_league(tmp_path, attendance=stage == "appeals")
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE rounds SET format = ? WHERE id = ?", (round_format, ROUND_ID))
        await db.commit()
    amend = league.channel(AMEND_CHANNEL)
    standing = set(amend.messages)

    if stage == "reports":
        await league.bot.change_queue.ask(
            "results.amend.prompt",
            {
                "stage": "reports", "round_id": ROUND_ID, "division_id": DIVISION_ID,
                "channel_id": AMEND_CHANNEL, "session_types": ["FEATURE_RACE"],
                "round_number": 3, "division_name": "Pro",
            },
            interaction=_manager(league),
            what="the stage-two prompt of round 3's amendment",
        )
    else:
        await _approve_reports(league)
    await run_queue(league.bot)

    [posted] = [
        amend.messages[mid].view for mid in sorted(set(amend.messages) - standing)
        if type(amend.messages[mid].view).__name__ == view
    ]
    assert posted.state.is_sprint is is_sprint


def _refuses_the_buttons_once() -> Any:
    """A `fail_when` refusing the first post that carries buttons, and no other."""
    refused: list[bool] = []

    def _refuse(_content: Any, kwargs: dict[str, Any]) -> bool:
        if kwargs.get("view") is not None and not refused:
            refused.append(True)
            return True
        return False

    return _refuse


@pytest.mark.parametrize("undeletable", [
    pytest.param(False, id="taken down at once"),
    pytest.param(True, id="Discord will not delete them"),
])
@pytest.mark.parametrize("stage, job", [
    pytest.param("reports", "post_reports_prompt", id="report-stage"),
    pytest.param("appeals", "post_appeals_prompt", id="appeals-stage"),
])
async def test_a_stage_prompt_retried_after_its_last_part_was_refused_leaves_one_whole_prompt(
    tmp_path, stage, job, undeletable,
):
    """An amendment stage's prompt runs to several messages (#722): the report stage's, as Marco
    carries sixty reports; the appeals stage's, as forty drivers are warned of. Discord takes the
    earlier parts and refuses the last, which carries the buttons, so the amendment's lane stops
    at the post. The earlier parts are taken down at once or, where Discord will not delete them,
    by the retry before it posts. Retried, the job posts the whole prompt again, so one whole
    prompt stands, its buttons on its last part."""
    lane = f"channel:{AMEND_CHANNEL}"
    league = await _amend_league(tmp_path, attendance=stage == "appeals")
    amend = league.channel(AMEND_CHANNEL)
    if stage == "reports":
        async with get_connection(league.db_path) as db:
            row = await (await db.execute(
                "SELECT id FROM race_session_results WHERE driver_user_id = ?", (MARCO,)
            )).fetchone()
            for _ in range(60):
                await db.execute(
                    "INSERT INTO penalty_records (race_result_id, penalty_type, time_seconds, "
                    "description, justification, applied_by, applied_at) "
                    "VALUES (?, 'TIME', 5, 'Corner cutting', 'Turn 4, lap 12', '77', ?)",
                    (row["id"], NOW.isoformat()),
                )
            await db.commit()
    else:
        league.attendance.warnings = [
            "**Attendance limits reached on approval (40):**",
            *(
                f"- <@{uid}> (Test Driver {uid} of the Long Display Names) — 7 points, limit 6: "
                "approving moves them to Reserve."
                for uid in range(5001, 5041)
            ),
        ]
    standing = set(amend.messages)
    sent_before = league.sent_to(AMEND_CHANNEL)
    refuses = _refuses_the_buttons_once()

    def _refuse(content: Any, kwargs: dict[str, Any]) -> bool:
        refused = refuses(content, kwargs)
        if refused and undeletable:
            amend.message_delete_fails = http_error(text="Discord is down")
        return refused

    amend.fail_when = _refuse

    if stage == "reports":
        await league.bot.change_queue.ask(
            "results.amend.prompt",
            {
                "stage": "reports", "round_id": ROUND_ID, "division_id": DIVISION_ID,
                "channel_id": AMEND_CHANNEL, "session_types": ["FEATURE_RACE"],
                "round_number": 3, "division_name": "Pro",
            },
            interaction=_manager(league),
            what="the stage-two prompt of round 3's amendment",
        )
    else:
        await _approve_reports(league)
    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path, lane)
    assert stopped is not None and stopped["name"] == job
    first_try = league.sent_to(AMEND_CHANNEL)[len(sent_before):]
    assert first_try, "the first try posted no part before its last was refused"
    assert set(amend.messages) - standing == (set(first_try) if undeletable else set())

    amend.message_delete_fails = None
    await retry_job(league.bot, lane=lane)

    assert await stopped_job(league.db_path, lane) is None
    assert [part for part in first_try if part in amend.messages] == []
    parts = sorted(set(amend.messages) - standing)
    assert len(parts) > 1
    assert [amend.messages[part].view is not None for part in parts] == (
        [False] * (len(parts) - 1) + [True]
    )

async def test_the_amendment_checks_read_the_handed_clock(tmp_path):
    league = await _amend_league(tmp_path, deadline="2099-01-01T00:00:00+00:00")
    _clock(league).now = datetime(2100, 1, 1, tzinfo=timezone.utc)

    interaction = await _approve_reports(league)
    await run_queue(league.bot)

    assert "no longer open" in acknowledgement(interaction)
    assert await _record_drivers(league) == [MARCO]
    assert (await _amend_row(league))["reports_approved_at"] is None


# ---------------------------------------------------------------------------
# A stage stuck on the queue ("Leave it while stuck")
# ---------------------------------------------------------------------------


async def test_a_stopped_report_stage_left_past_its_deadline_is_not_swept_while_in_hand(tmp_path):
    league = await _amend_league(tmp_path)
    with points_fail():
        await _approve_reports(league)
        await run_queue(league.bot)
    assert await stopped_at(league) == "apply"

    assert await _sweep(league, after=timedelta(hours=2)) == 0

    row = await _amend_row(league)
    assert row["pre_amendment_state"] is not None
    assert not _amend_channel_deleted(league)
    assert "put back" not in league.log()


async def test_a_stopped_stage_retried_past_its_deadline_is_approved_but_not_carried_on(tmp_path):
    """The owner ruled (2026-10-05): an amendment's reports approval that lands after the
    amendment's half-hour, stuck on the queue and retried late, keeps the deadline. "The half-hour
    covers both steps and is never extended." The reply says the half-hour has passed, the
    amendment will be undone in the next few minutes, and to run /results rounds amend again,
    never that its appeals stage is posted below.

    The reports are recorded as approved; no appeals prompt is posted, as it could not be
    approved; and the next sweep undoes the amendment. Alex presses Approve ten minutes before
    the half-hour ends and the retry lands a minute after it, so that his reply, which the queue
    updates only for fourteen minutes, is still updated."""
    league = await _amend_league(tmp_path)
    _clock(league).advance(minutes=20)
    with points_fail():
        interaction = await _approve_reports(league)
        await run_queue(league.bot)
    _clock(league).advance(minutes=11)

    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert (await _amend_row(league))["reports_approved_at"] is not None
    assert await _record_drivers(league) == [LIAM]
    assert _amend_appeals_prompts(league) == []
    reply = updated_reply(interaction)
    assert "/results rounds amend" in reply
    assert "posted below" not in reply
    assert re.search(r"half[- ](?:an )?hour", reply.lower()), (
        "the reply does not say the half-hour has passed"
    )
    assert "undone" in reply.lower(), "the reply does not say the amendment will be undone"

    assert await _sweep(league, after=timedelta(hours=2)) == 1

    row = await _amend_row(league)
    assert row is None or row["pre_amendment_state"] is None
    assert _amend_channel_deleted(league)


async def test_a_discarded_stage_past_its_deadline_is_undone_at_the_next_sweep(tmp_path):
    league = await _amend_league(tmp_path)
    with points_fail():
        await _approve_reports(league)
        await run_queue(league.bot)
    _clock(league).advance(hours=2)
    await discard_job(league.bot)

    assert await _sweep(league, after=timedelta(hours=2)) == 1

    row = await _amend_row(league)
    assert row is None or row["pre_amendment_state"] is None
    assert _amend_channel_deleted(league)
    assert "put back" in league.log()



class _Killed(BaseException):
    """The bot's process killed: no handler of the bot's sees it, nothing more is saved."""


async def test_a_lapse_run_again_after_a_stop_tells_the_log_channel_once(tmp_path, monkeypatch):
    """Alex's amendment of round 3 is past its half-hour, and the sweep asks for its lapse. The
    round is put back, then the bot is killed as the queue comes to save the lapse's
    `record_lapse` job: after the job has done its work, before its mark is saved. When the bot
    starts again the queue runs that job again. The log channel is told once that the amendment
    lapsed and the round was put back, counting the lines posted and those still waiting to be."""
    from leaguebot.framework.services.queue.change_queue import ChangeQueue

    league = await _amend_league(tmp_path)
    saving = ChangeQueue._save_result
    killing = {"now": True}

    async def _save_result(self: Any, db: Any, change: Any, row: Any, *args: Any) -> Any:
        if row["name"] == "record_lapse" and killing["now"]:
            killing["now"] = False
            raise _Killed()
        return await saving(self, db, change, row, *args)

    monkeypatch.setattr(ChangeQueue, "_save_result", _save_result)

    with pytest.raises(_Killed):
        await _sweep(league, after=timedelta(hours=2))
    assert not killing["now"], "the lapse never reached its record_lapse job"
    await restart_queue(league.bot)
    await run_queue(league.bot)

    told = "\n".join([league.log(), *await queued_log_lines(league.db_path)])
    assert told.count(LAPSED) == 1
    assert _amend_channel_deleted(league)

@pytest.mark.parametrize("stage", ["reports", "appeals"])
@pytest.mark.parametrize("lapsed", [False, True], ids=["inside", "past"])
async def test_a_discarded_stage_past_its_deadline_names_the_undoing_and_one_before_it_names_approve_again(
    tmp_path, stage, lapsed,
):
    """A stage whose points cannot be recalculated stops the queue at `apply`, and a league admin
    discards it: the report stage's sessions, or the appeals stage's cascade of standings, raise
    as a fault in the bot would. Inside the half-hour, nothing was changed and Alex may press Approve again; past
    it, the next sweep undoes the amendment, so the reply says so and names `/results rounds
    amend` instead. For the past case Alex presses Approve twenty minutes in and the discard lands
    eleven minutes later, so that his reply, which the queue updates for fourteen minutes, is
    still updated."""
    league = await _amend_league(tmp_path, reports_approved=stage == "appeals")
    if lapsed:
        _clock(league).advance(minutes=20)
    fault = points_fail() if stage == "reports" else patch(
        "leaguebot.results.services.round_amendment.amendment_stage_changes.cascade_recompute_from_round_on",
        new=AsyncMock(side_effect=RuntimeError("the standings could not be calculated")),
    )
    with fault:
        if stage == "reports":
            interaction = await _approve_reports(league)
        else:
            interaction = await _approve_appeals(league)
        await run_queue(league.bot)
    assert await stopped_at(league) == "apply"
    if lapsed:
        _clock(league).advance(minutes=11)

    await discard_job(league.bot)

    reply = updated_reply(interaction)
    assert "Nothing was changed" in reply
    if lapsed:
        assert re.search(r"half[- ](?:an )?hour", reply.lower()), (
            "the reply does not say the half-hour has passed"
        )
        assert "undone in the next few minutes" in reply
        assert "/results rounds amend" in reply
        assert "Press Approve" not in reply
    else:
        assert "Press Approve again" in reply
        if stage == "reports":
            assert "before it lapses" in reply
        assert "undone" not in reply.lower()


async def test_recovery_leaves_alone_an_amendment_whose_stage_is_in_hand(tmp_path):
    from leaguebot.results.services.round_amendment.amend_end_changes import (
        recover_orphaned_amend_channels,
    )

    league = await _amend_league(tmp_path)
    await block_queue(league)
    await _approve_reports(league)

    await recover_orphaned_amend_channels(league.bot, queue=league.bot.change_queue)

    row = await _amend_row(league)
    assert row is not None and row["pre_amendment_state"] is not None
    assert not _amend_channel_deleted(league)


# ---------------------------------------------------------------------------
# The appeals stage, which commits the amendment
# ---------------------------------------------------------------------------


@_NOT_IN_WORDS
async def test_a_stop_after_the_last_stage_is_saved_finishes_the_rebuild_on_restart(tmp_path):
    """Round 3's amendment is at its appeals stage, a points-configuration picker of the round
    still recorded in the amendment channel. The stage is approved and the bot stops just after
    its save: the save has already dropped the picker's row. After the restart the rebuild is
    finished: the standings and attendance are rebuilt once, the superseded verdict and results
    come down, the results are posted once, and the amendment channel is deleted."""
    league = await _amend_league(tmp_path, reports_approved=True, attendance=True)
    await plant_picker(league.db_path, ROUND_ID, AMEND_CHANNEL)
    await _approve_appeals(league)
    await _run_until_done(league, APPEALS, "apply")
    assert await picker_rows(league.db_path) == []

    await restart_queue(league.bot)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert await one(
        league.db_path,
        "SELECT COUNT(*) FROM driver_standings_snapshots WHERE round_id = ? AND driver_user_id = ?",
        ROUND_ID, MARCO,
    ) == 1
    assert len(league.attendance._calls("recalculate_on")) == 1
    assert OLD_VERDICT not in league.channel(VERDICTS_CHANNEL).messages
    assert OLD_RESULTS not in league.channel(RESULTS_CHANNEL).messages
    assert len(league.sent_to(RESULTS_CHANNEL)) == 1
    assert _amend_channel_deleted(league)
    assert "Round amended | Success" in league.log()


@_NOT_IN_WORDS
async def test_a_superseded_announcement_stays_where_a_replacement_was_discarded(tmp_path):
    league = await _amend_league(tmp_path, reports_approved=True)
    # The heading goes first and is a job of its own (owner, Gate 2): only Liam's verdict, the
    # replacement of OLD_VERDICT, is refused, picked by its text, since a verdict starts
    # "**Season 1 Pro Round 3 — ..." as the heading does.
    league.channel(VERDICTS_CHANNEL).fail_when = (
        lambda content, _kwargs: f"**Driver**: <@{LIAM}>" in content
    )
    interaction = await _approve_appeals(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "announce_verdict"

    await discard_job(league.bot)

    assert await stopped_at(league) is None
    assert OLD_VERDICT in league.channel(VERDICTS_CHANNEL).messages
    assert f"/{VERDICTS_CHANNEL}/{OLD_VERDICT}" in updated_reply(interaction)
    assert "Round amended | Incomplete" in league.log()


#: A superseded verdict announcement in four chunks: the anchor and its first continuation
#: posted just now, the last two posted in 2015 and so past Discord's bulk delete.
YOUNG_VERDICT, YOUNG_VERDICT_CHUNK, OLD_VERDICT_CHUNK, LAST_VERDICT_CHUNK = 8961, 8962, 8963, 8964


async def test_a_superseded_announcement_s_chunks_are_deleted_together_and_a_discard_links_each_left(
    tmp_path,
):
    """Round 3's amendment is at its appeals stage. Liam's superseded verdict announcement stands
    in the verdicts channel as four chunks: the first two posted just now, the last two in 2015,
    and the bot may manage the channel's messages. Alex approves the appeals stage, and Discord
    refuses to delete the two 2015 chunks. The two young chunks go in one bulk request; the
    queue stops at `take_down_verdict`, the two old chunks standing. Alex presses Discard: the
    reply names a superseded verdict announcement that could not be deleted, linking each of the
    two chunks left and neither chunk deleted."""
    league = await _amend_league(tmp_path, reports_approved=True)
    verdicts = league.channel(VERDICTS_CHANNEL)
    del verdicts.messages[OLD_VERDICT]
    anchor = verdicts.seed(YOUNG_VERDICT, "Liam: 5 seconds", at=NOW)
    young = verdicts.seed(YOUNG_VERDICT_CHUNK, "Liam: 5 seconds, continued", at=NOW)
    old = verdicts.seed(OLD_VERDICT_CHUNK, "Liam: 5 seconds, continued")
    last = verdicts.seed(LAST_VERDICT_CHUNK, "Liam: 5 seconds, continued")
    refused = http_error(discord.Forbidden, status=403, text="Missing Permissions")
    for i in (old, last):
        verdicts.messages[i].delete.side_effect = refused
    superseded = [{"anchor": anchor, "chunks": json.dumps([anchor, young, old, last]),
                   "channel_id": VERDICTS_CHANNEL, "driver_user_id": LIAM}]
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE round_amend_channels SET superseded_announcements = ?",
                         (json.dumps(superseded),))
        await db.commit()
    interaction = await _approve_appeals(league)
    await run_queue(league.bot)

    assert await stopped_at(league) == "take_down_verdict"
    assert [sorted(call) for call in verdicts.bulk_calls] == [sorted([anchor, young])]
    assert {anchor, young}.isdisjoint(verdicts.messages) and {old, last} <= set(verdicts.messages)

    await discard_job(league.bot)

    assert await stopped_at(league) is None
    [line] = [line for line in updated_reply(interaction).splitlines()
              if "superseded verdict announcement could not be deleted" in line]
    assert f"/{VERDICTS_CHANNEL}/{old}" in line and f"/{VERDICTS_CHANNEL}/{last}" in line
    assert f"/{VERDICTS_CHANNEL}/{anchor}" not in line
    assert f"/{VERDICTS_CHANNEL}/{young}" not in line


@_NOT_IN_WORDS
async def test_the_last_stage_s_reposts_are_retried(tmp_path):
    league = await _amend_league(tmp_path, reports_approved=True)
    results = league.channel(RESULTS_CHANNEL)
    results.send_fails = http_error(status=403, text="Missing Access")
    await _approve_appeals(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "post_session_results"
    assert OLD_RESULTS in results.messages

    results.send_fails = None
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert OLD_RESULTS not in results.messages
    assert len(league.sent_to(RESULTS_CHANNEL)) == 1
    assert _amend_channel_deleted(league)
    assert "Round amended | Success" in league.log()


@_NOT_IN_WORDS
async def test_the_amendment_s_outcome_names_what_was_discarded(tmp_path, caplog):
    """Round 3's amendment has its reports approved, and Alex presses Approve on its appeals stage
    in the amendment channel. Discord refuses the results channel's repost, which a league admin
    discards. At the stop the amendment channel still stands, so Alex's reply is updated once, to
    say the approval is stopped. The rest of the rebuild then runs and the amendment channel is
    deleted, and with it the reply, which is not edited again, no error logged for it. The
    interaction channel is told, with a warning, that round 3 of Pro is amended by Alex's approval,
    and to repost the results with `/results rounds sync`."""
    league = await _amend_league(tmp_path, reports_approved=True)
    league.channel(RESULTS_CHANNEL).send_fails = http_error(status=403, text="Missing Access")
    interaction = await _approve_appeals(league, pressed_in=AMEND_CHANNEL)
    with caplog.at_level(logging.INFO):
        await run_queue(league.bot)
        assert await stopped_at(league) == "post_session_results"
        reply_lost(interaction)

        await discard_job(league.bot)

    assert _amend_channel_deleted(league)
    told = _told(league)
    assert told.startswith("⚠️"), told
    assert "Round 3 (Pro)" in told, told
    assert f"approved by <@{MEMBER_ID}>" in told, told
    assert "/results rounds sync" in told, told
    assert interaction.edit_original_response.await_count == 1
    assert re.fullmatch(
        r"❌ .+ is stopped at job #\d+ and will be tried again\.", updated_reply(interaction),
    ), updated_reply(interaction)
    assert _reply_errors(caplog) == []
    assert OLD_RESULTS in league.channel(RESULTS_CHANNEL).messages
    assert "Round amended | Incomplete" in league.log()


async def test_a_discarded_repost_during_pending_completion_names_results_rounds_amend(tmp_path):
    league = await _amend_league(
        tmp_path, reports_approved=True, season_stage="PENDING_COMPLETION",
    )
    league.channel(RESULTS_CHANNEL).send_fails = http_error(status=403, text="Missing Access")
    interaction = await _approve_appeals(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "post_session_results"

    await discard_job(league.bot)

    reply = updated_reply(interaction)
    assert "/results rounds amend" in reply
    assert "/results rounds sync" not in reply


_AMEND_AGAIN = "`/results rounds amend division_name:Pro round_number:3`"
#: Division Am's latest scored round, which a sack reaching it posts Am's sheet again at.
AM_ROUND_ID = 9201


@pytest.mark.parametrize("fails", [
    pytest.param("apply_sanction", id="the-sanction"),
    pytest.param("attendance_sheet", id="the-sheet-after-the-sanctions"),
    pytest.param("other_division_sheet", id="another-division-s-sheet-after-a-sack"),
])
async def test_a_sanction_discarded_during_pending_completion_names_no_attendance_sync(
    tmp_path, fails
):
    """The season is pending completion, attendance on. Round 3's amendment has its reports
    approved, and Alex approves its appeals stage; the rebuild finds Marco owed an autoreserve.
    Discord refuses either his sanction or the sheet posted again after it, and a league admin
    discards it. The reply and the log name what was not done, and name no `/attendance sync`, a
    command refused while the season is pending completion, but re-running the round's amendment
    with the full command, `/results rounds amend division_name:Pro round_number:3`, as for a
    discarded repost.

    Where Marco is sacked instead, the sack reaching division Am, and Am's own sheet, posted again
    at its latest scored round (its round 2), is the one refused, the command named is amending
    that round, `/results rounds amend division_name:Am round_number:2`, which posts Am's sheet
    again: amending Pro's round would not, Marco being sacked already."""
    league = await _amend_league(
        tmp_path, reports_approved=True, attendance=True, season_stage="PENDING_COMPLETION",
    )
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    amend_again = _AMEND_AGAIN
    if fails == "other_division_sheet":
        amend_again = "`/results rounds amend division_name:Am round_number:2`"
        async with get_connection(league.db_path) as db:
            await db.execute(
                "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, "
                "track_name, status) VALUES (?, ?, 2, '2026-01-25T18:00:00+00:00', 'NORMAL', "
                "'Monza', 'FINAL')",
                (AM_ROUND_ID, OTHER_DIVISION_ID),
            )
            await db.commit()
        league.attendance.candidates = [
            candidate(MARCO_PROFILE, MARCO, "AUTOSACK", other_divisions=(OTHER_DIVISION_ID,))
        ]
        scored = league.attendance.latest_scored_round

        async def _am_scored(division_id: int) -> int | None:
            return AM_ROUND_ID if division_id == OTHER_DIVISION_ID else await scored(division_id)

        league.attendance.latest_scored_round = _am_scored
        posted_sheet = league.attendance.post_sheet

        async def _am_sheet_refused(round_id: int, division_id: int, **kwargs: Any) -> Any:
            if division_id == OTHER_DIVISION_ID:
                raise http_error(status=403, text="Missing Access")
            return await posted_sheet(round_id, division_id, **kwargs)

        league.attendance.post_sheet = _am_sheet_refused
        fails = "attendance_sheet"
    elif fails == "apply_sanction":
        league.attendance.apply_fails = {MARCO_PROFILE: http_error(status=403, text="Missing Access")}
    else:
        posted = league.attendance.post_sheet
        tries: list[int] = []

        async def _later_sheet_refused(*args: Any, **kwargs: Any) -> Any:
            tries.append(1)
            if len(tries) > 1:
                raise http_error(status=403, text="Missing Access")
            return await posted(*args, **kwargs)

        league.attendance.post_sheet = _later_sheet_refused
    interaction = await _approve_appeals(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == fails

    await discard_job(league.bot)

    assert await stopped_at(league) is None
    reply = updated_reply(interaction)
    if fails == "apply_sanction":
        assert f"<@{MARCO}>" in reply, reply
    assert "/attendance sync" not in reply, reply
    assert "/attendance sync" not in league.log()
    assert amend_again in reply, reply
    assert amend_again in league.log()


async def test_the_rebuild_goes_in_the_order_a_league_reads_it(tmp_path):
    """[RES-AMD-077] The rebuild announces each round's report verdicts, then its
    appeal verdicts, then posts the attendance sheet and the sanctions, and only then every
    round's results and standings, so that the tables show the seats as the sanctions leave them.
    Round 3's amendment, its reports approved (Liam's and Marco's) and attendance on, with Marco owed
    an autoreserve, has its appeals stage approved by Alex with a 10-second correction for Marco
    upheld: every verdict goes before the sheet, the sheet before Marco's sanction, the sanction
    before Pro's lineup, and all of them before the first results or standings."""
    from leaguebot.results.services.review.penalty_service import StagedPenalty
    from leaguebot.results.models.points_config import SessionType

    league = await _amend_league(tmp_path, reports_approved=True, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    correction = StagedPenalty(
        driver_user_id=MARCO, session_type=SessionType.FEATURE_RACE, penalty_type="TIME",
        penalty_seconds=10, description="Track limits", justification="Appeal upheld, lap 7",
    )
    await league.bot.change_queue.ask(
        APPEALS,
        {
            "round_id": ROUND_ID,
            "division_id": DIVISION_ID,
            "session_types": ["FEATURE_RACE"],
            "staged": [correction.to_payload()],
            "pardons": [],
            "appeals_prompt_message_id": AMEND_APPEALS_PROMPT,
        },
        interaction=_manager(league),
        what="✅ Approve on round 3's amendment appeals",
    )
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    [change] = await changes_of(league.db_path, APPEALS)
    jobs = [row["name"] for row in await step_rows(league.db_path, change["id"])]
    verdicts = [i for i, name in enumerate(jobs) if name == "announce_verdict"]
    sheets = [i for i, name in enumerate(jobs) if name == "attendance_sheet"]
    tables = [i for i, name in enumerate(jobs)
              if name in ("post_session_results", "post_standings")]
    sanction, lineup = jobs.index("apply_sanction"), jobs.index("refresh_lineup")
    assert verdicts and sheets and tables
    assert max(verdicts) < min(sheets) < sanction < lineup < min(tables), jobs
    assert max(sheets) < min(tables), jobs
    channel = league.channel(VERDICTS_CHANNEL)
    said = [channel.messages[mid].content or "" for mid in league.sent_to(VERDICTS_CHANNEL)]
    reports = [i for i, text in enumerate(said) if "Corner cutting" in text]
    appeals = [i for i, text in enumerate(said) if "Track limits" in text]
    assert len(reports) == 2 and len(appeals) == 1
    assert max(reports) < min(appeals)


#: The words of the one render notice round 3's rebuilt Feature Race picture is drawn with.
SESSION_NOTICE = "Font7 was unavailable, so a substitute was drawn"


async def test_the_amendment_s_outcome_names_the_session_picture_drawn_with_notices(
    tmp_path, caplog,
):
    """Images on and the results picture's template sound: round 3's amendment has its reports
    approved, and the league manager Alex presses Approve on its appeals stage in the amendment
    channel. The rebuild's Feature Race picture draws as a PNG with one font substituted. The
    notice reaches the log channel once, in a block opening with Alex and the press ("| ✅ Approve
    on round 3's amendment appeals |"), then "Image render notices — <picture>:" and the notice
    grouped beneath "Font substituted", naming its field. The amendment channel is deleted, and
    with it the reply, which is never edited, no error logged for it: the interaction channel is
    told round 3 of Pro is amended, Alex named, and the channels rebuilt, and the line ends in one
    "Image notices" section listing the picture under the name its log line gives it, linked to
    the log channel's message holding it, and the notice beneath, once (owner decision
    2026-11-24; [IMG-PST-025], #550; issues #635, #705)."""
    from leaguebot.image.models.image_module import RenderNotice
    from tests.results.test_rounds_sync_change import _results_drawn

    league = await _amend_league(tmp_path, reports_approved=True)
    stack, render = _results_drawn(league, tmp_path)
    render.return_value.notices = [RenderNotice(
        image_type="results_race_template", notice_kind="FONT_SUBSTITUTED",
        field_id="driver_name_1", detail=SESSION_NOTICE,
    )]
    with stack, caplog.at_level(logging.INFO):
        interaction = await _approve_appeals(league, pressed_in=AMEND_CHANNEL)
        reply_lost(interaction)
        await run_queue(league.bot)

    held = [(n, line) for n, line in enumerate(league.bot.log_channel.sent, 1)
            if SESSION_NOTICE in line]
    assert len(held) == 1, league.bot.log_channel.sent
    assert await stopped_at(league) is None
    assert _amend_channel_deleted(league)
    assert interaction.edit_original_response.await_count == 0
    assert _reply_errors(caplog) == []
    told = _told(league)
    assert told.startswith(
        f"✅ Round 3 (Pro) is amended: its appeals stage was approved by <@{MEMBER_ID}>, and the "
        "division's channels are rebuilt in round order."
    ), told
    assert told.count("⚠️ **Image notices**") == 1, told
    n, line = held[0]
    opening = (f"`Alex` (`<@{MEMBER_ID}>`) | ✅ Approve on round 3's amendment appeals | "
               "Image render notices — ")
    assert line.startswith(opening), line
    label, grouped = line.removeprefix(opening).split(":\n", 1)
    assert grouped.splitlines()[:2] == [
        "Font substituted",
        f"- `driver_name_1` — {SESSION_NOTICE}",
    ], line
    assert f"**{label.replace('**', '')}** ([see them in the log](https://discord.test/{n}))" in told, told
    assert told.count(SESSION_NOTICE) == 1, told


# ---------------------------------------------------------------------------
# What the rebuild posts again, and what it leaves alone
# ---------------------------------------------------------------------------

#: Round 2 at Bahrain, before the amended round; round 5 at Monza, cancelled; round 7 at Suzuka,
#: after round 4 but stored before it (a lower id).
EARLIER_ROUND_ID = 19
CANCELLED_ROUND_ID = 23
LAST_ROUND_ID = 18
#: What each of those rounds, and round 4, has standing in the results, standings and verdicts
#: channels.
OLD_ROUND_RESULTS = {EARLIER_ROUND_ID: 8970, LATER_ROUND_ID: 8971, CANCELLED_ROUND_ID: 8972,
                     LAST_ROUND_ID: 8973}
OLD_ROUND_STANDINGS = {EARLIER_ROUND_ID: 8974, LATER_ROUND_ID: 8975, LAST_ROUND_ID: 8976}
EARLIER_VERDICT = 8977
CANCELLED_VERDICT = 8978
LATER_REPORT = 8979
LATER_APPEAL = 8980
#: The banner heading round 3's verdicts, and round 4's.
OLD_BANNER = 8981
LATER_BANNER = 8982


async def _seed_round(
    league: ReviewLeague, round_id: int, number: int, track: str, *, status: str = "FINAL",
) -> dict[int, int]:
    """Round *number* of Pro at *track* (round 4 is already there), its Feature Race with Liam
    first and Marco second, its results posted, and, where it is not cancelled, its standings
    posted. A cancelled round's session is cancelled with it. Gives each driver's result id."""
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT OR IGNORE INTO rounds (id, division_id, round_number, scheduled_at, format, "
            "track_name, status) VALUES (?, ?, ?, '2026-02-01T18:00:00+00:00', 'NORMAL', ?, ?)",
            (round_id, DIVISION_ID, number, track, status),
        )
        session = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status, "
            "config_name) VALUES (?, ?, 'FEATURE_RACE', ?, 'Standard')",
            (round_id, DIVISION_ID, "CANCELLED" if status == "CANCELLED" else "ACTIVE"),
        )
        await record_session_post(
            db, round_id, DIVISION_ID, "FEATURE_RACE", OLD_ROUND_RESULTS[round_id],
            message_ids=[OLD_ROUND_RESULTS[round_id]],
        )
        results: dict[int, int] = {}
        for position, driver in enumerate((LIAM, MARCO), start=1):
            cursor = await db.execute(
                "INSERT INTO race_session_results (session_result_id, driver_user_id, "
                "team_instance_id, finishing_position, outcome, base_time_ms, points_awarded) "
                "VALUES (?, ?, 3001, ?, 'CLASSIFIED', ?, ?)",
                (session.lastrowid, driver, position, 3_600_000 + position * 1000,
                 25 if position == 1 else 18),
            )
            results[driver] = int(cursor.lastrowid or 0)
        if round_id in OLD_ROUND_STANDINGS:
            await db.execute(
                "DELETE FROM driver_standings_snapshots WHERE round_id = ?", (round_id,)
            )
            await db.execute(
                "INSERT INTO driver_standings_snapshots (round_id, division_id, driver_user_id, "
                "standing_position, total_points) VALUES (?, ?, ?, 1, 25)",
                (round_id, DIVISION_ID, LIAM),
            )
            await set_standings_message_id_on(
                db, DIVISION_ID, round_id, OLD_ROUND_STANDINGS[round_id],
                message_ids=json.dumps([OLD_ROUND_STANDINGS[round_id]]),
            )
        await db.commit()
    league.channel(RESULTS_CHANNEL).seed(OLD_ROUND_RESULTS[round_id], f"round {number} results")
    if round_id in OLD_ROUND_STANDINGS:
        league.channel(STANDINGS_CHANNEL).seed(
            OLD_ROUND_STANDINGS[round_id], f"round {number} standings"
        )
    return results


async def _announced_verdict(
    league: ReviewLeague, result_id: int, anchor: int | None, *, description: str,
    table: str = "penalty_records", justification: str | None = None,
) -> None:
    """A 5-second verdict of *description* on *result_id*, announced as *anchor* in the verdicts
    channel (where one is given): a report in `penalty_records`, or an upheld appeal in
    `appeal_records`.

    *justification* defaults to "Lap 7" for a report and "Appeal upheld" for an appeal. The
    penalty row that upholding an appeal writes beside it is seeded with the appeal's own
    justification, "Appeal upheld": upholding copies the description and the justification into
    both rows, and `penalty_service.reports_only` pairs the two on all six fields, the text
    included, so a row with any other justification is a separate report."""
    async with get_connection(league.db_path) as db:
        if table == "penalty_records":
            await db.execute(
                "INSERT INTO penalty_records (race_result_id, penalty_type, time_seconds, "
                "description, justification, applied_by, applied_at, announcement_message_id, "
                "announcement_message_ids, announcement_channel_id) "
                "VALUES (?, 'TIME', 5, ?, ?, '77', ?, ?, ?, ?)",
                (result_id, description, justification or "Lap 7", NOW.isoformat(), anchor,
                 json.dumps([anchor]) if anchor else None,
                 str(VERDICTS_CHANNEL) if anchor else None),
            )
        else:
            await db.execute(
                "INSERT INTO appeal_records (race_result_id, status, penalty_type, time_seconds, "
                "description, justification, submitted_by, submitted_at, "
                "announcement_message_id, announcement_message_ids, announcement_channel_id) "
                "VALUES (?, 'UPHELD', 'TIME', 5, ?, ?, '78', ?, ?, ?, ?)",
                (result_id, description, justification or "Appeal upheld", NOW.isoformat(),
                 anchor,
                 json.dumps([anchor]) if anchor else None,
                 str(VERDICTS_CHANNEL) if anchor else None),
            )
        await db.commit()
    if anchor is not None:
        league.channel(VERDICTS_CHANNEL).seed(anchor, description)


async def _banner(league: ReviewLeague, round_id: int, message_id: int, *,
                  heads_sanctions: bool = False) -> None:
    """The banner heading *round_id*'s verdicts, standing in the verdicts channel, and heading an
    attendance sanction card too where *heads_sanctions*."""
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO verdict_banner_messages (round_id, channel_id, message_id, posted_at, "
            "heads_sanctions) VALUES (?, ?, ?, ?, ?)",
            (round_id, str(VERDICTS_CHANNEL), str(message_id), NOW.isoformat(),
             int(heads_sanctions)),
        )
        await db.commit()
    league.channel(VERDICTS_CHANNEL).seed(message_id, "a banner")


async def _banners_left(league: ReviewLeague) -> list[int]:
    async with get_connection(league.db_path) as db:
        cursor = await db.execute("SELECT message_id FROM verdict_banner_messages ORDER BY id")
        return [int(row[0]) for row in await cursor.fetchall()]


def _rounds_headed(league: ReviewLeague, cid: int) -> list[int]:
    """The round numbers headed in what the bot posted or edited in channel *cid*, in the order
    it did so, each once."""
    import re

    messages = league.channel(cid).messages
    seen: list[int] = []
    for kind, ch, mid in league.events:
        if ch != cid or kind not in ("send", "edit") or mid not in messages:
            continue
        for number in re.findall(r"Round (\d+)", str(messages[mid].content or "")):
            if int(number) not in seen:
                seen.append(int(number))
    return seen


def _sent_saying(league: ReviewLeague, text: str) -> list[int]:
    channel = league.channel(VERDICTS_CHANNEL)
    return [mid for mid in league.sent_to(VERDICTS_CHANNEL)
            if text in str(getattr(channel.messages.get(mid), "content", "") or "")]


async def test_the_rebuild_reposts_every_round_s_results_and_standings_in_round_order(tmp_path):
    """[RES-AMD-078] Every raced round of the division is reposted, in round order, and not the
    amended round alone, a repost being a new message. Round 2 comes before the
    amended round 3; round 4 and round 7 after it, round 7 stored first; round 5 is cancelled."""
    league = await _amend_league(tmp_path, reports_approved=True)
    await _seed_round(league, EARLIER_ROUND_ID, 2, "Bahrain")
    await _seed_round(league, LATER_ROUND_ID, 4, "Spa")
    await _seed_round(league, CANCELLED_ROUND_ID, 5, "Monza", status="CANCELLED")
    await _seed_round(league, LAST_ROUND_ID, 7, "Suzuka")
    await _approve_appeals(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert _rounds_headed(league, RESULTS_CHANNEL) == [2, 3, 4, 7]
    assert _rounds_headed(league, STANDINGS_CHANNEL) == [2, 3, 4, 7]
    assert OLD_ROUND_RESULTS[CANCELLED_ROUND_ID] in league.channel(RESULTS_CHANNEL).messages


async def test_an_amendment_s_rebuild_with_only_the_latest_kept_draws_no_earlier_round_s_standings(
    tmp_path,
):
    """Rounds 2, 3, 4 and 7 of Pro raced, each with its standings standing, round 5 cancelled,
    the league keeping only the latest round's standings (`/results standings keep
    rounds:Only the latest`). Round 3's amendment is approved: every raced round's results are
    posted again in round order, as ever, but of the standings only round 7's, the latest raced
    round's, are posted, and every earlier round's standings come down after it, so that the
    standings channel holds round 7's new table alone."""
    league = await _amend_league(tmp_path, reports_approved=True)
    await _seed_round(league, EARLIER_ROUND_ID, 2, "Bahrain")
    await _seed_round(league, LATER_ROUND_ID, 4, "Spa")
    await _seed_round(league, CANCELLED_ROUND_ID, 5, "Monza", status="CANCELLED")
    await _seed_round(league, LAST_ROUND_ID, 7, "Suzuka")
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO results_module_config (id, module_enabled, standings_kept) "
            "VALUES (1, 1, 'LATEST') ON CONFLICT(id) DO UPDATE SET standings_kept = 'LATEST'"
        )
        await db.commit()
    await _approve_appeals(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert _rounds_headed(league, RESULTS_CHANNEL) == [2, 3, 4, 7]
    [new] = league.sent_to(STANDINGS_CHANNEL)
    assert set(league.channel(STANDINGS_CHANNEL).messages) == {new}
    assert _rounds_headed(league, STANDINGS_CHANNEL) == [7]


async def test_every_verdict_from_the_amended_round_on_is_announced_again_under_its_own_round(
    tmp_path,
):
    """[RES-AMD-079] All of a round's verdicts are announced, in order, and not only those the
    amendment changed, every round from the amended one on. Round 4 holds a
    report for Marco (pit lane speeding) and Liam's upheld appeal (track limits), with the penalty
    row upholding it writes beside it; round 2's verdict for Marco, before the amended round, and
    cancelled round 5's, stand."""
    league = await _amend_league(tmp_path, reports_approved=True)
    earlier = await _seed_round(league, EARLIER_ROUND_ID, 2, "Bahrain")
    later = await _seed_round(league, LATER_ROUND_ID, 4, "Spa")
    cancelled = await _seed_round(league, CANCELLED_ROUND_ID, 5, "Monza", status="CANCELLED")
    await _announced_verdict(league, earlier[MARCO], EARLIER_VERDICT, description="Unsafe rejoin")
    await _announced_verdict(league, cancelled[MARCO], CANCELLED_VERDICT, description="Blocking")
    await _announced_verdict(league, later[MARCO], LATER_REPORT, description="Pit lane speeding")
    await _announced_verdict(league, later[LIAM], LATER_APPEAL, description="Track limits",
                             table="appeal_records")
    await _announced_verdict(league, later[LIAM], None, description="Track limits",
                             justification="Appeal upheld")
    await _approve_appeals(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert _rounds_headed(league, VERDICTS_CHANNEL) == [3, 4]
    [report] = _sent_saying(league, "Pit lane speeding")
    [appeal] = _sent_saying(league, "Track limits")
    said = league.channel(VERDICTS_CHANNEL).messages
    assert "Round 4" in said[report].content and "Round 3" not in said[report].content
    assert league.sent_to(VERDICTS_CHANNEL).index(report) < league.sent_to(
        VERDICTS_CHANNEL).index(appeal)
    # The column is TEXT, the message id written as its string.
    assert int(await one(
        league.db_path, "SELECT announcement_message_id FROM appeal_records"
    )) == appeal, "the upheld appeal was not announced as an appeal"
    assert LATER_REPORT not in said and LATER_APPEAL not in said
    assert EARLIER_VERDICT in said and CANCELLED_VERDICT in said


#: The written heading over a batch of round 4's verdicts, image generation being off.
ROUND_4_HEADING = "**Season 1 Pro Round 4**"


async def test_each_round_s_verdicts_are_announced_again_under_one_heading_of_its_own(tmp_path):
    """[RES-VER-009, RES-VER-007]: one heading is posted for each approval, naming its round, and a
    batch of verdicts is headed however the league is configured. In the rebuild, round 3's
    reports and its upheld correction sit under one heading for round 3, and round 4's report
    under one for round 4. The headings the rebuild posts are new, so the take-down of the
    superseded banners leaves them standing. Round 3's amendment has its reports approved (Liam's
    and Marco's); round 4 holds Marco's announced report; each round has its old banner."""
    from leaguebot.results.models.points_config import SessionType
    from leaguebot.results.services.review.penalty_service import StagedPenalty

    league = await _amend_league(tmp_path, reports_approved=True)
    later = await _seed_round(league, LATER_ROUND_ID, 4, "Spa")
    await _announced_verdict(league, later[MARCO], LATER_REPORT, description="Pit lane speeding")
    await _banner(league, ROUND_ID, OLD_BANNER)
    await _banner(league, LATER_ROUND_ID, LATER_BANNER)
    correction = StagedPenalty(
        driver_user_id=MARCO, session_type=SessionType.FEATURE_RACE, penalty_type="TIME",
        penalty_seconds=10, description="Track limits", justification="Appeal upheld, lap 7",
    )
    await league.bot.change_queue.ask(
        APPEALS,
        {
            "round_id": ROUND_ID,
            "division_id": DIVISION_ID,
            "session_types": ["FEATURE_RACE"],
            "staged": [correction.to_payload()],
            "pardons": [],
            "appeals_prompt_message_id": AMEND_APPEALS_PROMPT,
        },
        interaction=_manager(league),
        what="✅ Approve on round 3's amendment appeals",
    )
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    channel = league.channel(VERDICTS_CHANNEL)
    sent = league.sent_to(VERDICTS_CHANNEL)
    said = [str(channel.messages[mid].content or "") for mid in sent]
    headings = [i for i, text in enumerate(said) if text in (HEADING, ROUND_4_HEADING)]
    assert [said[i] for i in headings] == [HEADING, ROUND_4_HEADING]
    round_3 = [i for i, text in enumerate(said)
               if "Corner cutting" in text or "Track limits" in text]
    [round_4] = [i for i, text in enumerate(said) if "Pit lane speeding" in text]
    assert len(round_3) == 3
    assert headings[0] < min(round_3) and max(round_3) < headings[1] < round_4
    new_headings = [sent[i] for i in headings]
    assert all(mid in channel.messages for mid in new_headings)
    assert OLD_BANNER not in channel.messages and LATER_BANNER not in channel.messages
    assert await _banners_left(league) == new_headings


async def test_a_report_the_same_size_as_an_upheld_appeal_is_announced_as_a_report(tmp_path):
    """[RES-AMD-079] All of a round's verdicts are announced. Round 4 holds
    Liam's upheld appeal (5 seconds, track limits), with the penalty row upholding it writes
    beside it, and a separate 5-second report for Liam (unsafe rejoin), neither yet announced.
    The upheld appeal is announced once, as an appeal; the report of the same size is no copy of
    it, and is announced as a report."""
    league = await _amend_league(tmp_path, reports_approved=True)
    later = await _seed_round(league, LATER_ROUND_ID, 4, "Spa")
    # The report is seeded first, as production writes it (the report stage before the appeals
    # stage), so it holds the lower id: a pairing on the driver, session, type and seconds alone
    # would then claim it rather than the upheld appeal's own row, and this test would fail.
    await _announced_verdict(league, later[LIAM], None, description="Unsafe rejoin")
    await _announced_verdict(league, later[LIAM], None, description="Track limits",
                             table="appeal_records")
    await _announced_verdict(league, later[LIAM], None, description="Track limits",
                             justification="Appeal upheld")
    await _approve_appeals(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    [appeal] = _sent_saying(league, "Track limits")
    [report] = _sent_saying(league, "Unsafe rejoin")
    # The column is TEXT, the message id written as its string.
    assert int(await one(
        league.db_path, "SELECT announcement_message_id FROM appeal_records"
    )) == appeal
    assert int(await one(
        league.db_path,
        "SELECT announcement_message_id FROM penalty_records WHERE description = ?",
        "Unsafe rejoin",
    )) == report


# ---------------------------------------------------------------------------
# The superseded announcements and their banners
# ---------------------------------------------------------------------------


async def test_a_round_s_old_banner_comes_down_once_its_verdicts_are_announced_again(tmp_path):
    """[RES-AMD-081] A round's superseded announcements, and the banner heading them, are
    removed only once every one of that round's replacements has been posted. Round 3's
    old banner heads Liam's old verdict."""
    league = await _amend_league(tmp_path, reports_approved=True)
    await _banner(league, ROUND_ID, OLD_BANNER)
    await _approve_appeals(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    replacements = _sent_saying(league, "Corner cutting")
    assert len(replacements) == 2
    taken_down = league.events.index(("delete", VERDICTS_CHANNEL, OLD_BANNER))
    assert taken_down > max(
        league.events.index(("send", VERDICTS_CHANNEL, mid)) for mid in replacements
    )
    assert OLD_VERDICT not in league.channel(VERDICTS_CHANNEL).messages
    assert OLD_BANNER not in await _banners_left(league)


async def test_a_round_left_with_no_verdict_loses_its_old_announcement_and_banner(tmp_path):
    """[RES-AMD-082] A round left with no verdict has its superseded announcements and their
    banner removed likewise. The report stage approved no report for
    round 3, Liam's old verdict and its banner standing."""
    league = await _amend_league(tmp_path, reports_approved=True)
    async with get_connection(league.db_path) as db:
        await db.execute("DELETE FROM penalty_records")
        await db.commit()
    await _banner(league, ROUND_ID, OLD_BANNER)
    await _approve_appeals(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert _sent_saying(league, "Corner cutting") == []
    assert OLD_VERDICT not in league.channel(VERDICTS_CHANNEL).messages
    assert OLD_BANNER not in league.channel(VERDICTS_CHANNEL).messages
    assert await _banners_left(league) == []


async def test_a_banner_heading_a_sanction_card_is_kept(tmp_path):
    """[RES-AMD-083] A banner that also heads an attendance sanction card is kept, the card
    staying where it is. Round 3's old banner heads Liam's
    old verdict and a sanction card. The rebuild's heading for round 3 is a job of its own (owner,
    Gate 2), recorded as it is posted, so the table holds it beside the kept banner."""
    league = await _amend_league(tmp_path, reports_approved=True)
    await _banner(league, ROUND_ID, OLD_BANNER, heads_sanctions=True)
    await _approve_appeals(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    said = league.channel(VERDICTS_CHANNEL).messages
    assert OLD_VERDICT not in said
    assert OLD_BANNER in said
    [heading] = verdict_headings(league)
    assert heading in said
    assert await _banners_left(league) == [OLD_BANNER, heading]


#: The banner heading round 2's verdicts, before the amended round.
EARLIER_BANNER = 8983


async def test_an_earlier_round_s_banner_is_left_alone(tmp_path):
    """[RES-AMD-079, RES-AMD-080] The verdicts are announced again from the amended round on, so
    only those rounds' superseded announcements and banners come down. Round 2, before the
    amended round 3, has Marco's announced verdict under its own banner; round 3's old banner heads
    Liam's old verdict."""
    league = await _amend_league(tmp_path, reports_approved=True)
    earlier = await _seed_round(league, EARLIER_ROUND_ID, 2, "Bahrain")
    await _announced_verdict(league, earlier[MARCO], EARLIER_VERDICT, description="Unsafe rejoin")
    await _banner(league, EARLIER_ROUND_ID, EARLIER_BANNER)
    await _banner(league, ROUND_ID, OLD_BANNER)
    await _approve_appeals(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    said = league.channel(VERDICTS_CHANNEL).messages
    assert EARLIER_BANNER in said and EARLIER_VERDICT in said
    assert OLD_BANNER not in said
    assert EARLIER_BANNER in await _banners_left(league)
    assert OLD_BANNER not in await _banners_left(league)
    assert _sent_saying(league, "Unsafe rejoin") == []


async def test_a_later_round_s_replacements_do_not_license_the_amended_round_s_take_down(
    tmp_path,
):
    """[RES-AMD-081] A round's superseded announcements come down only once every
    one of *that round's* replacements is posted. Discord refuses round 3's verdict cards, and a
    league admin discards each; round 4's report for Marco is announced again. Each round's heading
    is a job of its own (owner, Gate 2), so round 3's stands over no verdict, and both new
    headings are recorded beside the old banner kept for round 3."""
    league = await _amend_league(tmp_path, reports_approved=True)
    later = await _seed_round(league, LATER_ROUND_ID, 4, "Spa")
    await _announced_verdict(league, later[MARCO], LATER_REPORT, description="Pit lane speeding")
    await _banner(league, ROUND_ID, OLD_BANNER)
    await _banner(league, LATER_ROUND_ID, LATER_BANNER)
    league.channel(VERDICTS_CHANNEL).fail_when = (
        lambda content, _kwargs: "Round 3" in content and "Corner cutting" in content
    )
    await _approve_appeals(league)
    await run_queue(league.bot)
    for _ in range(6):
        if await stopped_at(league) != "announce_verdict":
            break
        await discard_job(league.bot)

    assert await stopped_at(league) is None
    said = league.channel(VERDICTS_CHANNEL).messages
    assert len(_sent_saying(league, "Pit lane speeding")) == 1
    assert LATER_REPORT not in said and LATER_BANNER not in said
    assert OLD_VERDICT in said and OLD_BANNER in said
    [round_3_heading] = verdict_headings(league)
    [round_4_heading] = _sent_saying(league, ROUND_4_HEADING)
    assert round_3_heading in said
    assert _sent_saying(league, "Corner cutting") == []
    assert await _banners_left(league) == [OLD_BANNER, round_3_heading, round_4_heading]


#: Round 5's report for Marco, and the banner heading it.
FIFTH_REPORT = 8984
FIFTH_BANNER = 8985
#: The written heading over a batch of round 5's verdicts or cards, image generation being off.
ROUND_5_HEADING = "**Season 1 Pro Round 5**"


def _cards_posted_for_real(league: ReviewLeague) -> list[int]:
    """Make the double's announcement post the card as the real hook does, through
    `announce_sanction`, at the foot of the verdicts channel beneath the latest banner of the round
    it is handed. Gives the list each such round is appended to as its card is announced."""
    from leaguebot.results.services.review import verdict_announcement_service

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
    return headed_by


async def _heads_sanctions(league: ReviewLeague, banner: int) -> int:
    return await one(
        league.db_path,
        "SELECT heads_sanctions FROM verdict_banner_messages WHERE message_id = ?",
        str(banner),
    )


async def test_an_amendment_that_sanctions_keeps_the_banner_its_card_stands_under(tmp_path):
    """[RES-AMD-084]. A sanction card goes beneath the
    banner the rebuild posts for its round, and the round's old banner comes down. Round 3 is
    amended in a division already at round 5, whose report for Marco stands under round 5's old
    banner. The rebuild carries the totals to round 5, where Marco is over a threshold. It announces
    round 5's report again under a new round 5 heading before it works out the sanctions, so Marco's
    card goes beneath that new heading, which is marked as heading a card and kept; round 5's old
    banner heads no card and comes down with round 3's and the superseded announcements."""
    league = await _amend_league(tmp_path, reports_approved=True, attendance=True)
    await _seed_round(league, LATER_ROUND_ID, 4, "Spa")
    fifth = await _seed_round(league, LAST_ROUND_ID, 5, "Monza")
    await _announced_verdict(league, fifth[MARCO], FIFTH_REPORT, description="Pit lane speeding")
    await _banner(league, ROUND_ID, OLD_BANNER)
    await _banner(league, LAST_ROUND_ID, FIFTH_BANNER)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    headed_by = _cards_posted_for_real(league)
    await _approve_appeals(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert headed_by == [LAST_ROUND_ID]
    sent = league.sent_to(VERDICTS_CHANNEL)
    [heading] = _sent_saying(league, ROUND_5_HEADING)
    [report] = _sent_saying(league, "Pit lane speeding")
    card = sent[-1]
    assert sent.index(heading) < sent.index(report) < sent.index(card)
    assert await _heads_sanctions(league, heading) == 1
    assert heading in await _banners_left(league)
    said = league.channel(VERDICTS_CHANNEL).messages
    for superseded in (FIFTH_BANNER, OLD_BANNER, OLD_VERDICT, FIFTH_REPORT):
        assert superseded not in said
    assert FIFTH_BANNER not in await _banners_left(league)
    assert OLD_BANNER not in await _banners_left(league)


#: An earlier attendance sanction card standing beneath round 5's banner.
FIFTH_CARD = 8986


async def test_a_card_falling_due_at_a_round_the_rebuild_posts_no_banner_for_raises_its_own(
    tmp_path,
):
    """[RES-AMD-084]: after an amendment, a sanction card falling due at a round the
    rebuild posted no banner for raises one of its own, so that it never reads as belonging to an
    earlier round. Round 3 is amended, its reports (Liam's and Marco's) announced again under a new
    round 3 heading. Round 5 is the division's latest round, with no verdict of its own: its old
    banner heads only an earlier sanction card. The rebuild carries the totals to round 5, where
    Marco is now over a threshold. A new round 5 heading is posted after round 3's verdicts, and
    Marco's card goes beneath it; round 5's old banner is kept over its earlier card, so round 5
    shows two banners."""
    league = await _amend_league(tmp_path, reports_approved=True, attendance=True)
    await _seed_round(league, LATER_ROUND_ID, 4, "Spa")
    await _seed_round(league, LAST_ROUND_ID, 5, "Monza")
    await _banner(league, LAST_ROUND_ID, FIFTH_BANNER, heads_sanctions=True)
    league.channel(VERDICTS_CHANNEL).seed(FIFTH_CARD, "an earlier sanction card")
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    headed_by = _cards_posted_for_real(league)
    await _approve_appeals(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert headed_by == [LAST_ROUND_ID]
    sent = league.sent_to(VERDICTS_CHANNEL)
    [round_3_heading] = verdict_headings(league)
    round_3 = _sent_saying(league, "Corner cutting")
    [heading] = _sent_saying(league, ROUND_5_HEADING)
    card = sent[-1]
    assert len(round_3) == 2
    assert (sent.index(round_3_heading) < min(map(sent.index, round_3))
            < max(map(sent.index, round_3)) < sent.index(heading) < sent.index(card))
    assert await _heads_sanctions(league, heading) == 1
    said = league.channel(VERDICTS_CHANNEL).messages
    assert FIFTH_BANNER in said and FIFTH_CARD in said
    assert await _banners_left(league) == [FIFTH_BANNER, round_3_heading, heading]


# ---------------------------------------------------------------------------
# The attendance sheet and the sanctions
# ---------------------------------------------------------------------------


async def test_an_amendment_judges_its_sanctions_at_the_round_it_corrects(tmp_path):
    """[RES-AMD-085] The attendance sheet is reposted once, for the round the running totals
    stand at. Round 4 is final after the amended round 3, so the sheet is
    drawn once, against round 4; who is owed a sanction is asked of attendance for round 3, the
    round the amendment corrects, which attendance judges from (#722). No driver is over a
    threshold."""
    from unittest.mock import AsyncMock

    league = await _amend_league(tmp_path, reports_approved=True, attendance=True)
    sheet = AsyncMock(wraps=league.attendance.post_sheet)
    owed = AsyncMock(wraps=league.attendance.sanction_candidates)
    league.attendance.post_sheet = sheet
    league.attendance.sanction_candidates = owed
    await _approve_appeals(league)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert sheet.await_count == 1
    assert sheet.await_args.args[:2] == (LATER_ROUND_ID, DIVISION_ID)
    assert owed.await_args.args[:2] == (ROUND_ID, DIVISION_ID)


async def test_a_stage_approval_is_refused_while_a_staging_is_in_hand(tmp_path):
    """Round 3 is under an amendment whose report stage is open in the amendment channel, and
    that channel's lane is stopped, so the report for Marco Alex has just added there is still
    waiting to be shown. Alex presses Approve on the report stage: it is refused at the press,
    telling him a change to the review is still being shown, and the stage is not approved."""
    from leaguebot.results.models.points_config import SessionType
    from leaguebot.results.services.review.review_state import PenaltyReviewState
    from tests.results.test_review_stage_change import _add_penalty, _alex

    league = await _amend_league(tmp_path)
    await block_queue(league, lane=f"channel:{AMEND_CHANNEL}")
    state = PenaltyReviewState(
        round_id=ROUND_ID, division_id=DIVISION_ID, submission_channel_id=AMEND_CHANNEL,
        session_types_present=[SessionType.FEATURE_RACE], db_path=league.db_path,
        bot=league.bot,
        queue=league.bot.change_queue, server_config=league.bot.config_service.get_server_config, router=league.bot.output_router, attendance=attendance_after_review_of(league.db_path), prompt_message_id=AMEND_PROMPT, approval_message_id=AMEND_APPROVAL,
        round_number=3, division_name="Pro", is_amendment=True,
    )
    await _add_penalty(state, _alex(league), driver=MARCO)

    interaction = await _approve_reports(league)
    await run_queue(league.bot)

    # Refused at the press, so no change of the approval's is saved at all.
    assert await changes_of(league.db_path, REPORTS) == []
    assert "still being shown" in acknowledgement(interaction) + updated_reply(interaction)
    assert (await _amend_row(league))["reports_approved_at"] is None


@pytest.mark.parametrize("stage, seconds, round_format, session, liam_now", [
    pytest.param("reports", -5, "NORMAL", "Race", f"<@{LIAM}>", id="report-stage"),
    pytest.param("appeals", -10, "SPRINT", "Feature Race", f"<@{LIAM}>",
                 id="appeals-stage-of-a-sprint-round", marks=_NOT_IN_WORDS),
    pytest.param("reports", -5, "NORMAL", "Race", TEST_LIAM, id="test-driver"),
    pytest.param("appeals", -10, "NORMAL", "Race", f"<@{LIAM_NOW}>",
                 id="driver-changed-account", marks=_NOT_IN_WORDS),
])
async def test_a_stage_is_not_approved_while_a_driver_has_more_taken_back_than_penalties(
    tmp_path, stage, seconds, round_format, session, liam_now,
):
    """[RES-AMD-087] Round 3 is under an amendment of its race, in which Liam carries no penalty.
    At the report stage it keeps a -5s report of his, whose penalty in the game the corrected
    classification dropped; at the appeals stage of a sprint round it keeps a -10s correction of
    his, whose +10s report was removed in the report stage, which was approved without it. +5s for
    Marco stands before it on the list. Alex presses Approve: he is refused, told to remove #2, and
    the session as the round names it, and one line in the log channel records it, naming Liam.
    Nothing is saved or posted and the stage stays open on the same deadline. With the entry gone,
    Alex presses Approve again and the stage is approved. Where test mode created Liam, the reply
    and the log line name him by his test name beside his mention ([COR-TST-051]); where he has
    changed account since the round, by the account he uses now."""
    league = await _amend_league(tmp_path)
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE rounds SET format = ? WHERE id = ?", (round_format, ROUND_ID))
        await db.commit()
    marco, liam = penalty(MARCO), penalty(LIAM, seconds)
    if stage == "appeals":
        await _approve_reports(league, staged=[], appeals=[marco, liam])
        await run_queue(league.bot)
        assert (await _amend_row(league))["reports_approved_at"] is not None
    await _name_liam(league, liam_now)
    kind, approve = (REPORTS, _approve_reports) if stage == "reports" else (
        APPEALS, _approve_appeals)
    asked = len(await changes_of(league.db_path, kind))
    row, results, records = (
        await _amend_row(league), await race_rows(league.db_path), await _record_drivers(league),
    )
    events = list(league.events)

    refused = await approve(league, staged=[marco, liam])
    await run_queue(league.bot)

    assert acknowledgement(refused) == (
        f"❌ This stage cannot be approved: {liam_now} has more time taken back than penalties in "
        f"the **{session}**. Remove #2 (**{seconds}s**) first."
    )
    [line] = _refusals(league)
    for named in ("`Alex`", "✅ Approve", _logged(liam_now), "more time taken back than penalties"):
        assert named in line, (named, line)
    assert len(line.splitlines()) == 1
    assert len(await changes_of(league.db_path, kind)) == asked
    assert await _amend_row(league) == row
    assert await race_rows(league.db_path) == results
    assert await _record_drivers(league) == records
    assert await _appeal_rows(league) == []
    assert league.events == events

    await approve(league, staged=[marco])
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    column = "postrace_time_penalties_ms" if stage == "reports" else "appeal_time_penalties_ms"
    assert (await race_rows(league.db_path))[MARCO][column] == 5000
    if stage == "reports":
        assert (await _amend_row(league))["reports_approved_at"] is not None
    else:
        assert "Round amended | Success" in league.log()


#: The earlier part of the amendment's report-stage prompt and of its approval question, each
#: posted in two, the parts carrying the buttons being `AMEND_PROMPT` and `AMEND_APPROVAL` (#722).
EARLIER_AMEND_PROMPT_PART, EARLIER_AMEND_APPROVAL_PART = 8948, 8949


async def test_approving_an_amendment_s_report_stage_takes_its_screens_down_whole(tmp_path):
    """Round 3 is under an amendment whose report stage stands in the amendment channel, Liam's
    5-second report staged, its prompt and its approval question each too long for one message
    and standing in two parts, the buttons on the second (#722), all four posted just now. Alex
    presses Approve on it. The stage is approved, every part of both is taken down, none left
    standing in the channel, by one `delete_message` job in one bulk request naming the four
    (#637), and the appeals stage's prompt is put up. The same press with each in one message is
    pinned by test_the_report_stage_writes_the_reports_the_manager_approved."""
    from leaguebot.results.models.points_config import SessionType
    from leaguebot.results.services.review.penalty_review_views import _ask_reports_approved
    from leaguebot.results.services.review.review_state import PenaltyReviewState

    league = await _amend_league(tmp_path)
    amend = league.channel(AMEND_CHANNEL)
    del amend.messages[AMEND_PROMPT], amend.messages[AMEND_APPROVAL]
    earlier_prompt, prompt, earlier_approval, approval = (
        amend.seed(EARLIER_AMEND_PROMPT_PART, "the amendment's reports, part 1", at=NOW),
        amend.seed(AMEND_PROMPT, "the amendment's reports", at=NOW),
        amend.seed(EARLIER_AMEND_APPROVAL_PART, "approve these reports?, part 1", at=NOW),
        amend.seed(AMEND_APPROVAL, "approve these reports?", at=NOW),
    )
    state = PenaltyReviewState(
        round_id=ROUND_ID, division_id=DIVISION_ID, submission_channel_id=AMEND_CHANNEL,
        session_types_present=[SessionType.FEATURE_RACE], db_path=league.db_path,
        bot=league.bot, queue=league.bot.change_queue,
        server_config=league.bot.config_service.get_server_config,
        router=league.bot.output_router, attendance=attendance_after_review_of(league.db_path),
        staged=[penalty(LIAM)], prompt_message_id=prompt,
        approval_message_id=approval, round_number=3, division_name="Pro",
        is_amendment=True,
    )
    state.prompt_message_ids = [earlier_prompt, prompt]
    state.approval_message_ids = [earlier_approval, approval]
    parts = [prompt, approval, earlier_prompt, earlier_approval]

    await _ask_reports_approved(
        _manager(league), state, queue=league.bot.change_queue,
        what="✅ Approve on round 3's amendment reports",
    )
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert (await _amend_row(league))["reports_approved_at"] is not None
    assert [part for part in parts if part in amend.messages] == []
    assert len(_amend_appeals_prompts(league)) == 1
    deletes = [json.loads(row["payload"]) for row in await step_rows(league.db_path)
               if row["name"] == "delete_message"
               and json.loads(row["payload"])["channel_id"] == AMEND_CHANNEL]
    assert [sorted(job["message_ids"]) for job in deletes] == [sorted(parts)]
    assert [sorted(call) for call in amend.bulk_calls] == [sorted(parts)]


# ---------------------------------------------------------------------------
# The upheld appeals the amended session already carries (#946)
# ---------------------------------------------------------------------------

#: When member 78 upheld Liam's appeal: before the amendment, whose clock gives NOW.
APPEAL_UPHELD_AT = (NOW - timedelta(days=2)).isoformat()


async def _amend_a_session_with_an_appeal(tmp_path: Any) -> tuple[ReviewLeague, Any]:
    """Round 3 under an amendment of its race, which Liam won by a second from Marco on the
    corrected classification. The race carries one report, 5 seconds for Liam, and one upheld
    appeal, 5 seconds off his time, decided by member 78 two days ago; as in production, the
    appeal has a row in `penalty_records` too. The amendment's report stage is put up by its own
    job. Gives the league and the report stage's view."""
    league = await _amend_league(tmp_path)
    async with get_connection(league.db_path) as db:
        await db.execute("DELETE FROM penalty_records")
        liam = (await (await db.execute(
            "SELECT id FROM race_session_results WHERE driver_user_id = ?", (LIAM,)
        )).fetchone())["id"]
        for seconds, description, author, when in (
            (5, "Corner cutting", "77", NOW.isoformat()),
            (-5, "Racing incident", "78", APPEAL_UPHELD_AT),
        ):
            await db.execute(
                "INSERT INTO penalty_records (race_result_id, penalty_type, time_seconds, "
                "description, justification, applied_by, applied_at) "
                "VALUES (?, 'TIME', ?, ?, 'Onboard footage', ?, ?)",
                (liam, seconds, description, author, when),
            )
        await db.execute(
            "INSERT INTO appeal_records (race_result_id, status, penalty_type, time_seconds, "
            "description, justification, submitted_by, submitted_at) "
            "VALUES (?, 'UPHELD', 'TIME', -5, 'Racing incident', 'Onboard footage', '78', ?)",
            (liam, APPEAL_UPHELD_AT),
        )
        await db.commit()
    await league.bot.change_queue.ask(
        "results.amend.prompt",
        {
            "stage": "reports", "round_id": ROUND_ID, "division_id": DIVISION_ID,
            "channel_id": AMEND_CHANNEL, "session_types": ["FEATURE_RACE"],
            "round_number": 3, "division_name": "Pro",
        },
        interaction=_manager(league),
        what="the stage-two prompt of round 3's amendment",
    )
    await run_queue(league.bot)
    [reports] = [message.view for message in league.channel(AMEND_CHANNEL).messages.values()
                 if type(message.view).__name__ == "PenaltyReviewView"]
    return league, reports


async def _appeal_rows(league: ReviewLeague) -> list[tuple[Any, ...]]:
    async with get_connection(league.db_path) as db:
        cursor = await db.execute(
            "SELECT r.driver_user_id, a.time_seconds, a.description, a.justification, "
            "a.submitted_by, a.submitted_at FROM appeal_records a "
            "JOIN race_session_results r ON r.id = a.race_result_id"
        )
        return [tuple(row) for row in await cursor.fetchall()]


async def test_an_upheld_appeal_is_kept_through_both_stages_of_an_amendment(tmp_path):
    """[RES-AMD-048] A stage approved without change leaves the round's decisions exactly as
    they stood. Alex presses Approve on the report stage, then on the appeals stage,
    changing nothing. The appeals stage lists Liam's upheld appeal, and the round keeps it once,
    with its text, its author and its time; his report's 5 seconds and his appeal's both count, so
    he still wins from Marco, whom the report alone would have put ahead."""
    league, reports = await _amend_a_session_with_an_appeal(tmp_path)

    await reports.approve_btn.callback(_manager(league))
    await run_queue(league.bot)

    [prompt] = _amend_appeals_prompts(league)
    message = league.channel(AMEND_CHANNEL).messages[prompt]
    assert "Staged Corrections (1)" in message.content
    assert "**-5s**" in message.content
    assert (await race_rows(league.db_path))[MARCO]["finishing_position"] == 1

    await message.view.approve_btn.callback(_manager(league))
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert await _appeal_rows(league) == [
        (LIAM, -5, "Racing incident", "Onboard footage", "78", APPEAL_UPHELD_AT)
    ]
    rows = await race_rows(league.db_path)
    assert rows[LIAM]["postrace_time_penalties_ms"] == 5000
    assert rows[LIAM]["appeal_time_penalties_ms"] == -5000
    assert [rows[LIAM]["finishing_position"], rows[MARCO]["finishing_position"]] == [1, 2]


async def test_an_appeal_removed_in_the_appeals_stage_is_removed_from_the_round(tmp_path):
    """[RES-AMD-047] A decision removed in the stage is removed from the round. Alex
    approves the report stage, removes Liam's upheld appeal in the appeals stage, presses No
    Changes / Confirm with nothing left staged, and Approve on the question it posts: the round
    holds no appeal, and Liam's report alone counts."""
    league, reports = await _amend_a_session_with_an_appeal(tmp_path)
    await reports.approve_btn.callback(_manager(league))
    await run_queue(league.bot)
    [prompt] = _amend_appeals_prompts(league)
    view = league.channel(AMEND_CHANNEL).messages[prompt].view
    [remove] = [item for item in view.children if item.custom_id == "ar_remove_0"]

    await remove.callback(_manager(league))
    await run_queue(league.bot)
    assert view.state.staged_appeals == []
    [prompt] = _amend_appeals_prompts(league)
    messages = league.channel(AMEND_CHANNEL).messages
    await messages[prompt].view.no_changes_btn.callback(_manager(league))
    await run_queue(league.bot)
    [question] = [message for message in messages.values()
                  if type(message.view).__name__ == "AppealsApprovalView"]
    press = _manager(league)
    press.channel_id = AMEND_CHANNEL
    press.message.id = question.id
    [approve] = [item for item in question.view.children if item.label == "✅ Approve"]
    await approve.callback(press)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert await _appeal_rows(league) == []
    rows = await race_rows(league.db_path)
    assert rows[LIAM]["appeal_time_penalties_ms"] == 0
    assert [rows[LIAM]["finishing_position"], rows[MARCO]["finishing_position"]] == [2, 1]


# ---------------------------------------------------------------------------
# What an approved amendment leaves on record (#1149)
# ---------------------------------------------------------------------------

#: A driver of no result of round 3 until an amendment enters them.
NOAH = 103


async def _race_entered_again(
    league: ReviewLeague, *classification: tuple[int, str], amended_by: int = 77,
) -> None:
    """Stage one of round 3's amendment, written in earnest: the Feature Race entered again by
    *amended_by* under "Standard", its drivers in the order given, each with their time or their
    gap to the first. The race as it stood is kept in the amendment's snapshot."""
    from leaguebot.results.models.points_config import SessionType
    from leaguebot.results.services.round_amendment.amendment_writes import AmendedSession

    rows = [
        {"driver_user_id": driver, "team_instance_id": 3001, "position": position,
         "outcome": "CLASSIFIED", "total_time": time}
        for position, (driver, time) in enumerate(classification, start=1)
    ]
    await amend_stage_one(
        league.db_path, ROUND_ID, DIVISION_ID,
        [AmendedSession(SessionType.FEATURE_RACE, rows, "Standard")], amended_by, league.bot,
        now=NOW,
    )


async def _no_report(league: ReviewLeague) -> None:
    """Round 3 carries no report."""
    async with get_connection(league.db_path) as db:
        await db.execute("DELETE FROM penalty_records")
        await db.commit()


async def _table(league: ReviewLeague, table: str) -> list[dict[str, Any]]:
    """Every row of *table*, whole, oldest first."""
    async with get_connection(league.db_path) as db:
        cursor = await db.execute(f"SELECT * FROM {table} ORDER BY id")
        return [dict(row) for row in await cursor.fetchall()]


async def _amended_line(league: ReviewLeague) -> str:
    """Alex approves the amendment's appeals stage with nothing staged: the one line logged of the
    round amended, as a league reads it."""
    await _approve_appeals(league)
    await run_queue(league.bot)
    assert await stopped_at(league) is None
    [line] = [line for line in league.bot.log_channel.sent if "Round amended" in line]
    return as_read(line)


@_NAMES_NO_RESULT
@pytest.mark.parametrize("classification, changed", [
    pytest.param(
        ((MARCO, "1:00:01.000"), (LIAM, "+1.000")),
        "  results changed, before → after:\n"
        "    Race\n"
        f"      <@{LIAM}> (Liam Lavoie): P1, 1:00:01.000, 25 points → P2, 1:00:02.000, 18 points\n"
        f"      <@{MARCO}>: P2, 1:00:02.000, 18 points → P1, 1:00:01.000, 25 points",
        id="two-swapped",
    ),
    pytest.param(
        ((LIAM, "1:00:01.000"), (NOAH, "+2.000")),
        "  results changed, before → after:\n"
        "    Race\n"
        f"      <@{MARCO}>: P2, 1:00:02.000, 18 points → not in the results\n"
        f"      <@{NOAH}>: not in the results → P2, 1:00:03.000, 18 points",
        id="one-added-and-one-left-out",
    ),
    pytest.param(
        ((LIAM, "1:00:00.500"), (MARCO, "+1.500")),
        "  results changed, before → after:\n"
        "    Race\n"
        f"      <@{LIAM}> (Liam Lavoie): P1, 1:00:01.000, 25 points → P1, 1:00:00.500, 25 points",
        id="a-time-corrected-with-nobody-moved",
    ),
    pytest.param(
        ((LIAM, "1:00:01.000"), (MARCO, "+1.000")), "  results changed: none",
        id="nothing-changed",
    ),
])
async def test_the_round_amended_line_names_each_driver_whose_result_changed(
    tmp_path, classification, changed,
):
    """Round 3's race stood as Liam first, in 1:00:01.000 and on 25 points, and Marco second, a
    second behind and on 18. An amendment entered it again: the two swapped; Marco left out and
    Noah put in his place; Liam's time alone corrected, nobody moved; or the same race. Its reports
    are approved, and Alex approves its appeals with nothing staged. The one log line names Alex,
    the season, the division, the round and the session, that no correction was applied, and then
    each driver whose result changed, in the order the race stood, with their position, time and
    points before and after; one left out or put in reads "not in the results" on the side they
    are missing from, one whose result is the same is not listed, and where none changed the line
    says so [RES-LOG-009]. Liam is a driver test mode created, and his test name stands beside his
    mention; Marco and Noah are real ones, named by their mention alone [COR-TST-051]."""
    league = await _amend_league(tmp_path, reports_approved=True)
    await a_test_driver(league.db_path, LIAM_PROFILE, "Liam Lavoie")
    await points_for_the_places(league.db_path)
    await _no_report(league)
    await _race_entered_again(league, *classification)

    assert await _amended_line(league) == (
        f"`Alex` (<@{MEMBER_ID}>) | Round amended | Success\n"
        "  season: 1, division: Pro\n"
        "  round: 3, sessions: Race\n"
        "  corrections applied: none\n"
        f"{changed}"
    )


@_NAMES_NO_RESULT
async def test_a_driver_who_changed_account_is_no_change(tmp_path):
    """Liam won round 3's race and has changed his Discord account since. An amendment enters the
    same race again, Liam under the account he uses now, and is approved: the log line says that no
    result changed, a change of account alone being no change of result."""
    league = await _amend_league(tmp_path, reports_approved=True)
    await points_for_the_places(league.db_path)
    await _no_report(league)
    await _name_liam(league, f"<@{LIAM_NOW}>")
    await _race_entered_again(league, (LIAM_NOW, "1:00:01.000"), (MARCO, "+1.000"))

    line = await _amended_line(league)

    assert line.endswith("\n  results changed: none"), line


@_NOT_AUDITED
async def test_an_approved_amendment_is_audited_with_the_results_before_and_after(tmp_path):
    """Attendance is on. Round 3's race stood as Liam first and Marco second, Marco carrying a
    5-second report, and Marco a pardon for not answering the check-in. A manager (77) opened an
    amendment that enters the race again with Marco first; Alex approves its reports with 5 seconds
    on Liam in place of Marco's; Sam (78) approves its appeals with those 5 seconds taken back, no
    pardon being kept. As soon as that last save is made, the audit holds one entry for the
    amendment, by Sam, in Pro. Before and after alike it gives the race whole: its state, its points
    configuration, who entered it, every driver's row as the database held it, enough to enter the
    race again, and its reports and appeals, each with its driver, text and author; and the round's
    pardons, Marco's before and none after. The penalties are Marco's report alone before; after,
    his is gone and they are Liam's 5 seconds, by Alex, and the 5 taken back, by Sam, which stand
    under the appeals too. It says who opened the amendment, who approved its reports and when, and
    who approved its appeals [RES-LOG-012, RES-LOG-014]."""
    league = await _amend_league(tmp_path, attendance=True, attendance_hook=_real_attendance)
    await points_for_the_places(league.db_path)
    await _marco_never_answered(league)
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO attendance_pardons (attendance_id, pardon_type, justification, "
            "granted_by, granted_at) VALUES (41, 'NO_RSVP', 'Told us in advance', 77, ?)",
            (NOW.isoformat(),),
        )
        await db.commit()
    stood = await _table(league, "race_session_results")
    await _race_entered_again(league, (MARCO, "1:00:00.000"), (LIAM, "+3.000"))
    await _approve_reports(league, staged=[penalty(LIAM)])
    await run_queue(league.bot)
    await _approve_appeals(league, staged=[penalty(LIAM, -5)], by=another_manager())
    await _run_until_done(league, APPEALS, "apply")

    [entry] = await audited(league.db_path, "ROUND_AMENDED")
    assert (entry["actor_id"], entry["division_id"]) == (78, DIVISION_ID)
    assert "Sam" in entry["actor_name"]
    old, new = entry["old_value"], entry["new_value"]
    assert _holds(
        new, round_id=ROUND_ID, round_number=3, opened_by=77, reports_approved_by=MEMBER_ID,
        reports_approved_at=NOW.isoformat(), appeals_approved_by=78,
    ), new

    [before], [after] = old["sessions"], new["sessions"]
    assert _holds(before, session_type="FEATURE_RACE", status="ACTIVE", config_name="Standard",
                  submitted_by=None, fl_driver_override=None), before
    assert _holds(after, session_type="FEATURE_RACE", status="ACTIVE", config_name="Standard",
                  submitted_by=77, submitted_at=NOW.isoformat()), after
    assert before["drivers"] == stood
    assert after["drivers"] == await _table(league, "race_session_results")
    assert [row["driver_user_id"] for row in before["drivers"]] == [LIAM, MARCO]
    assert [row["driver_user_id"] for row in after["drivers"]] == [MARCO, LIAM]

    [report] = before["penalties"]
    assert _holds(report, driver_user_id=MARCO, penalty_type="TIME", time_seconds=5,
                  description="Corner cutting", justification="Turn 4, lap 12",
                  applied_by=77, applied_at=NOW.isoformat()), report
    assert before["appeals"] == []
    # Marco's report is gone, and the correction is among the penalties as among the appeals: the
    # database records an appeal's correction in both tables.
    [given, corrected] = after["penalties"]
    assert _holds(given, driver_user_id=LIAM, penalty_type="TIME", time_seconds=5,
                  description="Corner cutting", justification="Turn 4, lap 12",
                  applied_by=MEMBER_ID, applied_at=NOW.isoformat()), given
    assert _holds(corrected, driver_user_id=LIAM, penalty_type="TIME", time_seconds=-5,
                  description="Corner cutting", justification="Turn 4, lap 12",
                  applied_by=78, applied_at=NOW.isoformat()), corrected
    [upheld] = after["appeals"]
    assert _holds(upheld, driver_user_id=LIAM, penalty_type="TIME", time_seconds=-5,
                  description="Corner cutting", justification="Turn 4, lap 12",
                  submitted_by=78, submitted_at=NOW.isoformat()), upheld

    [pardoned] = old["pardons"]
    assert _holds(pardoned, discord_user_id=MARCO, pardon_type="NO_RSVP",
                  justification="Told us in advance", granted_by=77), pardoned
    assert new["pardons"] == []


@pytest.mark.parametrize("ending", ["cancelled", "lapsed"])
async def test_an_amendment_not_approved_audits_nothing(tmp_path, ending):
    """Round 3's race is entered again with Marco ahead of Liam, and Alex approves the amendment's
    reports; then he cancels it, or leaves its appeals stage past the half-hour, and the sweep
    ends it. The round is put back, Liam ahead, and the audit holds no entry of a round amended:
    neither the reports' approval, nor the cancellation, nor the lapse writes one [RES-AMD-062,
    RES-AMD-065]."""
    league = await _amend_league(tmp_path)
    await points_for_the_places(league.db_path)
    await _race_entered_again(league, (MARCO, "1:00:01.000"), (LIAM, "+1.000"))
    await _approve_reports(league)
    await run_queue(league.bot)
    row = await _amend_row(league)
    assert row is not None and row["reports_approved_at"] is not None

    if ending == "cancelled":
        await league.bot.change_queue.ask(
            "results.amend.cancel",
            {
                "amend_id": row["id"], "round_id": ROUND_ID, "division_id": DIVISION_ID,
                "channel_id": AMEND_CHANNEL, "round_number": 3, "division_name": "Pro",
            },
            interaction=_manager(league),
            what="Cancel Amendment on round 3's amendment",
        )
        await run_queue(league.bot)
    else:
        assert await _sweep(league, after=timedelta(hours=2)) == 1

    assert await stopped_at(league) is None
    assert (await race_rows(league.db_path))[LIAM]["finishing_position"] == 1
    assert await audited(league.db_path, "ROUND_AMENDED") == []


# ---------------------------------------------------------------------------
# The report stage's pardons come from the builder's hook (#439 slice 8, G4)
# ---------------------------------------------------------------------------


async def test_the_report_stage_offers_the_pardons_the_builder_s_hook_gives(monkeypatch):
    """The amendment's change types are built with an attendance hook. When the job that puts
    round 3's report stage up runs, the review it opens is handed that same hook, so the hook
    says which of the round's pardons the stage may offer; results asks nothing of attendance's
    switch itself [ARC-MOD-020]."""
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from leaguebot.results.services.round_amendment import amendment_stage_changes as stages, amendment_writes
    from leaguebot.results.services.review import review_posting

    hook = MagicMock()
    hook.pardons_to_review = AsyncMock(return_value=[])
    *_, prompt = stages.amendment_stage_changes(
        attendance=hook, drawing=MagicMock(), now=lambda: NOW, queue=MagicMock(),
        config=MagicMock(),
        server_config=AsyncMock(return_value=None),
        router=MagicMock(),
    )
    review = AsyncMock(return_value=SimpleNamespace(prompt_message_id=8990, prompt_message_ids=[8990]))
    monkeypatch.setattr(amendment_writes, "run_amendment_review_stages", review)
    channel = SimpleNamespace(id=AMEND_CHANNEL)
    monkeypatch.setattr(review_posting, "_league_guild", AsyncMock(return_value=MagicMock()))
    monkeypatch.setattr(review_posting, "_channel", lambda *_args: channel)
    # The job reads the round's format on a connection of its own; the stub holds no database.
    monkeypatch.setattr(stages, "get_connection", lambda _path: AsyncMock())
    monkeypatch.setattr(stages, "_round_names", AsyncMock(return_value=(3, "Pro", 1, False)))
    ctx = SimpleNamespace(
        db_path="unused.db", bot=MagicMock(), kept=None,
        step_payload={"channel_id": AMEND_CHANNEL, "round_id": ROUND_ID,
                      "division_id": DIVISION_ID, "round_number": 3,
                      "division_name": "Pro", "session_types": ["FEATURE_RACE"]},
    )

    await prompt.steps[stages.POST_AMENDMENT_REPORTS_PROMPT].run(ctx)

    [call] = review.await_args_list
    assert call.kwargs.get("attendance") is hook
