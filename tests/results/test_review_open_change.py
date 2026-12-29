"""Opening a round's penalty review through the change queue: `results.review.open` (#439, slice 2).

Issue #208 first pinned this, against `enter_penalty_state`; the file was renamed from
`test_enter_penalty_state.py` when the review moved onto the queue. `review_open_change.py` carries
it as a change: `names` resolves the drivers' display names, `open` saves the round's standings
snapshots, the review flag and the status in one save, the posting jobs put out the interim results
and standings, `post_review_prompt` posts the prompt, and `close` writes the line.

**The flag goes up before anything is posted.** A stop during posting has to look like a
penalty-review orphan on the next restart, not a mid-submission one: the mid-submission recovery
path *deletes the session results and skips the round*. The `open` save is the first that writes.

**The round's status moves in the same save as the flag**, and only out of a cancellable state, so
a resubmission cannot drag a round that has reached appeals, or ended, backwards. A round in review
can no longer be cancelled; `ROUND_CANCELLABLE` is read from the model so the two cannot drift.

**A post Discord refuses stops the queue, and the prompt waits for it** ("Prompt waits"). It is
tried again, not swallowed (defect 11); `results_posted` is set only once the posts land. A
discarded post leaves the results unposted, and the prompt still comes.

**Recovery asks with `publish = False`** where the interim results went out before the restart:
that skips the posting and nothing else.

**The sessions offered are the active ones, in racing order**, and the prompt's message id is
saved with its post, so the next restart can replace it (`test_review_prompt_change.py` pins
where the prompt is posted and its id saved).

**A Discard of the `open` save or of the prompt asks for the review again**, as the bot ("Discard
reopens the review"). **Restart recovery** asks the queue rather than reopening the review itself,
and leaves alone a round whose review a change is still carrying out.

The league, its fake channels and its queue are `tests.support.review_league`'s, on a database of
this file's own.
"""
from __future__ import annotations

import json
import os
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.core.models.round import ROUND_CANCELLABLE, RoundStatus
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.publishing.results_post_service import (
    get_standings_message_id,
    set_standings_message_id_on,
)
from tests.support.change_queue import (
    MEMBER_ID,
    SERVER_ID,
    acknowledgement,
    discard_job,
    http_error,
    member_interaction,
    restart_queue,
    retry_job,
    run_queue,
    seed_server,
    step_rows,
    stopped_job,
    tier_member,
    updated_reply,
)
from tests.support.review_league import (
    APPROVAL,
    LIAM,
    LIAM_PROFILE,
    MARCO,
    MARCO_PROFILE,
    OLD_STANDINGS,
    PROMPT,
    ReviewLeague,
    block_queue,
    changes_of,
    penalty,
    points_fail,
    run_until_done,
    stopped_at,
)
from tests.support.mentions import NOBODY, USERS_ONLY, notified
from tests.support.season_league import picker_rows, plant_picker
from tests.support.session_posts import record_session_post
from tests.support.teams import seed_team_instances


KIND = "results.review.open"
SEASON_ID = 1
DIVISION_ID = 11
ROUND_ID = 21
RESULTS_CHANNEL = 700
STANDINGS_CHANNEL = 701
SUBMISSION_CHANNEL = 702
OLD_RESULTS = 8800
OLD_APPEALS_PROMPT = 8950
CANCEL_MESSAGE = 8960
#: The earlier part of a prompt, of an approval question and of an appeals prompt each posted in
#: two, the parts carrying the buttons being `PROMPT`, `APPROVAL` and `OLD_APPEALS_PROMPT` (#722).
EARLIER_PROMPT_PART, EARLIER_APPROVAL_PART, EARLIER_APPEALS_PART = 8890, 8891, 8892
#: What the review's prompt says of the round's tables: that they are posted, or that one was held
#: back or discarded.
TABLES_POSTED = (
    "Interim results and standings have been posted. Review them and apply any penalties below "
    "before approving."
)
NOT_ALL_POSTED = (
    "⚠️ Not all of this round's interim results and standings were posted with its review. "
    "Approving posts them all. Apply any penalties below before approving."
)
#: What the channel reads once a failed resubmission's review is back, and a cancelled one's.
FAILED_LINE = (
    "⚠️ **Resubmission failed.** The earlier results stand, and any session entered again was not "
    "kept. Press **🔄 Resubmit Initial Results** to start over."
)
CANCELLED_LINE = "↩️ **Resubmission cancelled.** The earlier results stand."
#: The log's entry of a resubmission that failed as its first session was asked for: the failure of
#: the button Alex pressed, by the name and the round its request carries.
ALEX = f"`Alex` (`<@{MEMBER_ID}>`)"
FAILED_PRESS = (
    f"❌ {ALEX} | the “Resubmit Initial Results” button of round 3 (Pro) | Failed"
)
#: What the log channel says of round 3's tables while round 2 is being amended.
HELD_BACK = (
    "⚠️ Round 3's results and standings were not posted, as round 2 is being amended. "
    "Approving round 3's reports posts them."
)


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


async def _make_db(
    tmp_path,
    *,
    name: str = "review_open",
    round_status: str = RoundStatus.AWAITING_RESULTS.value,
    sessions=(("FEATURE_RACE", "ACTIVE"),),
    results_channel: int | None = RESULTS_CHANNEL,
    standings_channel: int | None = STANDINGS_CHANNEL,
    config_row: bool = True,
    in_review: bool = False,
    results_posted: bool = False,
    prompt: int | None = None,
    resubmitting: bool = False,
    appeals_prompt: int | None = None,
    round_format: str = "NORMAL",
) -> str:
    """Division 11 (Pro) of season 1, its round 3 at Silverstone with its submission channel open,
    a round of *round_format*.
    Liam (101) won each race session and Marco (102) came second. Where *results_posted* is set, the
    interim results went out before, as message 8800 in the results channel."""
    db_path = os.path.join(str(tmp_path), f"{name}.db")
    await run_migrations(db_path)
    await seed_server(db_path)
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
        await seed_team_instances(db, DIVISION_ID, 3001)
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, "
            "track_name, status) VALUES (?, ?, 3, '2026-02-01T18:00:00+00:00', ?, "
            "'Silverstone', ?)",
            (ROUND_ID, DIVISION_ID, round_format, round_status),
        )
        await db.execute(
            "INSERT INTO round_submission_channels (round_id, channel_id, created_at, "
            "in_penalty_review, results_posted, prompt_message_id, resubmitting) "
            "VALUES (?, ?, '2026-02-01T00:00:00+00:00', ?, ?, ?, ?)",
            (ROUND_ID, SUBMISSION_CHANNEL, int(in_review), int(results_posted), prompt,
             int(resubmitting)),
        )
        if appeals_prompt is not None:
            await db.execute(
                "UPDATE round_submission_channels SET appeals_prompt_message_id = ?",
                (appeals_prompt,),
            )
        if config_row:
            await db.execute(
                "INSERT INTO division_results_config (division_id, results_channel_id, "
                "standings_channel_id, reserves_in_standings) VALUES (?, ?, ?, 1)",
                (DIVISION_ID, results_channel, standings_channel),
            )
        for profile, driver in ((LIAM_PROFILE, LIAM), (MARCO_PROFILE, MARCO)):
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
                "VALUES (?, ?, 'ASSIGNED')",
                (profile, str(driver)),
            )
        for session_type, status in sessions:
            posted = results_posted and session_type == "FEATURE_RACE"
            session = await db.execute(
                "INSERT INTO session_results (round_id, division_id, session_type, status) "
                "VALUES (?, ?, ?, ?)",
                (ROUND_ID, DIVISION_ID, session_type, status),
            )
            if posted:
                await record_session_post(
                    db, ROUND_ID, DIVISION_ID, session_type, OLD_RESULTS,
                    message_ids=[OLD_RESULTS],
                )
            if not session_type.endswith("RACE"):
                continue
            for position, (profile, driver, points) in enumerate(
                ((LIAM_PROFILE, LIAM, 25), (MARCO_PROFILE, MARCO, 18)), start=1,
            ):
                await db.execute(
                    "INSERT INTO race_session_results (session_result_id, driver_user_id, "
                    "team_instance_id, finishing_position, outcome, base_time_ms, "
                    "points_awarded, driver_profile_id) "
                    "VALUES (?, ?, 3001, ?, 'CLASSIFIED', ?, ?, ?)",
                    (session.lastrowid, driver, position, 3_600_000 + position * 1000, points,
                     profile),
                )
        await db.execute(
            "INSERT OR REPLACE INTO attendance_config (id, module_enabled) VALUES (1, 0)"
        )
        await db.execute("CREATE TABLE attendance_recorded (round_id INTEGER, pardons INTEGER)")
        await db.commit()
    return db_path


async def _league(tmp_path, **kwargs: Any) -> ReviewLeague:
    """The league of `_make_db`, its bot with a real queue and the real change types."""
    league = ReviewLeague(await _make_db(tmp_path, **kwargs), attendance=False)
    await league.build()
    league.bot.config_service.get_league_server_id = AsyncMock(return_value=SERVER_ID)
    league.bot.add_view = MagicMock()
    return league


async def _open(league: ReviewLeague, *, by_bot: bool = False, for_alex: bool = False,
                run: bool = True, interaction: Any = None, **changes: Any) -> int | None:
    """Ask for round 3's review to open, as the paste of the league manager Alex or as the bot,
    then run the queue. With *for_alex*, the bot asks it for Alex, as the queue does of a review
    his last paste or his resubmission has asked for. *changes* replace the payload's defaults;
    one given as None is left out. With *interaction*, Alex asks through it, and its reply is
    updated with the outcome. Gives what the queue's `ask` gives."""
    from leaguebot.framework.models.change import ChangeOrigin

    payload: dict[str, Any] = {"round_id": ROUND_ID, "label": "Provisional Results",
                               "publish": True}
    payload.update(changes)
    payload = {key: value for key, value in payload.items() if value is not None}
    change_id = await league.bot.change_queue.ask(
        KIND, payload, interaction=interaction,
        actor=None if by_bot else tier_member("manager", display_name="Alex", name="Alex#0001"),
        what="the penalty review of round 3",
        origin=ChangeOrigin.BOT if by_bot or for_alex else ChangeOrigin.MEMBER,
    )
    if run:
        await run_queue(league.bot)
    return change_id


def _prompts(league: ReviewLeague, view: str = "PenaltyReviewView") -> list[int]:
    return [
        mid for mid, message in league.channel(SUBMISSION_CHANNEL).messages.items()
        if type(message.view).__name__ == view
    ]


def _prompt_view(league: ReviewLeague) -> Any:
    prompts = _prompts(league)
    assert len(prompts) == 1
    return league.channel(SUBMISSION_CHANNEL).messages[prompts[0]].view


def _prompt_text(league: ReviewLeague) -> str:
    """The text of the one penalty review prompt standing in the submission channel."""
    [prompt] = _prompts(league)
    return str(league.channel(SUBMISSION_CHANNEL).messages[prompt].content)


