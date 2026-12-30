"""Each results paste a turn on the round's lane (#439, slice 6b, C47).

A league manager's message in a round's open submission channel is taken by
`ResultsCog.on_message`: it is marked ⏳ at once and `results.submission.turn` is asked for it, as
the member's, on the round's own lane (``channel:<submission channel>``). When its turn comes the
change judges the paste against the session the round then expects, saves it or refuses it, posts
"✅ … results saved." and the next session's prompt, and lastly clears the mark. The last paste
hands the penalty review to the league (`results.review.open`) and says the provisional results and
standings are being posted, the penalty review following, with its job number [RES-SUB-053]. A
message typed while a turn still waits in the channel is turned away at once with a note and
deleted. A message from anyone but a league manager is ignored.

The league is `ongoing_league`'s, results on: Pro's rounds 1 and 2 are final, so that round 3 has no
earlier round to wait for [RES-SUB-048], and round 3 awaits results, its submission open in
channel `SUBMISSION_CHANNEL`; the admin (77) holds the league managers' role. The division's seats,
as the paste's validation reads them, are Liam (101) and Marco (102) at Echo, shorthand ECH;
Conor (103) races in Am.
"""
from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from contextlib import ExitStack
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import Verdict
from leaguebot.core.models.round import RoundFormat
from leaguebot.image.models.image_module import RenderNotice
from leaguebot.framework.utils.member_names import member_named
from leaguebot.results.services.submission import result_submission_service, paste_reading
from leaguebot.results.services.submission.result_submission_service import get_sessions_for_format
from leaguebot.results.services.submission.paste_reading import DivisionValidationData
from leaguebot.results.utils import results_formatter
from tests.results.test_rounds_sync_change import _results_drawn
from tests.support.change_queue import (
    MANAGER_ROLE_ID,
    MARK,
    change_rows,
    discard_job,
    followup_edits,
    held_on,
    http_error,
    member_interaction,
    queued_log_lines,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
    typed_message,
)
from tests.support.drawn_notices import (
    linked_section,
    logged_notices,
    standings_drawn_with_a_notice,
)
from tests.support.review_league import block_queue
from tests.support.season_league import (
    ADMIN_ID,
    DIVISIONS,
    LIAM,
    PRO,
    SEASON_NUMBER,
    SUBMISSION_CHANNEL,
    SeasonLeague,
    accept_session,
    ongoing_league,
    open_submission,
    round_id,
)

KIND = "results.submission.turn"
REVIEW_OPEN = "results.review.open"
ROUND_3 = round_id(PRO, 3)
RESULTS = DIVISIONS[PRO][3].results
STANDINGS = DIVISIONS[PRO][3].standings
LANE = f"channel:{SUBMISSION_CHANNEL}"


QUALIFYING, RACE = (
    results_formatter.format_session_label(session, is_sprint=False)
    for session in get_sessions_for_format(RoundFormat.NORMAL)[:2]
)
QUALI_PASTE = "1, <@101>, ECH, Soft, 1:19.000, N/A\n2, <@102>, ECH, Soft, 1:19.500, +0.500"
RACE_PASTE = "1, <@101>, ECH, 1:30:00.000, 1:20.000, N/A\n2, <@102>, ECH, +5.000, 1:21.000, N/A"
#: Conor races in Am, not Pro.
OUTSIDER_PASTE = "1, <@103>, ECH, Soft, 1:19.000, N/A"

_SEATED = DivisionValidationData(
    division_driver_ids={101, 102}, team_of_role={811: 31}, reserve_team_role_id=None,
    driver_team_map={101: 31, 102: 31}, reserve_driver_ids=set(), team_names={31: "Echo"},
    team_of_shorthand={"ech": 31},
)


async def _league(tmp_path: Any, monkeypatch: Any) -> SeasonLeague:
    """The league of the module docstring."""
    league = await ongoing_league(tmp_path)
    league.roles_held[ADMIN_ID] = {MANAGER_ROLE_ID}
    await league.write("UPDATE rounds SET status = 'FINAL' WHERE id = ?", round_id(PRO, 2))
    await league.write("UPDATE rounds SET status = 'AWAITING_RESULTS' WHERE id = ?", ROUND_3)
    await open_submission(league, ROUND_3)
    sub = league.channel(SUBMISSION_CHANNEL)
    if not isinstance(getattr(sub, "posted", None), list):
        sub.posted = []
    monkeypatch.setattr(
        paste_reading, "_build_division_validation_data",
        AsyncMock(return_value=_SEATED),
    )
    return league


async def _type(league: SeasonLeague, content: str, *, author: int = ADMIN_ID) -> Any:
    """*author* types *content* in round 3's submission channel, and the results cog hears it.
    Gives the message."""
    from leaguebot.results.cogs.results_cog import ResultsCog

    message = typed_message(
        league.channel(SUBMISSION_CHANNEL), league._member(author), content,
        created_at=league.clock.now,
    )
    await ResultsCog(league.bot).on_message(message)
    return message


async def _sessions(league: SeasonLeague) -> list[tuple[str, str]]:
    rows = await league.rows(
        "SELECT session_type, status FROM session_results WHERE round_id = ? ORDER BY id", ROUND_3
    )
    return [(row["session_type"], row["status"]) for row in rows]


async def _turns(league: SeasonLeague) -> list[dict[str, Any]]:
    return [row for row in await change_rows(league.db_path) if row["kind"] == KIND]


def _said(league: SeasonLeague) -> str:
    return "\n".join(league.texts(SUBMISSION_CHANNEL))


async def test_a_paste_is_marked_at_once_and_saved_with_the_next_prompt_when_its_turn_comes(
    tmp_path, monkeypatch,
):
    """The admin pastes round 3's qualifying. At once the paste is marked ⏳ and nothing is saved
    or posted. When the queue runs, the qualifying is saved, the channel says "✅ **Qualifying**
    results saved." and then asks for the race, its hint saying that where drivers share the
    fastest lap an `FL:` line, the first or the last, says whose it is, and the mark is
    cleared."""
    league = await _league(tmp_path, monkeypatch)

    paste = await _type(league, QUALI_PASTE)
    assert MARK in paste.marks
    assert await _sessions(league) == []
    assert league.texts(SUBMISSION_CHANNEL) == []

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _sessions(league) == [("FEATURE_QUALIFYING", "ACTIVE")]
    saved, prompt = league.texts(SUBMISSION_CHANNEL)
    assert f"✅ **{QUALIFYING}** results saved." in saved
    assert f"📋 Submit **{RACE}** results" in prompt
    assert (
        "Where drivers share the fastest lap, add `FL: @Driver` as the first or last line, "
        "saying whose it is."
    ) in prompt
    assert MARK not in paste.marks


async def _refused_lines(league: SeasonLeague) -> list[str]:
    """Every `Results submitted | Refused` line written to the log channel, queued or posted, its
    mentions read without the backticks the log channel posts them in."""
    lines = [*await queued_log_lines(league.db_path), *league.bot.log_channel.sent]
    return [line.replace("`<@", "<@").replace(">`", ">") for line in lines
            if "Results submitted | Refused" in line]


def _names_the_paste(line: str, *, reason: str, content: str,
                     session: str = QUALIFYING) -> None:
    """*line* names season 3, Pro, round 3 and *session* as the round names it, gives *reason* on a `reason:` line,
    and quotes the paste *content* as typed."""
    assert f"season: {SEASON_NUMBER}, division: Pro\n" in line, line
    assert f"round: 3, session: {session}\n" in line, line
    assert "reason:" in line and reason in line, line
    assert content in line, line


@pytest.mark.parametrize("held", [
        pytest.param(False, id="at any time"),
        pytest.param(True, id="during the catch-up after a restart"),
    ])
