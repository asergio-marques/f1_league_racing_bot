"""Putting a division's standings channel right once the standings setting is switched (#721):
the bot's own change `results.standings.kept_apply`, one for each division of the live season,
on the league's lane.

The league is `review_league`'s: division 11 (Pro) of season 1, being raced, its rounds 3 and 4
final and raced, results switched on, images off. Its standings channel 701 holds round 3's
standings as message 8801; a test adds round 4's (8811), and Pro's opening or final
classification where it needs them. Division 12 (Am) has nothing raced.

The owner's decisions (2026-12-04): switching the setting changes every division's standings
channel at once, as queued jobs; switching back to "every round" posts every raced round's
standings again, Round 1 to N, without the opening classification; and at pending completion the
channels are still changed at once. The apply is asked here as the setting's save asks it, as the
bot's own change, with the division and the value the setting was switched to; the queue is then
run, and the test reads the channel, the database and the log channel.
"""
from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from discord import app_commands

from leaguebot.core.models.season import SeasonStage, status_of_stage
from leaguebot.framework.db.database import get_connection
from leaguebot.results.services.publishing.results_post_service import (
    get_standings_message_id,
    set_standings_message_id_on,
)
from tests.support.change_queue import (
    change_rows,
    discard_job,
    http_error,
    retry_job,
    run_queue,
    stopped_job,
)
from tests.support.drawn_notices import (
    linked_section,
    logged_notices,
    standings_drawn_with_a_notice,
)
from tests.support.review_league import (
    AMEND_CHANNEL,
    DIVISION_ID,
    LATER_ROUND_ID,
    LIAM,
    LIAM_PROFILE,
    MARCO,
    MARCO_PROFILE,
    OLD_RESULTS,
    OTHER_DIVISION_ID,
    RESULTS_CHANNEL,
    ROUND_ID,
    SEASON_ID,
    STANDINGS_CHANNEL,
    ReviewLeague,
    block_queue,
    channel,
    review_league,
)
from tests.support.settings_league import interaction as member_asks
from tests.support.settings_league import said
from tests.support.switches import answer_switch
from tests.support.undecorate import undecorate

KIND = "results.standings.kept_apply"
#: What `/results standings keep` is given for "Only the latest".
ONLY_THE_LATEST = app_commands.Choice(name="Only the latest", value="LATEST")
#: Round 3's and round 4's standings, standing in Pro's standings channel.
OLD_STANDINGS = 8801
OLD_LATER_STANDINGS = 8811
#: Pro's opening and final classifications: the drivers' table and the teams'.
OPENING_DRIVERS = 4000
OPENING_TEAMS = 4001
FINAL_DRIVERS = 4100
FINAL_TEAMS = 4101
#: Am's standings channel, and its opening classification standing there.
AM_STANDINGS = 706
AM_OPENING_DRIVERS = 4200
AM_OPENING_TEAMS = 4201


async def _league(tmp_path: Any, *, kept: str = "LATEST") -> ReviewLeague:
    """`review_league`'s league with round 3 final, results switched on and the league's standings
    setting *kept* (`LATEST` for "Only the latest", `EVERY_ROUND` for "Every round"), and the real
    season and module services the apply's check reads. The server proves a channel gone by its
    fetch, as Discord does."""
    league = await review_league(tmp_path, round_status="FINAL")
    await _write(league, "INSERT OR REPLACE INTO results_module_config (id, module_enabled) "
                         "VALUES (1, 1)")
    await _kept(league, kept)
    answer_switch(league.bot.module_service, "results", True)
    vars(league.bot.season_service).pop("get_divisions", None)
    league.guild.fetch_channel = league.bot.fetch_channel
    return league


async def _write(league: ReviewLeague, sql: str, *args: Any) -> None:
    async with get_connection(league.db_path) as db:
        await db.execute(sql, args)
        await db.commit()