def _at(league: ReviewLeague, kind: str, channel_id: int, message_id: int) -> int:
    return league.events.index((kind, channel_id, message_id))


def _in_tables_channels(league: ReviewLeague) -> list[tuple[str, int, int]]:
    """Every message posted, edited or deleted in the results and standings channels, in order."""
    return [event for event in league.events if event[1] in (RESULTS_CHANNEL, STANDINGS_CHANNEL)]


def _contents(league: ReviewLeague, channel_id: int) -> list[str]:
    channel = league.channel(channel_id)
    return [channel.messages[mid].content for mid in league.sent_to(channel_id)
            if mid in channel.messages]


async def _fail_the_open_save(db_path: str, failing: bool) -> None:
    """While *failing*, a fault of the database refuses any write of the review flag, so the
    `open` save fails and is rolled back."""
    async with get_connection(db_path) as db:
        if failing:
            await db.execute(
                "CREATE TRIGGER fail_open BEFORE UPDATE OF in_penalty_review "
                "ON round_submission_channels BEGIN SELECT RAISE(ABORT, 'disk fault'); END"
            )
        else:
            await db.execute("DROP TRIGGER fail_open")
        await db.commit()


async def _refuse_the_job(
    db_path: str, kind: str, refusing: bool, *, job: str = "close",
) -> None:
    """While *refusing*, a fault of the database refuses to save the job *job* of any change of
    *kind* as done, so that save fails and is rolled back and the queue stops at it. A league
    admin's Discard of the job is still saved."""
    async with get_connection(db_path) as db:
        if refusing:
            await db.execute(
                "CREATE TRIGGER refuse_job BEFORE UPDATE OF done_at ON queued_change_steps "
                f"WHEN NEW.name = '{job}' AND NEW.done_at IS NOT NULL "
                "AND COALESCE(NEW.result, '') NOT LIKE '%\"discarded\"%' AND (SELECT kind FROM "
                f"queued_changes WHERE id = NEW.change_id) = '{kind}' "
                "BEGIN SELECT RAISE(ABORT, 'disk fault'); END"
            )
        else:
            await db.execute("DROP TRIGGER refuse_job")
        await db.commit()


async def _channel_row(db_path) -> dict:
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT * FROM round_submission_channels WHERE round_id = ?", (ROUND_ID,),
        )
        return dict(await cursor.fetchone())


async def _round_status(db_path) -> str:
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT status FROM rounds WHERE id = ?", (ROUND_ID,))
        return (await cursor.fetchone())["status"]


async def _recover(league: ReviewLeague) -> None:
    """Restart: a fresh queue on the same database, then restart recovery, then the queue run."""
    from leaguebot.results.services.submission.submission_recovery import (
        recover_orphaned_submission_channels,
    )


    await restart_queue(league.bot)
    await recover_orphaned_submission_channels(league.bot, queue=league.bot.change_queue)
    await run_queue(league.bot)


# ---------------------------------------------------------------------------
# The flag, the status, and their order
# ---------------------------------------------------------------------------


async def test_the_channel_is_marked_as_in_review(tmp_path):
    league = await _league(tmp_path)

    await _open(league)

    assert (await _channel_row(league.db_path))["in_penalty_review"] == 1


async def test_the_review_flag_is_set_before_any_posting(tmp_path):
    """A stop during posting has to look like a penalty-review orphan on the next restart, not a
    mid-submission one — the mid-submission recovery path deletes the session results and skips
    the round, so this order is a division's race."""
    league = await _league(tmp_path, name="open_flag_order")
    await _open(league, run=False)

    await run_until_done(league, "open")

    assert (await _channel_row(league.db_path))["in_penalty_review"] == 1
    assert league.sent_to(RESULTS_CHANNEL) == []
    assert league.sent_to(STANDINGS_CHANNEL) == []


@pytest.mark.parametrize("status", sorted(ROUND_CANCELLABLE))
async def test_a_cancellable_round_moves_into_review(tmp_path, status):
    """Read from the model's own frozenset: a state added to what may be cancelled and not
    to what may enter review would strand a round with its results in."""
    league = await _league(tmp_path, name=f"open_from_{status}", round_status=status)

    await _open(league)

    assert await _round_status(league.db_path) == RoundStatus.AWAITING_REPORT_VERDICTS.value


@pytest.mark.parametrize(
    "status",
    [RoundStatus.AWAITING_APPEAL_VERDICTS.value, RoundStatus.FINAL.value],
)
async def test_a_round_past_review_is_not_dragged_backwards(tmp_path, status):
    """A resubmission asks for the review again, and a round that has reached appeals or ended
    must not be reopened for report verdicts that were already given."""
    league = await _league(tmp_path, name=f"open_keep_{status}", round_status=status,
                           in_review=True, results_posted=True, prompt=PROMPT)

    await _open(league, label="Provisional Results")

    assert await _round_status(league.db_path) == status
    assert _prompts(league) == []


async def test_a_round_in_review_can_no_longer_be_cancelled(tmp_path):
    """The drivers have reports and appeals to lodge, and calling the round off would take
    that from them. The status is what enforces it."""
    league = await _league(tmp_path, name="open_uncancellable")

    await _open(league)

    assert await _round_status(league.db_path) not in ROUND_CANCELLABLE


# ---------------------------------------------------------------------------
# The interim results
# ---------------------------------------------------------------------------


async def test_the_interim_results_and_standings_are_posted(tmp_path):
    """Round 3's review opens: its results table and its standings are each posted for the first
    time, notifying the drivers they name, and the prompt says that they have been posted."""
    league = await _league(tmp_path, name="open_posts")

    await _open(league)

    assert len(league.sent_to(RESULTS_CHANNEL)) == 1
    assert len(league.sent_to(STANDINGS_CHANNEL)) == 1
    for channel_id in (RESULTS_CHANNEL, STANDINGS_CHANNEL):
        [sent] = league.channel(channel_id).send.await_args_list
        assert notified(sent.kwargs.get("allowed_mentions")) == USERS_ONLY
    assert (await _channel_row(league.db_path))["results_posted"] == 1
    assert TABLES_POSTED in _prompt_text(league)


async def test_the_standings_are_ordered_by_the_names_they_are_posted_under(tmp_path):
    """The stored classification and the one the league is shown cannot be allowed to
    disagree, so the display names the `names` job resolves order the snapshot as well as label
    it: the job runs before the save that writes the snapshot."""
    league = await _league(tmp_path, name="open_names")

    await _open(league)

    names = [row["name"] for row in await step_rows(league.db_path)]
    assert names.index("names") < names.index("open")
    async with get_connection(league.db_path) as db:
        cursor = await db.execute(
            "SELECT driver_user_id FROM driver_standings_snapshots WHERE round_id = ? "
            "ORDER BY standing_position",
            (ROUND_ID,),
        )
        assert [row[0] for row in await cursor.fetchall()] == [LIAM, MARCO]


LATER_ROUND_ID = 22
LATER_STANDINGS = 8870


async def _round_four_raced_and_posted(league: ReviewLeague) -> None:
    """Round 4 of Pro at Spa raced and final before round 3's review opens: Marco (102) won with 25
    points and Liam (101) came second with 15, its standings counting round 4 alone (Marco 25,
    Liam 15) and posted as message 8870 in the standings channel; the league keeping only the
    latest round's standings."""
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO results_module_config (id, module_enabled, standings_kept) "
            "VALUES (1, 1, 'LATEST') ON CONFLICT(id) DO UPDATE SET standings_kept = 'LATEST'"
        )
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, "
            "track_name, status) VALUES (?, ?, 4, '2026-02-08T18:00:00+00:00', 'NORMAL', "
            "'Spa', 'FINAL')",
            (LATER_ROUND_ID, DIVISION_ID),
        )
        session = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) "
            "VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE')",
            (LATER_ROUND_ID, DIVISION_ID),
        )
        for position, (profile, driver, points) in enumerate(
            ((MARCO_PROFILE, MARCO, 25), (LIAM_PROFILE, LIAM, 15)), start=1,
        ):
            await db.execute(
                "INSERT INTO race_session_results (session_result_id, driver_user_id, "
                "team_instance_id, finishing_position, outcome, base_time_ms, "
                "points_awarded, driver_profile_id) "
                "VALUES (?, ?, 3001, ?, 'CLASSIFIED', ?, ?, ?)",
                (session.lastrowid, driver, position, 3_600_000 + position * 1000, points,
                 profile),
            )
            await db.execute(
                "INSERT INTO driver_standings_snapshots (round_id, division_id, driver_user_id, "
                "standing_position, total_points) VALUES (?, ?, ?, ?, ?)",
                (LATER_ROUND_ID, DIVISION_ID, driver, position, points),
            )
        await set_standings_message_id_on(
            db, DIVISION_ID, LATER_ROUND_ID, LATER_STANDINGS,
            message_ids=f"[{LATER_STANDINGS}]",
        )
        await db.commit()
    league.channel(STANDINGS_CHANNEL).seed(LATER_STANDINGS, "round 4 standings")


async def test_with_only_the_latest_kept_an_earlier_round_s_review_recomputes_the_latest_standings_it_posts(
    tmp_path
):
    """Round 4 of Pro raced and posted (Marco 25, Liam 15) before round 3's results come in late,
    the league keeping only the latest. Round 3's review opens (Liam 25, Marco 18): round 4's
    standings are worked out again to count round 3 (Marco 43, Liam 40), and those are the
    standings posted, as round 4's, under its own number; round 3's own standings are not
    posted."""
    league = await _league(tmp_path, name="open_latest")
    await _round_four_raced_and_posted(league)

    await _open(league)

    assert await stopped_job(league.db_path) is None
    async with get_connection(league.db_path) as db:
        cursor = await db.execute(
            "SELECT driver_user_id, total_points FROM driver_standings_snapshots "
            "WHERE round_id = ? ORDER BY standing_position",
            (LATER_ROUND_ID,),
        )
        assert [tuple(row) for row in await cursor.fetchall()] == [(MARCO, 43), (LIAM, 40)]
    posted = await get_standings_message_id(league.db_path, DIVISION_ID, LATER_ROUND_ID)
    content = league.channel(STANDINGS_CHANNEL).messages[posted].content
    assert "Pro Round 4 " in content
    assert "**43 pts**" in content and "**40 pts**" in content
    assert await get_standings_message_id(league.db_path, DIVISION_ID, ROUND_ID) is None


async def test_a_first_submission_is_labelled_plainly(tmp_path):
    league = await _league(tmp_path, name="open_plain")

    await _open(league)

    posted = _contents(league, RESULTS_CHANNEL)
    assert posted
    assert all("Provisional Results" in content for content in posted)
    assert not any("(amended)" in content for content in posted)