async def test_a_paste_while_its_turn_waits_is_turned_away_with_a_note(tmp_path, monkeypatch, held):
    """The admin pastes the qualifying, then the race before the queue has reached the first.
    The second is deleted at once and a note in the channel says the earlier message is still
    waiting its turn; the refusal is logged, one ⛔ line naming the admin, season 3, round 3 and
    the qualifying still waited on [RES-SUB-025, RES-LOG-002]; only one turn is asked, and only
    the qualifying is saved when it runs. So too just after a restart, while the catch-up holds
    the first paste's turn: the second is turned away all the same, and the first is asked, and
    marked ⏳, once the catch-up ends."""
    league = await _league(tmp_path, monkeypatch)
    queue = league.bot.change_queue

    if held:
        queue.hold()
        asking = asyncio.create_task(_type(league, QUALI_PASTE))
        await held_on(queue, SUBMISSION_CHANNEL)
    else:
        await _type(league, QUALI_PASTE)
    second = await _type(league, RACE_PASTE)
    if held:
        assert await _turns(league) == []
        async with queue.sweeping():
            pass
        first = await asyncio.wait_for(asking, timeout=5)
        assert MARK in first.marks

    assert second.gone
    assert "still waiting its turn" in _said(league)
    logged = "\n".join(await queued_log_lines(league.db_path)) + league.log()
    assert logged.count("⛔") == 1, logged
    line = logged[logged.index("⛔"):]
    assert f"<@{ADMIN_ID}>" in line and "Round 3" in line and QUALIFYING in line, line
    assert f"season {SEASON_NUMBER}" in line.lower(), line
    assert len(await _turns(league)) == 1
    await run_queue(league.bot)
    assert await _sessions(league) == [("FEATURE_QUALIFYING", "ACTIVE")]


async def test_a_paste_that_fails_validation_is_refused_by_its_job_with_a_line(
    tmp_path, monkeypatch,
):
    """The admin pastes a qualifying naming Conor, who races in Am. When its turn comes nothing
    is saved, the channel is told he held no confirmed seat in this division when the round
    started (#947), the qualifying is asked for again, and the rejected input is logged
    [RES-LOG-002]."""
    league = await _league(tmp_path, monkeypatch)

    await _type(league, OUTSIDER_PASTE)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _sessions(league) == []
    said = _said(league)
    assert (
        "driver <@103> held no confirmed seat in this division when the round started."
    ) in said
    assert f"📋 Submit **{QUALIFYING}** results" in said
    assert "<@103>" in "\n".join(await queued_log_lines(league.db_path)) + league.log()


@pytest.mark.parametrize(("round_format", "recorded_in", "refused_in"), [
    pytest.param(
        "NORMAL", "Qualifying", "Race", id="normal",
    ),
    pytest.param("SPRINT", "Sprint Qualifying", "Sprint Race", id="sprint"),
])
async def test_a_team_disagreement_across_a_first_submission_s_sessions_is_refused(
    tmp_path, monkeypatch, round_format, recorded_in, refused_in,
):
    """Liam is a reserve, so no seat pins his team: only the qualifying already saved does,
    under Echo. The race pasted with him under Golf is refused, saying where he was
    recorded, and only the qualifying is saved. The refusal names that session as the round does
    (#720): "in Qualifying of this round" on a normal round, "in Sprint Qualifying" on a sprint
    round. So do the log channel's lines [RES-CON-002]: `Results submitted | Success` names the
    qualifying saved, as "Sprint Qualifying" on a sprint round, and `Results submitted | Refused`
    the race refused, as "Sprint Race"."""
    league = await _league(tmp_path, monkeypatch)
    await league.write("UPDATE rounds SET format = ? WHERE id = ?", round_format, ROUND_3)
    monkeypatch.setattr(
        paste_reading, "_build_division_validation_data",
        AsyncMock(return_value=DivisionValidationData(
            division_driver_ids={101, 102}, team_of_role={}, reserve_team_role_id=None,
            driver_team_map={102: 31}, reserve_driver_ids={101},
            team_names={31: "Echo", 32: "Golf"},
            team_of_shorthand={"ech": 31, "glf": 32},
        )),
    )
    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)

    await _type(league, RACE_PASTE.replace("<@101>, ECH", "<@101>, GLF"))
    await run_queue(league.bot)

    assert (
        f"Row 1: driver <@101> was recorded under **Echo** in {recorded_in} of this round, "
        "but is submitted here as GLF."
    ) in _said(league)
    qualifying = get_sessions_for_format(RoundFormat[round_format])[0]
    assert await _sessions(league) == [(qualifying.value, "ACTIVE")]
    logged = [*await queued_log_lines(league.db_path), *league.bot.log_channel.sent]
    [accepted] = [line for line in logged if "Results submitted | Success" in line]
    assert f"round: 3, session: {recorded_in}\n" in accepted, accepted
    [refused] = await _refused_lines(league)
    assert f"round: 3, session: {refused_in}\n" in refused, refused


async def test_a_paste_judged_against_the_session_expected_when_it_runs(tmp_path, monkeypatch):
    """The admin pastes a race while the qualifying is still expected; before the queue reaches
    it, the qualifying is saved. When the paste's turn runs it is judged as the race, the session
    the round then expects, and saved as the race."""
    league = await _league(tmp_path, monkeypatch)

    await _type(league, RACE_PASTE)
    await accept_session(league, ROUND_3, session="FEATURE_QUALIFYING")
    await run_queue(league.bot)

    assert ("FEATURE_RACE", "ACTIVE") in await _sessions(league)


async def test_cancelled_typed_is_confirmed_in_the_submission_channel_only(tmp_path, monkeypatch):
    """The admin types CANCELLED for the qualifying. When its turn comes the qualifying is saved
    as cancelled and the submission channel says "✅ **Qualifying** marked as CANCELLED."; nothing
    is posted in Pro's results channel (decision 17: the line comes with the round's tables)."""
    league = await _league(tmp_path, monkeypatch)

    await _type(league, "CANCELLED")
    await run_queue(league.bot)

    assert await _sessions(league) == [("FEATURE_QUALIFYING", "CANCELLED")]
    assert f"✅ **{QUALIFYING}** marked as CANCELLED." in _said(league)
    assert league.texts(RESULTS) == []


async def test_the_last_paste_says_the_results_are_being_posted_with_its_job_number(
    tmp_path, monkeypatch,
):
    """The qualifying is saved; the admin pastes the race, the last session. When its turn comes
    the race is saved, `results.review.open` is asked for round 3, and the channel says
    "⏳ Posting the provisional results and standings; the penalty review follows (job #N).",
    N being that change's first job, and no longer that the penalty review is being opened."""
    league = await _league(tmp_path, monkeypatch)
    await accept_session(league, ROUND_3, session="FEATURE_QUALIFYING")

    await _type(league, RACE_PASTE)
    await run_queue(league.bot)

    assert ("FEATURE_RACE", "ACTIVE") in await _sessions(league)
    [review] = [row for row in await change_rows(league.db_path) if row["kind"] == REVIEW_OPEN]
    assert json.loads(review["payload"])["round_id"] == ROUND_3
    first = min(step["id"] for step in await step_rows(league.db_path, review["id"]))
    assert (
        "⏳ Posting the provisional results and standings; the penalty review follows "
        f"(job #{first})." in _said(league)
    )
    assert "is being opened" not in _said(league)


async def test_a_refused_prompt_stops_the_queue_with_the_session_saved(tmp_path, monkeypatch):
    """Discord refuses the race's prompt in the submission channel. The qualifying's turn stops
    at `post_prompt`, on the round's lane, with the qualifying already saved. A league admin
    discards it, and that ends nothing: the qualifying stays saved, no lane is stopped, no review
    is asked for, the channel is told nothing more and the log speaks of no resubmission. The race
    can still be pasted, and is saved (#792)."""
    league = await _league(tmp_path, monkeypatch)
    league.channel(SUBMISSION_CHANNEL).fail_when = (
        lambda content, _kwargs: "📋 Submit" in str(content)
    )

    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)

    job = await stopped_job(league.db_path, LANE)
    assert job is not None and job["name"] == "post_prompt"
    assert await _sessions(league) == [("FEATURE_QUALIFYING", "ACTIVE")]
    assert await stopped_job(league.db_path, "league") is None
    told = league.texts(SUBMISSION_CHANNEL)

    await discard_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    assert await _sessions(league) == [("FEATURE_QUALIFYING", "ACTIVE")]
    assert REVIEW_OPEN not in [row["kind"] for row in await change_rows(league.db_path)]
    assert league.texts(SUBMISSION_CHANNEL) == told
    assert "resubmission" not in league.log().lower()

    await _type(league, RACE_PASTE)
    await run_queue(league.bot)

    assert await _sessions(league) == [
        ("FEATURE_QUALIFYING", "ACTIVE"), ("FEATURE_RACE", "ACTIVE"),
    ]