async def _kept(league: ReviewLeague, kept: str) -> None:
    """The league's standings setting switched to *kept*."""
    await _write(league, "UPDATE results_module_config SET standings_kept = ? WHERE id = 1", kept)


async def _round_4_posted(league: ReviewLeague) -> None:
    """Round 4 at Spa holds a Feature Race too, Liam winning it, its standings standing as
    message 8811 in the standings channel and recorded on its snapshot."""
    async with get_connection(league.db_path) as db:
        session = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status, "
            "config_name) VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE', 'Standard')",
            (LATER_ROUND_ID, DIVISION_ID),
        )
        for position, (profile, driver, points) in enumerate(
            ((LIAM_PROFILE, LIAM, 25), (MARCO_PROFILE, MARCO, 18)), start=1,
        ):
            await db.execute(
                "INSERT INTO race_session_results (session_result_id, driver_user_id, "
                "team_instance_id, finishing_position, outcome, base_time_ms, points_awarded, "
                "driver_profile_id) VALUES (?, ?, 3001, ?, 'CLASSIFIED', ?, ?, ?)",
                (session.lastrowid, driver, position, 3_600_000 + position * 1000, points,
                 profile),
            )
        await set_standings_message_id_on(
            db, DIVISION_ID, LATER_ROUND_ID, OLD_LATER_STANDINGS,
            message_ids=f"[{OLD_LATER_STANDINGS}]",
        )
        await db.commit()
    league.channel(STANDINGS_CHANNEL).seed(OLD_LATER_STANDINGS, "Pro Round 4 standings")


async def _classification_posted(
    league: ReviewLeague, occasion: str, drivers: int, teams: int, *,
    division_id: int = DIVISION_ID, channel_id: int = STANDINGS_CHANNEL,
) -> None:
    """The division's *occasion* classification (`SEASON_OPENING` or `SEASON_FINAL`) standing in
    its standings channel, the drivers' table as message *drivers* and the teams' as *teams*,
    recorded as results records it."""
    await _write(
        league,
        "INSERT INTO classification_posts (division_id, occasion, standings_message_id, "
        "constructor_standings_message_id, standings_message_ids, "
        "constructor_standings_message_ids) VALUES (?, ?, ?, ?, ?, ?)",
        division_id, occasion, drivers, teams, json.dumps([drivers]), json.dumps([teams]),
    )
    league.channel(channel_id).seed(drivers, f"{occasion} drivers")
    league.channel(channel_id).seed(teams, f"{occasion} teams")


async def _classification_ids(
    league: ReviewLeague, occasion: str, division_id: int = DIVISION_ID,
) -> tuple[Any, ...] | None:
    """The ids recorded of the division's *occasion* classification, or None where it has none."""
    async with get_connection(league.db_path) as db:
        row = await (await db.execute(
            "SELECT standings_message_id, constructor_standings_message_id, "
            "standings_message_ids, constructor_standings_message_ids FROM classification_posts "
            "WHERE division_id = ? AND occasion = ?",
            (division_id, occasion),
        )).fetchone()
    return None if row is None else tuple(row)


async def _pending_completion(league: ReviewLeague) -> None:
    """Every division has finished, and the season stands at Pending completion."""
    await _write(
        league, "UPDATE seasons SET stage = ?, status = ? WHERE id = ?",
        SeasonStage.PENDING_COMPLETION.value,
        status_of_stage(SeasonStage.PENDING_COMPLETION).value, SEASON_ID,
    )


async def _apply(
    league: ReviewLeague, kept: str = "LATEST", *, division_id: int = DIVISION_ID,
    name: str = "Pro",
) -> int | None:
    """The bot asks for *name*'s standings channel to be put right for the setting *kept*, as
    the setting's save asks it; the queue is not run. Gives what the queue's `ask` gives."""
    from leaguebot.framework.models.change import ChangeOrigin

    return await league.bot.change_queue.ask(
        KIND, {"division_id": division_id, "division_name": name, "kept": kept},
        what=f"putting {name}'s standings channel right", origin=ChangeOrigin.BOT,
    )


