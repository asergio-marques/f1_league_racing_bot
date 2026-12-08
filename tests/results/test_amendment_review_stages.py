"""Showing a settled round's decisions back to the manager, so they can change them (#345).

Stage two of the amendment replay. The corrected classification has been written and posted as
initial results; what the round *decided* about that classification is reviewed next.

**The decisions are read back out of the database.** They were written when the round was
originally reviewed and nothing has held them in memory since. `load_staged_from_records` turns
the stored rows back into the staged entries the review screens already draw, so the manager
sees round 3's four penalties with a Remove button beside each — and a manager who changes
nothing approves exactly what was there before.

**The state is marked an amendment.** That is what stops approving either screen moving the
round: a first pass sets `AWAITING_APPEAL_VERDICTS`, then `FINAL`, finishes the division and may
wind the season down. An amended round is already FINAL and has been through all of it.

**The amendment channel is the review channel.** `submission_channel_id` names it, which is how
stage three reaches the same place without knowing it is an amendment at all.
"""
from __future__ import annotations

import os
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review.penalty_service import StagedPenalty
from tests.support.change_queue import in_a_job
from tests.support.mentions import NOBODY, notified
from tests.support.teams import seed_team_instances
from tests.support.switches import answer_switch, switch_asked

SEASON_ID = 31
DIVISION_ID = 41
ROUND_ID = 51
CHANNEL_ID = 6001


async def _db(tmp_path, name: str) -> tuple[str, int]:
    db_path = os.path.join(str(tmp_path), f"{name}.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status) "
            "VALUES (?, 3, '2026-01-01', 'ACTIVE')",
            (SEASON_ID,),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (?, ?, 'Pro', 1, 555)",
            (DIVISION_ID, SEASON_ID),
        )
        await seed_team_instances(db, DIVISION_ID, 3001)
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, status) "
            "VALUES (?, ?, 3, '2026-02-01T18:00:00+00:00', 'NORMAL', 'FINAL')",
            (ROUND_ID, DIVISION_ID),
        )
        session = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) "
            "VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE')",
            (ROUND_ID, DIVISION_ID),
        )
        cursor = await db.execute(
            "INSERT INTO race_session_results (session_result_id, driver_user_id, "
            "team_instance_id, finishing_position) VALUES (?, 101, 3001, 1)",
            (session.lastrowid,),
        )
        await db.commit()
        return db_path, cursor.lastrowid


async def _penalty(db_path, result_id, *, justification="Wholly at fault"):
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO penalty_records (race_result_id, penalty_type, time_seconds, "
            "description, justification, applied_by, applied_at) "
            "VALUES (?, 'TIME', 5, 'Contact', ?, '77', '2026-02-02T00:00:00+00:00')",
            (result_id, justification),
        )
        await db.commit()


def _channel():
    channel = MagicMock()
    channel.id = CHANNEL_ID
    sent: list = []

    async def _send(content=None, **kwargs):
        message = MagicMock()
        message.id = 8001 + len(sent)
        sent.append((content, kwargs.get("view")))
        return message

    channel.send = AsyncMock(side_effect=_send)
    channel._sent = sent
    return channel


async def _run(db_path, channel=None, *, attendance=True, **handed_in: Any):
    """Stage two's prompt posted for round 3 of Pro, inside a job: the prompt is a post the
    amendment's stage-two job makes (#439 slice 6b), never one made outside a job. Imported here
    so the file still collects should the function move.

    Attendance is on or off as *attendance* says, in the league's own setting and in the bot's
    module service alike. The function is handed attendance's real hook, over that setting, where
    it takes one (#439 slice 8, G4: the hook says which pardons the review may offer); until it
    does, it reads the switch itself, so the pins below hold either way. Anything in
    *handed_in* is handed to the function by keyword as it stands."""
    import inspect

    from leaguebot.attendance.services.hooks.attendance_after_review import AttendanceAfterReview
    from leaguebot.results.services.round_amendment.amendment_writes import run_amendment_review_stages

    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT OR REPLACE INTO attendance_config (id, module_enabled) VALUES (1, ?)",
            (int(attendance),),
        )
        await db.commit()
    channel = channel or _channel()
    bot = MagicMock()
    bot.add_view = MagicMock()
    bot.db_path = db_path
    answer_switch(bot.module_service, "attendance", attendance)
    handed = (
        {"attendance": AttendanceAfterReview(bot, MagicMock())}
        if "attendance" in inspect.signature(run_amendment_review_stages).parameters else {}
    )
    with in_a_job():
        state = await run_amendment_review_stages(
            db_path, ROUND_ID, DIVISION_ID, channel, bot, bot.change_queue,
            bot.config_service.get_server_config, bot.output_router,
            round_number=3, division_name="Pro",
            session_types=[SessionType.FEATURE_RACE], **handed, **handed_in,
        )
    return state, channel, bot