@pytest.mark.parametrize("why", ["closed by a cancellation", "held by an amendment"])
async def test_a_paste_in_a_channel_held_by_an_amendment_or_closed_by_a_cancellation_is_refused_when_it_runs(
    tmp_path, monkeypatch, why,
):
    """The admin pastes the qualifying; before its turn comes, round 3's submission is closed by
    a cancellation, or round 2 of Pro is opened for amendment. When the turn runs nothing is
    saved and no prompt is posted, and one `Results submitted | Refused` line is logged naming
    season 3, Pro, round 3 and the qualifying, the reason the channel was given, and the paste
    [RES-LOG-002, RES-LOG-003]."""
    league = await _league(tmp_path, monkeypatch)

    await _type(league, QUALI_PASTE)
    if why == "closed by a cancellation":
        await league.write(
            "UPDATE round_submission_channels SET closed = 1 WHERE round_id = ?", ROUND_3
        )
    else:
        await league.write(
            "INSERT INTO round_amend_channels (round_id, channel_id, session_types, created_at) "
            "VALUES (?, 7700, '[\"FEATURE_RACE\"]', ?)",
            round_id(PRO, 2), league.clock.now.isoformat(),
        )
    await run_queue(league.bot)

    assert await _sessions(league) == []
    assert "📋 Submit" not in _said(league)
    [line] = await _refused_lines(league)
    _names_the_paste(
        line, content=QUALI_PASTE,
        reason=("Round 3's results submission has been closed" if why == "closed by a cancellation"
                else "Round 2 of this division is being amended"),
    )


async def test_a_paste_whose_round_is_cancelled_before_its_turn_is_logged(tmp_path, monkeypatch):
    """The admin pastes round 3's qualifying; before its turn comes, round 3 is cancelled. When
    the turn runs nothing is saved, the channel is told the round has been cancelled, and one
    `Results submitted | Refused` line is logged naming season 3, Pro, round 3 and the qualifying,
    with that reason and the paste [RES-LOG-002, RES-LOG-003]."""
    league = await _league(tmp_path, monkeypatch)

    await _type(league, QUALI_PASTE)
    await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", ROUND_3)
    await run_queue(league.bot)

    assert await _sessions(league) == []
    assert "Round 3 has been cancelled" in _said(league)
    [line] = await _refused_lines(league)
    _names_the_paste(line, content=QUALI_PASTE, reason="Round 3 has been cancelled")


#: The race with Marco's Fastest Lap given as N/A.
RACE_PASTE_MAX_NO_LAP = (
    "1, <@101>, ECH, 1:30:00.000, 1:20.000, N/A\n2, <@102>, ECH, +5.000, N/A, N/A"
)


@pytest.mark.parametrize(
    ("paste", "reason"),
    [
        pytest.param(
            f"FL: <@103>\n{RACE_PASTE}",
            "FL override <@103> is not in the submitted results",
            id="not-in-the-paste",
        ),
        pytest.param(
            f"FL: <@102>\n{RACE_PASTE_MAX_NO_LAP}",
            "FL override <@102> has no recorded fastest lap",
            id="no-recorded-lap",
        ),
    ]
    + [
        pytest.param(
            f"FL: <@102>\n1, <@101>, ECH, 1:30:00.000, 1:20.000, N/A\n"
            f"2, <@102>, ECH, {outcome}, N/A, N/A",
            "FL override <@102> has no recorded fastest lap",
            id=f"{outcome.lower()}-no-recorded-lap",
        )
        for outcome in ("DSQ", "DNS")
    ],
)
async def test_a_fastest_lap_override_refused_is_logged(tmp_path, monkeypatch, paste, reason):
    """The qualifying is saved; the admin pastes the race with an `FL:` line the paste cannot
    support: "FL: <@103>", Conor, who is not among its finishers, or "FL: <@102>", Marco,
    whose Fastest Lap is N/A, whether he finished second or is given as DSQ or DNS. When its
    turn comes nothing is saved, the channel is told the reason, and one
    `Results submitted | Refused` line is logged naming season 3, Pro, round 3 and the race, with
    that reason and the paste ([RES-LOG-002, RES-LOG-003, RES-PAS-057]; owner Q-G3a; #769)."""
    league = await _league(tmp_path, monkeypatch)
    await accept_session(league, ROUND_3, session="FEATURE_QUALIFYING")

    await _type(league, paste)
    await run_queue(league.bot)

    assert ("FEATURE_RACE", "ACTIVE") not in await _sessions(league)
    assert f"❌ {reason}. Please correct and resubmit." in _said(league)
    [line] = await _refused_lines(league)
    _names_the_paste(line, content=paste, session=RACE, reason=reason)


async def test_the_validation_refusal_s_line_in_full(tmp_path, monkeypatch):
    """The admin pastes a qualifying naming Conor, who races in Am. The one
    `Results submitted | Refused` line logged when its turn comes names the admin, then season 3
    and Pro, round 3 and Qualifying as the round names it, then the paste quoted, with no
    `reason:` line [RES-LOG-002, RES-LOG-003, RES-LOG-011]."""
    league = await _league(tmp_path, monkeypatch)

    await _type(league, OUTSIDER_PASTE)
    await run_queue(league.bot)

    [line] = await _refused_lines(league)
    assert (
        f"{member_named('Admin', ADMIN_ID)} | Results submitted | Refused\n"
        f"  season: {SEASON_NUMBER}, division: Pro\n"
        "  round: 3, session: Qualifying\n"
        f"  input:\n```\n{OUTSIDER_PASTE}\n```"
    ) in line, line
    assert "reason:" not in line, line


async def test_a_cancellation_saved_between_the_settling_and_the_save_saves_no_session(
    tmp_path, monkeypatch,
):
    """The admin pastes round 3's qualifying. Its turn is judged and settled, finding the round
    open, and its save is next; before the save runs, a cancellation's save records round 3
    cancelled. The session's save then saves nothing and answers in the channel that round 3 has
    been cancelled, so its results can no longer be entered, and no prompt for the race is
    posted; and one `Results submitted | Refused` line is logged naming season 3, Pro, round 3 and
    the qualifying, with the reason that round 3 has been cancelled and the paste
    [RES-LOG-002, RES-LOG-003]."""
    league = await _league(tmp_path, monkeypatch)

    await _type(league, QUALI_PASTE)
    for _ in range(50):
        turns = await _turns(league)
        if turns and any(job["name"] == "settle" and job["done_at"]
                         for job in await step_rows(league.db_path, turns[0]["id"])):
            break
        await run_queue(league.bot, steps=1)
    else:
        raise AssertionError("the turn was never settled")
    await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", ROUND_3)

    await run_queue(league.bot)

    assert await _sessions(league) == []
    assert ("⛔ Round 3 has been cancelled, so its results can no longer be entered. Nothing was "
            "saved.") in _said(league)
    assert "📋 Submit" not in _said(league)
    assert await stopped_job(league.db_path) is None
    [line] = await _refused_lines(league)
    _names_the_paste(line, content=QUALI_PASTE, reason="Round 3 has been cancelled")


async def test_a_message_by_someone_other_than_a_league_manager_is_ignored(tmp_path, monkeypatch):
    """Liam, a driver without the league managers' role, types in the submission channel. The
    message is not marked, no turn is asked and nothing is posted."""
    league = await _league(tmp_path, monkeypatch)

    message = await _type(league, QUALI_PASTE, author=LIAM)

    assert message.marks == set()
    assert await _turns(league) == []
    await run_queue(league.bot)
    assert await _sessions(league) == []
    assert league.texts(SUBMISSION_CHANNEL) == []


async def test_a_paste_typed_while_the_queue_is_stopped_waits_and_later_ones_are_turned_away(
    tmp_path, monkeypatch,
):
    """Round 3's own lane is stopped at another job. The admin's qualifying paste is marked and
    waits, nothing saved; a second paste is turned away with a note, and the refusal is logged,
    one ⛔ line naming the admin, round 3 and the qualifying still waited on [RES-LOG-002].
    Once the stopped job is retried and goes through, the qualifying is saved and its mark
    cleared."""
    league = await _league(tmp_path, monkeypatch)
    holder = await block_queue(league, lane=LANE)

    first = await _type(league, QUALI_PASTE)
    await run_queue(league.bot)
    assert MARK in first.marks
    assert await _sessions(league) == []
    second = await _type(league, RACE_PASTE)
    assert second.gone
    logged = "\n".join(await queued_log_lines(league.db_path)) + league.log()
    turned_away = [line for line in logged.splitlines() if "⛔" in line]
    assert len(turned_away) == 1, logged
    line = logged[logged.index(turned_away[0]):]
    assert f"<@{ADMIN_ID}>" in line and "Round 3" in line and QUALIFYING in line, line

    holder["fail"] = False
    await retry_job(league.bot, lane=LANE)

    assert await _sessions(league) == [("FEATURE_QUALIFYING", "ACTIVE")]
    assert MARK not in first.marks


