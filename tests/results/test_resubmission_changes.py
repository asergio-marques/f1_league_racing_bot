"""A round's results resubmitted on the change queue (#439, slice 6b, C51–C53).

A league manager presses **🔄 Resubmit Initial Results** on the penalty review's prompt. The press
asks `results.resubmission.start` with its interaction, acknowledged privately as under way: its
jobs flag the channel `resubmitting` (`mark`), take the review prompt and any approval message down
(`delete_prompt`, `delete_approval`), post the announcement with its Cancel button, recording its
id (`post_announcement`), and post the first session's prompt (`post_prompt`). The round's results
stand meanwhile.

Each paste typed in the submission channel is then a `results.resubmission.turn` on the round's
lane (``channel:<submission channel>``): marked ⏳ at once, saved as a draft of the resubmission
(`resubmission_drafts`) when its turn comes, followed by the next session's prompt. The last paste
hands `results.resubmission.swap` to the league lane, which replaces the round's results with the
drafts, deletes them, and asks the review again; the Cancel button comes down and the review's
prompt comes back through the round's lane. A restart during a resubmission abandons it in the
review opening's own jobs (`abandon_resubmission`, `take_down_cancel`, `post_restart_notice`), the
drafts surviving until then; where the channel is gone the resubmission still ends, the prompt and
the notice standing in a fresh channel [RES-RST-010].

The league, its channels and its queue are `test_review_open_change.py`'s: round 3 of Pro, a Normal
round, its Feature Race won by Liam (101) ahead of Marco (102), its review open in submission channel
702. The division's seats, as a paste's validation reads them, are Liam and Marco at team 3001,
shorthand ECH.
"""
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import discord
import pytest

from leaguebot.framework.db.database import get_connection
from leaguebot.core.models.round import RoundFormat
from leaguebot.results.services.review import penalty_wizard
from leaguebot.results.services.submission import result_submission_service, paste_reading
from leaguebot.results.services.submission.result_submission_service import (
    ResubmissionCancelView,
    get_sessions_for_format,
)
from leaguebot.results.services.submission.paste_reading import DivisionValidationData
from leaguebot.results.utils import results_formatter
from tests.results.test_review_open_change import (
    RESULTS_CHANNEL,
    SUBMISSION_CHANNEL,
    _league,
    _open,
    _prompt_view,
    _prompts,
    _recover,
    _refuse_the_job,
)
from tests.results.test_submission_turn_change import tables_drawn_with_notices
from tests.support.change_queue import (
    MARK,
    MEMBER_ID,
    acknowledgement,
    change_rows,
    discard_job,
    followup_edits,
    http_error,
    member_interaction,
    queued_log_lines,
    restart_queue,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
    tier_member,
    typed_message,
    updated_reply,
)
from tests.support.drawn_notices import linked_section, logged_notices
from tests.support.review_league import DIVISION_ID, NOW, ReviewLeague, audited, block_queue
from tests.support.session_posts import session_post

START_KIND = "results.resubmission.start"
TURN_KIND = "results.resubmission.turn"
SWAP_KIND = "results.resubmission.swap"
REVIEW_OPEN = "results.review.open"
ROUND_ID = 21
LANE = f"channel:{SUBMISSION_CHANNEL}"
ANNOUNCEMENT = "⚠️ **Results resubmission started.**"

QUALIFYING_TYPE, RACE_TYPE = get_sessions_for_format(RoundFormat.NORMAL)[:2]
QUALIFYING, RACE = (
    results_formatter.format_session_label(session, is_sprint=False)
    for session in (QUALIFYING_TYPE, RACE_TYPE)
)
_NOT_AUDITED = pytest.mark.xfail(
    strict=True, reason="#1149: a resubmission replacing a round's results is not audited",
)
RACE_PASTE = "1, <@102>, ECH, 1:30:00.000, 1:20.000, N/A\n2, <@101>, ECH, +5.000, 1:21.000, N/A"

_SEATED = DivisionValidationData(
    division_driver_ids={101, 102}, team_of_role={}, reserve_team_role_id=None,
    driver_team_map={101: 3001, 102: 3001}, reserve_driver_ids=set(),
    team_names={3001: "Team 3001"}, team_of_shorthand={"ech": 3001},
)


def _manager() -> Any:
    return tier_member("manager", display_name="Alex", name="Alex#0001")


async def _reviewing(tmp_path: Any, monkeypatch: Any) -> ReviewLeague:
    """The league of the module docstring, round 3's review prompt posted through the queue."""
    league = await _league(tmp_path)
    await _open(league)
    sub = league.channel(SUBMISSION_CHANNEL)
    sub.posted = []
    monkeypatch.setattr(penalty_wizard, "_is_league_manager", AsyncMock(return_value=True))
    monkeypatch.setattr(
        paste_reading, "_build_division_validation_data",
        AsyncMock(return_value=_SEATED),
    )
    return league


async def _press_resubmit(league: ReviewLeague, *, run: bool = True) -> Any:
    """The manager presses Resubmit on round 3's review prompt; then, where *run*, the queue is
    run. Gives the press's interaction."""
    view = _prompt_view(league)
    interaction = member_interaction(league.bot, user=_manager())
    interaction.channel_id = SUBMISSION_CHANNEL
    button = next(item for item in view.children
                  if getattr(item, "custom_id", None) == "pw_resubmit")
    await button.callback(interaction)
    if run:
        await run_queue(league.bot)
    return interaction