async def test_the_rounds_existing_reports_are_shown_back(tmp_path):
    """The manager edits what was decided, rather than retyping it from memory."""
    db_path, result_id = await _db(tmp_path, "stage_hydrate")
    await _penalty(db_path, result_id)

    state, _, _ = await _run(db_path)

    assert len(state.staged) == 1
    assert state.staged[0].driver_user_id == 101
    assert state.staged[0].penalty_seconds == 5


async def test_the_justification_comes_back_with_the_report(tmp_path):
    """Approving unchanged has to preserve it; a blank would rewrite the round's record."""
    db_path, result_id = await _db(tmp_path, "stage_justification")
    await _penalty(db_path, result_id, justification="Forced a rival wide at turn four")

    state, _, _ = await _run(db_path)

    assert state.staged[0].justification == "Forced a rival wide at turn four"


async def test_the_state_is_marked_an_amendment(tmp_path):
    """**What stops approving the screens moving a settled round.**

    Without it the report stage would set `AWAITING_APPEAL_VERDICTS` on a FINAL round and the
    appeal stage would finish the division a second time.
    """
    db_path, _ = await _db(tmp_path, "stage_flag")

    state, _, _ = await _run(db_path)

    assert state.is_amendment is True


@pytest.mark.xfail(strict=True, reason="#720: run_amendment_review_stages takes no is_sprint")
@pytest.mark.parametrize("is_sprint", [True, False], ids=["sprint", "normal"])
async def test_the_state_knows_whether_the_round_is_a_sprint(tmp_path, is_sprint):
    """Round 3 of Pro is amended, the stage's prompt posted with the round's format handed in:
    the review's state says whether the round is a sprint, which is how its sessions are named,
    "Feature Race" on a sprint round and "Race" on a normal one (#720)."""
    db_path, _ = await _db(tmp_path, f"stage_sprint_{is_sprint}")

    state, _, _ = await _run(db_path, is_sprint=is_sprint)

    assert state.is_sprint is is_sprint


async def test_the_amendment_channel_is_the_review_channel(tmp_path):
    """Stage three reads `submission_channel_id` and posts there without knowing it differs."""
    db_path, _ = await _db(tmp_path, "stage_channel")

    state, _, _ = await _run(db_path)

    assert state.submission_channel_id == CHANNEL_ID


async def test_the_screen_is_posted_with_its_view(tmp_path):
    """A prompt with no view is a message the manager cannot act on. Stage two's prompt for
    round 3 of Pro is posted with its view, saying it is stage 2 of 3, and notifies nobody."""
    db_path, result_id = await _db(tmp_path, "stage_posted")
    await _penalty(db_path, result_id)

    _, channel, bot = await _run(db_path)

    content, view = channel._sent[0]
    assert view is not None
    assert "Stage 2 of 3" in content
    [sent] = channel.send.await_args_list
    assert notified(sent.kwargs.get("allowed_mentions")) == NOBODY
    bot.add_view.assert_called_once()


async def test_the_prompt_says_that_approving_changes_nothing_by_default(tmp_path):
    """A manager amending a lap time must not fear they are re-deciding the whole round."""
    db_path, _ = await _db(tmp_path, "stage_wording")

    _, channel, _ = await _run(db_path)

    content, _ = channel._sent[0]
    assert "keeps them exactly as they stand" in content


async def test_a_round_that_was_never_penalised_still_opens_the_stage(tmp_path):
    """The manager may want to *add* a report the original review missed."""
    db_path, _ = await _db(tmp_path, "stage_empty")

    state, channel, _ = await _run(db_path)

    assert state.staged == []
    assert channel._sent


