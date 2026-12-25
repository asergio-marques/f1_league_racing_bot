"""Opening a round's results submission on the change queue (#439, slice 6b, C45).

At a round's start its timer asks the queue for `results.submission.open`, as the bot. The change's
jobs move the round off NOT_RUN in a save of their own (`start_round`), create the round's
submission channel in the interaction channel's category and record it (`create_channel`, results
spec :244), post
the opening that pings the league managers' role (`post_opening`) and the first session's prompt
(`post_prompt`). The channel's creation cannot be discarded: without it the round would never have
its results submitted, so Discard on it is refused and only Retry clears it (core spec :130,
decision 12 of the slice). A round whose start falls while the queue is stopped stays not run, and
so cancellable, until the stop clears and the queue reaches it (Q17).

The league is `ongoing_league`'s, results on: Pro's round 3 is NOT_RUN, its results channel 606; the
league's interaction channel stands in a category of the server's; the server creates each text
channel asked of it as a channel double of the league's. The change is asked as its timer asks it.
"""
from __future__ import annotations

import inspect
import itertools
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from leaguebot.core.models.round import RoundFormat
from leaguebot.results.services.submission.result_submission_service import get_sessions_for_format
from leaguebot.results.utils import results_formatter
from tests.support.change_queue import (
    acknowledgement,
    change_rows,
    discard_job,
    http_error,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
)
from tests.support.review_league import block_queue, channel
from tests.support.season_league import (
    DIVISIONS,
    LEWIS,
    MAX,
    PRO,
    SeasonLeague,
    amend_round,
    amendment_changes,
    ongoing_league,
    profile_id,
    round_id,
)

KIND = "results.submission.open"
ROUND_3 = round_id(PRO, 3)

_new_ids = itertools.count(7600)


async def _league(tmp_path: Any, **options: Any) -> SeasonLeague:
    """The league of the module docstring, its server creating text channels. Gives the league;
    the ids of the channels created are kept in `league.created`."""
    league = await ongoing_league(tmp_path, **options)
    league.created = []
    league.bot.interaction_channel.category = MagicMock(name="the interaction channel's category")
    league.create_fails = None

    async def _create(name: str, **kwargs: Any) -> Any:
        if league.create_fails is not None:
            raise league.create_fails
        made = league._recording(channel(next(_new_ids), league.events))
        made.name = name
        made.category = kwargs.get("category")
        made.guild = league.guild
        league.channels[made.id] = made
        league.created.append(made.id)
        return made

    league.guild.create_text_channel = AsyncMock(side_effect=_create)
    return league


async def _ask(league: SeasonLeague, round_: int = ROUND_3) -> None:
    """Ask the queue to open *round_*'s submission as its round-start timer does, as the bot; the
    queue is not run."""
    from leaguebot.framework.models.change import ChangeOrigin

    await league.bot.change_queue.ask(
        KIND, {"round_id": round_}, what="opening round 3's results submission",
        origin=ChangeOrigin.BOT,
    )


async def _status(league: SeasonLeague, round_: int = ROUND_3) -> str:
    [row] = await league.rows("SELECT status FROM rounds WHERE id = ?", round_)
    return row["status"]


async def _submission(league: SeasonLeague, round_: int = ROUND_3) -> list[dict[str, Any]]:
    return await league.rows(
        "SELECT channel_id, closed FROM round_submission_channels WHERE round_id = ?", round_
    )


async def _first_session_label(league: SeasonLeague) -> str:
    [row] = await league.rows("SELECT format FROM rounds WHERE id = ?", ROUND_3)
    fmt = RoundFormat(row["format"])
    first = get_sessions_for_format(fmt)[0]
    return results_formatter.format_session_label(first, is_sprint=fmt is RoundFormat.SPRINT)


async def _open_changes(league: SeasonLeague) -> list[dict[str, Any]]:
    return [row for row in await change_rows(league.db_path) if row["kind"] == KIND]