async def test_a_division_with_no_results_channel_posts_no_results(tmp_path):
    """Configuring one is optional, and the review has to open either way: a channel the
    division was never given plans no job."""
    league = await _league(tmp_path, name="open_nores", results_channel=None)

    await _open(league)

    assert "post_session_results" not in [row["name"] for row in await step_rows(league.db_path)]
    assert len(league.sent_to(STANDINGS_CHANNEL)) == 1
    assert len(_prompts(league)) == 1


async def test_a_division_with_no_standings_channel_posts_no_standings(tmp_path):
    league = await _league(tmp_path, name="open_nostand", standings_channel=None)

    await _open(league)

    assert "post_standings" not in [row["name"] for row in await step_rows(league.db_path)]
    assert len(league.sent_to(RESULTS_CHANNEL)) == 1
    assert len(_prompts(league)) == 1


async def test_a_deleted_results_channel_stops_the_queue_at_its_post(tmp_path):
    """The id is configured but the channel has gone. The post fails and stops the queue, the
    prompt waiting behind it, until the manager sets the channel and presses Retry."""
    league = await _league(tmp_path, name="open_gone")
    del league.channels[RESULTS_CHANNEL]

    await _open(league)

    assert await stopped_at(league) == "post_session_results"
    assert _prompts(league) == []


async def test_a_division_with_no_configuration_still_enters_review(tmp_path):
    """Nothing is configured, so no post is planned — the review is the part that matters and
    it must not depend on the channels being set up."""
    league = await _league(tmp_path, name="open_noconfig", config_row=False)

    await _open(league)

    assert len(_prompts(league)) == 1
    assert (await _channel_row(league.db_path))["in_penalty_review"] == 1


async def test_a_failure_to_post_stops_the_queue_before_the_review_opens(tmp_path):
    """The interim results are not swallowed any more: Discord's refusal stops the queue at the
    post, and the prompt, which waits for them, is not yet posted."""
    league = await _league(tmp_path, name="open_post_fails")
    league.channel(RESULTS_CHANNEL).send_fails = http_error(status=503, text="Discord is down")

    await _open(league)

    assert await stopped_at(league) == "post_session_results"
    assert _prompts(league) == []


async def test_a_failure_to_post_leaves_the_results_unposted(tmp_path):
    """`results_posted` is set only once the posts land, which is what makes the next restart
    post them rather than assume it was done."""
    league = await _league(tmp_path, name="open_post_fails_flag")
    league.channel(RESULTS_CHANNEL).send_fails = http_error(status=503, text="Discord is down")

    await _open(league)

    assert (await _channel_row(league.db_path))["results_posted"] == 0


# ---------------------------------------------------------------------------
# Recovery
# ---------------------------------------------------------------------------


async def test_recovery_skips_the_posting(tmp_path):
    """Asked with `publish = False` only where the results went out already — posting again
    would put a second provisional table in the division's channel after every restart."""
    league = await _league(tmp_path, name="open_skip", in_review=True, results_posted=True,
                           round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)

    await _open(league, by_bot=True, publish=False)

    names = [row["name"] for row in await step_rows(league.db_path)]
    assert "post_session_results" not in names
    assert "post_standings" not in names
    assert league.sent_to(RESULTS_CHANNEL) == []
    assert league.sent_to(STANDINGS_CHANNEL) == []


async def test_recovery_still_opens_the_review(tmp_path):
    """Skipping the posting must not skip the flag, the status or the prompt — the round is
    being recovered *into* review."""
    league = await _league(tmp_path, name="open_skip_rest", results_posted=True)

    await _open(league, by_bot=True, publish=False)

    assert len(_prompts(league)) == 1
    assert (await _channel_row(league.db_path))["in_penalty_review"] == 1
    assert await _round_status(league.db_path) == RoundStatus.AWAITING_REPORT_VERDICTS.value


async def test_a_round_that_does_not_exist_does_nothing(tmp_path):
    """A request outliving its round is no longer due: the bot's is dropped at its check rather
    than stopping the queue, and nothing is posted."""
    league = await _league(tmp_path, name="open_noround")

    change_id = await _open(league, by_bot=True, round_id=9999)

    assert change_id is None
    assert await stopped_at(league) is None
    assert league.sent_to(SUBMISSION_CHANNEL) == []


# ---------------------------------------------------------------------------
# The prompt
# ---------------------------------------------------------------------------


async def test_the_view_is_registered_for_persistent_routing(tmp_path):
    """Its buttons have to keep working across a restart, which is what `add_view` with the
    message id is for."""
    league = await _league(tmp_path, name="open_addview")

    await _open(league)

    league.bot.add_view.assert_called_once()
    assert league.bot.add_view.call_args.kwargs["message_id"] == _prompts(league)[0]


CANNOT_DISCARD_CLOSE = (
    "⛔ This job can't be discarded: without it round 3 in **Pro** could be left in its penalty "
    "review with no prompt, never final, until the bot restarts. Fix what stopped it and press "
    "**Retry**."
)


async def test_the_opening_s_closing_job_cannot_be_discarded(tmp_path):
    """Round 3's last paste, by the league manager Alex, asks for its penalty review. The review
    opens, but the save of its last job, which hands the prompt to round 3's lane, fails and stops
    the league lane at `close`. A league admin's Discard on it is refused, saying round 3 in Pro
    could be left in its penalty review with no prompt, never final, until the bot restarts; the
    queue stays stopped there and no prompt is posted. Once the fault is lifted, a Retry hands the
    prompt over and it is posted in the submission channel, its id saved."""
    league = await _league(tmp_path, name="open_close_undiscardable")
    await _refuse_the_job(league.db_path, KIND, True)
    await _open(league)
    stopped = await stopped_job(league.db_path, "league")
    assert stopped is not None and stopped["name"] == "close"

    refused = await discard_job(league.bot)

    assert acknowledgement(refused) == CANNOT_DISCARD_CLOSE
    assert (await stopped_job(league.db_path, "league"))["id"] == stopped["id"]
    assert _prompts(league) == []

    await _refuse_the_job(league.db_path, KIND, False)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    [prompt] = _prompts(league)
    assert (await _channel_row(league.db_path))["prompt_message_id"] == prompt


# ---------------------------------------------------------------------------
# The sessions offered to the stewards
# ---------------------------------------------------------------------------


async def test_the_rounds_active_sessions_are_offered(tmp_path):
    """A steward can only penalise a session that is in the review, so one missing here is
    a session nobody can apply a penalty to."""
    league = await _league(
        tmp_path, name="open_sessions", config_row=False,
        sessions=(("FEATURE_RACE", "ACTIVE"), ("FEATURE_QUALIFYING", "ACTIVE")),
    )

    await _open(league)

    assert set(_prompt_view(league).state.session_types_present) == {
        SessionType.FEATURE_RACE,
        SessionType.FEATURE_QUALIFYING,
    }


async def test_a_superseded_session_is_not_offered(tmp_path):
    """It is not what the round is any more, and penalising it would apply a penalty to
    results that were already replaced."""
    league = await _league(
        tmp_path, name="open_superseded", config_row=False,
        sessions=(("FEATURE_RACE", "ACTIVE"), ("FEATURE_QUALIFYING", "SUPERSEDED")),
    )

    await _open(league)

    assert _prompt_view(league).state.session_types_present == [SessionType.FEATURE_RACE]


async def test_the_sessions_are_offered_in_racing_order(tmp_path):
    """Sprint before feature, qualifying before its race. A sprint round reviewed
    feature-first reads as a different race, and the steward is working from memory of the
    evening."""
    league = await _league(
        tmp_path, name="open_order", config_row=False,
        sessions=(
            ("FEATURE_RACE", "ACTIVE"),
            ("SPRINT_QUALIFYING", "ACTIVE"),
            ("FEATURE_QUALIFYING", "ACTIVE"),
            ("SPRINT_RACE", "ACTIVE"),
        ),
    )

    await _open(league)

    assert _prompt_view(league).state.session_types_present == list(SessionType)


@pytest.mark.parametrize("round_format, is_sprint", [
    pytest.param("NORMAL", False, id="normal"),
    pytest.param("SPRINT", True, id="sprint"),
])
async def test_the_state_carries_the_round_and_division_it_describes(tmp_path, round_format, is_sprint):
    """Every prompt the steward sees is titled from these, and the round number is what
    tells two reviews open at once apart. Whether the round is a sprint says how its sessions
    are named: "Race" on a normal round, "Feature Race" on a sprint round (#720)."""
    league = await _league(tmp_path, name="open_state", config_row=False, round_format=round_format)

    await _open(league)

    state = _prompt_view(league).state
    assert state.round_id == ROUND_ID
    assert state.division_id == DIVISION_ID
    assert state.round_number == 3
    assert state.division_name == "Pro"
    assert state.submission_channel_id == SUBMISSION_CHANNEL
    assert state.is_sprint is is_sprint


@pytest.mark.parametrize(
    "route",
    [
        "reports-approve",
        "reports-approve-bare",
        "recovery",
        "appeals-recovery",
    ],
)
async def test_the_change_names_its_round_and_division(tmp_path, caplog, route):
    """What a review's change is doing names round 3 (Pro) wherever its payload carries the
    round's number and the division's name: the approval of its reports as Alex presses Approve,
    read in his acknowledgement; the opening of its review asked for by restart recovery, the
    queue held stopped so nothing starts; and the appeals prompt recovery posts again. (The last
    paste's ask is a turn's job, its payload's naming pinned in `test_result_submission_wizard.py`.) A bot's
    request has no acknowledgement, so its change type's own wording of the saved payload is read.
    An approval asked with a bare payload reads as it did before."""
    import json
    import logging

    from leaguebot.results.services.review.review_open_change import (
        APPEALS_OPEN_KIND,
        appeals_open_change,
        review_open_change,
    )

    caplog.set_level(logging.INFO, logger="leaguebot.framework.services.queue.change_queue")
    appeals = route == "appeals-recovery"
    league = await _league(
        tmp_path, name=f"names_{route}", in_review=True, results_posted=True,
        prompt=None if appeals else PROMPT,
        appeals_prompt=OLD_APPEALS_PROMPT if appeals else None,
        round_status=(RoundStatus.AWAITING_APPEAL_VERDICTS if appeals
                      else RoundStatus.AWAITING_REPORT_VERDICTS).value,
    )
    alex = tier_member("manager", display_name="Alex", name="Alex#0001")
    await block_queue(league)

    if route.startswith("reports-approve"):
        payload: dict = {"round_id": ROUND_ID, "division_id": DIVISION_ID, "staged": [],
                         "pardons": [], "prompt_message_id": PROMPT, "approval_message_id": None}
        if route == "reports-approve":
            payload.update(round_number=3, division_name="Pro")
        interaction = member_interaction(league.bot, user=alex)
        await league.bot.change_queue.ask(
            "results.reports.approve", payload, interaction=interaction,
            what="✅ Approve on round 3's penalty review",
        )
        said = acknowledgement(interaction)
        if route == "reports-approve":
            assert said.startswith("⏳ Approving round 3's reports (Pro).")
        else:
            assert said.startswith("⏳ Approving the round's reports.")
        return

    await _recover(league)

    kind, change_type = ((APPEALS_OPEN_KIND, appeals_open_change(queue=MagicMock(), server_config=AsyncMock(return_value=None), router=MagicMock(), attendance=MagicMock())) if appeals
                         else (KIND, review_open_change(queue=MagicMock(), server_config=AsyncMock(return_value=None), router=MagicMock(), attendance=MagicMock())))
    [change] = await changes_of(league.db_path, kind)
    saved = json.loads(change["payload"])
    assert (saved["round_number"], saved["division_name"]) == (3, "Pro")
    assert change_type.doing(saved).endswith("of round 3 (Pro)")