async def _type(league: ReviewLeague, content: str, *, run: bool = True) -> Any:
    """The manager types *content* in channel 702 and the results cog hears it; then, where *run*,
    the queue is run. Gives the message."""
    from leaguebot.results.cogs.results_cog import ResultsCog

    message = typed_message(league.channel(SUBMISSION_CHANNEL), _manager(), content,
                            created_at=NOW)
    await ResultsCog(league.bot).on_message(message)
    if run:
        await run_queue(league.bot)
    return message


async def _rows(league: ReviewLeague, sql: str, *args: Any) -> list[dict[str, Any]]:
    async with get_connection(league.db_path) as db:
        return [dict(row) for row in await (await db.execute(sql, args)).fetchall()]


async def _row(league: ReviewLeague) -> dict[str, Any]:
    [row] = await _rows(league, 
        "SELECT in_penalty_review, results_posted, resubmitting, resubmit_prompt_message_id, "
        "resubmit_started_by FROM round_submission_channels WHERE round_id = ?", ROUND_ID,
    )
    return row


async def _drafts(league: ReviewLeague) -> list[tuple[str, str]]:
    rows = await _rows(league,
        "SELECT session_type, status FROM resubmission_drafts WHERE round_id = ? "
        "ORDER BY session_type", ROUND_ID,
    )
    return [(row["session_type"], row["status"]) for row in rows]


async def _sessions(league: ReviewLeague) -> list[tuple[str, str]]:
    rows = await _rows(league,
        "SELECT session_type, status FROM session_results WHERE round_id = ? ORDER BY id", ROUND_ID
    )
    return [(row["session_type"], row["status"]) for row in rows]


async def _changes(league: ReviewLeague, kind: str) -> list[dict[str, Any]]:
    return [row for row in await change_rows(league.db_path) if row["kind"] == kind]


def _announcement(league: ReviewLeague) -> Any:
    [message] = [message for message in league.channel(SUBMISSION_CHANNEL).messages.values()
                 if str(message.content).startswith(ANNOUNCEMENT)]
    return message


def _texts(league: ReviewLeague) -> list[str]:
    sub = league.channel(SUBMISSION_CHANNEL)
    return [str(sub.messages[mid].content) for mid in league.sent_to(SUBMISSION_CHANNEL)
            if mid in sub.messages]


async def test_resubmit_is_acknowledged_and_takes_the_prompt_down_before_announcing(
    tmp_path, monkeypatch,
):
    """The manager presses Resubmit. They are answered privately that it is under way, and
    nothing has changed yet: the prompt stands and the channel is not resubmitting. Once the
    queue runs, the channel is flagged resubmitting, the review prompt is deleted, and only then
    is the announcement posted with its Cancel button, followed by the prompt for the first
    session, Qualifying; the round's results still stand, and the acknowledgement is updated to
    say the resubmission started.

    The round stays in review with its results posted throughout; `resubmitting` is what lets the
    pastes through the review channel's guard. Left up, the prompt's Approve would finalise the
    results being replaced, and its Resubmit would start a second collector reading the same
    channel. The results stand until every session has been entered again (#210): deleting them
    here left the round with no results at all, and nothing to put them back."""
    league = await _reviewing(tmp_path, monkeypatch)
    [prompt] = _prompts(league)

    interaction = await _press_resubmit(league, run=False)

    assert acknowledgement(interaction).startswith("⏳")
    assert _prompts(league) == [prompt]
    row = await _row(league)
    assert (row["in_penalty_review"], row["results_posted"], row["resubmitting"]) == (1, 1, 0)

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert [change["state"] for change in await _changes(league, START_KIND)] == ["DONE"]
    row = await _row(league)
    assert (row["in_penalty_review"], row["results_posted"], row["resubmitting"]) == (1, 1, 1)
    assert _prompts(league) == []
    announcement = _announcement(league)
    assert isinstance(announcement.view, ResubmissionCancelView)
    assert (league.events.index(("delete", SUBMISSION_CHANNEL, prompt))
            < league.events.index(("send", SUBMISSION_CHANNEL, announcement.id)))
    assert any(f"📋 Submit **{QUALIFYING}** results" in text for text in _texts(league))
    assert await _sessions(league) == [("FEATURE_RACE", "ACTIVE")]
    assert "Resubmission started" in updated_reply(interaction)


async def test_the_announcement_s_id_is_saved_with_its_mark(tmp_path, monkeypatch):
    """Once the queue has run the press, the submission row records the announcement's id and
    the manager who started the resubmission, saved with the mark of the job that posted it. A
    restart ends the resubmission: its sweep needs the message to take the Cancel button down,
    nothing listening for it any more, and its lapse line names who started it."""
    league = await _reviewing(tmp_path, monkeypatch)

    await _press_resubmit(league)

    row = await _row(league)
    assert row["resubmit_prompt_message_id"] == _announcement(league).id
    assert int(row["resubmit_started_by"]) == MEMBER_ID
    [change] = await _changes(league, START_KIND)
    [posted] = [step for step in await step_rows(league.db_path, change["id"])
                if step["name"] == "post_announcement"]
    assert posted["done_at"] is not None