async def test_the_round_start_asks_and_the_queue_opens_the_channel_with_its_opening_and_first_prompt(
    tmp_path,
):
    """Round 3's start asks the queue to open its submission: nothing is created as it is asked.
    The queue then creates one channel in the interaction channel's category (results spec :244),
    records it as round 3's open submission, and posts in it the opening ("Results submission
    open for **Round 3** (Pro)", naming its sessions, Qualifying and Race) and then the first
    session's prompt. The round-start timer's callback asks the queue rather than running the
    submission itself."""
    from leaguebot.results import wiring

    league = await _league(tmp_path)

    await _ask(league)
    assert league.created == []
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    assert league.channel(made).category is league.bot.interaction_channel.category
    assert await _submission(league) == [{"channel_id": made, "closed": 0}]
    opening, prompt = league.texts(made)
    assert "Results submission open for **Round 3** (Pro)" in opening
    assert "Qualifying" in opening and "Race" in opening
    assert f"📋 Submit **{await _first_session_label(league)}** results" in prompt
    assert [row["kind"] for row in await _open_changes(league)] == [KIND]
    assert "run_result_submission_job" not in inspect.getsource(
        wiring.register_scheduler_callbacks
    )


async def test_the_round_moves_off_not_run_in_the_open_s_save(tmp_path):
    """Discord refuses to create round 3's channel (Missing Permissions). The queue stops at the
    channel's creation, its notice in the log channel naming the Manage Channels permission the
    bot needs (#456), and round 3 is already awaiting results: its move off NOT_RUN was saved
    with the mark of the job before it, `start_round`. No submission is recorded, and no penalty
    review is asked."""
    league = await _league(tmp_path)
    league.create_fails = http_error(discord.Forbidden, status=403, text="Missing Permissions")

    await _ask(league)
    await run_queue(league.bot)

    job = await stopped_job(league.db_path)
    assert job is not None and job["name"] == "create_channel"
    assert "Manage Channels" in league.log()
    assert await _status(league) == "AWAITING_RESULTS"
    [change] = await _open_changes(league)
    [start] = [step for step in await step_rows(league.db_path, change["id"])
               if step["name"] == "start_round"]
    assert start["done_at"] is not None
    assert league.created == []
    assert await league.rows("SELECT round_id FROM round_submission_channels") == []
    assert [row for row in await change_rows(league.db_path)
            if row["kind"] == "results.review.open"] == []


NO_LINEUP = "#947: a round keeps no lineup of the seats held as it started"


async def _lineup(league: SeasonLeague) -> dict[int, str]:
    """Round 3's lineup: each driver's account and the team it gives them."""
    return {
        int(row["account"]): row["team"]
        for row in await league.rows(
            "SELECT dp.discord_user_id AS account, ti.name AS team FROM round_lineups rl "
            "JOIN driver_profiles dp ON dp.id = rl.driver_profile_id "
            "JOIN team_instances ti ON ti.id = rl.team_instance_id WHERE rl.round_id = ?", ROUND_3,
        )
    }


@pytest.mark.xfail(strict=True, reason=NO_LINEUP)
async def test_starting_a_round_records_its_lineup_in_the_same_save(tmp_path):
    """Lewis and Max hold confirmed seats at Ferrari in Pro as round 3 starts. The save that moves
    the round off NOT_RUN records its lineup: while a fault refuses the lineup's rows the queue
    stops at `start_round` with the round still NOT_RUN; once it is lifted and the job retried the
    round awaits results and its lineup holds the two at Ferrari."""
    league = await _league(tmp_path)
    await league.write(
        "CREATE TRIGGER refuse_the_lineup BEFORE INSERT ON round_lineups "
        "BEGIN SELECT RAISE(ABORT, 'disk fault'); END"
    )
    await _ask(league)
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "start_round"
    assert await _status(league) == "NOT_RUN"

    await league.write("DROP TRIGGER refuse_the_lineup")
    await retry_job(league.bot)

    assert await _status(league) == "AWAITING_RESULTS"
    assert await _lineup(league) == {LEWIS: "Ferrari", MAX: "Ferrari"}


@pytest.mark.xfail(strict=True, reason=NO_LINEUP)
async def test_a_start_run_again_by_a_restart_leaves_the_first_lineup_alone(tmp_path):
    """Round 3 starts with Lewis and Max at Ferrari, its submission open. Max then loses his seat,
    and the bot restarts mid-submission: results' recovery clears the submission and opens it
    afresh, running the round's start again. The lineup still holds Max at Ferrari."""
    from leaguebot.results.wiring import start_up_steps

    league = await _league(tmp_path)
    await _start_passed(league, minutes=1)
    await _ask(league)
    await run_queue(league.bot)
    await league.write("DELETE FROM driver_season_assignments WHERE driver_profile_id = ?",
                       profile_id(MAX))
    await league.write("UPDATE team_seats SET driver_profile_id = NULL WHERE driver_profile_id = ?",
                       profile_id(MAX))

    await dict(start_up_steps(league.bot))["orphaned submission channels"]()
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len(await _open_changes(league)) == 2
    assert await _lineup(league) == {LEWIS: "Ferrari", MAX: "Ferrari"}