# ---------------------------------------------------------------------------
# Defect 11's first case: the interim results on the queue
# ---------------------------------------------------------------------------


async def test_interim_results_discord_refuses_stop_the_queue_and_are_retried_not_swallowed(
    tmp_path,
):
    league = await _league(tmp_path, name="open_retried")
    league.channel(RESULTS_CHANNEL).send_fails = http_error(status=403, text="Missing Access")
    await _open(league)
    assert await stopped_at(league) == "post_session_results"

    league.channel(RESULTS_CHANNEL).send_fails = None
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert len(league.sent_to(RESULTS_CHANNEL)) == 1
    assert (await _channel_row(league.db_path))["results_posted"] == 1
    assert len(_prompts(league)) == 1


async def test_the_review_prompt_waits_for_the_interim_results(tmp_path):
    league = await _league(tmp_path, name="open_prompt_waits")

    await _open(league)

    prompt = _at(league, "send", SUBMISSION_CHANNEL, _prompts(league)[0])
    assert _at(league, "send", RESULTS_CHANNEL, league.sent_to(RESULTS_CHANNEL)[0]) < prompt
    assert _at(league, "send", STANDINGS_CHANNEL, league.sent_to(STANDINGS_CHANNEL)[0]) < prompt


async def test_a_discarded_interim_post_leaves_results_unposted_and_the_prompt_still_comes(
    tmp_path,
):
    """The review's own log line reads `| Incomplete`, not `| Success`, naming the table not
    posted and ending with the two commands that post it, as the approvals' lines do. The prompt
    says that not all the tables were posted, and still does once Alex stages a penalty and it is
    redrawn."""
    from tests.results.test_review_stage_change import _add_penalty, _alex

    league = await _league(tmp_path, name="open_post_discarded")
    league.channel(RESULTS_CHANNEL).send_fails = http_error(status=403, text="Missing Access")
    await _open(league)
    assert await stopped_at(league) == "post_session_results"

    await discard_job(league.bot)

    assert await stopped_at(league) is None
    assert league.sent_to(RESULTS_CHANNEL) == []
    assert len(_prompts(league)) == 1
    assert (await _channel_row(league.db_path))["results_posted"] == 0
    log = league.log()
    assert "Penalty review opened | Success" not in log
    opened = log[log.index("Penalty review opened | Incomplete"):]
    assert "Round 3's Feature Race results were not posted." in opened
    assert "standings were not posted" not in opened
    assert "Repair the cause, then run `/results rounds sync` and `/results standings sync`." in opened
    assert NOT_ALL_POSTED in _prompt_text(league)
    assert TABLES_POSTED not in _prompt_text(league)

    await _add_penalty(_prompt_view(league).state, _alex(league, message=_prompts(league)[0]))
    await run_queue(league.bot)

    assert "**Staged Penalties (1):**" in _prompt_text(league)
    assert NOT_ALL_POSTED in _prompt_text(league)


@pytest.mark.parametrize("job", ["open", "post_review_prompt"])
async def test_a_discarded_open_or_review_prompt_asks_for_the_review_again(tmp_path, job):
    """"Discard reopens the review": once the `open` save or the prompt's post is discarded,
    `close` asks for the review again, as the bot, and the fresh request opens it. Where the
    save was discarded, the reply of the one who asked ends by saying nothing was changed and
    that the review is being opened again."""
    league = await _league(tmp_path, name=f"open_reopened_{job}")
    asker = member_interaction(league.bot)
    if job == "open":
        await _fail_the_open_save(league.db_path, True)
    else:
        league.channel(SUBMISSION_CHANNEL).fail_when = (
            lambda _content, kwargs: type(kwargs.get("view")).__name__ == "PenaltyReviewView"
        )
    await _open(league, interaction=asker)
    assert await stopped_at(league) == job

    await discard_job(league.bot, run=False)
    if job == "open":
        await _fail_the_open_save(league.db_path, False)
    else:
        league.channel(SUBMISSION_CHANNEL).fail_when = None
    await run_queue(league.bot)

    asked = await changes_of(league.db_path, KIND)
    assert len(asked) == 2
    assert asked[1]["origin"] == "BOT"
    assert await stopped_at(league) is None
    assert len(_prompts(league)) == 1
    assert (await _channel_row(league.db_path))["in_penalty_review"] == 1
    if job == "open":
        assert updated_reply(asker).splitlines()[-1] == (
            "Nothing was changed. The penalty review is being opened again."
        )
    if job == "post_review_prompt":
        # The opening that lost its prompt says so, as the approvals do of a lost appeals
        # prompt; the review asked for again then records its own opening.
        lines = league.bot.log_channel.sent
        [first] = [line for line in lines if "Penalty review opened | Incomplete" in line]
        assert "⚠️ The penalty review prompt was not posted. It is being posted again." in first
        assert lines.index(first) < next(
            i for i, line in enumerate(lines) if "Penalty review opened | Success" in line
        )


async def test_an_opening_whose_table_and_prompt_were_both_discarded_names_no_sync_command(
    tmp_path,
):
    """The results table's post is discarded, and then the prompt's. The review asked for again
    posts every table afresh itself, so the opening's `Incomplete` line names the table as not
    posted and as posted again with the review, and the prompt as being posted again; it sends
    the manager to neither sync command, which would post the tables a second time."""
    league = await _league(tmp_path, name="open_both_discarded")
    league.channel(RESULTS_CHANNEL).send_fails = http_error(status=403, text="Missing Access")
    league.channel(SUBMISSION_CHANNEL).fail_when = (
        lambda _content, kwargs: type(kwargs.get("view")).__name__ == "PenaltyReviewView"
    )
    await _open(league)
    assert await stopped_at(league) == "post_session_results"
    await discard_job(league.bot)
    assert await stopped_at(league) == "post_review_prompt"

    await discard_job(league.bot, run=False)
    league.channel(RESULTS_CHANNEL).send_fails = None
    league.channel(SUBMISSION_CHANNEL).fail_when = None
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert len(league.sent_to(RESULTS_CHANNEL)) == 1, "the reopened review did not post the table"
    lines = league.bot.log_channel.sent
    [first] = [line for line in lines if "Penalty review opened | Incomplete" in line]
    assert "Round 3's Feature Race results were not posted." in first
    assert "posted again with the review" in first
    assert "/results rounds sync" not in first
    assert "/results standings sync" not in first
    assert "⚠️ The penalty review prompt was not posted. It is being posted again." in first


# ---------------------------------------------------------------------------
# A resubmission, and its return to review
# ---------------------------------------------------------------------------


async def test_a_resubmission_is_published_as_provisional_results(tmp_path):
    """Once a resubmission has replaced the results, the review opens again with the new
    results posted as "Provisional Results", the new message standing before the earlier
    provisional one is deleted."""
    league = await _league(tmp_path, name="open_resubmitted", in_review=True,
                           results_posted=True,
                           round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)

    await _open(league, label="Provisional Results")

    new = league.sent_to(RESULTS_CHANNEL)
    assert len(new) == 1
    assert "Provisional Results" in league.channel(RESULTS_CHANNEL).messages[new[0]].content
    assert OLD_RESULTS not in league.channel(RESULTS_CHANNEL).messages
    assert _at(league, "send", RESULTS_CHANNEL, new[0]) < _at(
        league, "delete", RESULTS_CHANNEL, OLD_RESULTS
    )
    assert len(_prompts(league)) == 1


async def test_a_cancelled_resubmission_is_recorded_once_the_review_is_back(tmp_path):
    """A cancel puts the review back first: its line in the channel and in the log come after
    the prompt stands, never while the prompt is still owed. The cancel button is taken off."""
    league = await _league(tmp_path, name="open_cancelled", in_review=True,
                           results_posted=True, resubmitting=True,
                           round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)
    submission = league.channel(SUBMISSION_CHANNEL)
    submission.seed(CANCEL_MESSAGE, "🔄 Resubmission under way")
    submission.messages[CANCEL_MESSAGE].view = MagicMock()
    submission.fail_when = (
        lambda _content, kwargs: type(kwargs.get("view")).__name__ == "PenaltyReviewView"
    )

    await _open(league, publish=False, returning="cancelled", cancel_message_id=CANCEL_MESSAGE)

    assert await stopped_at(league) == "post_review_prompt"
    assert "cancelled" not in league.log()
    assert not any("Resubmission cancelled" in text for text in _contents(league, SUBMISSION_CHANNEL))

    submission.fail_when = None
    await retry_job(league.bot)

    prompt = _prompts(league)[0]
    cancel_lines = [mid for mid in league.sent_to(SUBMISSION_CHANNEL)
                    if "Resubmission cancelled" in submission.messages[mid].content]
    assert len(cancel_lines) == 1
    assert submission.messages[cancel_lines[0]].content == (
        "↩️ **Resubmission cancelled.** The earlier results stand."
    )
    assert _at(league, "send", SUBMISSION_CHANNEL, prompt) < _at(
        league, "send", SUBMISSION_CHANNEL, cancel_lines[0]
    )
    sent = [call for call in submission.send.await_args_list
            if type(call.kwargs.get("view")).__name__ == "PenaltyReviewView"
            or "Resubmission cancelled" in (call.args[0] if call.args else "")]
    assert len(sent) == 3  # the prompt refused, the prompt, the line
    assert all(notified(call.kwargs.get("allowed_mentions")) == NOBODY for call in sent)
    assert league.log().count("resubmission of round 3") == 1
    lines = league.bot.log_channel.sent
    [cancel] = [line for line in lines if "cancelled by" in line]
    assert cancel.startswith("↩️ ")
    assert f"cancelled by `Alex` (`<@{MEMBER_ID}>`)" in cancel.split("\n", 1)[0]
    assert "The earlier results stand." in cancel
    assert "Press 🔄 Resubmit Initial Results to start again." in cancel
    assert not any("RESULTS_RESUBMISSION | Cancelled" in line for line in lines)
    assert submission.messages[CANCEL_MESSAGE].view is None
    row = await _channel_row(league.db_path)
    assert row["resubmitting"] == 0
    assert row["resubmit_prompt_message_id"] is None