async def test_marking_the_resubmission_cannot_be_discarded(tmp_path, monkeypatch):
    """The manager Alex presses Resubmit on round 3's review prompt in Pro. The save of the
    change's first job, which flags the submission channel as resubmitting and records who
    started it, fails and stops round 3's lane at `mark`. A league admin's Discard on it is
    refused, saying round 3 in Pro's resubmission would run unrecorded: its pastes would be
    refused and its review left with no prompt until the bot restarts. The lane stays stopped
    there, the review prompt still stands and the channel is not resubmitting. Once the fault is
    lifted, a Retry flags the channel, takes the prompt down and posts the announcement."""
    league = await _reviewing(tmp_path, monkeypatch)
    [prompt] = _prompts(league)
    await _refuse_the_job(league.db_path, START_KIND, True, job="mark")
    await _press_resubmit(league)
    stopped = await stopped_job(league.db_path, LANE)
    assert stopped is not None and stopped["name"] == "mark"

    refused = await discard_job(league.bot, lane=LANE)

    assert acknowledgement(refused) == (
        "⛔ This job can't be discarded: without it round 3 in **Pro**'s resubmission would run "
        "unrecorded: its pastes would be refused and its review left with no prompt until the bot "
        "restarts. Fix what stopped it and press **Retry**."
    )
    assert (await stopped_job(league.db_path, LANE))["id"] == stopped["id"]
    assert _prompts(league) == [prompt]
    assert (await _row(league))["resubmitting"] == 0

    await _refuse_the_job(league.db_path, START_KIND, False, job="mark")
    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    assert (await _row(league))["resubmitting"] == 1
    assert _prompts(league) == []
    assert _announcement(league).view is not None


async def test_each_resubmitted_paste_is_a_draft_saved_by_its_turn(tmp_path, monkeypatch):
    """With the resubmission started, the manager types CANCELLED for Qualifying. The message is
    marked ⏳ at once and a turn asked on the round's lane; nothing is saved until it runs. Once it
    runs, Qualifying is saved as a cancelled draft of the resubmission, the round's own results
    are untouched, the prompt for the Feature Race follows, in the words of a first submission
    (where drivers share the fastest lap an `FL:` line, the first or the last, says whose it is),
    and the mark is cleared."""
    league = await _reviewing(tmp_path, monkeypatch)
    await _press_resubmit(league)

    message = await _type(league, "CANCELLED", run=False)

    assert MARK in message.marks
    [turn] = await _changes(league, TURN_KIND)
    assert turn["lane"] == LANE
    assert await _drafts(league) == []

    await run_queue(league.bot)

    assert await _drafts(league) == [(QUALIFYING_TYPE.value, "CANCELLED")]
    assert await _sessions(league) == [("FEATURE_RACE", "ACTIVE")]
    [prompt] = [text for text in _texts(league) if f"📋 Submit **{RACE}** results" in text]
    assert (
        "Where drivers share the fastest lap, add `FL: @Driver` as the first or last line, "
        "saying whose it is."
    ) in prompt
    assert MARK not in message.marks


async def test_a_paste_whose_resubmission_ended_before_its_turn_loses_its_mark(
    tmp_path, monkeypatch,
):
    """Alex types Qualifying while the resubmission stands, and the resubmission ends (Cancel
    ran) before the paste's turn does. The turn finds nothing to take and clears the paste's ⏳
    mark, rather than being refused with the mark left on the message for good; nothing is held."""
    league = await _reviewing(tmp_path, monkeypatch)
    await _press_resubmit(league)
    message = await _type(league, "CANCELLED", run=False)
    assert MARK in message.marks
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE round_submission_channels SET resubmitting = 0, "
            "resubmit_prompt_message_id = NULL WHERE round_id = ?", (ROUND_ID,),
        )
        await db.commit()

    await run_queue(league.bot)

    assert MARK not in message.marks
    assert await _drafts(league) == []
    assert await stopped_job(league.db_path) is None


async def test_a_resubmitted_paste_while_its_turn_waits_is_turned_away_and_logged(
    tmp_path, monkeypatch,
):
    """With the resubmission started, the manager types CANCELLED for Qualifying and, before its
    turn has run, types it again. The second message is turned away at once: deleted, with a note
    in the channel that the earlier message is still waiting its turn, and no second turn is
    asked; the first stays marked ⏳. The refusal is logged: one ⛔ line naming the manager,
    round 3 and Qualifying still waited on [RES-LOG-002]. Once the queue runs, only the first is
    saved as a draft."""
    from tests.support.change_queue import queued_log_lines

    league = await _reviewing(tmp_path, monkeypatch)
    await _press_resubmit(league)
    first = await _type(league, "CANCELLED", run=False)

    second = await _type(league, "CANCELLED", run=False)

    assert second.gone
    assert MARK in first.marks
    assert len(await _changes(league, TURN_KIND)) == 1
    assert any("still waiting its turn" in text for text in _texts(league))
    logged = "\n".join(await queued_log_lines(league.db_path)) + league.log()
    turned_away = [line for line in logged.splitlines() if "⛔" in line]
    assert len(turned_away) == 1, logged
    line = logged[logged.index(turned_away[0]):]
    assert f"<@{MEMBER_ID}>" in line and "Round 3" in line and QUALIFYING in line, line

    await run_queue(league.bot)

    assert await _drafts(league) == [(QUALIFYING_TYPE.value, "CANCELLED")]