async def test_a_paste_is_taken_while_the_league_is_stopped(tmp_path, monkeypatch):
    """The league lane is stopped at a job of its own. The admin pastes the qualifying: on
    round 3's lane it is saved and the race asked for all the same, and the league stays
    stopped."""
    league = await _league(tmp_path, monkeypatch)
    await block_queue(league, lane="league")

    paste = await _type(league, QUALI_PASTE)
    await run_queue(league.bot)

    assert await _sessions(league) == [("FEATURE_QUALIFYING", "ACTIVE")]
    assert f"📋 Submit **{RACE}** results" in _said(league)
    assert MARK not in paste.marks
    assert await stopped_job(league.db_path, "league") is not None


async def test_the_last_paste_s_mark_stays_until_its_review_prompt_appears(tmp_path, monkeypatch):
    """The qualifying is saved and the league lane is stopped. The admin pastes the race: it is
    saved, but its ⏳ stays, since the review it handed to the league has not yet posted its
    prompt. Once the league's stopped job goes through, the review opens and the mark is
    cleared."""
    league = await _league(tmp_path, monkeypatch)
    await accept_session(league, ROUND_3, session="FEATURE_QUALIFYING")
    holder = await block_queue(league, lane="league")

    paste = await _type(league, RACE_PASTE)
    await run_queue(league.bot)

    assert ("FEATURE_RACE", "ACTIVE") in await _sessions(league)
    assert MARK in paste.marks

    holder["fail"] = False
    await retry_job(league.bot, lane="league")
    assert MARK not in paste.marks


async def test_a_message_typed_while_the_league_holds_the_last_paste_s_review_is_turned_away(
    tmp_path, monkeypatch,
):
    """The qualifying is saved and the league lane is stopped. The admin pastes the race, which
    hands the review to the league, and then types again: the message is deleted at once with
    the note, and the refusal is logged, one ⛔ line naming the admin and round 3. It is not
    marked and left to be ignored when it runs."""
    league = await _league(tmp_path, monkeypatch)
    await accept_session(league, ROUND_3, session="FEATURE_QUALIFYING")
    await block_queue(league, lane="league")
    await _type(league, RACE_PASTE)
    await run_queue(league.bot)

    again = await _type(league, "one more thing")

    assert again.gone
    assert MARK not in again.marks
    assert "still waiting its turn" in _said(league)
    logged = "\n".join(await queued_log_lines(league.db_path)) + league.log()
    line = logged[logged.index("⛔"):]
    assert logged.count("⛔") == 1 and f"<@{ADMIN_ID}>" in line and "Round 3" in line, logged
    assert len([row for row in await _turns(league)]) == 1


async def test_a_message_typed_while_the_league_holds_a_round_of_cancelled_sessions_is_turned_away(
    tmp_path, monkeypatch,
):
    """Every session is entered as cancelled and the league lane is stopped, so the cancelled
    lines are not yet posted. A message typed in the channel meanwhile is turned away with the
    note and the refusal is logged."""
    league = await _league(tmp_path, monkeypatch)
    await accept_session(league, ROUND_3, session="FEATURE_QUALIFYING", status="CANCELLED")
    await block_queue(league, lane="league")
    await _type(league, "CANCELLED")
    await run_queue(league.bot)

    again = await _type(league, "one more thing")

    assert again.gone
    assert "still waiting its turn" in _said(league)
    logged = "\n".join(await queued_log_lines(league.db_path)) + league.log()
    assert logged.count("⛔") == 1 and "Round 3" in logged, logged


async def test_a_paste_s_turn_writes_only_its_round_s_rows(tmp_path, monkeypatch):
    """The admin pastes the qualifying. Its turn runs on round 3's lane, and writes the round's
    session results alone: the rounds, the standings and the season are as they were."""
    league = await _league(tmp_path, monkeypatch)
    reads = (
        "SELECT * FROM rounds ORDER BY id",
        "SELECT * FROM driver_standings_snapshots ORDER BY id",
        "SELECT * FROM seasons ORDER BY id",
    )
    before = [await league.rows(sql) for sql in reads]

    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)

    [turn] = await _turns(league)
    assert turn["lane"] == LANE
    assert await _sessions(league) == [("FEATURE_QUALIFYING", "ACTIVE")]
    assert [await league.rows(sql) for sql in reads] == before


# ---------------------------------------------------------------------------
# C48 — the configuration choice a turn of its own
# ---------------------------------------------------------------------------

CONFIG_KIND = "results.submission.config"
#: A second points configuration attached to the season, so that the session's is chosen.
HEAVY = "Heavy"



async def _two_configs(league: SeasonLeague) -> None:
    """The season has a second points configuration, "Heavy", attached beside "Standard"."""
    await league.write("INSERT INTO points_config_store (config_name) VALUES (?)", HEAVY)
    [season] = await league.rows("SELECT id FROM seasons")
    await league.write(
        "INSERT INTO season_points_links (season_id, config_name) VALUES (?, ?)",
        season["id"], HEAVY,
    )


def _picker(league: SeasonLeague) -> Any:
    """The message standing in the submission channel that offers the configurations."""
    [picker] = [message for message in league.channel(SUBMISSION_CHANNEL).messages.values()
                if message.view is not None
                and "Select the points configuration" in str(message.content)]
    return picker


def _choice(league: SeasonLeague, picker: Any, *, by: int = ADMIN_ID) -> Any:
    """A press of a button on *picker* by *by*, the admin unless another is given: its
    response, edits and follow-ups recorded; the acknowledgement, where it is a follow-up, is a
    message whose edits are recorded."""
    press = member_interaction(
        league.bot, user=league._member(by), created_at=league.clock.now,
    )
    press.guild = league.guild
    press.channel_id = SUBMISSION_CHANNEL
    press.message = picker
    answered = {"done": False}

    async def _answer(*_args: Any, **_kwargs: Any) -> None:
        answered["done"] = True

    for name in ("send_message", "defer", "edit_message"):
        setattr(press.response, name, AsyncMock(side_effect=_answer))
    press.response.is_done = MagicMock(side_effect=lambda: answered["done"])
    press.acknowledged = MagicMock()
    press.acknowledged.edit = AsyncMock()
    press.followup.send = AsyncMock(return_value=press.acknowledged)
    return press


def _button(picker: Any, label: str) -> Any:
    """The button labelled *label* on *picker*."""
    [button] = [item for item in picker.view.children if getattr(item, "label", None) == label]
    return button


async def _press(league: SeasonLeague, label: str = HEAVY, *, by: int = ADMIN_ID) -> Any:
    """*by*, the admin unless another is given, presses *label*, "Heavy" unless another is given,
    on the configuration picker; gives the press."""
    picker = _picker(league)
    press = _choice(league, picker, by=by)
    await _button(picker, label).callback(press)
    return press


def _private_texts(press: Any) -> list[str]:
    """Every message the press was answered with privately, in order."""
    calls = [*press.response.send_message.await_args_list, *press.followup.send.await_args_list]
    return [str(call.args[0] if call.args else call.kwargs.get("content", ""))
            for call in calls if call.kwargs.get("ephemeral")]


async def _configs(league: SeasonLeague) -> list[tuple[str, str, str | None]]:
    rows = await league.rows(
        "SELECT session_type, status, config_name FROM session_results WHERE round_id = ? "
        "ORDER BY id", ROUND_3,
    )
    return [(row["session_type"], row["status"], row["config_name"]) for row in rows]