@pytest.mark.parametrize("returning, said, recorded", [
    pytest.param("cancelled", CANCELLED_LINE, f"cancelled by {ALEX}", id="cancelled"),
    pytest.param("failed", FAILED_LINE, FAILED_PRESS, id="failed", marks=pytest.mark.xfail(
        strict=True, reason="#792: a failed return is logged before its prompt stands, and is not "
                            "carried on",
    )),
])
async def test_a_resubmission_s_return_whose_prompt_was_discarded_is_told_once_it_is_back(
    tmp_path, returning, said, recorded,
):
    """A league admin discards the prompt's post of a cancel's return, or of the return of a
    resubmission that failed as its first session was asked for. The line in the channel and in the
    log still wait for a prompt to stand: the first change posts neither, and the review it asks
    for again carries the return on, posting both once its own prompt is up, naming the manager who
    cancelled, or who pressed Resubmit, and taking the Cancel button off. The log is told of the end
    in no other words, before or after."""
    league = await _league(tmp_path, name="open_returned_discarded", in_review=True,
                           results_posted=True, resubmitting=True,
                           round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)
    submission = league.channel(SUBMISSION_CHANNEL)
    submission.seed(CANCEL_MESSAGE, "🔄 Resubmission under way")
    submission.messages[CANCEL_MESSAGE].view = MagicMock()
    submission.fail_when = (
        lambda _content, kwargs: type(kwargs.get("view")).__name__ == "PenaltyReviewView"
    )
    failed = returning == "failed"
    await _open(
        league, for_alex=failed, publish=False, returning=returning,
        cancel_message_id=CANCEL_MESSAGE, started_by_named=ALEX if failed else None,
        round_label="round 3 (Pro)" if failed else None,
    )
    assert await stopped_at(league) == "post_review_prompt"

    await discard_job(league.bot)

    # The first change has ended and the review asked for again is stopped at its own prompt.
    asked = await changes_of(league.db_path, KIND)
    assert len(asked) == 2
    assert await stopped_at(league) == "post_review_prompt"
    assert _prompts(league) == []
    assert said not in _contents(league, SUBMISSION_CHANNEL)
    assert not any(recorded in line for line in league.bot.log_channel.sent)
    assert "failed before the earlier results" not in league.log()

    submission.fail_when = None
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert "failed before the earlier results" not in league.log()
    [prompt] = _prompts(league)
    [line] = [mid for mid in league.sent_to(SUBMISSION_CHANNEL)
              if "**Resubmission " in submission.messages[mid].content]
    assert submission.messages[line].content == said
    assert _at(league, "send", SUBMISSION_CHANNEL, prompt) < _at(
        league, "send", SUBMISSION_CHANNEL, line
    )
    [entry] = [line for line in league.bot.log_channel.sent if recorded in line]
    assert recorded in entry.split("\n", 1)[0]
    assert "The earlier results stand." in entry
    assert submission.messages[CANCEL_MESSAGE].view is None
    assert (await _channel_row(league.db_path))["resubmitting"] == 0


async def test_a_cancel_button_whose_take_down_is_refused_stops_the_queue(tmp_path):
    """A cancel puts round 3's review back, and Discord refuses the edit that takes the Cancel
    button off the resubmission's announcement. The queue stops at that job, with the button
    still standing and the cancel's line not yet posted; Retry takes the button off and the line
    follows."""
    league = await _league(tmp_path, name="open_cancel_refused", in_review=True,
                           results_posted=True, resubmitting=True,
                           round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)
    submission = league.channel(SUBMISSION_CHANNEL)
    submission.seed(CANCEL_MESSAGE, "🔄 Resubmission under way")
    announcement = submission.messages[CANCEL_MESSAGE]
    announcement.view = MagicMock()
    edit = announcement.edit
    announcement.edit = AsyncMock(
        side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
    )

    await _open(league, publish=False, returning="cancelled", cancel_message_id=CANCEL_MESSAGE)

    assert await stopped_at(league) == "take_down_cancel"
    assert announcement.view is not None
    assert not any("Resubmission cancelled" in text for text in _contents(league, SUBMISSION_CHANNEL))

    announcement.edit = edit
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert announcement.view is None
    assert any("Resubmission cancelled" in text for text in _contents(league, SUBMISSION_CHANNEL))


async def test_a_cancel_button_already_gone_completes_its_take_down(tmp_path):
    """A cancel puts round 3's review back, but the resubmission's announcement carrying the
    Cancel button was deleted by hand. Taking the button down finds nothing to edit, completes,
    and the cancel's line is posted: the queue does not stop."""
    league = await _league(tmp_path, name="open_cancel_gone", in_review=True,
                           results_posted=True, resubmitting=True,
                           round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)

    await _open(league, publish=False, returning="cancelled", cancel_message_id=CANCEL_MESSAGE)

    assert await stopped_at(league) is None
    assert any("Resubmission cancelled" in text
               for text in _contents(league, SUBMISSION_CHANNEL))
    assert (await _channel_row(league.db_path))["resubmitting"] == 0


@pytest.mark.xfail(strict=True, reason="#792: a failed resubmission's channel is told nothing")
async def test_a_resubmission_that_fails_before_the_swap_returns_to_review_and_says_so(tmp_path):
    """A resubmission that failed before its results were swapped in leaves the earlier results
    standing: the bot asks for the review back, the channel is told once, after the prompt, that
    the resubmission failed, and the log says the resubmission ended [RES-REV-069]."""
    league = await _league(tmp_path, name="open_failed", in_review=True, results_posted=True,
                           resubmitting=True,
                           round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)

    await _open(league, by_bot=True, publish=False, returning="failed")

    assert await stopped_at(league) is None
    [prompt] = _prompts(league)
    assert (await _channel_row(league.db_path))["resubmitting"] == 0
    assert "resubmission of round 3" in league.log()
    messages = league.channel(SUBMISSION_CHANNEL).messages
    [line] = [mid for mid in league.sent_to(SUBMISSION_CHANNEL)
              if messages[mid].content == FAILED_LINE]
    assert _at(league, "send", SUBMISSION_CHANNEL, prompt) < _at(
        league, "send", SUBMISSION_CHANNEL, line
    )


AMENDED_ROUND_ID = 19
AMEND_CHANNEL = 705


async def _amend_round_two(league: ReviewLeague) -> None:
    """Round 2 of the division, FINAL, under an amendment opened in its own channel and not yet
    ended: another round of the division holds it."""
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, "
            "track_name, status) VALUES (?, ?, 2, '2026-01-25T18:00:00+00:00', 'NORMAL', "
            "'Monza', 'FINAL')",
            (AMENDED_ROUND_ID, DIVISION_ID),
        )
        await db.execute(
            "INSERT INTO round_amend_channels (round_id, channel_id, session_types, created_at, "
            "pre_amendment_state, expires_at, started_by) "
            "VALUES (?, ?, '[\"FEATURE_RACE\"]', '2026-10-05T12:00:00+00:00', ?, "
            "'2026-10-05T12:30:00+00:00', 77)",
            (AMENDED_ROUND_ID, AMEND_CHANNEL, '{"sessions": [], "profiles_before": []}'),
        )
        await db.commit()


@pytest.mark.parametrize("returning, unposted", [
    ("cancelled", False),
    pytest.param("failed", False, marks=pytest.mark.xfail(
        strict=True, reason="#792: a failed resubmission's channel is told nothing",
    )),
    ("recovery", False),
    pytest.param("cancelled", True),
    pytest.param("recovery", True),
])
async def test_a_cancelled_resubmission_returns_to_review_while_another_round_is_amended(
    tmp_path, returning, unposted,
):
    """Round 3 is resubmitting while round 2 of the same division is under an amendment. The
    amendment holds back only what would publish: the review put back without publishing, by the
    manager's Cancel, by the bot after a resubmission failed before the swap, or by restart
    recovery, posts nothing it could expose, so it is accepted and runs. So does restart recovery's
    of a round whose tables were not all posted, which asks to publish them: the review comes back
    and they are held back. Where a table had been discarded before Alex pressed Cancel, his Cancel
    posts none either. Whether the tables count as posted is left as it stood, and the prompt
    says which. The channel is told of the cancel, or of the failure. A paste of round 3, which
    publishes, is still refused."""
    restarted = returning == "recovery"
    league = await _league(tmp_path, name=f"open_held_{returning}", in_review=True,
                           results_posted=not unposted, resubmitting=not restarted,
                           prompt=PROMPT if restarted else None,
                           round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)
    await _amend_round_two(league)
    submission = league.channel(SUBMISSION_CHANNEL)
    submission.seed(CANCEL_MESSAGE, "🔄 Resubmission under way")
    submission.messages[CANCEL_MESSAGE].view = MagicMock()

    if returning == "cancelled":
        change_id = await _open(league, publish=False, returning="cancelled",
                                cancel_message_id=CANCEL_MESSAGE)
    elif returning == "failed":
        change_id = await _open(league, by_bot=True, publish=False, returning="failed")
    else:
        change_id = await _open(league, by_bot=True, publish=unposted, old_prompt_id=PROMPT)

    assert change_id is not None
    assert await stopped_at(league) is None
    assert len(_prompts(league)) == 1
    assert league.sent_to(RESULTS_CHANNEL) == []
    assert league.sent_to(STANDINGS_CHANNEL) == []
    row = await _channel_row(league.db_path)
    assert row["in_penalty_review"] == 1
    assert row["resubmitting"] == 0
    assert row["results_posted"] == (0 if unposted else 1)
    assert (NOT_ALL_POSTED if unposted else TABLES_POSTED) in _prompt_text(league)
    if returning == "cancelled":
        assert submission.messages[CANCEL_MESSAGE].view is None
        assert CANCELLED_LINE in _contents(league, SUBMISSION_CHANNEL)
        assert any("cancelled by" in line for line in league.bot.log_channel.sent)
    elif returning == "failed":
        assert "resubmission of round 3" in league.log()
        assert FAILED_LINE in _contents(league, SUBMISSION_CHANNEL)
    else:
        assert PROMPT not in submission.messages

    paste = await _open(league, run=False)
    await run_queue(league.bot)

    assert paste is None
    assert len(_prompts(league)) == 1
    assert league.sent_to(RESULTS_CHANNEL) == []
    assert league.sent_to(STANDINGS_CHANNEL) == []