async def test_the_last_resubmitted_paste_swaps_the_results_takes_cancel_down_and_opens_the_review(
    tmp_path, monkeypatch,
):
    """The manager types CANCELLED for Qualifying, then the Feature Race's results. Once the queue
    has run, the round's results are replaced by the resubmission's (Qualifying cancelled), the
    drafts are gone, the channel is no longer resubmitting, the announcement's Cancel button is
    taken down, the swap ran on the league lane, the review was asked again after it, and a
    fresh review prompt stands in channel 702. After the Feature Race's "received" line the channel
    was told once that the results are being posted, the review following, with the number of the
    swap's first job and no mention of a stopped queue [RES-SUB-053]."""
    league = await _reviewing(tmp_path, monkeypatch)
    await _press_resubmit(league)

    await _type(league, "CANCELLED")
    await _type(league, RACE_PASTE)

    assert await stopped_job(league.db_path) is None
    assert (QUALIFYING_TYPE.value, "CANCELLED") in await _sessions(league)
    assert await _drafts(league) == []
    assert (await _row(league))["resubmitting"] == 0
    assert _announcement(league).view is None
    [swap] = await _changes(league, SWAP_KIND)
    assert (swap["lane"] or "league") == "league" and swap["state"] == "DONE"
    assert [change["id"] for change in await _changes(league, REVIEW_OPEN)][-1] > swap["id"]
    assert len(_prompts(league)) == 1
    said = _texts(league)
    first_job = min(step["id"] for step in await step_rows(league.db_path, swap["id"]))
    posting = (
        "⏳ Posting the provisional results and standings; the penalty review follows "
        f"(job #{first_job})."
    )
    assert [text for text in said if text.startswith("⏳ Posting")] == [posting]
    assert said.index(posting) > said.index(f"✅ **{RACE}** results received.")


async def test_a_resubmission_s_drafts_survive_a_restart_until_it_is_abandoned(
    tmp_path, monkeypatch,
):
    """Qualifying is saved as a cancelled draft when the bot restarts: the draft is still there
    on the fresh queue. The start-up then abandons the resubmission, and the draft is deleted with
    it; the round's own results stand."""
    league = await _reviewing(tmp_path, monkeypatch)
    await _press_resubmit(league)
    await _type(league, "CANCELLED")

    await restart_queue(league.bot)

    assert await _drafts(league) == [(QUALIFYING_TYPE.value, "CANCELLED")]

    await _recover(league)

    assert await _drafts(league) == []
    assert (await _row(league))["resubmitting"] == 0
    assert await _sessions(league) == [("FEATURE_RACE", "ACTIVE")]


async def test_a_restart_during_a_resubmission_abandons_it_in_the_review_s_own_jobs(
    tmp_path, monkeypatch,
):
    """The bot restarts mid-resubmission. The start-up asks one change of the round, its review's
    opening, whose own jobs abandon the resubmission, take the Cancel button down and post the
    restart notice; once it has run the channel is no longer resubmitting, the announcement has
    no Cancel button, and a review prompt stands again."""
    league = await _reviewing(tmp_path, monkeypatch)
    await _press_resubmit(league)
    asked_before = {change["id"] for change in await change_rows(league.db_path)}

    await _recover(league)

    asked = [change for change in await change_rows(league.db_path)
             if change["id"] not in asked_before]
    assert [change["kind"] for change in asked] == [REVIEW_OPEN]
    names = [step["name"] for step in await step_rows(league.db_path, asked[0]["id"])]
    for name in ("abandon_resubmission", "take_down_cancel", "post_restart_notice"):
        assert name in names
    assert await stopped_job(league.db_path) is None
    assert (await _row(league))["resubmitting"] == 0
    assert _announcement(league).view is None
    assert len(_prompts(league)) == 1


async def test_a_refused_cancel_take_down_after_the_swap_stops_the_queue(tmp_path, monkeypatch):
    """Discord refuses to edit the announcement (Missing Permissions) when its Cancel button is to
    come down after the last paste. The results are swapped all the same and the drafts gone,
    and the round's lane stops at the take-down, not the league's."""
    league = await _reviewing(tmp_path, monkeypatch)
    await _press_resubmit(league)
    _announcement(league).edit = AsyncMock(
        side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
    )

    await _type(league, "CANCELLED")
    await _type(league, RACE_PASTE)

    assert await stopped_job(league.db_path, LANE) is not None
    assert await stopped_job(league.db_path, "league") is None
    assert await _drafts(league) == []
    assert (await _row(league))["resubmitting"] == 0