async def test_a_round_starting_while_the_queue_is_stopped_opens_when_it_clears_and_is_cancellable_till_then(
    tmp_path,
):
    """The queue is stopped at another job when round 3's start asks for its submission. The
    round stays NOT_RUN, so a league manager may still cancel it, and no channel is created. Once
    the stopped job is retried and goes through, the queue opens round 3's submission: the round
    awaits results and its channel is created and recorded."""
    league = await _league(tmp_path)
    holder = await block_queue(league)

    await _ask(league)
    await run_queue(league.bot)

    assert await _status(league) == "NOT_RUN"
    assert league.created == []
    assert await _submission(league) == []

    holder["fail"] = False
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _status(league) == "AWAITING_RESULTS"
    [made] = league.created
    assert await _submission(league) == [{"channel_id": made, "closed": 0}]


async def test_a_round_with_results_off_asks_the_wind_down(tmp_path):
    """The results module is off when round 3 starts. The queue makes round 3 FINAL, creates no
    channel, and asks for the season's wind-down, as the bot."""
    from leaguebot.core.services.seasons.season_lifecycle_service import WIND_DOWN

    league = await _league(tmp_path)
    await league.switch("results", False)

    await _ask(league)
    await run_queue(league.bot)

    assert await _status(league) == "FINAL"
    assert league.created == []
    assert await _submission(league) == []
    assert WIND_DOWN in [row["kind"] for row in await change_rows(league.db_path)]


@pytest.mark.xfail(strict=True, reason=NO_LINEUP)
async def test_a_round_started_with_results_off_records_no_lineup(tmp_path):
    """The results module is off when round 3 starts, so the round ends FINAL with no result ever
    to be entered. No lineup is recorded for it, and no moment one was recorded for."""
    league = await _league(tmp_path)
    await league.switch("results", False)

    await _ask(league)
    await run_queue(league.bot)

    assert await _status(league) == "FINAL"
    assert await _lineup(league) == {}
    [row] = await league.rows("SELECT lineup_recorded_for FROM rounds WHERE id = ?", ROUND_3)
    assert row["lineup_recorded_for"] is None


async def test_a_cancelled_round_s_open_is_dropped(tmp_path):
    """Round 3 was cancelled before the queue reached its opening. The opening is dropped as no
    longer due: the queue does not stop, no channel is created, and round 3 stays CANCELLED."""
    league = await _league(tmp_path)
    await _ask(league)
    await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", ROUND_3)

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert league.created == []
    assert await _submission(league) == []
    assert await _status(league) == "CANCELLED"


async def test_a_second_open_asked_while_the_first_is_stopped_is_dropped_once_the_channel_stands(
    tmp_path,
):
    """Test mode's advance asks round 3's opening twice: the first stops at the channel's
    creation (Discord refuses it), and the second is asked behind it. Once the refusal clears and
    the first is retried, the second finds the submission open and is dropped as no longer due:
    one channel is made, and the queue does not stop."""
    league = await _league(tmp_path)
    league.create_fails = http_error(discord.Forbidden, status=403, text="Missing Permissions")
    await _ask(league)
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "create_channel"
    await _ask(league)

    league.create_fails = None
    await retry_job(league.bot)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    assert await _submission(league) == [{"channel_id": made, "closed": 0}]