async def test_a_configuration_choice_saves_the_session_and_moves_on(tmp_path, monkeypatch):
    """The season has two points configurations attached. The admin pastes round 3's
    qualifying; its turn offers the configurations in the submission channel and saves nothing
    yet. The admin presses "Heavy": `results.submission.config` is asked on round 3's lane, and
    when it runs the qualifying is saved scored by "Heavy" and the race is asked for."""
    league = await _league(tmp_path, monkeypatch)
    await _two_configs(league)

    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)
    assert await _configs(league) == []
    assert "📋 Submit" not in _said(league)

    await _press(league)
    [choice] = [row for row in await change_rows(league.db_path) if row["kind"] == CONFIG_KIND]
    assert choice["lane"] == LANE
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _configs(league) == [("FEATURE_QUALIFYING", "ACTIVE", HEAVY)]
    assert f"📋 Submit **{RACE}** results" in _said(league)


#: A second league manager, who presses the picker the admin's paste posted.
PRESSER = 78


async def test_a_paste_held_once_its_configuration_is_chosen_is_logged_naming_the_presser(
    tmp_path, monkeypatch,
):
    """The season has two points configurations attached. The admin pastes round 3's
    qualifying and its turn offers the configurations; round 2 of Pro is then opened for
    amendment, and a second league manager (78) presses "Heavy". When the choice runs nothing is
    saved, and one `Results submitted | Refused` line is logged naming the presser, not the admin,
    with season 3, Pro, round 3 and the qualifying, the amendment as the reason, and the paste
    [RES-LOG-002, RES-LOG-003]."""
    league = await _league(tmp_path, monkeypatch)
    league.roles_held[PRESSER] = {MANAGER_ROLE_ID}
    await _two_configs(league)
    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)
    await league.write(
        "INSERT INTO round_amend_channels (round_id, channel_id, session_types, created_at) "
        "VALUES (?, 7700, '[\"FEATURE_RACE\"]', ?)",
        round_id(PRO, 2), league.clock.now.isoformat(),
    )

    await _press(league, by=PRESSER)
    await run_queue(league.bot)

    assert await _configs(league) == []
    [line] = await _refused_lines(league)
    assert f"<@{PRESSER}>" in line.split(" | ")[0], line
    assert f"<@{ADMIN_ID}>" not in line, line
    _names_the_paste(line, content=QUALI_PASTE,
                     reason="Round 2 of this division is being amended")


async def test_the_picker_is_edited_by_the_press_s_own_response(tmp_path, monkeypatch):
    """The admin presses "Heavy" on the configuration picker. The picker is changed to
    "🔧 Config selected: **Heavy**", its buttons taken off, by the press's own response (a reply,
    not a job); the bot makes no edit of the picker message of its own."""
    league = await _league(tmp_path, monkeypatch)
    await _two_configs(league)
    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)
    picker = _picker(league)

    press = await _press(league)
    await run_queue(league.bot)

    [edit] = press.response.edit_message.await_args_list
    assert f"Config selected: **{HEAVY}**" in str(edit.kwargs.get("content"))
    assert "view" in edit.kwargs and edit.kwargs["view"] is None
    assert ("edit", SUBMISSION_CHANNEL, picker.id) not in league.events


async def test_a_configuration_choice_is_acknowledged_and_updated_and_kept_while_the_queue_is_stopped(
    tmp_path, monkeypatch,
):
    """Round 3's own lane is stopped at another job when the admin presses "Heavy". The press is
    answered privately that the choice is under way, naming the stopped job; nothing is saved.
    Once the stopped job is retried and goes through, the qualifying is saved scored by "Heavy"
    and the private answer is updated with the outcome."""
    league = await _league(tmp_path, monkeypatch)
    await _two_configs(league)
    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)
    holder = await block_queue(league, lane=LANE)

    press = await _press(league)
    await run_queue(league.bot)

    [acknowledged] = _private_texts(press)
    assert acknowledged.startswith("⏳") and "stopped at job #" in acknowledged
    assert await _configs(league) == []

    holder["fail"] = False
    await retry_job(league.bot, lane=LANE)

    assert await _configs(league) == [("FEATURE_QUALIFYING", "ACTIVE", HEAVY)]
    assert press.acknowledged.edit.await_args_list or press.edit_original_response.await_args_list


def tables_drawn_with_notices(league: Any, monkeypatch: Any, tmp_path: Any) -> ExitStack:
    """Images are on: a round's race table and its two standings pictures are each drawn with one
    font substituted. Gives the patches, to enter as the pictures are drawn."""
    stack, render = _results_drawn(league, tmp_path)
    render.return_value.notices = [RenderNotice(
        image_type="results_race_template", notice_kind="FONT_SUBSTITUTED",
        field_id="driver_name_1", detail="a substitute font was drawn",
    )]
    standings_drawn_with_a_notice(league, monkeypatch, tmp_path)
    return stack


async def test_the_points_button_s_reply_gains_the_notices_of_the_provisional_tables(
    tmp_path, monkeypatch,
):
    """Images are on, each table drawn with a font substituted, and the season has two points
    configurations attached. Round 3's qualifying is saved; the admin pastes the race, its last
    session, and presses "Heavy". The race is saved and the provisional results and standings are
    posted. The admin's private reply says at first what it says today, that the race is saved,
    scored by "Heavy", and once the tables are up gains, after a blank line, one "Image notices"
    section naming the race's picture and the two standings pictures, each linked to the log
    message holding its notice and with it beneath ([IMG-PST-025, IMG-PST-040])."""
    league = await _league(tmp_path, monkeypatch)
    await _two_configs(league)
    await accept_session(league, ROUND_3, session="FEATURE_QUALIFYING")
    await _type(league, RACE_PASTE)
    await run_queue(league.bot)

    with tables_drawn_with_notices(league, monkeypatch, tmp_path):
        press = await _press(league)
        await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    notices = logged_notices(league.bot.log_channel)
    assert len(notices) == 3, notices
    words = f"✅ The {RACE} of round 3 is saved, scored by **{HEAVY}**."
    assert followup_edits(press) == [
        words, f"{words}\n\n{linked_section(league.bot.log_channel, notices)}"]


async def test_a_last_session_pasted_alone_keeps_its_tables_notices_to_the_log_channel(
    tmp_path, monkeypatch,
):
    """Images are on, each table drawn with a font substituted, and the season has one points
    configuration attached, so no button is offered. Round 3's qualifying is saved; the admin
    pastes the race, its last session. It is saved at once and the provisional results and
    standings are posted. A paste has no reply to add to: the log channel holds the notice of the
    race's picture and of the two standings pictures, and nothing in the submission channel, nor
    in Pro's results and standings channels, lists one ([IMG-PST-021]; the owner, 2026-12-29)."""
    league = await _league(tmp_path, monkeypatch)
    await accept_session(league, ROUND_3, session="FEATURE_QUALIFYING")

    with tables_drawn_with_notices(league, monkeypatch, tmp_path):
        await _type(league, RACE_PASTE)
        await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert ("FEATURE_RACE", "ACTIVE") in await _sessions(league)
    notices = logged_notices(league.bot.log_channel)
    # The stand-in race drawing names no season, division or round: each is known by its end.
    assert [label.partition(" — ")[2] for label in notices] == [
        "Race", "drivers standings", "constructors standings"], notices
    assert f"✅ **{RACE}** results saved." in _said(league)
    public = [*league.texts(SUBMISSION_CHANNEL), *league.texts(RESULTS), *league.texts(STANDINGS)]
    kept_out = ["Image notices", *(line for told in notices.values() for line in told)]
    assert [text for text in public if any(each in text for each in kept_out)] == []


#: The season's other points configuration, attached beside "Heavy".
STANDARD = "Standard"


def _presser_refusals(lines: list[str]) -> list[str]:
    """The refusal lines among *lines* naming the second league manager, whose mention the log
    channel writes in code."""
    return [line for line in lines if line.startswith("⛔") and f"`<@{PRESSER}>`" in line]