async def test_a_restart_notice_whose_channel_is_gone_stands_in_the_fresh_one(
    tmp_path, monkeypatch,
):
    """Channel 702 was deleted by hand during the resubmission, while the bot was stopped. At the
    restart the queue does not stop and the resubmission still ends: the round is no longer
    resubmitting and its drafts are gone. One notice stands in the fresh channel, saying that the
    channel was deleted, that the sessions entered so far were lost and that the earlier results
    still stand [RES-RST-008, RES-RST-010]."""
    league = await _reviewing(tmp_path, monkeypatch)
    await _press_resubmit(league)
    await _type(league, "CANCELLED")
    league.channels.pop(SUBMISSION_CHANNEL)

    await _recover(league)

    assert await stopped_job(league.db_path) is None
    assert (await _row(league))["resubmitting"] == 0
    assert await _drafts(league) == []
    [made] = league.created
    [notice] = [str(message.content) for message in league.channel(made).messages.values()
                if "earlier results still stand" in str(message.content)]
    assert "channel was deleted" in notice
    assert "the sessions entered so far were lost" in notice


async def test_the_last_resubmitted_paste_hands_the_swap_to_the_league(tmp_path, monkeypatch):
    """The league lane is stopped at another job when the manager types the last paste. The
    paste's turn still runs on the round's lane, but the swap waits on the league: the round is
    still resubmitting and the message keeps its ⏳ mark. The channel is told meanwhile that the
    results are being posted, with the number of the swap's first job, and that they are posted
    once the job the queue is stopped at is cleared [RES-SUB-053]. Once the stopped job is retried
    and goes through, the swap runs and the channel is no longer resubmitting."""
    league = await _reviewing(tmp_path, monkeypatch)
    await _press_resubmit(league)
    await _type(league, "CANCELLED")
    holder = await block_queue(league, lane="league")
    blocker = await stopped_job(league.db_path, "league")
    assert blocker is not None

    message = await _type(league, RACE_PASTE)

    [turn] = [change for change in await _changes(league, TURN_KIND)
              if change["state"] == "DONE"][-1:]
    assert turn["lane"] == LANE
    [swap] = await _changes(league, SWAP_KIND)
    assert swap["state"] == "QUEUED"
    assert (await _row(league))["resubmitting"] == 1
    assert MARK in message.marks
    first_job = min(step["id"] for step in await step_rows(league.db_path, swap["id"]))
    assert [text for text in _texts(league) if text.startswith("⏳ Posting")] == [
        "⏳ Posting the provisional results and standings; the penalty review follows "
        f"(job #{first_job}). The queue is stopped at job #{blocker['id']}, "
        "so they are posted once that job is cleared."
    ]

    holder["fail"] = False
    await retry_job(league.bot, lane="league")

    assert (await _row(league))["resubmitting"] == 0
    assert MARK not in message.marks


async def test_an_amended_resubmission_replaces_the_earlier_tables(tmp_path, monkeypatch):
    """Round 3's provisional Feature Race table was posted in Pro's results channel when its
    review opened. Alex resubmits, types CANCELLED for Qualifying and then Marco ahead of Liam for
    the Feature Race. When the queue runs, the review opens again and posts the amended race
    table, headed "Provisional Results" with no "(amended)", recorded as the race's results
    message, and only then is the earlier table deleted: the amended table replaces the original
    rather than standing beside it ([RES-REV-065]; owner Q-E6)."""
    league = await _reviewing(tmp_path, monkeypatch)
    earlier = league.sent_to(RESULTS_CHANNEL)
    assert earlier
    await _press_resubmit(league)

    await _type(league, "CANCELLED")
    await _type(league, RACE_PASTE)

    assert await stopped_job(league.db_path) is None
    race = await session_post(league.db_path, ROUND_ID, RACE_TYPE.value)
    assert race is not None
    amended = race.message_id
    assert amended not in earlier
    content = str(league.channel(RESULTS_CHANNEL).messages[amended].content)
    assert "Provisional Results" in content
    assert "(amended)" not in content
    for message_id in earlier:
        assert message_id not in league.channel(RESULTS_CHANNEL).messages
        assert (league.events.index(("delete", RESULTS_CHANNEL, message_id))
                > league.events.index(("send", RESULTS_CHANNEL, amended)))