async def test_an_open_with_no_results_channel_stops_the_queue_naming_the_command(tmp_path):
    """Pro has no results channel set when round 3 starts. The queue stops rather than passing
    over it, its stop notice in the log channel naming `/results channel results`, and no
    channel is created. Once the channel is set again (606) and the job retried, the submission
    opens: one channel is created and recorded, the queue runs clear, and round 3 awaits its
    results (#456)."""
    league = await _league(tmp_path)
    await league.write(
        "UPDATE division_results_config SET results_channel_id = NULL WHERE division_id = ?", PRO,
    )

    await _ask(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is not None
    assert "/results channel results" in league.log()
    assert league.created == []

    await league.write(
        "UPDATE division_results_config SET results_channel_id = 606 WHERE division_id = ?", PRO,
    )
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    assert await _submission(league) == [{"channel_id": made, "closed": 0}]
    assert await _status(league) == "AWAITING_RESULTS"


async def test_the_opening_of_a_submission_cannot_be_discarded(tmp_path):
    """Discord refuses to create round 3's channel, so the queue stops at its creation. A league
    admin presses Discard: it is refused, privately, saying round 3 in Pro would never have its
    results submitted; the refusal is written to the log channel and the job still stops the
    queue. Once Discord allows it, a Retry creates and records the channel and posts the opening."""
    league = await _league(tmp_path)
    league.create_fails = http_error(discord.Forbidden, status=403, text="Missing Permissions")
    await _ask(league)
    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "create_channel"

    refused = await discard_job(league.bot)

    assert "would never have its results submitted" in acknowledgement(refused)
    assert "can't be discarded" in league.log()
    assert (await stopped_job(league.db_path))["id"] == stopped["id"]
    assert league.created == []

    league.create_fails = None
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    [made] = league.created
    assert await _submission(league) == [{"channel_id": made, "closed": 0}]
    assert "Results submission open for **Round 3** (Pro)" in league.texts(made)[0]


CANNOT_DISCARD_START = (
    "⛔ This job can't be discarded: without it round 3 in **Pro** would never open for results, "
    "and its season could never be completed. Fix what stopped it and press **Retry**."
)


async def test_starting_the_round_cannot_be_discarded(tmp_path):
    """Round 3 starts, and the save that moves it off NOT_RUN fails, stopping the queue at
    `start_round`. A league admin presses Discard: it is refused, saying round 3 in Pro would never
    open for results and its season could never be completed; the queue stays stopped there and
    round 3 is still NOT_RUN, with no channel created. Once the fault is lifted, a Retry starts the
    round: it awaits results and its submission channel is created and recorded."""
    league = await _league(tmp_path)
    with patch(
        "leaguebot.results.services.submission.submission_changes.set_round_status_on",
        side_effect=RuntimeError("the rounds table is locked"),
    ):
        await _ask(league)
        await run_queue(league.bot)
        stopped = await stopped_job(league.db_path)
        assert stopped is not None and stopped["name"] == "start_round"

        refused = await discard_job(league.bot)

        assert acknowledgement(refused) == CANNOT_DISCARD_START
        assert (await stopped_job(league.db_path))["id"] == stopped["id"]
        assert await _status(league) == "NOT_RUN"
        assert league.created == []

    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _status(league) == "AWAITING_RESULTS"
    [made] = league.created
    assert await _submission(league) == [{"channel_id": made, "closed": 0}]


async def test_a_round_cancelled_while_its_start_stood_stopped_is_dropped_on_retry(tmp_path):
    """Round 3 starts, and the save that moves it off NOT_RUN fails, stopping the queue at
    `start_round`. While it stands stopped a league manager cancels round 3. Once the fault is
    lifted, a Retry finds the round cancelled and drops the start as no longer due: the queue runs
    on, no channel is created and round 3 stays CANCELLED."""
    league = await _league(tmp_path)
    with patch(
        "leaguebot.results.services.submission.submission_changes.set_round_status_on",
        side_effect=RuntimeError("the rounds table is locked"),
    ):
        await _ask(league)
        await run_queue(league.bot)
        stopped = await stopped_job(league.db_path)
        assert stopped is not None and stopped["name"] == "start_round"
    await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", ROUND_3)

    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert league.created == []
    assert await _submission(league) == []
    assert await _status(league) == "CANCELLED"


# ---------------------------------------------------------------------------
# A round start missed while the bot was down (#450)
# ---------------------------------------------------------------------------

#: The name of results' start-up step that catches up the round starts missed while the bot was
#: down, as `start_up_steps(bot)` gives it.
MISSED_STARTS = "missed round starts"


async def _start_passed(league: SeasonLeague, round_: int = ROUND_3, **ago: float) -> None:
    """Move *round_*'s start to the given time before the queue's clock (*ago*, as `timedelta`
    takes it)."""
    from datetime import timedelta, timezone

    when = (league.clock.now - timedelta(**ago)).astimezone(timezone.utc).isoformat()
    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?", when, round_)


async def _catch_up(league: SeasonLeague) -> None:
    """Run results' start-up step that catches up the round starts missed, as the start-up sweep
    runs it, before the queue runs."""
    from leaguebot.results.wiring import start_up_steps

    await dict(start_up_steps(league.bot))[MISSED_STARTS]()


async def _fire_job(league: SeasonLeague, monkeypatch: Any, round_: int = ROUND_3) -> None:
    """Fire *round_*'s `results` job, as APScheduler runs it: through the one runner, which looks
    up the handler the builder registered for `results`. The league's scheduler is a double, so
    the runner is handed the handlers the builder signed up on it through `register_timer`; the
    runner swallows a handler's fault, so one that raises is raised again here."""
    from types import SimpleNamespace

    from leaguebot.framework.services.jobs import scheduler as scheduler_service

    handlers = {
        call.args[0]: call.args[1]
        for call in league.bot.scheduler_service.register_timer.call_args_list
    }
    faults: list[BaseException] = []

    async def _handler(key: int) -> None:
        try:
            await handlers["results"](key)
        except Exception as fault:  # noqa: BLE001 — raised again below, past the runner
            faults.append(fault)

    monkeypatch.setattr(scheduler_service, "_GLOBAL_SERVICE",
                        SimpleNamespace(
        _timer_callbacks={"results": _handler}, _report=AsyncMock(),
    ))
    await scheduler_service._one_off_timer_job("results", round_)
    if faults:
        raise faults[0]


async def _opened_rounds(league: SeasonLeague) -> list[int]:
    """The round of each opening asked of the queue, in the order asked."""
    import json

    return [json.loads(row["payload"])["round_id"] for row in await _open_changes(league)]


async def test_a_round_whose_start_passed_while_the_bot_was_down_opens_at_the_restart(tmp_path):
    """Round 3's start fell two hours before the bot's clock, while the bot was down, and its
    `results` job was lost with the stop. At the restart results' catch-up asks the queue to open
    round 3's submission, as its job would have, and the queue opens it: round 3 awaits results and
    its one channel is created and recorded, with its opening posted. Rounds 1 and 2, raced already,
    and round 4, whose start is ahead, are asked nothing."""
    league = await _league(tmp_path)
    await _start_passed(league, hours=2)

    await _catch_up(league)
    await run_queue(league.bot)

    assert await _opened_rounds(league) == [ROUND_3]
    assert await stopped_job(league.db_path) is None
    assert await _status(league) == "AWAITING_RESULTS"
    [made] = league.created
    assert await _submission(league) == [{"channel_id": made, "closed": 0}]
    assert "Results submission open for **Round 3** (Pro)" in league.texts(made)[0]


async def test_a_round_start_that_cannot_be_asked_is_reported_once_and_the_next_round_s_still_is(
    tmp_path,
):
    """Rounds 3 and 4 of Pro both started while the bot was down, three hours and one hour before
    its clock, and neither has been opened. At the restart the queue refuses round 3's opening.
    Run through the start-up sweep, results' "missed round starts" step still asks round 4's
    opening; the error the step raised is results' own and names round 3 alone, with the queue's
    error; and the sweep posts one line to the log channel, naming round 3 in core's form,
    "round 3 in **Pro**" (#287, B11)."""
    from tests.support.start_up_sweep import round_failures, run_results_start_up_step

    league = await _league(tmp_path)
    round_4 = round_id(PRO, 4)
    await _start_passed(league, hours=3)
    await _start_passed(league, round_4, hours=1)
    refused = RuntimeError("the database is locked")
    ask = league.bot.change_queue.ask

    async def refusing(kind: str, payload: dict[str, Any], *args: Any, **kwargs: Any) -> Any:
        if kind == KIND and payload.get("round_id") == ROUND_3:
            raise refused
        return await ask(kind, payload, *args, **kwargs)

    league.bot.change_queue.ask = refusing

    lines, error = await run_results_start_up_step(league.bot, MISSED_STARTS)

    assert await _opened_rounds(league) == [round_4]
    assert round_failures(error) == {ROUND_3: refused}
    assert lines == [
        "❌ The bot's start-up step `missed round starts` failed for round 3 in **Pro** — "
        "the bot hit an internal fault. The details are in the host's log."
    ]


async def _opened_before_the_stop(league: SeasonLeague) -> None:
    await _ask(league)
    await run_queue(league.bot)


async def _cancelled(league: SeasonLeague) -> None:
    await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", ROUND_3)


async def _in_hand(league: SeasonLeague) -> None:
    league.holder = await block_queue(league)
    await _ask(league)
    await run_queue(league.bot)


async def _stopped_id(league: SeasonLeague) -> int | None:
    """The id of the job the queue is stopped at, or None."""
    stopped = await stopped_job(league.db_path)
    return None if stopped is None else stopped["id"]


@pytest.mark.parametrize(
    ("before", "opened", "channels"),
    [
        pytest.param(_opened_before_the_stop, [ROUND_3], 1, id="opened before the stop"),
        pytest.param(_cancelled, [], 0, id="cancelled"),
        pytest.param(_in_hand, [ROUND_3], 0, id="its opening in hand on a stopped queue"),
    ],
)
async def test_a_round_whose_start_passed_is_not_opened_again_at_the_restart(
    tmp_path, before: Any, opened: list[int], channels: int,
):
    """Round 3's start fell two hours before the bot's clock, and before the bot stopped round 3
    was in one of three states: its submission opened by its job, its channel standing; cancelled
    by a league manager; or its opening asked by its job but in hand, the queue stopped at another
    job ahead of it. At the restart results' catch-up asks no opening of round 3: the openings
    asked of the queue are the job's alone, the queue runs on without stopping anew, and no further
    channel is made (one standing where it was opened, none where cancelled or still in hand)."""
    league = await _league(tmp_path)
    await _start_passed(league, hours=2)
    await before(league)
    stopped = await _stopped_id(league)

    await _catch_up(league)
    await run_queue(league.bot)

    assert await _opened_rounds(league) == opened
    assert await _stopped_id(league) == stopped
    assert len(league.created) == channels


async def test_a_round_whose_amendment_stopped_across_the_restart_moves_its_start_ahead_is_not_opened(
    tmp_path, monkeypatch,
):
    """A league manager amends round 3's moment to a day ahead, and the amendment waits on the
    league's lane behind a change stopped on a failure, across the restart. Round 3's old start
    has fallen two hours before the bot's clock by then. At the restart both results' catch-up and
    the late `results` job find round 3 still not run and ask its opening, once, behind the
    amendment. Once the stopped change is retried the amendment runs first and moves round 3's
    start a day ahead, and the opening is dropped at its check, the start no longer passed: round 3
    stays not run, no channel is made and the queue does not stop (core specification, "Amending
    and cancelling a round")."""
    from datetime import timedelta

    league = await _league(tmp_path)
    league.holder = await block_queue(league)
    await run_queue(league.bot)
    day_ahead = (league.clock.now + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S")
    assert await amend_round(league, "Pro", 3, scheduled_at=day_ahead) is not None
    assert len(await amendment_changes(league)) == 1
    await _start_passed(league, hours=2)

    await _catch_up(league)
    await _fire_job(league, monkeypatch)
    league.holder["fail"] = False
    await retry_job(league.bot)

    assert await _opened_rounds(league) == [ROUND_3]
    assert await stopped_job(league.db_path) is None
    assert await _status(league) == "NOT_RUN"
    assert league.created == []


async def test_a_round_whose_start_passed_while_its_amendment_stood_stopped_opens_once_when_retried(
    tmp_path, monkeypatch,
):
    """A league manager amends round 3's track, leaving its moment, and the amendment waits on the
    league's lane behind a change stopped on a failure. Round 3's start falls two hours before the
    bot's clock while it waits, outside test mode, and both results' catch-up and the late
    `results` job ask its opening, once, behind the amendment. Once the stopped change is retried
    the amendment runs, and the opening, whose start has passed and which is still to be run, opens
    round 3's submission once: it awaits results and one channel is made."""
    league = await _league(tmp_path)
    league.holder = await block_queue(league)
    await run_queue(league.bot)
    assert await amend_round(league, "Pro", 3, track="Hungaroring") is not None
    assert len(await amendment_changes(league)) == 1
    await _start_passed(league, hours=2)

    await _catch_up(league)
    await _fire_job(league, monkeypatch)
    league.holder["fail"] = False
    await retry_job(league.bot)

    assert await _opened_rounds(league) == [ROUND_3]
    assert await stopped_job(league.db_path) is None
    assert await _status(league) == "AWAITING_RESULTS"
    assert len(league.created) == 1


async def test_a_round_whose_start_is_ahead_by_the_bot_s_clock_is_not_opened_at_the_restart(
    tmp_path,
):
    """Round 3's start is an hour before the host's clock but an hour after the bot's: the queue's
    clock, pinned to the host's as the league is built, is put back two hours. At the restart
    results' catch-up asks nothing, judging "passed" by the queue's clock and never the host's:
    round 3 stays not run, and no channel is made."""
    league = await _league(tmp_path)
    await _start_passed(league, hours=1)
    league.clock.advance(hours=-2)

    await _catch_up(league)
    await run_queue(league.bot)

    assert await _opened_rounds(league) == []
    assert await _status(league) == "NOT_RUN"
    assert league.created == []


@pytest.mark.parametrize("weather", [
    pytest.param(False, id="weather off"),
    pytest.param(True, id="weather on, its late job fired too"),
])
async def test_under_test_mode_a_missed_round_start_is_left_to_the_advance(
    tmp_path, monkeypatch, weather: bool,
):
    """Test mode is on, with results on and weather off or on. Round 3's submission is left to
    `/test-mode advance` to open in its turn: with weather off no job is armed for it (core
    specification, "What confirming placements does": each round's results job is armed "save where
    the results module is on and the weather module off under test mode, whose advance then opens it
    by hand"), and with weather on its job stands but a late firing opens nothing, as the
    amendment's catch-up opens a passed round "at once, outside test mode". Round 3's start fell two
    hours before the bot's clock. At the restart results' catch-up runs and, with weather on, round
    3's late `results` job fires too: neither asks an opening, round 3 stays not run, and no channel
    is made."""
    league = await _league(tmp_path, test_mode=True, weather=weather)
    await _start_passed(league, hours=2)

    await _catch_up(league)
    if weather:
        await _fire_job(league, monkeypatch)
    await run_queue(league.bot)

    assert await _opened_rounds(league) == []
    assert await _status(league) == "NOT_RUN"
    assert league.created == []


async def test_under_test_mode_with_weather_on_a_round_start_after_the_restart_opens_on_time(
    tmp_path, monkeypatch,
):
    """Test mode and weather are on, so round 3's `results` job stands (core specification, "What
    confirming placements does"). Round 3's start is an hour after the bot's clock when the bot comes
    up, and results' catch-up runs and asks nothing. The bot's clock then moves two hours on, past
    round 3's start, and its `results` job fires while the bot is up, an hour after the start: the
    handler holds back only a start that passed while the bot was down. Round 3's opening is asked
    of the queue once, and the queue opens it: round 3 awaits results, and one channel is made."""
    league = await _league(tmp_path, test_mode=True, weather=True)
    await _start_passed(league, hours=-1)

    await _catch_up(league)
    assert await _opened_rounds(league) == []
    league.clock.advance(hours=2)
    await _fire_job(league, monkeypatch)
    await run_queue(league.bot)

    assert await _opened_rounds(league) == [ROUND_3]
    assert await _status(league) == "AWAITING_RESULTS"
    assert len(league.created) == 1


@pytest.mark.parametrize("job_first", [
    pytest.param(True, id="the job first"),
    pytest.param(False, id="the catch-up first"),
])
async def test_the_late_job_and_the_catch_up_both_firing_open_the_round_once(
    tmp_path, monkeypatch, job_first: bool,
):
    """Round 3's start fell two hours before the bot's clock, while the bot was down, and its
    `results` job, armed with no lateness limit, survived the stop. At the restart both the late
    job and results' catch-up fire for round 3, in either order, before the queue runs. Round 3's
    opening is asked of the queue once, and the queue opens it once: round 3 awaits results, one
    channel is made and recorded, and the queue does not stop."""
    league = await _league(tmp_path)
    await _start_passed(league, hours=2)

    if job_first:
        await _fire_job(league, monkeypatch)
        await _catch_up(league)
    else:
        await _catch_up(league)
        await _fire_job(league, monkeypatch)
    await run_queue(league.bot)

    assert await _opened_rounds(league) == [ROUND_3]
    assert await stopped_job(league.db_path) is None
    assert await _status(league) == "AWAITING_RESULTS"
    [made] = league.created
    assert await _submission(league) == [{"channel_id": made, "closed": 0}]


# ---------------------------------------------------------------------------
# A called-off round's start posts its notes in place of the opening (#757)
async def test_under_test_mode_with_results_off_advance_offers_a_round_s_start_and_closes_it_final(
    tmp_path,
):
    """Test mode is on and the results module off. Pro's round 3 (Silverstone) is not yet run, its
    start a day ahead, the first start of any round still to run. `/test-mode advance` offers
    round 3's start (phase 4, kind `results`) and runs it through the step results signs up for
    it. The reply says the round closes as final once the queue reaches it, the log names the round
    start; once the queue runs, round 3 is final and no submission channel is made."""
    from datetime import timedelta

    from leaguebot.core.services.test_mode.test_mode_service import (
        AdvanceStatus,
        AdvanceSteps,
        get_next_pending_phase,
        run_advance_step,
    )
    from leaguebot.results.services.submission.submission_changes import advance_step
    from tests.support.pending_steps_hook import pending_steps_read

    league = await _league(tmp_path, results=False, test_mode=True)
    await league.write(
        "UPDATE rounds SET scheduled_at = ? WHERE id = ?",
        (league.clock.now + timedelta(days=1)).isoformat(), ROUND_3,
    )
    steps = AdvanceSteps()
    steps.register_step("results", advance_step(league.bot.change_queue, league.db_path))

    entry = await get_next_pending_phase(
        league.db_path, league.bot.round_jobs, now=league.clock.now,
        pending_steps_read=pending_steps_read(),
    )
    assert entry is not None
    assert (entry["round_id"], entry["phase_number"], entry["kind"]) == (ROUND_3, 4, "results")

    outcome = await run_advance_step(league.bot.round_jobs, entry, advance_steps=steps)
    await run_queue(league.bot)

    assert outcome.status is AdvanceStatus.ASKED
    assert outcome.reply == (
        "⏩ The start of **Pro** — **Round 3** (**Silverstone**) is on the change queue: with "
        "results off, the round closes as final as soon as the queue reaches it."
    )
    assert outcome.log == (
        "  phase: round start (on the change queue)\n  division: Pro\n  round: Round 3"
    )
    assert await _status(league) == "FINAL"
    assert league.created == []
    assert await _submission(league) == []


# ---------------------------------------------------------------------------

#: Pro's results and standings channels, where a called-off round's notes go at its start.
PRO_RESULTS = DIVISIONS[PRO][3].results
PRO_STANDINGS = DIVISIONS[PRO][3].standings
#: The kind of results' change that posts a called-off round's two notes.
CANCELLED_NOTICE_KIND = "results.round.cancelled_notice"


async def test_a_called_off_round_s_start_posts_the_results_and_standings_notes(
    tmp_path, monkeypatch,
):
    """Pro's round 3 (Silverstone) was called off before its start: it is recorded cancelled, not
    as not held, and its `results` timer was kept. Its start passes a minute before the bot's clock
    and the timer fires, and the queue runs. In place of the opening, results' cancelled-notice
    change is asked once and posts its two notes, silently: Pro's results channel gets "📢 **Round
    3 Cancelled: Pro**" then "Round 3 (Silverstone) has been cancelled. No results will be posted
    for it.", and Pro's standings channel the same heading then "Round 3 (Silverstone) has been
    cancelled. The standings do not change for it." No opening is asked, no submission channel is
    made, the queue does not stop, and round 3 stays cancelled."""
    league = await _league(tmp_path)
    await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", ROUND_3)
    await _start_passed(league, minutes=1)

    await _fire_job(league, monkeypatch)
    await run_queue(league.bot)

    asked = [row for row in await change_rows(league.db_path)
             if row["kind"] == CANCELLED_NOTICE_KIND]
    assert len(asked) == 1
    assert await _opened_rounds(league) == []
    assert await stopped_job(league.db_path) is None
    heading = "\U0001f4e2 **Round 3 Cancelled: Pro**\nRound 3 (Silverstone) has been cancelled. "
    for cid, text in ((PRO_RESULTS, "No results will be posted for it."),
                      (PRO_STANDINGS, "The standings do not change for it.")):
        [sent] = league.channel(cid).send.call_args_list
        assert str(sent.args[0]) == heading + text
        assert sent.kwargs.get("silent") is True
    assert league.created == []
    assert await _submission(league) == []
    assert await _status(league) == "CANCELLED"


async def test_a_called_off_round_s_start_before_the_bot_came_up_under_test_mode_is_left_to_advance(
    tmp_path, monkeypatch,
):
    """Test mode and weather are on. Pro's round 3 was called off, recorded cancelled and not as
    not held, and its `results` timer kept. Its start fell two hours before the bot's clock, while
    the bot was down, and at the restart the late timer fires and the queue runs. Nothing is asked
    of the queue for round 3, neither the opening nor the cancelled-notice change, and Pro's
    results and standings channels are sent nothing: the notes are left to `/test-mode advance`,
    as a late start is under test mode."""
    league = await _league(tmp_path, test_mode=True, weather=True)
    await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", ROUND_3)
    await _start_passed(league, hours=2)

    await _fire_job(league, monkeypatch)
    await run_queue(league.bot)

    assert [row for row in await change_rows(league.db_path)
            if row["kind"] in (KIND, CANCELLED_NOTICE_KIND)] == []
    league.channel(PRO_RESULTS).send.assert_not_called()
    league.channel(PRO_STANDINGS).send.assert_not_called()
    assert await _status(league) == "CANCELLED"