@pytest.mark.parametrize("ran_first", [False, True], ids=["waiting", "ran"])
async def test_a_second_press_of_the_picker_is_refused_privately_and_the_first_choice_stands(
    tmp_path, monkeypatch, ran_first,
):
    """The season has two points configurations attached. The admin pastes round 3's qualifying
    and its turn offers the configurations; the admin presses "Heavy". Then — while the choice
    waits its turn, or once it has run — a second league manager (78) presses "Standard" on the
    same picker. His press does not touch the message: he is told, seen by him alone, that the
    configuration has already been chosen, naming Heavy, and one refusal line names him. One
    choice is asked, and the qualifying is saved scored by Heavy."""
    league = await _league(tmp_path, monkeypatch)
    league.roles_held[PRESSER] = {MANAGER_ROLE_ID}
    await _two_configs(league)
    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)

    await _press(league, HEAVY)
    if ran_first:
        await run_queue(league.bot)
    second = await _press(league, STANDARD, by=PRESSER)
    await run_queue(league.bot)

    second.response.edit_message.assert_not_awaited()
    [told] = _private_texts(second)
    assert told.startswith("⚠️"), told
    assert "already been chosen" in told and HEAVY in told, told
    assert len([row for row in await change_rows(league.db_path)
                if row["kind"] == CONFIG_KIND]) == 1
    assert await _configs(league) == [("FEATURE_QUALIFYING", "ACTIVE", HEAVY)]
    lines = [*await queued_log_lines(league.db_path), *league.bot.log_channel.sent]
    assert len(_presser_refusals(lines)) == 1, lines


async def test_a_press_made_while_the_first_press_s_edit_is_in_flight_is_refused(
    tmp_path, monkeypatch,
):
    """The season has two points configurations attached, and the admin's qualifying paste has
    posted the picker. The admin presses "Heavy", and while Discord has yet to answer that press's
    edit of the message, a second league manager (78) presses "Standard". His press does not
    touch the message and is refused, seen by him alone, saying the configuration is being
    chosen, naming Heavy; one choice is asked, and the qualifying is saved scored by Heavy."""
    league = await _league(tmp_path, monkeypatch)
    league.roles_held[PRESSER] = {MANAGER_ROLE_ID}
    await _two_configs(league)
    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)
    picker = _picker(league)
    first = _choice(league, picker)
    begun, answered = asyncio.Event(), asyncio.Event()

    async def _edit_in_flight(*_args: Any, **_kwargs: Any) -> None:
        begun.set()
        await answered.wait()

    first.response.edit_message = AsyncMock(side_effect=_edit_in_flight)
    pressing = asyncio.create_task(_button(picker, HEAVY).callback(first))
    await asyncio.wait_for(begun.wait(), timeout=5)

    second = await _press(league, STANDARD, by=PRESSER)
    answered.set()
    await pressing
    await run_queue(league.bot)

    second.response.edit_message.assert_not_awaited()
    [told] = _private_texts(second)
    assert told.startswith("⚠️") and "is being chosen" in told and HEAVY in told, told
    assert len([row for row in await change_rows(league.db_path)
                if row["kind"] == CONFIG_KIND]) == 1
    assert await _configs(league) == [("FEATURE_QUALIFYING", "ACTIVE", HEAVY)]


async def test_a_picker_whose_edit_fails_can_be_pressed_again(tmp_path, monkeypatch):
    """The season has two points configurations attached, and the admin's qualifying paste has
    posted the picker. The admin presses "Heavy", but Discord refuses the press's edit of the
    message: no choice is asked and the buttons stay up. He presses "Standard": that press edits
    the message, its choice is asked, and the qualifying is saved scored by Standard."""
    league = await _league(tmp_path, monkeypatch)
    await _two_configs(league)
    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)
    picker = _picker(league)
    first = _choice(league, picker)
    first.response.edit_message = AsyncMock(side_effect=http_error())

    with pytest.raises(discord.HTTPException):
        await _button(picker, HEAVY).callback(first)
    assert [row for row in await change_rows(league.db_path) if row["kind"] == CONFIG_KIND] == []

    second = await _press(league, STANDARD)
    await run_queue(league.bot)

    [edit] = second.response.edit_message.await_args_list
    assert f"Config selected: **{STANDARD}**" in str(edit.kwargs.get("content"))
    assert len([row for row in await change_rows(league.db_path)
                if row["kind"] == CONFIG_KIND]) == 1
    assert await _configs(league) == [("FEATURE_QUALIFYING", "ACTIVE", STANDARD)]


#: The picker's text as the qualifying paste's turn posts it.
PICKER_TEXT = "🔧 Select the points configuration for this session:"


def _failing_once(monkeypatch: Any, queue: Any, name: str, call: int, outcome: Any) -> None:
    """The queue's *name* (``check`` or ``ask``) gives *outcome* on its *call*-th call — raising
    it where it is an exception — and runs as it does otherwise."""
    real = getattr(queue, name)
    calls = {"made": 0}

    async def _wrapped(*args: Any, **kwargs: Any) -> Any:
        calls["made"] += 1
        if calls["made"] == call:
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome
        return await real(*args, **kwargs)

    monkeypatch.setattr(queue, name, _wrapped)


async def _chooses_again(league: SeasonLeague) -> None:
    """The admin presses "Standard" on the picker: that press edits the message, its choice is
    the one choice asked, and the qualifying is saved scored by Standard."""
    second = await _press(league, STANDARD)
    await run_queue(league.bot)

    [edit] = second.response.edit_message.await_args_list
    assert f"Config selected: **{STANDARD}**" in str(edit.kwargs.get("content"))
    assert len([row for row in await change_rows(league.db_path)
                if row["kind"] == CONFIG_KIND]) == 1
    assert await _configs(league) == [("FEATURE_QUALIFYING", "ACTIVE", STANDARD)]


def _put_back(press: Any, picker: Any) -> None:
    """*press*'s response was edited back to the picker: its text, and its buttons."""
    [restored] = press.edit_original_response.await_args_list
    assert restored.kwargs.get("content") == PICKER_TEXT, restored
    view = restored.kwargs.get("view")
    assert view is picker.view, restored
    assert {getattr(item, "label", None) for item in view.children} == {HEAVY, STANDARD}


async def test_a_picker_whose_check_fails_can_be_pressed_again(tmp_path, monkeypatch):
    """The season has two points configurations attached, and the admin's qualifying paste has
    posted the picker. The admin presses "Heavy", but the queue's check of the choice fails on a
    fault in the bot (the database is locked): he is told the press stopped on a fault, no
    choice is asked and the message is left alone. He presses "Standard": that press edits the
    message, its choice is asked, and the qualifying is saved scored by Standard."""
    league = await _league(tmp_path, monkeypatch)
    await _two_configs(league)
    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)
    _failing_once(monkeypatch, league.bot.change_queue, "check", 1,
                  sqlite3.OperationalError("database is locked"))
    picker = _picker(league)
    first = _choice(league, picker)
    button = _button(picker, HEAVY)

    with pytest.raises(sqlite3.OperationalError) as raised:
        await button.callback(first)
    await picker.view.on_error(first, raised.value, button)

    [told] = _private_texts(first)
    assert told.startswith("❌"), told
    first.response.edit_message.assert_not_awaited()
    assert [row for row in await change_rows(league.db_path) if row["kind"] == CONFIG_KIND] == []
    await _chooses_again(league)


async def test_a_picker_whose_ask_is_refused_after_its_edit_is_put_back(tmp_path, monkeypatch):
    """The season has two points configurations attached, and the admin's qualifying paste has
    posted the picker. The admin presses "Heavy": the queue's check lets the choice through and
    the press edits the message, but the ask, checking again, refuses it. He is told why, seen by
    him alone; nothing is asked, and the message is put back to the picker, its text and its
    buttons. He presses "Standard": that press edits the message, its choice is asked, and the
    qualifying is saved scored by Standard."""
    league = await _league(tmp_path, monkeypatch)
    await _two_configs(league)
    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)
    _failing_once(monkeypatch, league.bot.change_queue, "check", 2,
                  Verdict.refuse("⛔ Not this time."))
    picker = _picker(league)
    first = _choice(league, picker)

    await _button(picker, HEAVY).callback(first)

    first.response.edit_message.assert_awaited_once()
    assert any("Not this time." in text for text in _private_texts(first)), _private_texts(first)
    assert [row for row in await change_rows(league.db_path) if row["kind"] == CONFIG_KIND] == []
    _put_back(first, picker)
    await _chooses_again(league)