@_NOT_AUDITED
@pytest.mark.parametrize("race, held", [
    pytest.param(RACE_PASTE, True, id="the-race-entered-again"),
    pytest.param("CANCELLED", False, id="every-session-not-held"),
])
async def test_a_resubmission_is_audited_with_the_results_before_and_after(
    tmp_path, monkeypatch, race, held,
):
    """Round 3's race stood as Liam first and Marco second. Alex presses Resubmit and enters the
    round again: CANCELLED for Qualifying, and then the race with Marco ahead of Liam, or CANCELLED
    for the race too, so that no session of the round was held. The audit holds one entry for the
    resubmission, by Alex, in Pro, naming the round and Alex as the member who started it. Before
    and after alike it gives each session with its state, its points configuration, who entered it
    and every driver's row as the database held it, enough to enter the round again; a session not
    held is there as cancelled, with no driver [RES-LOG-012, RES-LOG-015]."""
    league = await _reviewing(tmp_path, monkeypatch)
    stood = await _rows(league, "SELECT * FROM race_session_results ORDER BY id")
    [race_stood] = await _rows(
        league, "SELECT * FROM session_results WHERE round_id = ? AND session_type = ?",
        ROUND_ID, RACE_TYPE.value,
    )
    assert [row["driver_user_id"] for row in stood] == [101, 102]
    await _press_resubmit(league)
    await _type(league, "CANCELLED")
    await _type(league, race)
    assert await stopped_job(league.db_path) is None

    [entry] = await audited(league.db_path, "ROUND_RESUBMITTED")
    assert (entry["actor_id"], entry["division_id"]) == (MEMBER_ID, DIVISION_ID)
    assert "Alex" in entry["actor_name"]
    old, new = entry["old_value"], entry["new_value"]
    assert (new["round_id"], new["round_number"]) == (ROUND_ID, 3)
    assert int(new["started_by"]) == MEMBER_ID
    before, after = (
        {session["session_type"]: session for session in kept["sessions"]} for kept in (old, new)
    )
    for key in ("status", "config_name", "submitted_by", "submitted_at", "fl_driver_override"):
        assert before[RACE_TYPE.value][key] == race_stood[key], key
    assert before[RACE_TYPE.value]["drivers"] == stood

    assert set(after) == {QUALIFYING_TYPE.value, RACE_TYPE.value}
    assert after[QUALIFYING_TYPE.value]["status"] == "CANCELLED"
    assert after[QUALIFYING_TYPE.value]["drivers"] == []
    assert after[RACE_TYPE.value]["status"] == ("ACTIVE" if held else "CANCELLED")
    entered = await _rows(league, "SELECT * FROM race_session_results ORDER BY id")
    assert [row["driver_user_id"] for row in entered] == ([102, 101] if held else [])
    assert after[RACE_TYPE.value]["drivers"] == entered


QUALI_PASTE = "1, <@102>, ECH, Soft, 1:19.000, N/A\n2, <@101>, ECH, Soft, 1:19.500, +0.500"
#: The line a resubmission's picker is closed with once its session is entered.
ENTERED_LINE = f"ℹ️ This choice is closed: the {QUALIFYING} of round 3 (Pro) has been entered."
#: A press on a picker whose session is entered is refused with this, privately.
ALREADY_ENTERED = (
    f"ℹ️ The {QUALIFYING} of round 3 (Pro) has already been entered. Nothing was changed."
)


async def _two_configs(league: ReviewLeague) -> None:
    """The season has two points configurations attached, "Standard" and "Heavy"."""
    async with get_connection(league.db_path) as db:
        for name in ("Standard", "Heavy"):
            await db.execute(
                "INSERT OR IGNORE INTO points_config_store (config_name) VALUES (?)", (name,)
            )
            await db.execute(
                "INSERT INTO season_points_links (season_id, config_name) VALUES (?, ?)",
                (1, name),
            )
        await db.commit()


def _pickers(league: ReviewLeague) -> list[Any]:
    """Every points-configuration picker standing in channel 702 with its buttons, oldest
    first."""
    return sorted(
        (message for message in league.channel(SUBMISSION_CHANNEL).messages.values()
         if message.view is not None
         and "Select the points configuration" in str(message.content)),
        key=lambda message: message.id,
    )


def _button(picker: Any, label: str) -> Any:
    """The button labelled *label* on *picker*, as it stands."""
    [button] = [item for item in picker.view.children if getattr(item, "label", None) == label]
    return button


async def _choose(league: ReviewLeague, picker: Any, button: Any) -> Any:
    """Alex presses *button*, one of *picker*'s, whether or not it still stands; gives the
    press."""
    press = member_interaction(league.bot, user=_manager())
    press.guild = league.guild
    press.channel_id = SUBMISSION_CHANNEL
    press.message = picker
    await button.callback(press)
    return press


async def test_a_resubmission_s_points_button_s_reply_gains_the_notices_of_the_provisional_tables(
    tmp_path, monkeypatch,
):
    """Images are on, each table drawn with a font substituted, and the season has two points
    configurations attached. Alex resubmits round 3, types CANCELLED for Qualifying, pastes the
    Feature Race, its last session, and presses "Heavy". The race is held, the round's results are
    replaced by the resubmission's, and the provisional results and standings are posted again.
    Alex's private reply says at first what it says today, that the race is held, scored by
    "Heavy", and once the tables are up gains, after a blank line, one "Image notices" section
    naming the race's picture and the two standings pictures, each linked to the log message
    holding its notice and with it beneath ([IMG-PST-025, IMG-PST-040])."""
    league = await _reviewing(tmp_path, monkeypatch)
    await _two_configs(league)
    await _press_resubmit(league)
    await _type(league, "CANCELLED")
    await _type(league, RACE_PASTE)
    [picker] = _pickers(league)

    with tables_drawn_with_notices(league, monkeypatch, tmp_path):
        press = await _choose(league, picker, _button(picker, "Heavy"))
        await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    notices = logged_notices(league.bot.log_channel)
    assert len(notices) == 3, notices
    words = f"✅ The {RACE} of round 3 is held, scored by **Heavy**."
    assert followup_edits(press) == [
        words, f"{words}\n\n{linked_section(league.bot.log_channel, notices)}"]