async def _applies(league: ReviewLeague) -> list[str]:
    return [row["state"] for row in await change_rows(league.db_path) if row["kind"] == KIND]


async def _standings_id(league: ReviewLeague, round_id: int) -> Any:
    return await get_standings_message_id(league.db_path, DIVISION_ID, round_id)


def _standing(league: ReviewLeague, channel_id: int = STANDINGS_CHANNEL) -> set[int]:
    return set(league.channel(channel_id).messages)


def _lines(league: ReviewLeague, since: int = 0) -> list[str]:
    return [str(line) for line in league.bot.log_channel.sent[since:]]


@pytest.mark.parametrize("pending", [False, True], ids=["active", "pending-completion"])
async def test_switching_to_only_the_latest_takes_each_division_s_earlier_standings_and_opening_classification_down_at_once(
    tmp_path, pending,
):
    """Pro's standings channel holds round 3's standings (8801), round 4's (8811), the opening
    classification (4000, 4001) and the final classification (4100, 4101); the season is being
    raced, or stands at Pending completion. The league switches to "Only the latest", and the
    bot asks Pro's apply: round 4's standings, the latest raced round's, are posted again, then
    round 3's and round 4's old messages and both opening messages are deleted after it, so that
    the channel holds round 4's new table and the final classification alone. Round 4's new id is
    recorded, round 3's and the opening classification's ids are cleared, and the final
    classification keeps its ids."""
    league = await _league(tmp_path)
    await _round_4_posted(league)
    await _classification_posted(league, "SEASON_OPENING", OPENING_DRIVERS, OPENING_TEAMS)
    await _classification_posted(league, "SEASON_FINAL", FINAL_DRIVERS, FINAL_TEAMS)
    if pending:
        await _pending_completion(league)

    await _apply(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _applies(league) == ["DONE"]
    [new] = league.sent_to(STANDINGS_CHANNEL)
    assert _standing(league) == {new, FINAL_DRIVERS, FINAL_TEAMS}
    events = [(kind, mid) for kind, ch, mid in league.events if ch == STANDINGS_CHANNEL]
    for old in (OLD_STANDINGS, OLD_LATER_STANDINGS, OPENING_DRIVERS, OPENING_TEAMS):
        assert events.index(("send", new)) < events.index(("delete", old))
    assert await _standings_id(league, LATER_ROUND_ID) == new
    assert await _standings_id(league, ROUND_ID) is None
    opening = await _classification_ids(league, "SEASON_OPENING")
    assert opening is None or all(value is None for value in opening)
    assert await _classification_ids(league, "SEASON_FINAL") == (
        FINAL_DRIVERS, FINAL_TEAMS, json.dumps([FINAL_DRIVERS]), json.dumps([FINAL_TEAMS]),
    )
    assert OLD_RESULTS in league.channel(RESULTS_CHANNEL).messages


async def test_switching_back_to_every_round_posts_every_raced_round_s_standings_again_in_round_order(
    tmp_path,
):
    """The league kept only the latest, so Pro's standings channel holds round 4's standings
    alone (8811), round 3's ids cleared and its opening classification long taken down. The
    league switches back to "Every round", and the bot asks Pro's apply: round 3's standings are
    posted, then round 4's, in round order, 8811 deleted after round 4's new table, so that the
    channel holds the two new tables alone, each recorded on its round. The opening
    classification is not posted again."""
    league = await _league(tmp_path, kept="EVERY_ROUND")
    await _round_4_posted(league)
    async with get_connection(league.db_path) as db:
        await set_standings_message_id_on(db, DIVISION_ID, ROUND_ID, None)
        await db.commit()
    del league.channel(STANDINGS_CHANNEL).messages[OLD_STANDINGS]

    await _apply(league, "EVERY_ROUND")
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _applies(league) == ["DONE"]
    new_3, new_4 = league.sent_to(STANDINGS_CHANNEL)
    assert await _standings_id(league, ROUND_ID) == new_3
    assert await _standings_id(league, LATER_ROUND_ID) == new_4
    assert "Round 3" in league.channel(STANDINGS_CHANNEL).messages[new_3].content
    assert "Round 4" in league.channel(STANDINGS_CHANNEL).messages[new_4].content
    assert league.events.index(("send", STANDINGS_CHANNEL, new_4)) < league.events.index(
        ("delete", STANDINGS_CHANNEL, OLD_LATER_STANDINGS)
    )
    assert _standing(league) == {new_3, new_4}


@pytest.mark.xfail(strict=True, reason="#572: a division's apply tells its notices to no reply")
async def test_the_setting_s_reply_gains_the_notices_of_the_standings_posted_again(
    tmp_path, monkeypatch,
):
    """Images are on and each standings picture is drawn with a font substituted. Pro's rounds 3
    and 4 are raced, their standings standing, and Am has nothing raced. Admin runs `/results
    standings keep` for only the latest, and the queue runs: the setting is saved, and Pro's
    channel is then put right, round 4's standings posted again. The reply says at first what it
    says today, that each division's standings channel is being changed to match, and once Pro's
    standings are up gains, after a blank line, one "Image notices" section with its drivers' and
    its constructors' pictures, each linked to the log message holding its notice and with it
    beneath. Am, for which nothing is posted, adds nothing ([IMG-PST-025, IMG-PST-040])."""
    from leaguebot.results.cogs.results_cog import ResultsCog

    league = await _league(tmp_path, kept="EVERY_ROUND")
    await _round_4_posted(league)
    standings_drawn_with_a_notice(league, monkeypatch, tmp_path)
    asked = member_asks(league.bot, "results standings keep")
    asked.guild = league.guild

    await undecorate(ResultsCog.standings_keep)(ResultsCog(league.bot), asked, rounds=ONLY_THE_LATEST)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert league.sent_to(STANDINGS_CHANNEL)
    notices = logged_notices(league.bot.log_channel)
    assert len(notices) == 2, notices
    words = (
        "✅ The standings channels now keep **only the latest** standings. Each division's "
        "standings channel is being changed to match."
    )
    _on_the_queue, *told = said(asked)
    assert told == [words, f"{words}\n\n{linked_section(league.bot.log_channel, notices)}"]


async def test_a_division_with_nothing_raced_is_left_as_it_stands(tmp_path):
    """Division Am has nothing raced yet: its standings channel 706 holds its opening
    classification (4200, 4201) alone. The league switches to "Only the latest", and the bot asks
    Am's apply: nothing is posted in 706 and nothing deleted, and the opening classification
    stands with its ids, being the latest thing the channel holds."""
    league = await _league(tmp_path)
    league.channels[AM_STANDINGS] = channel(AM_STANDINGS, league.events)
    league.channels[AM_STANDINGS].guild = league.guild
    await _write(
        league,
        "INSERT INTO division_results_config (division_id, standings_channel_id) VALUES (?, ?)",
        OTHER_DIVISION_ID, AM_STANDINGS,
    )
    await _classification_posted(
        league, "SEASON_OPENING", AM_OPENING_DRIVERS, AM_OPENING_TEAMS,
        division_id=OTHER_DIVISION_ID, channel_id=AM_STANDINGS,
    )

    await _apply(league, division_id=OTHER_DIVISION_ID, name="Am")
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert league.sent_to(AM_STANDINGS) == []
    assert league.deleted_in(AM_STANDINGS) == []
    assert _standing(league, AM_STANDINGS) == {AM_OPENING_DRIVERS, AM_OPENING_TEAMS}
    assert await _classification_ids(league, "SEASON_OPENING", OTHER_DIVISION_ID) == (
        AM_OPENING_DRIVERS, AM_OPENING_TEAMS,
        json.dumps([AM_OPENING_DRIVERS]), json.dumps([AM_OPENING_TEAMS]),
    )


async def test_a_delete_discord_refuses_stops_the_queue_and_a_discard_names_the_message_for_deletion_by_hand(
    tmp_path,
):
    """Pro's standings channel holds round 3's standings (8801) and round 4's (8811), and Discord
    refuses to delete 8801. The league switches to "Only the latest", and the bot asks Pro's
    apply: round 4's standings are posted again, then the queue stops at 8801's deletion, 8801
    still standing. A league admin discards the job: 8801 still stands, and the apply's line in
    the log channel says Incomplete and links 8801 for deletion by hand."""
    league = await _league(tmp_path)
    await _round_4_posted(league)
    league.channel(STANDINGS_CHANNEL).messages[OLD_STANDINGS].delete = AsyncMock(
        side_effect=http_error(discord.Forbidden, status=403, text="Missing Access")
    )

    await _apply(league)
    await run_queue(league.bot)

    job = await stopped_job(league.db_path)
    assert job is not None and job["name"] == "delete_message", job
    assert OLD_STANDINGS in json.loads(job["payload"])["message_ids"]
    assert OLD_STANDINGS in _standing(league)

    since = len(league.bot.log_channel.sent)
    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert OLD_STANDINGS in _standing(league)
    lines = _lines(league, since)
    assert any(
        "Incomplete" in line and str(OLD_STANDINGS) in line and "delete it by hand" in line
        for line in lines
    ), lines


async def test_a_division_with_an_amendment_open_is_left_to_its_rebuild_and_the_log_says_so(
    tmp_path,
):
    """The league's lane is stopped at a job of another change. The league switches to "Only the
    latest", and the bot asks Pro's apply, which waits behind the stop; meanwhile an amendment of
    round 3 opens in channel 705. Once the stop is retried and the queue moves, the apply is
    dropped: nothing is posted or deleted in Pro's standings channel, 8801 and 8811 still stand,
    and a line in the log channel names the amendment and `/results standings sync`."""
    league = await _league(tmp_path)
    await _round_4_posted(league)
    holder = await block_queue(league)
    await _apply(league)
    await _write(
        league,
        "INSERT INTO round_amend_channels (round_id, channel_id, session_types, created_at) "
        "VALUES (?, ?, '[\"FEATURE_RACE\"]', '2026-10-05T11:00:00+00:00')",
        ROUND_ID, AMEND_CHANNEL,
    )
    since = len(league.bot.log_channel.sent)

    holder["fail"] = False
    await retry_job(league.bot)

    assert await _applies(league) == ["DROPPED"]
    assert league.sent_to(STANDINGS_CHANNEL) == []
    assert league.deleted_in(STANDINGS_CHANNEL) == []
    assert {OLD_STANDINGS, OLD_LATER_STANDINGS} <= _standing(league)
    lines = _lines(league, since)
    assert any("amend" in line.lower() and "/results standings sync" in line for line in lines), (
        lines)


async def test_an_apply_overtaken_by_a_later_switch_is_dropped(tmp_path):
    """The league's lane is stopped at a job of another change. The league switches to "Only the
    latest", and the bot asks Pro's apply, which waits behind the stop; meanwhile the league
    switches back to "Every round". Once the stop is retried and the queue moves, the apply is
    dropped, as no longer due: it posts and deletes nothing, and 8801 and 8811 still stand."""
    league = await _league(tmp_path)
    await _round_4_posted(league)
    holder = await block_queue(league)
    await _apply(league)
    await _kept(league, "EVERY_ROUND")

    holder["fail"] = False
    await retry_job(league.bot)

    assert await _applies(league) == ["DROPPED"]
    assert league.sent_to(STANDINGS_CHANNEL) == []
    assert league.deleted_in(STANDINGS_CHANNEL) == []
    assert {OLD_STANDINGS, OLD_LATER_STANDINGS} <= _standing(league)


async def _results_switched_off(league: ReviewLeague) -> None:
    """A league admin switches the Results & Standings module off."""
    await _write(league, "UPDATE results_module_config SET module_enabled = 0 WHERE id = 1")
    answer_switch(league.bot.module_service, "results", False)


async def _division_removed(league: ReviewLeague) -> None:
    """Division Pro is no longer in the database."""
    async with get_connection(league.db_path) as db:
        await db.execute("PRAGMA foreign_keys = OFF")
        await db.execute("DELETE FROM divisions WHERE id = ?", (DIVISION_ID,))
        await db.commit()


@pytest.mark.parametrize("meanwhile", [
    pytest.param(_results_switched_off, id="results switched off"),
    pytest.param(_division_removed, id="division removed"),
])
async def test_an_apply_reached_with_results_off_or_its_division_gone_is_dropped(
    tmp_path, meanwhile,
):
    """The league's lane is stopped at a job of another change. The league switches to "Only the
    latest", and the bot asks Pro's apply, which waits behind the stop; meanwhile a league admin
    switches the Results & Standings module off, or division Pro is removed. Once the stop is
    retried and the queue moves, the apply is dropped, as no longer due: it posts and deletes
    nothing in Pro's standings channel, and 8801 and 8811 still stand."""
    league = await _league(tmp_path)
    await _round_4_posted(league)
    holder = await block_queue(league)
    await _apply(league)
    await meanwhile(league)

    holder["fail"] = False
    await retry_job(league.bot)

    assert await _applies(league) == ["DROPPED"]
    assert league.sent_to(STANDINGS_CHANNEL) == []
    assert league.deleted_in(STANDINGS_CHANNEL) == []
    assert {OLD_STANDINGS, OLD_LATER_STANDINGS} <= _standing(league)


def _channel_deleted(league: ReviewLeague) -> dict[int, Any]:
    """Pro's standings channel 701 is deleted from the server, though still set; gives the
    messages it held."""
    return league.channels.pop(STANDINGS_CHANNEL).messages


def _cannot_send(league: ReviewLeague) -> dict[int, Any]:
    """Send Messages revoked on Pro's standings channel 701, which still stands; gives the
    messages it holds. Revoked by name: a bare `MagicMock` grants every permission."""
    denied = MagicMock()
    denied.send_messages = False
    standings = league.channel(STANDINGS_CHANNEL)
    standings.permissions_for = MagicMock(return_value=denied)
    return standings.messages


@pytest.mark.parametrize("meanwhile", [
    pytest.param(_channel_deleted, id="channel gone"),
    pytest.param(_cannot_send, id="send messages revoked"),
])
async def test_an_apply_whose_standings_channel_is_gone_stops_the_queue(tmp_path, meanwhile):
    """The league's lane is stopped at a job of another change. The league switches to "Only the
    latest", and the bot asks Pro's apply, which waits behind the stop; meanwhile Pro's standings
    channel 701 is deleted from the server, though still set, or the bot loses Send Messages in
    it. Once the stop is retried and the queue moves, the apply is refused at its check, stopping
    the league's lane at it, for the league to put the channel right and Retry: it is neither done
    nor dropped, nothing is posted, and round 3's standings (8801) are still held."""
    league = await _league(tmp_path)
    await _round_4_posted(league)
    holder = await block_queue(league)
    await _apply(league)
    held = meanwhile(league)

    holder["fail"] = False
    await retry_job(league.bot)

    [state] = await _applies(league)
    assert state not in ("DONE", "DROPPED"), state
    [apply] = [row for row in await change_rows(league.db_path) if row["kind"] == KIND]
    job = await stopped_job(league.db_path)
    assert job is not None and job["change_id"] == apply["id"], job
    assert not [mid for kind, ch, mid in league.events
                if ch == STANDINGS_CHANNEL and kind == "send"]
    assert OLD_STANDINGS in held