async def test_a_picker_whose_ask_fails_after_its_edit_is_put_back(tmp_path, monkeypatch):
    """The season has two points configurations attached, and the admin's qualifying paste has
    posted the picker. The admin presses "Heavy": the press edits the message, but the queue's
    ask of the choice fails on a fault in the bot (the database is locked), which the press
    raises. Nothing is asked, and the message is put back to the picker, its text and its
    buttons. He presses "Standard": that press edits the message, its choice is asked, and the
    qualifying is saved scored by Standard."""
    league = await _league(tmp_path, monkeypatch)
    await _two_configs(league)
    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)
    _failing_once(monkeypatch, league.bot.change_queue, "ask", 1,
                  sqlite3.OperationalError("database is locked"))
    picker = _picker(league)
    first = _choice(league, picker)

    with pytest.raises(sqlite3.OperationalError):
        await _button(picker, HEAVY).callback(first)

    first.response.edit_message.assert_awaited_once()
    assert [row for row in await change_rows(league.db_path) if row["kind"] == CONFIG_KIND] == []
    _put_back(first, picker)
    await _chooses_again(league)


async def test_the_picker_s_claim_is_held_until_it_is_put_back(tmp_path, monkeypatch):
    """The season has two points configurations attached, and the admin's qualifying paste has
    posted the picker. The admin presses "Heavy": the press edits the message, but the queue's ask,
    checking again, refuses the choice, and while the message is still being put back to the
    picker a second league manager (78) presses "Standard". His press does not touch the message
    and is told, seen by him alone, that the configuration is being chosen, naming Heavy. Once the
    put-back lands the picker stands, its text and its buttons, and nothing has been asked."""
    league = await _league(tmp_path, monkeypatch)
    league.roles_held[PRESSER] = {MANAGER_ROLE_ID}
    await _two_configs(league)
    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)
    _failing_once(monkeypatch, league.bot.change_queue, "check", 2,
                  Verdict.refuse("⛔ Not this time."))
    picker = _picker(league)
    first = _choice(league, picker)
    begun, landed = asyncio.Event(), asyncio.Event()

    async def _put_back_in_flight(*_args: Any, **_kwargs: Any) -> None:
        begun.set()
        await landed.wait()

    first.edit_original_response = AsyncMock(side_effect=_put_back_in_flight)
    pressing = asyncio.create_task(_button(picker, HEAVY).callback(first))
    await asyncio.wait_for(begun.wait(), timeout=5)

    second = await _press(league, STANDARD, by=PRESSER)
    landed.set()
    await pressing

    second.response.edit_message.assert_not_awaited()
    [told] = _private_texts(second)
    assert told.startswith("⚠️") and "is being chosen" in told and HEAVY in told, told
    _put_back(first, picker)
    assert picker.view.selected is None
    assert [row for row in await change_rows(league.db_path) if row["kind"] == CONFIG_KIND] == []


def _put_back_failures(caplog: Any) -> list[Any]:
    """The host's error records carrying the traceback of a put-back Discord refused."""
    return [record for record in caplog.records
            if record.levelno >= logging.ERROR and record.exc_info
            and isinstance(record.exc_info[1], discord.HTTPException)]


async def test_a_put_back_that_fails_keeps_the_original_fault_in_the_report(
    tmp_path, monkeypatch, caplog,
):
    """The season has two points configurations attached, and the admin's qualifying paste has
    posted the picker. The admin presses "Heavy": the press edits the message, but the queue's ask
    fails on a fault in the bot (the database is locked), and Discord then refuses the edit that
    would put the picker back. The press raises the database's fault, the one the choice failed
    on, not Discord's; the put-back's failure is logged on the host with its traceback."""
    league = await _league(tmp_path, monkeypatch)
    await _two_configs(league)
    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)
    _failing_once(monkeypatch, league.bot.change_queue, "ask", 1,
                  sqlite3.OperationalError("database is locked"))
    picker = _picker(league)
    first = _choice(league, picker)
    first.edit_original_response = AsyncMock(side_effect=http_error())

    with caplog.at_level(logging.ERROR), pytest.raises(sqlite3.OperationalError):
        await _button(picker, HEAVY).callback(first)

    first.edit_original_response.assert_awaited_once()
    assert _put_back_failures(caplog), caplog.records
    assert picker.view.selected is None


async def test_a_put_back_that_fails_after_a_refusal_gives_no_second_reply(
    tmp_path, monkeypatch, caplog,
):
    """The season has two points configurations attached, and the admin's qualifying paste has
    posted the picker. The admin presses "Heavy": the press edits the message, but the queue's ask,
    checking again, refuses the choice, and Discord then refuses the edit that would put the
    picker back. He is told of the refusal, seen by him alone, and of nothing else: the press does
    not fail on the put-back, whose failure is logged on the host with its traceback."""
    league = await _league(tmp_path, monkeypatch)
    await _two_configs(league)
    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)
    _failing_once(monkeypatch, league.bot.change_queue, "check", 2,
                  Verdict.refuse("⛔ Not this time."))
    picker = _picker(league)
    first = _choice(league, picker)
    first.edit_original_response = AsyncMock(side_effect=http_error())
    button = _button(picker, HEAVY)

    with caplog.at_level(logging.ERROR):
        try:
            await button.callback(first)
        except Exception as error:  # noqa: BLE001 — answered as the view answers a fault
            await picker.view.on_error(first, error, button)

    first.edit_original_response.assert_awaited_once()
    [told] = _private_texts(first)
    assert "Not this time." in told, told
    assert _put_back_failures(caplog), caplog.records
    assert picker.view.selected is None


async def test_a_picker_asking_the_queue_is_built_with_the_text_it_is_put_back_to():
    """A submission's picker, which asks the queue, is put back to the text it was posted with,
    so it cannot be built without one."""
    with pytest.raises(TypeError):
        result_submission_service._ConfigSelectView(
            [HEAVY, STANDARD], None, ask=(MagicMock(), CONFIG_KIND, {}), router=MagicMock(),
        )


# ---------------------------------------------------------------------------
# #750 slice 3 — every picker recorded, and taken down once its session is entered
# ---------------------------------------------------------------------------

#: The session the qualifying paste's pickers are for, as their lines name it.
QUALIFYING_OF_ROUND_3 = f"the {QUALIFYING} of round 3 (Pro)"
#: The line a picker is closed with once its session is entered.
ENTERED_LINE = f"ℹ️ This choice is closed: {QUALIFYING_OF_ROUND_3} has been entered."
#: A press on a picker whose session is entered is refused with this, privately.
ALREADY_ENTERED = (
    f"ℹ️ {QUALIFYING_OF_ROUND_3[0].upper()}{QUALIFYING_OF_ROUND_3[1:]} has already been entered. "
    "Nothing was changed."
)


def _pickers(league: SeasonLeague) -> list[Any]:
    """Every picker standing in the submission channel with its buttons, oldest first."""
    return sorted(
        (message for message in league.channel(SUBMISSION_CHANNEL).messages.values()
         if message.view is not None
         and "Select the points configuration" in str(message.content)),
        key=lambda message: message.id,
    )


async def _choice_rows(league: SeasonLeague) -> list[dict[str, Any]]:
    """Every `config_choices` row, oldest picker first."""
    return [dict(row) for row in await league.rows(
        "SELECT message_id, channel_id, round_id, session_type, resubmission "
        "FROM config_choices ORDER BY message_id"
    )]


async def _two_pickers(league: SeasonLeague) -> tuple[Any, Any]:
    """The admin pastes round 3's qualifying twice, before choosing, so two pickers stand for
    it; gives them, oldest first."""
    await _two_configs(league)
    for _paste in range(2):
        await _type(league, QUALI_PASTE)
        await run_queue(league.bot)
    first, second = _pickers(league)
    return first, second


async def _press_on(league: SeasonLeague, picker: Any, label: str, *, by: int = ADMIN_ID) -> Any:
    """*by* presses *label* on *picker*; gives the press."""
    press = _choice(league, picker, by=by)
    await _button(picker, label).callback(press)
    return press


async def test_a_picker_is_recorded_with_its_post(tmp_path, monkeypatch):
    """The season has two points configurations attached. The admin pastes round 3's qualifying,
    and its turn posts the picker. A `config_choices` row names the picker's message, the
    submission channel, round 3, the qualifying and that it is not a resubmission's."""
    league = await _league(tmp_path, monkeypatch)
    await _two_configs(league)

    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)

    picker = _picker(league)
    assert await _choice_rows(league) == [{
        "message_id": picker.id, "channel_id": SUBMISSION_CHANNEL, "round_id": ROUND_3,
        "session_type": "FEATURE_QUALIFYING", "resubmission": 0,
    }]