@pytest.mark.parametrize("left_by", ["race", "discarded take-down"])
async def test_a_picker_left_by_an_ended_resubmission_cannot_enter_the_next_one(
    tmp_path, monkeypatch, left_by,
):
    """The season has two points configurations attached. Alex resubmits round 3 and pastes its
    Qualifying, and Cancel ends the resubmission with the picker left standing with live
    buttons, in one of two ways:

    - **race:** the picker landed as Cancel ended the resubmission, so its record was never kept
      (its row is deleted here to stand for that race);
    - **discarded take-down:** Discord refused the edit that closes it, and a league admin
      discarded that job, so the picker keeps its buttons and its record.

    Alex presses Resubmit again, and before pasting anything presses "Standard" on the old
    picker. He is told privately that the resubmission has ended; nothing is drafted for the new
    resubmission, and the queue is not stopped."""
    league = await _reviewing(tmp_path, monkeypatch)
    await _two_configs(league)
    await _press_resubmit(league)
    await _type(league, QUALI_PASTE)
    [stranded] = _pickers(league)
    if left_by == "race":
        async with get_connection(league.db_path) as db:
            await db.execute("DELETE FROM config_choices WHERE message_id = ?", (stranded.id,))
            await db.commit()
    else:
        stranded.edit = AsyncMock(
            side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
        )

    view = _announcement(league).view
    press = member_interaction(league.bot, user=_manager())
    press.channel_id = SUBMISSION_CHANNEL
    cancel = next(item for item in view.children if getattr(item, "label", None) == "Cancel")
    await cancel.callback(press)
    await run_queue(league.bot)
    if left_by != "race":
        assert (await stopped_job(league.db_path, LANE))["name"] == "take_down_choice"
        await discard_job(league.bot, lane=LANE)
        assert await _rows(league, "SELECT message_id FROM config_choices") == [
            {"message_id": stranded.id}
        ]
    assert _pickers(league) == [stranded]

    await _press_resubmit(league)
    assert (await _row(league))["resubmitting"] == 1
    late = await _choose(league, stranded, _button(stranded, "Standard"))
    await run_queue(league.bot)

    late.response.edit_message.assert_not_awaited()
    said = [str(call.args[0] if call.args else call.kwargs.get("content", ""))
            for call in [*late.response.send_message.await_args_list,
                         *late.followup.send.await_args_list]
            if call.kwargs.get("ephemeral")]
    assert len(said) == 1 and "the resubmission has ended" in said[0], said
    assert await _rows(league, "SELECT session_type FROM resubmission_drafts "
                               "WHERE round_id = ?", ROUND_ID) == []
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize("end", ["cancel", "restart"])
async def test_a_resubmission_s_picker_closes_when_the_resubmission_ends(
    tmp_path, monkeypatch, end,
):
    """The season has two points configurations attached, "Standard" and "Heavy". Alex resubmits
    round 3 and pastes its Qualifying, and the picker asking which configuration scores it stands
    in channel 702. The resubmission then ends: Alex presses Cancel on the announcement, or the
    bot restarts and its start-up abandons the resubmission. Once the review is back, the picker
    reads "ℹ️ This choice is closed: the resubmission ended.", its buttons taken off, no
    `config_choices` row is left, and the queue is not stopped.

    The swap's return is left out: no picker can be standing when the swap runs, since every
    session is entered before it and entering one takes its pickers down, so the case could only
    be set up by writing a picker's row into the database by hand."""
    league = await _reviewing(tmp_path, monkeypatch)
    await _two_configs(league)
    await _press_resubmit(league)
    await _type(league, QUALI_PASTE)
    [picker] = _pickers(league)

    if end == "cancel":
        view = _announcement(league).view
        press = member_interaction(league.bot, user=_manager())
        press.channel_id = SUBMISSION_CHANNEL
        cancel = next(item for item in view.children if getattr(item, "label", None) == "Cancel")
        await cancel.callback(press)
        await run_queue(league.bot)
    else:
        await _recover(league)

    assert await stopped_job(league.db_path) is None
    assert (await _row(league))["resubmitting"] == 0
    assert picker.content == "ℹ️ This choice is closed: the resubmission ended."
    assert picker.view is None
    assert await _rows(league, "SELECT message_id FROM config_choices") == []


async def test_entering_a_resubmitted_session_takes_down_its_other_pickers(tmp_path, monkeypatch):
    """The season has two points configurations attached. Alex resubmits round 3 and pastes its
    Qualifying twice before choosing, so two pickers stand for it, and presses "Heavy" on the
    second. When the choice runs, one draft of the Qualifying is held, scored by Heavy; the first
    picker is edited to "ℹ️ This choice is closed: the Qualifying of round 3 (Pro) has been
    entered.", its buttons taken off; no `config_choices` row is left; and the queue is not
    stopped. Alex then presses "Standard" on the first picker's old buttons: he is told, seen by
    him alone, "ℹ️ The Qualifying of round 3 (Pro) has already been entered. Nothing was
    changed.", one refusal line is recorded, and the draft stays scored by Heavy."""
    league = await _reviewing(tmp_path, monkeypatch)
    await _two_configs(league)
    await _press_resubmit(league)
    await _type(league, QUALI_PASTE)
    await _type(league, QUALI_PASTE)
    first, second = _pickers(league)
    standard = _button(first, "Standard")

    await _choose(league, second, _button(second, "Heavy"))
    await run_queue(league.bot)

    drafts = await _rows(league, "SELECT session_type, config_name FROM resubmission_drafts "
                                 "WHERE round_id = ?", ROUND_ID)
    assert drafts == [{"session_type": QUALIFYING_TYPE.value, "config_name": "Heavy"}]
    assert await stopped_job(league.db_path) is None
    assert first.content == ENTERED_LINE
    assert first.view is None
    assert await _rows(league, "SELECT message_id FROM config_choices") == []

    late = await _choose(league, first, standard)
    await run_queue(league.bot)

    late.response.edit_message.assert_not_awaited()
    said = [str(call.args[0] if call.args else call.kwargs.get("content", ""))
            for call in [*late.response.send_message.await_args_list,
                         *late.followup.send.await_args_list]
            if call.kwargs.get("ephemeral")]
    assert said == [ALREADY_ENTERED]
    lines = [*await queued_log_lines(league.db_path), *league.bot.log_channel.sent]
    assert len([line for line in lines if "has already been entered" in line]) == 1, lines
    assert await _rows(league, "SELECT config_name FROM resubmission_drafts "
                               "WHERE round_id = ?", ROUND_ID) == [{"config_name": "Heavy"}]