@pytest.mark.parametrize("opening, approved", [
    pytest.param("restart", False, id="a-restart-s"),
    pytest.param("last paste", False, id="a-last-paste-s"),
    pytest.param("resubmission", False, id="a-resubmission-s"),
    pytest.param("last paste", True, id="a-last-paste-s-approved"),
])
async def test_tables_held_back_by_an_amendment_are_posted_once_it_has_ended(
    tmp_path, opening, approved,
):
    """Round 2 of Pro is being amended as round 3's review opens: put back by a restart, its tables
    never posted, or asked for by Alex's last paste or by his resubmission, which has replaced
    results whose race table and standings stand posted. Discord refuses the prompt, a league admin
    discards it and the review is asked for again: one prompt stands, saying that not all the
    tables were posted, no table is posted, redrawn or taken down, and they do not count as posted
    [RES-REV-024]. The log channel records Alex's opening as Incomplete, once, saying why the
    tables were held back and what posts them, and never as a Success; of the restart's it says
    nothing. The amendment then ends and the bot restarts, or Alex approves round 3's reports: the
    race table and the standings are posted once each, a resubmission's in place of the earlier
    ones."""
    for_alex, resubmitted = opening != "restart", opening == "resubmission"
    if resubmitted:
        league = await _league(tmp_path, name="open_held_back", in_review=True,
                               results_posted=True,
                               round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)
        async with get_connection(league.db_path) as db:
            await set_standings_message_id_on(
                db, DIVISION_ID, ROUND_ID, OLD_STANDINGS, message_ids=f"[{OLD_STANDINGS}]",
            )
            await db.execute("UPDATE round_submission_channels SET results_posted = 0")
            await db.commit()
    elif for_alex:
        league = await _league(tmp_path, name="open_held_back")
    else:
        league = await _league(tmp_path, name="open_held_back", in_review=True, prompt=PROMPT,
                               round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)
    await _amend_round_two(league)
    submission = league.channel(SUBMISSION_CHANNEL)
    submission.fail_when = (
        lambda _content, kwargs: type(kwargs.get("view")).__name__ == "PenaltyReviewView"
    )

    await _open(league, by_bot=not for_alex, for_alex=for_alex,
                old_prompt_id=None if for_alex else PROMPT)
    assert await stopped_at(league) == "post_review_prompt"
    await discard_job(league.bot, run=False)
    submission.fail_when = None
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    [held] = _prompts(league)
    assert NOT_ALL_POSTED in _prompt_text(league)
    assert _in_tables_channels(league) == []
    assert (await _channel_row(league.db_path))["results_posted"] == 0
    assert "Penalty review opened | Success" not in league.log()
    told = [line for line in league.bot.log_channel.sent if HELD_BACK in line]
    if for_alex:
        [opened] = told
        assert f"| Penalty review opened | Incomplete\n  round 3 (Pro)\n  {HELD_BACK}" in opened
    else:
        assert told == []

    async with get_connection(league.db_path) as db:
        await db.execute("DELETE FROM round_amend_channels")
        await db.commit()
    if approved:
        await _ask_report_approval(league, prompt=held, penalised=False)
        await run_queue(league.bot)
    else:
        await _recover(league)

    assert await stopped_at(league) is None
    if approved:
        assert await _round_status(league.db_path) == RoundStatus.AWAITING_APPEAL_VERDICTS.value
    else:
        assert _prompts(league) != [held]
        assert TABLES_POSTED in _prompt_text(league)
        assert (await _channel_row(league.db_path))["results_posted"] == 1
    [race] = league.sent_to(RESULTS_CHANNEL)
    if resubmitted:
        assert _in_tables_channels(league) == [
            ("send", RESULTS_CHANNEL, race), ("delete", RESULTS_CHANNEL, OLD_RESULTS),
            ("edit", STANDINGS_CHANNEL, OLD_STANDINGS),
        ]
    else:
        [standings] = league.sent_to(STANDINGS_CHANNEL)
        assert _in_tables_channels(league) == [
            ("send", RESULTS_CHANNEL, race), ("send", STANDINGS_CHANNEL, standings),
        ]


@pytest.mark.parametrize("by_bot", [
    pytest.param(False, id="a-member-s"), pytest.param(True, id="the-bot-s"),
])
async def test_an_open_with_its_channel_gone_has_it_replaced(tmp_path, by_bot):
    """Round 3's submission channel is gone, no deletion having been heard, when its review is
    opened: by Alex's last paste, or by the bot putting back a review whose tables are posted.
    The opening is not refused and stops nothing. One fresh channel is created, the review's one
    prompt standing in it, and the log channel is told once that the channel was deleted. After
    the paste, the race table and the standings are each posted once, and for the bot they are not
    posted again [RES-REV-011, RES-REV-024]."""
    if by_bot:
        league = await _league(tmp_path, name="open_bot_gone", in_review=True,
                               results_posted=True,
                               round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)
    else:
        league = await _league(tmp_path, name="open_member_gone")
    del league.channels[SUBMISSION_CHANNEL]

    await _open(league, by_bot=by_bot, publish=not by_bot)

    assert await stopped_at(league) is None
    [made] = league.created
    row = await _channel_row(league.db_path)
    assert (row["channel_id"], row["in_penalty_review"], row["results_posted"]) == (made, 1, 1)
    assert [type(message.view).__name__ for message in league.channel(made).messages.values()
            if message.view is not None] == ["PenaltyReviewView"]
    posted = 0 if by_bot else 1
    assert len(league.sent_to(RESULTS_CHANNEL)) == posted
    assert len(league.sent_to(STANDINGS_CHANNEL)) == posted
    assert league.log().count("⚠️ The submission channel of round 3 (Pro) was deleted.") == 1


async def test_a_bot_s_open_with_its_channel_unusable_stops_the_queue_with_the_reason(tmp_path):
    """The channel stands but Discord refuses the bot's messages in it. The bot's opening stops
    the queue at the prompt, naming the channel in the stop line, until it is put right and
    someone presses Retry; the channel is not replaced [RES-REV-024]."""
    league = await _league(tmp_path, name="open_bot_unusable", in_review=True,
                           results_posted=True,
                           round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)
    league.channel(SUBMISSION_CHANNEL).send_fails = http_error(status=403, text="Missing Access")

    await _open(league, by_bot=True, publish=False)

    assert await stopped_at(league) == "post_review_prompt"
    assert league.created == []
    stops = [line for line in league.bot.log_channel.sent
             if "The queue is stopped at job #" in line]
    assert len(stops) == 1
    assert f"<#{SUBMISSION_CHANNEL}>" in stops[0]


# ---------------------------------------------------------------------------
# Restart recovery
# ---------------------------------------------------------------------------


async def test_a_restart_brings_a_review_back_while_another_round_is_amended(tmp_path):
    """Discord refused the race table of round 3 of Pro and a league admin discarded it, the
    standings posted and the review's prompt standing. Round 2 is then being amended, its
    corrections written, when the bot restarts: results' two recoveries ask the queue in the order
    the start-up runs them, before it starts. The amendment is undone and its channel deleted, and
    only then are round 3's tables posted: the race table for the first time, the standings again
    in place of the earlier ones, once each. One new prompt stands, saying that they have been
    posted, and the old one is deleted [RES-RST-005, RES-RST-012]."""
    from leaguebot.results.wiring import start_up_steps

    league = await _league(tmp_path, name="recover_while_amended")
    results = league.channel(RESULTS_CHANNEL)
    results.send_fails = http_error(status=403, text="Missing Access")
    await _open(league)
    await discard_job(league.bot)
    results.send_fails = None
    [old] = _prompts(league)
    [standings] = league.sent_to(STANDINGS_CHANNEL)
    assert (await _channel_row(league.db_path))["results_posted"] == 0
    await _amend_round_two(league)
    before = len(league.events)

    for name, step in start_up_steps(league.bot):
        if name in ("orphaned amend channels", "orphaned submission channels"):
            await step()
    await restart_queue(league.bot)
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    async with get_connection(league.db_path) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) FROM round_amend_channels WHERE closed_at IS NULL"
        )
        assert (await cursor.fetchone())[0] == 0
    [new] = _prompts(league)
    assert new != old
    assert old not in league.channel(SUBMISSION_CHANNEL).messages
    assert TABLES_POSTED in _prompt_text(league)
    since = league.events[before:]
    undone = since.index(("delete_channel", AMEND_CHANNEL, AMEND_CHANNEL))
    [race] = league.sent_to(RESULTS_CHANNEL)
    assert undone < since.index(("send", RESULTS_CHANNEL, race))
    assert [event for event in since if event[1] == STANDINGS_CHANNEL] == [
        ("edit", STANDINGS_CHANNEL, standings)
    ]
    assert undone < since.index(("edit", STANDINGS_CHANNEL, standings))
    assert (await _channel_row(league.db_path))["results_posted"] == 1


async def _ask_report_approval(
    league: ReviewLeague, *, prompt: int = PROMPT, penalised: bool = True,
) -> None:
    """Alex approves round 3's reports on the review's prompt *prompt*, one penalty staged against
    Liam where *penalised*."""
    await league.bot.change_queue.ask(
        "results.reports.approve",
        {"round_id": ROUND_ID, "division_id": DIVISION_ID,
         "staged": [penalty(LIAM).to_payload()] if penalised else [], "pardons": [],
         "prompt_message_id": prompt, "approval_message_id": None},
        actor=tier_member("manager", display_name="Alex", name="Alex#0001"),
        what="✅ Approve on round 3's penalty review",
    )


async def test_recovery_leaves_alone_a_round_whose_review_is_in_hand(tmp_path):
    from leaguebot.results.services.submission.submission_recovery import (
        recover_orphaned_submission_channels,
    )

    league = await _league(tmp_path, name="recover_in_hand", in_review=True,
                           results_posted=True, prompt=PROMPT,
                           round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)
    await _ask_report_approval(league)


    await restart_queue(league.bot)
    await recover_orphaned_submission_channels(league.bot, queue=league.bot.change_queue)

    assert await changes_of(league.db_path, KIND) == []
    assert PROMPT in league.channel(SUBMISSION_CHANNEL).messages