async def test_entering_a_session_takes_down_its_other_pickers(tmp_path, monkeypatch):
    """The admin pastes round 3's qualifying twice before choosing, so two pickers stand for it,
    and presses "Heavy" on the second. When the choice runs the qualifying is saved once, scored
    by Heavy; the first picker is edited to "ℹ️ This choice is closed: the Qualifying of round 3
    (Pro) has been entered.", its buttons taken off; no `config_choices` row is left; and the
    lane is not stopped."""
    league = await _league(tmp_path, monkeypatch)
    first, second = await _two_pickers(league)

    await _press_on(league, second, HEAVY)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _configs(league) == [("FEATURE_QUALIFYING", "ACTIVE", HEAVY)]
    assert ("edit", SUBMISSION_CHANNEL, first.id) in league.events
    assert first.content == ENTERED_LINE
    assert first.view is None
    assert await _choice_rows(league) == []


async def test_a_press_on_a_picker_whose_session_is_entered_is_refused(tmp_path, monkeypatch):
    """Two pickers stand for round 3's qualifying; the admin chooses "Heavy" on the second, and
    the qualifying is saved. A second league manager (78) then presses "Standard" on the first.
    He is told, seen by him alone, "ℹ️ The Qualifying of round 3 (Pro) has already been entered.
    Nothing was changed."; the picker is not edited to "Config selected"; one refusal line names
    him; no second choice is asked, and the qualifying stays scored by Heavy."""
    league = await _league(tmp_path, monkeypatch)
    league.roles_held[PRESSER] = {MANAGER_ROLE_ID}
    first, second = await _two_pickers(league)
    standard = _button(first, STANDARD)
    await _press_on(league, second, HEAVY)
    await run_queue(league.bot)

    late = _choice(league, first, by=PRESSER)
    await standard.callback(late)
    await run_queue(league.bot)

    late.response.edit_message.assert_not_awaited()
    assert _private_texts(late) == [ALREADY_ENTERED]
    assert len([row for row in await change_rows(league.db_path)
                if row["kind"] == CONFIG_KIND]) == 1
    assert await _configs(league) == [("FEATURE_QUALIFYING", "ACTIVE", HEAVY)]
    lines = [*await queued_log_lines(league.db_path), *league.bot.log_channel.sent]
    refused = [line for line in _presser_refusals(lines) if "has already been entered" in line]
    assert len(refused) == 1, lines


async def test_a_press_caught_by_the_entry_closes_its_picker(tmp_path, monkeypatch):
    """Two pickers stand for round 3's qualifying; the admin chooses "Heavy" on the second, and
    the qualifying is saved. A press of "Standard" on the first had already passed the queue's
    first check (stood in for by letting that check through), and its press edits the message;
    the ask, checking again, refuses it, the session being entered. The message is edited to
    "ℹ️ This choice is closed: the Qualifying of round 3 (Pro) has been entered.", with no
    buttons, not put back to the picker; no second choice is asked, and the qualifying stays
    scored by Heavy."""
    league = await _league(tmp_path, monkeypatch)
    first, second = await _two_pickers(league)
    standard = _button(first, STANDARD)
    await _press_on(league, second, HEAVY)
    await run_queue(league.bot)
    _failing_once(monkeypatch, league.bot.change_queue, "check", 1, Verdict.go())

    late = _choice(league, first)
    await standard.callback(late)

    late.response.edit_message.assert_awaited_once()
    assert late.edit_original_response.await_args_list, "the message was left as Config selected"
    closed = late.edit_original_response.await_args_list[-1]
    assert closed.kwargs.get("content") == ENTERED_LINE, closed
    assert "view" in closed.kwargs and closed.kwargs["view"] is None, closed
    assert len([row for row in await change_rows(league.db_path)
                if row["kind"] == CONFIG_KIND]) == 1
    await run_queue(league.bot)
    assert await _configs(league) == [("FEATURE_QUALIFYING", "ACTIVE", HEAVY)]


async def test_a_cancelled_paste_takes_down_the_session_s_pickers(tmp_path, monkeypatch):
    """The season has two points configurations attached. The admin pastes round 3's qualifying,
    and its picker stands; he then types `CANCELLED` for it. When its turn comes the qualifying is
    saved as cancelled, the picker is edited to "ℹ️ This choice is closed: the Qualifying of
    round 3 (Pro) has been entered.", its buttons taken off, and no `config_choices` row is
    left."""
    league = await _league(tmp_path, monkeypatch)
    await _two_configs(league)
    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)
    picker = _picker(league)

    await _type(league, "CANCELLED")
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _sessions(league) == [("FEATURE_QUALIFYING", "CANCELLED")]
    assert picker.content == ENTERED_LINE
    assert picker.view is None
    assert await _choice_rows(league) == []


async def test_a_picker_already_gone_is_not_a_stop(tmp_path, monkeypatch):
    """Two pickers stand for round 3's qualifying, and the first has been deleted from the
    channel. The admin chooses "Heavy" on the second. The take-down of the first finds it gone
    and completes: the lane is not stopped, the qualifying is saved scored by Heavy, and no
    `config_choices` row is left."""
    league = await _league(tmp_path, monkeypatch)
    first, second = await _two_pickers(league)
    del league.channel(SUBMISSION_CHANNEL).messages[first.id]

    await _press_on(league, second, HEAVY)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _configs(league) == [("FEATURE_QUALIFYING", "ACTIVE", HEAVY)]
    assert await _choice_rows(league) == []


async def test_a_refused_picker_take_down_stops_the_lane(tmp_path, monkeypatch):
    """Two pickers stand for round 3's qualifying, and Discord refuses to edit the first (Missing
    Permissions). The admin chooses "Heavy" on the second. The qualifying is saved scored by
    Heavy, but round 3's lane stops at the take-down of the first picker, whose row is kept and
    whose buttons stand. Once the edit is allowed, Retry closes the first picker with "ℹ️ This
    choice is closed: the Qualifying of round 3 (Pro) has been entered." and drops its row."""
    league = await _league(tmp_path, monkeypatch)
    first, second = await _two_pickers(league)
    edit = first.edit
    first.edit = AsyncMock(
        side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
    )

    await _press_on(league, second, HEAVY)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path, LANE) is not None
    assert await _configs(league) == [("FEATURE_QUALIFYING", "ACTIVE", HEAVY)]
    assert [row["message_id"] for row in await _choice_rows(league)] == [first.id]
    assert first.view is not None

    first.edit = edit
    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    assert first.content == ENTERED_LINE
    assert first.view is None
    assert await _choice_rows(league) == []


async def _close_by_cancellation(db: Any) -> None:
    """Round 3's submission is closed as a cancellation closes it (`close_submissions_on`)."""
    await result_submission_service.close_submissions_on(db, [ROUND_3])


async def _erase_round_results(db: Any) -> None:
    """Round 3's result rows are deleted as a round's deletion or results' erasure deletes them
    (`results_purge_service._delete_rows`)."""
    from leaguebot.results.services.module import results_purge_service

    await results_purge_service._delete_rows(db, [ROUND_3])


async def _pack_the_bot(db: Any) -> None:
    """The bot leaves the server, and results' rows tied to it are cleared (`bot_packed_on`)."""
    from leaguebot.results.services.module import results_purge_service

    await results_purge_service.bot_packed_on(db)


@pytest.mark.parametrize("close", [
    pytest.param(_close_by_cancellation, id="closed-by-a-cancellation"),
    pytest.param(_erase_round_results, id="results-erased"),
    pytest.param(_pack_the_bot, id="bot-packed"),
])
async def test_closing_a_submission_drops_its_picker_rows(tmp_path, monkeypatch, close):
    """The season has two points configurations attached. The admin pastes round 3's qualifying,
    and its picker stands, recorded in `config_choices`. Round 3's submission is then closed:
    by a cancellation, by its result rows being deleted (a round's deletion, or results switched
    off with its data erased), or by the bot leaving the server. Once that save is committed, no
    `config_choices` row is left, so none outlives its channel or blocks the round's deletion."""
    league = await _league(tmp_path, monkeypatch)
    await _two_configs(league)
    await _type(league, QUALI_PASTE)
    await run_queue(league.bot)
    assert len(await _choice_rows(league)) == 1

    async with get_connection(league.db_path) as db:
        await close(db)
        await db.commit()

    assert await _choice_rows(league) == []