async def test_a_resubmission_s_picker_is_not_posted_once_cancel_has_ended_the_resubmission(
    tmp_path, monkeypatch,
):
    """The season has two points configurations attached, "Standard" and "Heavy". Alex resubmits
    round 3 and pastes its Qualifying, but Discord refuses the post of the picker asking which
    configuration scores it, so the round's lane stops at that post. Alex then presses Cancel on
    the announcement, which opens the review and ends the resubmission. Once the fault has
    passed, the stopped post is retried: no picker is posted, no `config_choices` row is left,
    and no picker stands with buttons after the resubmission has ended."""
    league = await _reviewing(tmp_path, monkeypatch)
    await _two_configs(league)
    await _press_resubmit(league)
    sub = league.channel(SUBMISSION_CHANNEL)
    sub.fail_when = lambda content, _kwargs: "Select the points configuration" in str(content)
    await _type(league, QUALI_PASTE)
    stopped = await stopped_job(league.db_path, LANE)
    assert stopped is not None and stopped["name"] == "post_config_choice"

    view = _announcement(league).view
    press = member_interaction(league.bot, user=_manager())
    press.channel_id = SUBMISSION_CHANNEL
    cancel = next(item for item in view.children if getattr(item, "label", None) == "Cancel")
    await cancel.callback(press)
    await run_queue(league.bot)
    assert (await _row(league))["resubmitting"] == 0

    sub.fail_when = None
    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    assert not [message for message in sub.messages.values()
                if "Select the points configuration" in str(message.content)]
    assert _pickers(league) == []
    assert await _rows(league, "SELECT message_id FROM config_choices") == []


#: Round 3's prompt and approval question, each too long for one message and posted in two
#: parts, the buttons on the second (#722). The prompt's second part is the one `_open` posts.
EARLIER_PROMPT_PART, EARLIER_APPROVAL_PART, APPROVAL_PART = 8780, 8781, 8782


async def test_starting_a_resubmission_takes_down_every_part_of_a_split_prompt_and_approval_question(
    tmp_path, monkeypatch,
):
    """Round 3's review prompt and its approval question were each too long for one message and
    were posted in two parts, the buttons on the second, the approval question's two just now.
    Alex presses Resubmit and the queue runs. Every part of both is deleted, not only the parts
    carrying the buttons, and each before the announcement is posted: a part left up would show a
    review the resubmission has set aside. The prompt's parts are taken down by one
    `delete_prompt` job and the approval question's by one `delete_approval` job, each carrying
    its parts, the buttons last; the approval question's two go in one bulk request in the
    bot-owned submission channel (#637)."""
    import json

    league = await _reviewing(tmp_path, monkeypatch)
    [prompt] = _prompts(league)
    sub = league.channel(SUBMISSION_CHANNEL)
    sub.seed(EARLIER_PROMPT_PART, "penalty review, part 1")
    approval = [sub.seed(EARLIER_APPROVAL_PART, "approve these penalties?, part 1", at=NOW),
                sub.seed(APPROVAL_PART, "approve these penalties?, part 2", at=NOW)]
    state = _prompt_view(league).state
    state.prompt_message_ids = [EARLIER_PROMPT_PART, prompt]
    state.approval_message_id = approval[-1]
    state.approval_message_ids = list(approval)
    parts = [EARLIER_PROMPT_PART, prompt, *approval]

    await _press_resubmit(league)

    assert await stopped_job(league.db_path) is None
    assert [part for part in parts if part in sub.messages] == []
    announced = league.events.index(("send", SUBMISSION_CHANNEL, _announcement(league).id))
    for part in parts:
        assert league.events.index(("delete", SUBMISSION_CHANNEL, part)) < announced
    rows = await step_rows(league.db_path)
    taken_down = {
        name: [json.loads(row["payload"]).get("message_ids") for row in rows if row["name"] == name]
        for name in ("delete_prompt", "delete_approval")
    }
    assert taken_down == {
        "delete_prompt": [[EARLIER_PROMPT_PART, prompt]], "delete_approval": [approval],
    }
    assert sub.bulk_calls == [approval]