@pytest.mark.parametrize("reports", [
    pytest.param(0, id="one-message"),
    pytest.param(60, id="several-parts"),
])
async def test_the_prompt_message_is_remembered(tmp_path, reports):
    """The refresh edits it in place as entries are added and removed. Where round 3 carries sixty
    reports, the amendment's report stage, listing each, is too long for one message: it is posted in as many parts as it needs (#722), each within Discord's limit and
    every line whole and in order, its buttons on the last part, and every part's id is kept, in
    the order posted, so that approving the stage takes it down whole."""
    from leaguebot.results.services.review.penalty_review_views import _render_prompt_content
    from leaguebot.utils.messages import DISCORD_MESSAGE_LIMIT

    db_path, result_id = await _db(tmp_path, "stage_msgid")
    for _ in range(reports):
        await _penalty(db_path, result_id)

    state, channel, bot = await _run(db_path)

    if not reports:
        assert state.prompt_message_id == 8001
        return
    content = await _render_prompt_content(state)
    assert len(content) > DISCORD_MESSAGE_LIMIT
    texts = [text for text, _ in channel._sent]
    assert len(texts) > 1
    assert all(len(text) <= DISCORD_MESSAGE_LIMIT for text in texts)
    posted = [line.strip() for text in texts for line in text.split("\n") if line.strip()]
    assert posted == [line.strip() for line in content.split("\n") if line.strip()]
    assert [view is not None for _, view in channel._sent] == [False] * (len(texts) - 1) + [True]
    ids = [8001 + n for n in range(len(texts))]
    assert state.prompt_message_ids == ids
    assert state.prompt_message_id == ids[-1]
    assert bot.add_view.call_args.kwargs["message_id"] == ids[-1]


# ---------------------------------------------------------------------------
# The round's pardons, only while attendance is on (#345)
# ---------------------------------------------------------------------------


async def _pardon(db_path) -> None:
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
            "VALUES (31, '101', 'ASSIGNED')"
        )
        await db.execute(
            "INSERT INTO driver_round_attendance (id, round_id, division_id, driver_profile_id, "
            "rsvp_status) VALUES (41, ?, ?, 31, 'NO_RSVP')",
            (ROUND_ID, DIVISION_ID),
        )
        await db.execute(
            "INSERT INTO attendance_pardons (attendance_id, pardon_type, justification, "
            "granted_by, granted_at) VALUES (41, 'NO_RSVP', 'Ill', 55, '2026-02-01T20:00:00+00:00')"
        )
        await db.commit()


async def test_the_rounds_pardons_are_shown_back_while_attendance_is_on(tmp_path):
    db_path, _ = await _db(tmp_path, "stage_pardons_on")
    await _pardon(db_path)

    state, _, _ = await _run(db_path, attendance=True)

    assert [p.pardon_type for p in state.staged_pardons] == ["NO_RSVP"]


async def test_the_rounds_pardons_are_not_offered_with_attendance_off(tmp_path):
    """The appeal stage writes them back only while the module is on; offered with it off, a
    pardon could be removed, the removal confirmed, and the round approved still carrying it."""
    db_path, _ = await _db(tmp_path, "stage_pardons_off")
    await _pardon(db_path)

    state, channel, _ = await _run(db_path, attendance=False)

    assert state.staged_pardons == []
    view = channel._sent[-1][1]
    assert not [c for c in view.children if "pardon_remove" in str(getattr(c, "custom_id", ""))]


async def test_the_review_asks_the_hook_and_never_reads_attendance_s_switch(tmp_path):
    """Round 3 carries a NO_RSVP pardon. The amendment's review is handed an attendance hook
    that offers no pardon, and reads the round's pardons as attendance's own does; the bot's
    module service fails the test if asked whether attendance is on. The review asks the hook
    once, with the round's pardon, offers none, and never reads attendance's switch itself
    (architecture.md :172-178)."""
    from tests.support.review_league import attendance_after_review_of

    from leaguebot.results.services.round_amendment.amendment_writes import run_amendment_review_stages

    db_path, _ = await _db(tmp_path, "stage_pardons_hook")
    await _pardon(db_path)
    bot = MagicMock()
    bot.add_view = MagicMock()
    answer_switch(bot.module_service, "attendance", AssertionError("results read attendance's switch itself"))
    hook = MagicMock()
    hook.pardons_to_review = AsyncMock(return_value=[])

    async def _recorded_pardons(round_id: int) -> list:
        return await attendance_after_review_of(db_path).recorded_pardons(round_id)

    hook.recorded_pardons = AsyncMock(side_effect=_recorded_pardons)

    with in_a_job():
        state = await run_amendment_review_stages(
            db_path, ROUND_ID, DIVISION_ID, _channel(), bot, bot.change_queue,
            bot.config_service.get_server_config, bot.output_router,
            round_number=3, division_name="Pro",
            session_types=[SessionType.FEATURE_RACE], attendance=hook,
        )

    [call] = hook.pardons_to_review.await_args_list
    assert [p.pardon_type for p in call.args[0]] == ["NO_RSVP"]
    assert state.staged_pardons == []
    assert not switch_asked(bot.module_service, "attendance")