async def test_recovery_leaves_alone_a_round_whose_approval_is_stopped(tmp_path):
    """The session is scored by a points configuration, so the approval's recalculation is
    reached and its failure stops the approval at `apply` (a session with none is skipped)."""
    league = await _league(tmp_path, name="recover_stopped", in_review=True,
                           results_posted=True, prompt=PROMPT,
                           round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE session_results SET config_name = 'Standard'")
        await db.commit()
    with points_fail():
        await _ask_report_approval(league)
        await run_queue(league.bot)
    assert await stopped_at(league) == "apply"

    await _recover(league)

    assert await changes_of(league.db_path, KIND) == []
    assert await stopped_at(league) == "apply"
    assert _prompts(league) == []


async def test_recovery_leaves_alone_a_round_whose_paste_is_queued_or_stopped(tmp_path):
    """The last paste of round 3 has asked for its review, every session's results in and the
    review flag still down, and the open waits behind an earlier job the queue is stopped at. A
    restart finds the round with no review open, as a first paste cut short would look, but the
    open is in hand on the queue: the results and the submission channel are kept and the review
    is not asked for twice. Once the stopped job is retried, the
    review opens."""
    league = await _league(tmp_path, name="recover_queued_paste")
    holder = await block_queue(league)
    await _open(league)
    assert await stopped_at(league) == "block"
    assert (await _channel_row(league.db_path))["in_penalty_review"] == 0

    await _recover(league)

    assert len(await changes_of(league.db_path, KIND)) == 1
    assert ("delete_channel", SUBMISSION_CHANNEL, SUBMISSION_CHANNEL) not in league.events
    assert (await _channel_row(league.db_path))["closed"] == 0
    async with get_connection(league.db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM session_results WHERE round_id = ?",
                                  (ROUND_ID,))
        assert (await cursor.fetchone())[0] == 1

    holder["fail"] = False
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert (await _channel_row(league.db_path))["in_penalty_review"] == 1
    assert len(_prompts(league)) == 1
    assert len(await changes_of(league.db_path, KIND)) == 1


@pytest.mark.parametrize("split", [
    pytest.param(False, id="one-message-each"),
    pytest.param(True, id="two-parts-each"),
])
async def test_recovery_reopens_a_report_stage_through_the_queue_replacing_the_old_prompt(
    tmp_path, split,
):
    """Round 3 was in its report stage when the bot stopped, its interim results out, its
    prompt 8900 standing and the approval message of a staged list, 8901, saved on its row. The
    start-up puts the review back: one change on the league lane, carrying both ids, posts the
    fresh prompt itself and deletes the old prompt and the approval message; nothing is asked of
    the round's lane. Where the old prompt and approval message each stood in two parts (#722),
    every part of both is deleted once the fresh prompt stands, and the row names the fresh
    prompt's parts alone, its buttons registered on the last of them."""
    league = await _league(tmp_path, name="recover_report", in_review=True,
                           results_posted=True, prompt=PROMPT,
                           round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE round_submission_channels SET approval_message_id = ?",
                         (APPROVAL,))
        if split:
            await db.execute(
                "UPDATE round_submission_channels SET prompt_message_ids = ?, "
                "approval_message_ids = ?",
                (json.dumps([EARLIER_PROMPT_PART, PROMPT]),
                 json.dumps([EARLIER_APPROVAL_PART, APPROVAL])),
            )
        await db.commit()
    old = [PROMPT, APPROVAL]
    if split:
        league.channel(SUBMISSION_CHANNEL).seed(EARLIER_PROMPT_PART, "penalty review, part 1")
        league.channel(SUBMISSION_CHANNEL).seed(EARLIER_APPROVAL_PART, "approve, part 1")
        old += [EARLIER_PROMPT_PART, EARLIER_APPROVAL_PART]

    await _recover(league)

    asked = await changes_of(league.db_path, KIND)
    assert len(asked) == 1
    assert asked[0]["origin"] == "BOT"
    assert (asked[0].get("lane") or "league") == "league"
    assert await changes_of(league.db_path, "results.review.prompt") == []
    payload = json.loads(asked[0]["payload"])
    assert payload["publish"] is False
    prompts = _prompts(league)
    assert len(prompts) == 1
    standing = league.channel(SUBMISSION_CHANNEL).messages
    assert [part for part in old if part in standing] == []
    for part in old:
        assert _at(league, "send", SUBMISSION_CHANNEL, prompts[0]) < _at(
            league, "delete", SUBMISSION_CHANNEL, part
        )
    assert league.sent_to(RESULTS_CHANNEL) == []
    if split:
        row = await _channel_row(league.db_path)
        assert json.loads(row["prompt_message_ids"]) == prompts
        assert row["prompt_message_id"] == prompts[0]
        assert json.loads(row["approval_message_ids"] or "[]") == []
        assert any(call.kwargs.get("message_id") == prompts[0]
                   for call in league.bot.add_view.call_args_list)
    else:
        assert payload["old_prompt_id"] == PROMPT
        assert payload["old_approval_id"] == APPROVAL


@pytest.mark.parametrize("case", ["standing", "already-gone", "prompt-discarded"])
async def test_a_put_back_deletes_the_old_approval_message_and_clears_the_row(tmp_path, case):
    """Round 3 was in its report stage when the bot stopped, its prompt 8900 standing and the
    approval message of a staged list, 8901, saved on its row. The start-up's put-back opens the
    review again as the bot, with both ids (``old_prompt_id`` and ``old_approval_id``). Once the
    fresh prompt stands, the old prompt and the approval message are both deleted, the approval
    message after the new prompt is posted, and the row's ``approval_message_id`` is cleared. Where
    the approval message was already deleted by hand, its deletion completes all the same: the
    queue does not stop. Where the fresh prompt's post fails and is discarded, the review asked
    for again carries both ids, so that both are still deleted once its prompt stands."""
    approval_gone = case == "already-gone"
    league = await _league(tmp_path, name="open_old_approval", in_review=True,
                           results_posted=True, prompt=PROMPT,
                           round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE round_submission_channels SET approval_message_id = ?",
                         (APPROVAL,))
        await db.commit()
    if approval_gone:
        del league.channel(SUBMISSION_CHANNEL).messages[APPROVAL]

    if case == "prompt-discarded":
        league.channel(SUBMISSION_CHANNEL).fail_when = (
            lambda _content, kwargs: type(kwargs.get("view")).__name__ == "PenaltyReviewView"
        )

    await _open(league, by_bot=True, publish=False, old_prompt_id=PROMPT,
                old_approval_id=APPROVAL)
    if case == "prompt-discarded":
        assert await stopped_at(league) is not None
        await discard_job(league.bot, run=False)
        league.channel(SUBMISSION_CHANNEL).fail_when = None
        await run_queue(league.bot)
        import json

        again = json.loads((await changes_of(league.db_path, KIND))[-1]["payload"])
        assert again["old_prompt_id"] == PROMPT
        assert again["old_approval_id"] == APPROVAL

    assert await stopped_at(league) is None
    [prompt] = _prompts(league)
    standing = league.channel(SUBMISSION_CHANNEL).messages
    assert PROMPT not in standing and APPROVAL not in standing
    if not approval_gone:
        assert _at(league, "send", SUBMISSION_CHANNEL, prompt) < _at(
            league, "delete", SUBMISSION_CHANNEL, APPROVAL
        )
    assert (await _channel_row(league.db_path))["approval_message_id"] is None


async def test_recovery_reopens_a_review_whose_open_was_discarded(tmp_path):
    """The paste asked for the review, its `open` save failed and was discarded, and the review
    `close` asked for again was dropped at its check (the league's server was out of the bot's
    cache then): nothing is in hand, and the round awaits its review. A restart asks for it, as
    the bot, and it opens with its results posted; the results are not taken for a first paste cut
    short and deleted.

    The server is what is missing, not the channel: a deleted channel is replaced, and one Discord
    refuses messages in stops the opening only at its prompt, the round already in its review."""
    league = await _league(tmp_path, name="recover_discarded_open")
    await _fail_the_open_save(league.db_path, True)
    await _open(league)
    assert await stopped_at(league) == "open"
    await discard_job(league.bot, run=False)
    await _fail_the_open_save(league.db_path, False)
    league.bot.get_guild = MagicMock(return_value=None)
    await run_queue(league.bot)
    assert await stopped_at(league) is None
    assert (await _channel_row(league.db_path))["in_penalty_review"] == 0
    league.bot.get_guild = MagicMock(return_value=league.guild)

    await _recover(league)

    asked = await changes_of(league.db_path, KIND)
    assert len(asked) == 3
    assert asked[2]["origin"] == "BOT"
    assert len(_prompts(league)) == 1
    assert len(league.sent_to(RESULTS_CHANNEL)) == 1
    assert (await _channel_row(league.db_path))["in_penalty_review"] == 1
    async with get_connection(league.db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM session_results WHERE round_id = ?",
                                  (ROUND_ID,))
        assert (await cursor.fetchone())[0] == 1


@pytest.mark.parametrize("split, approval", [
    pytest.param(False, False, id="one-message"),
    pytest.param(True, False, id="two-parts"),
    pytest.param(False, True, id="approval-question-standing"),
])
async def test_recovery_reposts_the_appeals_prompt_replacing_the_old_one(tmp_path, split, approval):
    """The appeals prompt is posted again as a change, its id saved for the next restart and its
    view registered so its buttons keep working across the next restart too. Where the old
    appeals prompt stood in two parts (#722), both are deleted, and the row names the fresh
    prompt's parts alone.

    Where No Changes / Confirm had posted the appeals review's approval question (8901) before
    the bot stopped, its id on the submission row (#783), the restart deletes it too, after the
    fresh appeals prompt is posted, and the row no longer names it: its Approve would otherwise
    stand beside a review that holds no question."""
    league = await _league(tmp_path, name="recover_appeals", in_review=True,
                           results_posted=True, appeals_prompt=OLD_APPEALS_PROMPT,
                           round_status=RoundStatus.AWAITING_APPEAL_VERDICTS.value)
    league.channel(SUBMISSION_CHANNEL).seed(OLD_APPEALS_PROMPT, "appeals review")
    if approval:
        async with get_connection(league.db_path) as db:
            await db.execute(
                "UPDATE round_submission_channels SET approval_message_id = ?, "
                "approval_message_ids = ?",
                (APPROVAL, json.dumps([APPROVAL])),
            )
            await db.commit()
    old = [OLD_APPEALS_PROMPT]
    if split:
        league.channel(SUBMISSION_CHANNEL).seed(EARLIER_APPEALS_PART, "appeals review, part 1")
        async with get_connection(league.db_path) as db:
            await db.execute(
                "UPDATE round_submission_channels SET appeals_prompt_message_ids = ?",
                (json.dumps([EARLIER_APPEALS_PART, OLD_APPEALS_PROMPT]),),
            )
            await db.commit()
        old.append(EARLIER_APPEALS_PART)

    await _recover(league)

    asked = await changes_of(league.db_path, "results.appeals.open")
    assert len(asked) == 1
    assert asked[0]["origin"] == "BOT"
    prompts = _prompts(league, "AppealsReviewView")
    assert len(prompts) == 1
    assert [part for part in old if part in league.channel(SUBMISSION_CHANNEL).messages] == []
    assert (await _channel_row(league.db_path))["appeals_prompt_message_id"] == prompts[0]
    if split:
        row = await _channel_row(league.db_path)
        assert json.loads(row["appeals_prompt_message_ids"]) == prompts
    assert any(call.kwargs.get("message_id") == prompts[0]
               for call in league.bot.add_view.call_args_list)
    assert await changes_of(league.db_path, KIND) == []
    if approval:
        assert APPROVAL not in league.channel(SUBMISSION_CHANNEL).messages
        assert _at(league, "send", SUBMISSION_CHANNEL, prompts[0]) < _at(
            league, "delete", SUBMISSION_CHANNEL, APPROVAL
        )
        row = await _channel_row(league.db_path)
        assert row["approval_message_id"] is None and row["approval_message_ids"] is None


async def _ask_appeals_approval(league: ReviewLeague) -> None:
    """Approve on round 3's appeals review, pressed by the league manager Alex on the standing
    appeals prompt: one upheld appeal, Liam's 5-second penalty taken back. Not yet run."""
    await league.bot.change_queue.ask(
        "results.appeals.approve",
        {"round_id": ROUND_ID, "division_id": DIVISION_ID,
         "staged": [penalty(LIAM, seconds=-5).to_payload()],
         "appeals_prompt_message_id": OLD_APPEALS_PROMPT},
        actor=tier_member("manager", display_name="Alex", name="Alex#0001"),
        what="✅ Approve on round 3's appeals review",
    )


async def test_recovery_leaves_alone_a_round_whose_appeals_approval_is_in_hand(tmp_path):
    """Round 3 awaits its appeal verdicts, its appeals prompt standing, and Approve on it waits
    on the queue when the bot restarts. Restart recovery asks no reopening of the appeals review,
    and the old prompt stands for the approval to take down."""
    from leaguebot.results.services.submission.submission_recovery import (
        recover_orphaned_submission_channels,
    )

    league = await _league(tmp_path, name="recover_appeals_in_hand", in_review=True,
                           results_posted=True, appeals_prompt=OLD_APPEALS_PROMPT,
                           round_status=RoundStatus.AWAITING_APPEAL_VERDICTS.value)
    league.channel(SUBMISSION_CHANNEL).seed(OLD_APPEALS_PROMPT, "appeals review")
    await _ask_appeals_approval(league)


    await restart_queue(league.bot)
    await recover_orphaned_submission_channels(league.bot, queue=league.bot.change_queue)

    assert await changes_of(league.db_path, APPEALS_OPEN) == []
    assert OLD_APPEALS_PROMPT in league.channel(SUBMISSION_CHANNEL).messages


async def test_recovery_leaves_alone_a_round_whose_appeals_approval_is_stopped(tmp_path):
    """Round 3's appeals approval stopped at its save, the points failing to recalculate (the
    session scored by a points configuration, so the recalculation is reached). Restart recovery
    asks no reopening of the appeals review: the approval stays stopped at `apply` and no new
    appeals prompt is posted."""
    league = await _league(tmp_path, name="recover_appeals_stopped", in_review=True,
                           results_posted=True, appeals_prompt=OLD_APPEALS_PROMPT,
                           round_status=RoundStatus.AWAITING_APPEAL_VERDICTS.value)
    league.channel(SUBMISSION_CHANNEL).seed(OLD_APPEALS_PROMPT, "appeals review")
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE session_results SET config_name = 'Standard'")
        await db.commit()
    with points_fail():
        await _ask_appeals_approval(league)
        await run_queue(league.bot)
    assert await stopped_at(league) == "apply"

    await _recover(league)

    assert await changes_of(league.db_path, APPEALS_OPEN) == []
    assert await stopped_at(league) == "apply"
    assert _prompts(league, "AppealsReviewView") == []


APPEALS_OPEN = "results.appeals.open"


@pytest.mark.parametrize("job", [
    pytest.param("open", id="open"),
    pytest.param("close", id="close"),
])
async def test_the_appeals_reopening_s_jobs_cannot_be_discarded(tmp_path, job):
    """Round 3 was awaiting its appeal verdicts, its appeals prompt 8950 standing, when the bot
    stopped. At the restart the prompt is asked for again, and the save of the reopening's first
    job (`open`, which plans the prompt) or of its last (`close`) fails, stopping the queue there.
    A league admin's Discard on it is refused, saying round 3 in Pro's appeals review would have no
    prompt and the round would not become final until the bot restarts; the queue stays stopped
    there. Once the fault is lifted, a Retry finishes the reopening: one appeals prompt stands, its
    id saved on the round's row, and the old prompt 8950 is gone."""
    league = await _league(tmp_path, name=f"appeals_reopen_{job}", in_review=True,
                           results_posted=True, appeals_prompt=OLD_APPEALS_PROMPT,
                           round_status=RoundStatus.AWAITING_APPEAL_VERDICTS.value)
    league.channel(SUBMISSION_CHANNEL).seed(OLD_APPEALS_PROMPT, "appeals review")
    await _refuse_the_job(league.db_path, APPEALS_OPEN, True, job=job)

    await _recover(league)
    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == job

    refused = await discard_job(league.bot)

    assert acknowledgement(refused) == (
        "⛔ This job can't be discarded: without it round 3 in **Pro**'s appeals review would "
        "have no prompt, and the round would not become final, until the bot restarts. Fix what "
        "stopped it and press **Retry**."
    )
    assert (await stopped_job(league.db_path))["id"] == stopped["id"]

    await _refuse_the_job(league.db_path, APPEALS_OPEN, False, job=job)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    [prompt] = _prompts(league, "AppealsReviewView")
    assert (await _channel_row(league.db_path))["appeals_prompt_message_id"] == prompt
    assert OLD_APPEALS_PROMPT not in league.channel(SUBMISSION_CHANNEL).messages
    [change] = await changes_of(league.db_path, APPEALS_OPEN)
    assert change["state"] == "DONE"


async def test_an_appeals_reopening_whose_round_moved_on_is_dropped_on_retry(tmp_path):
    """Round 3 was awaiting its appeal verdicts, its appeals prompt 8950 standing, when the bot
    stopped. At the restart the prompt is asked for again, and the save of the reopening's first
    job fails, stopping the queue at `open`. While it stands stopped round 3 becomes final and its
    submission channel's row is closed. Once the fault is lifted, a Retry finds the round no longer
    awaiting its appeals and drops the job: the reopening finishes, nothing is left stopped, no
    appeals prompt is posted and the old prompt 8950 is left as it stood."""
    league = await _league(tmp_path, name="appeals_reopen_moved_on", in_review=True,
                           results_posted=True, appeals_prompt=OLD_APPEALS_PROMPT,
                           round_status=RoundStatus.AWAITING_APPEAL_VERDICTS.value)
    league.channel(SUBMISSION_CHANNEL).seed(OLD_APPEALS_PROMPT, "appeals review")
    await _refuse_the_job(league.db_path, APPEALS_OPEN, True, job="open")
    await _recover(league)
    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "open"
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE rounds SET status = 'FINAL' WHERE id = ?", (ROUND_ID,))
        await db.execute(
            "UPDATE round_submission_channels SET closed = 1 WHERE round_id = ?", (ROUND_ID,)
        )
        await db.commit()
    await _refuse_the_job(league.db_path, APPEALS_OPEN, False, job="open")

    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert _prompts(league, "AppealsReviewView") == []
    assert OLD_APPEALS_PROMPT in league.channel(SUBMISSION_CHANNEL).messages
    [change] = await changes_of(league.db_path, APPEALS_OPEN)
    assert change["state"] == "DONE"


async def test_recovery_closes_a_final_round_left_with_an_open_channel(tmp_path):
    """Only a run from before #439 can leave a final round with its channel open. It is closed,
    with a line, rather than its dead review posted again at every restart, and the row of a
    points-configuration picker left standing in it goes with it."""
    league = await _league(tmp_path, name="recover_final", in_review=True,
                           results_posted=True, prompt=PROMPT,
                           round_status=RoundStatus.FINAL.value)
    await plant_picker(league.db_path, ROUND_ID, SUBMISSION_CHANNEL)

    await _recover(league)

    assert len(await changes_of(league.db_path, "results.review.close_stale")) == 1
    assert ("delete_channel", SUBMISSION_CHANNEL, SUBMISSION_CHANNEL) in league.events
    assert await picker_rows(league.db_path) == []
    assert (await _channel_row(league.db_path))["closed"] == 1
    assert _prompts(league) == []
    assert _prompts(league, "AppealsReviewView") == []
    assert "round 3" in league.log().lower()


async def test_recovery_no_longer_warns_of_penalties_already_applied(tmp_path):
    """The queue carries what was staged, so "already applied" can no longer happen: the
    warning is gone, and the column it read with it."""
    league = await _league(tmp_path, name="recover_no_warning", in_review=True,
                           results_posted=True, prompt=PROMPT,
                           round_status=RoundStatus.AWAITING_REPORT_VERDICTS.value)

    await _recover(league)

    assert "staged_penalties" not in await _channel_row(league.db_path)
    assert not any("already applied" in text.lower()
                   for text in _contents(league, SUBMISSION_CHANNEL))
    assert len(_prompts(league)) == 1


# ---------------------------------------------------------------------------
# A review's old parts in one channel come down by one job (#637)
# ---------------------------------------------------------------------------


def _restart_steps() -> list[Any]:
    """A restart of round 3's review whose old prompt and old approval question each stand in two
    parts in channel 600, the buttons on the second."""
    from leaguebot.results.services.review.review_open_change import prompt_steps

    return prompt_steps({
        "round_id": 3, "old_prompt_ids": [8890, 8900], "old_prompt_id": 8900,
        "old_approval_ids": [8891, 8901], "old_approval_id": 8901,
    }, 600)


def _appeals_stage_steps() -> list[Any]:
    """Round 3's appeals stage put up, the stage-one prompt and approval question each standing
    in two parts in channel 600."""
    from leaguebot.results.services.review.review_open_change import appeals_stage_steps

    return appeals_stage_steps({
        "round_id": 3, "division_id": 1, "channel_id": 600, "takedowns": [
            {"message_id": 8890, "what": "penalty review prompt"},
            {"message_id": 8900, "what": "penalty review prompt"},
            {"message_id": 8891, "what": "penalty approval message"},
            {"message_id": 8901, "what": "penalty approval message"},
        ],
    })


@pytest.mark.parametrize("planned, name, job", [
    pytest.param(_restart_steps, "delete_message", {
        "channel_id": 600, "message_ids": [8890, 8900], "what": "penalty review prompt",
        "kind": "owned",
    }, id="restart"),
    pytest.param(_restart_steps, "withdraw_approval", {
        "round_id": 3, "channel_id": 600, "message_ids": [8891, 8901],
        "what": "penalty approval message", "kind": "owned",
    }, id="restart-approval"),
    pytest.param(_appeals_stage_steps, "delete_message", {
        "channel_id": 600, "message_ids": [8890, 8900, 8891, 8901],
        "what": "penalty review prompt and penalty approval message", "kind": "owned",
    }, id="appeals-stage"),
])
def test_a_restart_and_an_appeals_stage_plan_one_delete_for_every_part(planned, name, job):
    """A restart of round 3's review plans its old prompt's two parts in channel 600 taken down,
    and its old approval question's two parts withdrawn; putting its appeals stage up plans the
    stage-one prompt's and approval question's four parts taken down. Each plans one job carrying
    every part, in order, the buttons last, in the bot-owned channel, named by the distinct things
    it takes down joined by "and": the old prompt's and the takedowns a `delete_message`, the
    approval question a `withdraw_approval` naming its round, whose record clears the row."""
    jobs = [step.payload for step in planned() if step.name == name]

    assert jobs == [job]
