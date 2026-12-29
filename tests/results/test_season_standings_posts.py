"""Results' opening and final standings, posted when a season is approved and when it
completes (2026-09-08).

The opening and final classifications bracket a season: the standings a league already reads
after every round, under the occasion's heading and with no message text (see
``leaguebot.core.models.classification_occasion.ClassificationOccasion``). Results posts its
own, one division at a time, each a job of the season's approval or of its completion on the
change queue, signed up to the hooks core declares for placements confirmed and for a season
ending [ARC-MOD-003]. Each posting reads the division's standings channel and its round as it
runs, the first round for the opening and the last round with results for the final, and raises
where it cannot post, for the queue to stop on. The standings channel is read from
`division_results_config`, where `/division results-channel` keeps it.

What matters here is which standings are posted for which division, against which round, and
that a posting raises where it cannot be made; what the standings *say* is covered by
``test_image_standings_service``.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.core.models.classification_occasion import ClassificationOccasion
from leaguebot.results.services.publishing.results_post_service import get_standings_message_id
from tests.support.change_queue import (
    discard_job,
    in_a_job,
    refuse_the_job,
    retry_job,
    run_queue,
    stopped_job,
)
from tests.support.season_classification import (
    classification_posts,
    first_round_id,
    guild_double,
    second_round_with_results,
    seed_season,
)
from tests.support.season_league import (
    AM,
    DIVISIONS,
    PRO,
    complete_season,
    pending_completion_league,
    press_approve,
    reply,
    season_league,
)

#: The queue's clock, as a job hands it to the opening and final standings.
NOW = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)


def _hook(db_path):
    """The hook signup answers how a driver is named, as the builder signs it up."""
    from types import SimpleNamespace

    from tests.support.review_workflows import sign_up_driver_names_read

    holder = SimpleNamespace(db_path=db_path)
    sign_up_driver_names_read(holder)
    return holder.driver_names_read




@pytest.fixture
async def db_path(tmp_path):
    path = str(tmp_path / "classification.db")
    await run_migrations(path)
    return path


async def test_the_opening_standings_are_posted_for_every_division(db_path):
    """Div A and Div B, one round and one seated driver each: each division's opening standings
    are posted once, under the opening's heading."""
    from leaguebot.results.services.standings import season_standings_posts as service

    _season_id, division_ids = await seed_season(db_path, divisions=("Div A", "Div B"))
    standings = AsyncMock(return_value=[])

    first, second = classification_posts(standings)
    with first, second:
        for division_id in division_ids:
            await service.post_opening_standings(
                _hook(db_path), guild_double(), db_path, division_id, now=NOW, as_text=False
            )

    assert standings.await_count == 2
    assert all(
        call.kwargs["occasion"] is ClassificationOccasion.SEASON_OPENING
        for call in standings.await_args_list
    )


async def test_the_opening_standings_are_drawn_against_the_division_s_first_round(db_path):
    """Not because they stand after it — the grid of rounds is read from the calendar."""
    from leaguebot.results.services.standings import season_standings_posts as service

    _season_id, division_ids = await seed_season(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO rounds (division_id, round_number, format, scheduled_at) "
            "VALUES (?, 2, 'NORMAL', '2026-03-01T18:00:00+00:00')",
            (division_ids[0],),
        )
        await db.commit()
    opener = await first_round_id(db_path, division_ids[0])
    standings = AsyncMock(return_value=[])

    first, second = classification_posts(standings)
    with first, second:
        await service.post_opening_standings(
            _hook(db_path), guild_double(), db_path, division_ids[0], now=NOW, as_text=False
        )

    assert standings.await_args.args[2] == opener


async def test_a_division_with_no_rounds_posts_no_opening_standings(db_path):
    """Div A's only round deleted: its opening standings post nothing."""
    from leaguebot.results.services.standings import season_standings_posts as service

    _season_id, division_ids = await seed_season(db_path)
    async with get_connection(db_path) as db:
        await db.execute("DELETE FROM rounds WHERE division_id = ?", (division_ids[0],))
        await db.commit()
    standings = AsyncMock(return_value=[])

    first, second = classification_posts(standings)
    with first, second:
        await service.post_opening_standings(
            _hook(db_path), guild_double(), db_path, division_ids[0], now=NOW, as_text=False
        )

    assert standings.await_count == 0


async def test_the_opening_standings_post_reads_the_division_s_standings_channel(db_path):
    """Div A's standings channel (900) is set with `/division results-channel`, in the results
    module's own settings: the opening classification is posted there, both championships."""
    from leaguebot.results.services.standings import season_standings_posts as service

    _season_id, division_ids = await seed_season(db_path)
    guild = guild_double()
    standings_channel = MagicMock()
    guild.get_channel.side_effect = lambda channel_id: (
        standings_channel if channel_id == 900 else None
    )
    standings = AsyncMock(return_value=[])

    first, second = classification_posts(standings)
    with first, second:
        await service.post_opening_standings(
            _hook(db_path), guild, db_path, division_ids[0], now=NOW, as_text=False
        )

    standings.assert_awaited_once()
    args = standings.await_args.args
    assert args[5] is standings_channel
    assert args[6], "the drivers' championship"
    assert args[7] is not None, "the constructors' championship"
    assert standings.await_args.kwargs["occasion"] is ClassificationOccasion.SEASON_OPENING
    assert args[10] == "", "the opening carries no lifecycle label"


async def test_an_opening_standings_channel_set_and_gone_raises(db_path):
    """Div A's standings channel (900) has been deleted from the server: the job raises for
    the queue to stop on, rather than passing over the division in silence."""
    from leaguebot.framework.models.change import StepFailedOnDiscord
    from leaguebot.results.services.standings import season_standings_posts as service

    _season_id, division_ids = await seed_season(db_path)
    guild = guild_double()
    guild.get_channel.return_value = None
    standings = AsyncMock(return_value=[])

    first, second = classification_posts(standings)
    with first, second, pytest.raises(StepFailedOnDiscord):
        await service.post_opening_standings(
            _hook(db_path), guild, db_path, division_ids[0], now=NOW, as_text=False
        )

    standings.assert_not_awaited()


async def test_a_division_with_no_standings_channel_set_posts_no_opening_standings(
    tmp_path, monkeypatch,
):
    """Am's standings channel never set: its opening standings job posts nothing and raises
    nothing, while Pro's posts."""
    from leaguebot.results.services.standings import season_standings_posts

    league = await season_league(tmp_path, monkeypatch=monkeypatch, results=True)
    await league.write(
        "UPDATE division_results_config SET standings_channel_id = NULL WHERE division_id = ?", AM,
    )

    for division in (PRO, AM):
        with in_a_job():
            await season_standings_posts.post_opening_standings(
                _hook(league.db_path), league.guild, league.db_path, division, now=NOW,
                as_text=False,
            )

    assert league.texts(DIVISIONS[PRO][3].standings)
    assert league.texts(DIVISIONS[AM][3].standings) == []


# ── The final standings ────────────────────────────────────────────────────
#
# Each division's final standings are a job of the season's completion on the change queue,
# raising where they cannot post, as the opening's are. They are posted beside the last round's
# ([RES-STA-042]).


def _liam(round_id: int, division_id: int):
    from leaguebot.results.models.standings_snapshot import DriverStandingsSnapshot

    return DriverStandingsSnapshot(
        id=0, round_id=round_id, division_id=division_id, driver_user_id=500,
        standing_position=1, total_points=25, finish_counts={}, first_finish_rounds={},
    )


def _final_inputs(round_id: int, division_id: int):
    """The drivers and teams of the round, as the final standings read them."""
    return (
        patch(
            "leaguebot.results.services.publishing.results_post_service.driver_standings_for_display",
            AsyncMock(return_value=[_liam(round_id, division_id)]),
        ),
        patch(
            "leaguebot.results.services.standings.standings_service.compute_team_standings",
            AsyncMock(return_value=[]),
        ),
    )


async def test_the_final_standings_are_drawn_against_the_last_round_with_results(db_path):
    """The final standings *are* that round's classification, restated under their own heading.
    Div A's round 2 is its last round with results, as the completion's first save finds it: its
    final standings are drawn against round 2, as the final classification."""
    from leaguebot.results.services.standings import season_standings_posts as service

    _season_id, division_ids = await seed_season(db_path)
    second = await second_round_with_results(db_path, division_ids[0])

    standings = AsyncMock(return_value=[])
    first, last = classification_posts(standings)
    inputs = _final_inputs(second, division_ids[0])
    with first, last, inputs[0], inputs[1]:
        await service.post_final_standings(
            _hook(db_path), guild_double(), db_path, division_ids[0], second, now=NOW, as_text=False
        )

    assert standings.await_args.args[2] == second
    assert standings.await_args.args[3] == 2
    assert standings.await_args.kwargs["occasion"] is ClassificationOccasion.SEASON_FINAL


async def test_the_final_standings_stand_beside_the_last_round_s_and_replace_nothing(db_path):
    """Div A's round 2 has its standings posted as message 9100, recorded against it. The final
    standings are posted as text: a new message is sent beside it, and 9100 is neither edited
    nor deleted, its recorded id unchanged."""
    from leaguebot.results.services.standings import season_standings_posts as service

    _season_id, division_ids = await seed_season(db_path)
    division_id = division_ids[0]
    round_id = await second_round_with_results(db_path, division_id, message_id=9100)
    old_message = MagicMock()
    old_message.edit = AsyncMock()
    old_message.delete = AsyncMock()
    channel = MagicMock()
    channel.send = AsyncMock(return_value=MagicMock(id=9200))
    channel.fetch_message = AsyncMock(return_value=old_message)
    channel.delete_messages = AsyncMock()
    guild = guild_double()
    guild.get_channel.side_effect = lambda channel_id: channel if channel_id == 900 else None

    first, second = _final_inputs(round_id, division_id)
    with first, second:
        with in_a_job():
            await service.post_final_standings(
                _hook(db_path), guild, db_path, division_id, round_id, now=NOW, as_text=True
            )

    channel.send.assert_awaited()
    old_message.edit.assert_not_awaited()
    old_message.delete.assert_not_awaited()
    channel.delete_messages.assert_not_awaited()
    assert await get_standings_message_id(db_path, division_id, round_id) == 9100


async def test_final_standings_whose_channel_was_deleted_raise(db_path):
    """Div A's standings channel (900) has been deleted from the server: the job raises for the
    queue to stop on."""
    from leaguebot.framework.models.change import StepFailedOnDiscord
    from leaguebot.results.services.standings import season_standings_posts as service

    _season_id, division_ids = await seed_season(db_path)
    round_id = await second_round_with_results(db_path, division_ids[0])
    guild = guild_double()
    guild.get_channel.return_value = None
    standings = AsyncMock(return_value=[])

    first, second = classification_posts(standings)
    inputs = _final_inputs(round_id, division_ids[0])
    with first, second, inputs[0], inputs[1], pytest.raises(StepFailedOnDiscord):
        await service.post_final_standings(
            _hook(db_path), guild, db_path, division_ids[0], round_id, now=NOW, as_text=False
        )

    standings.assert_not_awaited()


async def test_the_final_standings_record_no_message_id(db_path):
    """The final standings of Div A, drawn against its round 2, go out as message 9200 through
    results' posting that records nothing, asked to post afresh as the final classification:
    no id is recorded against round 2."""
    from leaguebot.results.services.standings import season_standings_posts as service
    from leaguebot.results.services.publishing.results_post_service import PostedTable

    _season_id, division_ids = await seed_season(db_path)
    division_id = division_ids[0]
    round_id = await second_round_with_results(db_path, division_id)
    produce = AsyncMock(return_value=[PostedTable([9200], [])])

    inputs = _final_inputs(round_id, division_id)
    with inputs[0], inputs[1], patch(
        "leaguebot.results.services.publishing.results_post_service.produce_standings", produce
    ):
        await service.post_final_standings(
            _hook(db_path), guild_double(), db_path, division_id, round_id, now=NOW, as_text=False
        )

    produce.assert_awaited_once()
    assert produce.await_args.args[2] == round_id
    assert produce.await_args.kwargs["fresh"] is True
    assert produce.await_args.kwargs["occasion"] is ClassificationOccasion.SEASON_FINAL
    assert await get_standings_message_id(db_path, division_id, round_id) is None


async def test_a_part_posted_final_standings_is_kept_and_removed_by_the_next_try(db_path):
    """Div A's final standings are refused part-way, and message 9201, already sent, could not be
    taken down: the error says that it still stands in the standings channel (900). The job raises
    with 9201 to keep; the next try, handed it, removes 9201 from the standings channel before it
    posts the whole again."""
    from leaguebot.framework.models.change import StepFailedOnDiscord, note_left_standing
    from leaguebot.results.services.standings import season_standings_posts as service

    _season_id, division_ids = await seed_season(db_path)
    division_id = division_ids[0]
    round_id = await second_round_with_results(db_path, division_id)
    channel = MagicMock()
    guild = guild_double()
    guild.get_channel.side_effect = lambda channel_id: channel if channel_id == 900 else None
    refusal = RuntimeError("the constructors' table was refused")
    note_left_standing(refusal, 900, [9201])
    produce = AsyncMock(side_effect=[refusal, []])
    remove = AsyncMock(return_value=([], []))

    inputs = _final_inputs(round_id, division_id)
    with inputs[0], inputs[1], patch(
        "leaguebot.results.services.publishing.results_post_service.produce_standings", produce
    ), patch(
        "leaguebot.results.services.publishing.results_post_service.remove_part_posted_messages", remove
    ):
        with pytest.raises(StepFailedOnDiscord) as failed:
            await service.post_final_standings(
                _hook(db_path), guild, db_path, division_id, round_id, now=NOW, as_text=False
            )
        assert failed.value.result == {"new": [9201], "channel_id": 900}
        remove.assert_not_awaited()

        await service.post_final_standings(
            _hook(db_path), guild, db_path, division_id, round_id,
            now=NOW, as_text=True, kept=failed.value.result,
        )

    remove.assert_awaited_once_with(channel, [9201], now=NOW)
    assert produce.await_count == 2


async def test_the_earlier_try_s_picture_lines_stay_on_what_a_removal_returns(db_path):
    """The earlier try left message 9201 posted in part and kept the line of a picture Discord
    refused. Taking 9201 down, `remove_earlier_try` returns what the job keeps, naming nothing
    left standing and still carrying the line, since a stop's result replaces what the job kept and
    the retry that posts the text must hand it back once. Where 9201 will not delete, the stop it
    raises names it as left and carries the line too, its reason "1 message of the earlier
    try could not be removed"."""
    from leaguebot.framework.models.change import DRAWN_LINES, StepFailedOnDiscord, drawn_lines_kept
    from leaguebot.results.services.standings import season_standings_posts as service

    line = "⚠️ Standings image — Pro round 2 — drivers standings: refused (Missing Access)"
    kept = {"new": [9201], "channel_id": 900, DRAWN_LINES: [line]}
    channel = MagicMock()
    guild = guild_double()
    guild.get_channel.side_effect = lambda channel_id: channel if channel_id == 900 else None
    removals = "leaguebot.results.services.publishing.results_post_service.remove_part_posted_messages"

    with patch(removals, AsyncMock(return_value=([], []))):
        removed = await service.remove_earlier_try(guild, kept, now=NOW)
    assert removed == {"new": [], "channel_id": 900, DRAWN_LINES: [line]}

    with patch(removals, AsyncMock(return_value=([9201], [RuntimeError("Missing Permissions")]))):
        with pytest.raises(StepFailedOnDiscord) as stopped:
            await service.remove_earlier_try(guild, kept, now=NOW)
    assert stopped.value.result["new"] == [9201]
    assert stopped.value.reason == "1 message of the earlier try could not be removed"
    assert drawn_lines_kept(stopped.value.result) == (line,)


async def test_the_final_standings_keep_the_earlier_try_s_picture_lines_when_this_try_fails(
    db_path,
):
    """Div A's final standings were part-posted and a picture refused on the first try, its line
    kept with the table standing. On the retry the table is taken down, then reading the
    standings fails on a fault in the bot, not Discord's: the stop that results names nothing
    left standing and keeps the picture's line."""
    from leaguebot.framework.models.change import DRAWN_LINES, StepFailedOnDiscord, drawn_lines_kept
    from leaguebot.results.services.standings import season_standings_posts as service

    _season_id, division_ids = await seed_season(db_path)
    division_id = division_ids[0]
    round_id = await second_round_with_results(db_path, division_id)
    channel = MagicMock()
    guild = guild_double()
    guild.get_channel.side_effect = lambda channel_id: channel if channel_id == 900 else None
    line = "⚠️ Standings image — Pro — drivers standings: refused (Missing Access)"
    kept = {"new": [9201], "channel_id": 900, DRAWN_LINES: [line]}
    remove = AsyncMock(return_value=([], []))

    inputs = _final_inputs(round_id, division_id)
    with inputs[0], inputs[1], patch(
        "leaguebot.results.services.publishing.results_post_service.produce_standings",
        AsyncMock(side_effect=RuntimeError("the teams could not be read")),
    ), patch(
        "leaguebot.results.services.publishing.results_post_service.remove_part_posted_messages", remove
    ):
        with pytest.raises(StepFailedOnDiscord) as stopped:
            await service.post_final_standings(
                _hook(db_path), guild, db_path, division_id, round_id, now=NOW, as_text=True,
                kept=kept,
            )

    remove.assert_awaited_once_with(channel, [9201], now=NOW)
    assert stopped.value.result["new"] == []
    assert drawn_lines_kept(stopped.value.result) == (line,)


async def test_a_final_standings_channel_never_set_posts_nothing(db_path):
    """Div A was never given a standings channel: its final standings post nothing and raise
    nothing."""
    from leaguebot.results.services.standings import season_standings_posts as service

    _season_id, division_ids = await seed_season(db_path)
    division_id = division_ids[0]
    round_id = await second_round_with_results(db_path, division_id)
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE division_results_config SET standings_channel_id = NULL "
            "WHERE division_id = ?",
            (division_id,),
        )
        await db.commit()
    standings = AsyncMock(return_value=[])

    first, second = classification_posts(standings)
    inputs = _final_inputs(round_id, division_id)
    with first, second, inputs[0], inputs[1]:
        await service.post_final_standings(
            _hook(db_path), guild_double(), db_path, division_id, round_id, now=NOW, as_text=False
        )

    standings.assert_not_awaited()


# ── A done save that fails after the posting went out ─────────────────────────────────────
#
# A classification's ids are saved with the mark that its job is done. Where that save fails
# the messages are already up and no id is recorded, so the job keeps what it sent and the
# channel it sent it to: the next try takes that copy down before it posts again, and a discard
# names it for removal by hand [ARC-PST-005].

_OCCASIONS = [
    pytest.param(ClassificationOccasion.SEASON_OPENING, "opening_standings", "opening standings", id="opening"),
    pytest.param(ClassificationOccasion.SEASON_FINAL, "final_standings", "final classification", id="final"),
]


async def _run_until_the_save_fails(tmp_path, monkeypatch, occasion):
    """Pro's classification of *occasion* posted, the save recording it refused once (Am's is
    left alone): the league, the interaction the change answers, and Pro's standings channel."""
    from leaguebot.results.services.publishing import results_post_service

    if occasion is ClassificationOccasion.SEASON_OPENING:
        league = await season_league(tmp_path, monkeypatch=monkeypatch, results=True)
        interaction = await press_approve(league)
    else:
        league = await pending_completion_league(tmp_path)
        interaction = await complete_season(league)
    assert not league.errors, league.errors
    saving = results_post_service.set_classification_message_id_on
    refused: list[int] = []

    async def _refuses_pro_once(db, division_id, *args, **kwargs):
        if division_id == PRO and not refused:
            refused.append(division_id)
            raise RuntimeError("the save marking the posting done was refused")
        return await saving(db, division_id, *args, **kwargs)

    monkeypatch.setattr(results_post_service, "set_classification_message_id_on", _refuses_pro_once)
    await run_queue(league.bot)
    assert refused, "the save was never made"
    return league, interaction, league.channel(DIVISIONS[PRO][3].standings)


def _names_for_deletion_by_hand(text: str, channel_id: int, ids: list[int]) -> bool:
    return any(
        "by hand" in line and f"<#{channel_id}>" in line and all(str(each) in line for each in ids)
        for line in text.splitlines()
    )


@pytest.mark.parametrize("occasion, job, word", _OCCASIONS)
async def test_a_classification_whose_done_save_fails_is_removed_by_the_next_try(
    tmp_path, monkeypatch, occasion, job, word,  # noqa: ARG001 — word is the discard test's
):
    """Pro's classification goes out as one message in its standings channel, and the save
    marking its job done is refused once: the queue stops at the job with the message standing
    and no id recorded. Retried, the job removes that first copy and posts once more, so one
    classification stands in the channel with its message id recorded against the division."""
    league, _interaction, standings = await _run_until_the_save_fails(
        tmp_path, monkeypatch, occasion
    )
    job_stopped_at = await stopped_job(league.db_path)
    assert job_stopped_at is not None and job_stopped_at["name"] == job
    first = sorted(standings.messages)
    assert len(first) == 1, first
    assert await league.rows(
        "SELECT * FROM classification_posts WHERE division_id = ? AND occasion = ?",
        PRO, occasion.value,
    ) == []

    await retry_job(league.bot)

    assert first[0] not in standings.messages, "the first copy still stands"
    [standing] = sorted(standings.messages)
    [recorded] = await league.rows(
        "SELECT * FROM classification_posts WHERE division_id = ? AND occasion = ?",
        PRO, occasion.value,
    )
    assert recorded["standings_message_id"] == standing


@pytest.mark.parametrize("occasion, job, word", _OCCASIONS)
async def test_a_discarded_classification_whose_done_save_failed_is_named_for_removal_by_hand(
    tmp_path, monkeypatch, occasion, job, word,
):
    """The same posting and refused save, and a league admin discards the job: the reply names
    the message left standing in Pro's standings channel, with the channel, for removal by hand,
    and no id is recorded for it."""
    league, interaction, standings = await _run_until_the_save_fails(
        tmp_path, monkeypatch, occasion
    )
    standing = sorted(standings.messages)

    await discard_job(league.bot)

    assert _names_for_deletion_by_hand(reply(interaction), DIVISIONS[PRO][3].standings, standing), \
        reply(interaction)
    assert f"a part of its {word} " in reply(interaction)
    assert sorted(standings.messages) == standing
    assert await league.rows(
        "SELECT * FROM classification_posts WHERE division_id = ? AND occasion = ?",
        PRO, occasion.value,
    ) == []


#: What the opening or final standings' line says where nothing posts their picture again.
_NOTHING_POSTS_IT = "no command posts the final classification again, and the text stands"


@pytest.mark.parametrize(("source", "fault", "put_right"), [
    pytest.param(
        "league", "the template has no rows",
        f"fix the standings template; {_NOTHING_POSTS_IT}", id="league",
    ),
    pytest.param(
        "bot", "the bot hit an internal fault",
        f"the fault is in the bot, and its detail is in the host's log; {_NOTHING_POSTS_IT}",
        id="bot",
    ),
    pytest.param(
        "host", "Inkscape is not installed on this host.",
        "Inkscape is not installed on the machine running the bot, and the host must install it; "
        f"{_NOTHING_POSTS_IT}",
        id="host",
    ),
    pytest.param(
        "discord", "Discord refused the picture (Missing Access)", _NOTHING_POSTS_IT,
        id="discord",
    ),
])
def test_a_standings_picture_line_says_what_puts_it_right_by_where_the_fault_lies(
    source, fault, put_right,
):
    """Pro's final classification went out as text where its drivers' picture was due, and the
    job writes its line to the log channel. The picture was not posted for one of four reasons:
    the league's template refused it ("league"), a fault in the bot ("bot"), Inkscape not
    installed on the host ("host"), or Discord refusing the upload ("discord"). The line keeps
    the fault's words, and says what puts it right by where the fault lies: to fix the standings
    template; that the fault is the bot's, with its detail in the host's log; that the host must
    install Inkscape; or, where Discord refused it, nothing of a template. Each ends saying that
    no command posts the final classification again and the text stands."""
    from types import SimpleNamespace

    from leaguebot.results.services.publishing.results_post_service import UploadFault
    from leaguebot.results.services.standings.season_standings_posts import (
        _refused_picture_line,
    )

    if source == "discord":
        words: str = UploadFault(fault)
    elif source == "league":
        words = fault
    else:
        from leaguebot.core.models.fault_source import FaultSource, FaultWords

        words = FaultWords(fault, FaultSource[source.upper()])
    ctx = SimpleNamespace(
        named="`Admin` (`<@4242>`)", what="the season's completion",
        step_payload={"division_name": "Pro"},
    )

    line = _refused_picture_line(ctx, "drivers", words, subject="final classification")

    assert line == (
        "`Admin` (`<@4242>`) | the season's completion | Standings posted as text\n"
        "  division: Pro\n"
        f"  problem: the drivers picture of the final classification could not be posted: {fault}\n"
        f"  to put it right: {put_right}"
    )


@pytest.mark.parametrize("occasion, job, word", _OCCASIONS)
async def test_a_classification_drawn_without_inkscape_says_the_host_must_install_it(
    tmp_path, monkeypatch, occasion, job, word,  # noqa: ARG001 — job is the save tests'
):
    """Images and results on, the standings aspect on, and Inkscape not installed on the host:
    each championship's render comes back with the converter's absence ("Inkscape is not
    installed on this host."), so the opening classification (season 3 approved) or the final
    one (the season completed) goes out as text. Every line the log channel is given for a
    picture not drawn opens with the member and the change, keeps those words and ends saying
    that the host must install Inkscape, and that no command posts the classification again and
    the text stands."""
    from types import SimpleNamespace

    from leaguebot.image.models.image_module import PROBLEM_CONVERTER_ABSENT, Problem
    from leaguebot.image.services.aspects import image_standings_post
    from tests.support.change_queue import queued_log_lines
    from tests.support.season_league import standings_pictures_are_due

    absent = "Inkscape is not installed on this host."
    if occasion is ClassificationOccasion.SEASON_OPENING:
        league = await season_league(tmp_path, monkeypatch=monkeypatch, results=True, images=True)
    else:
        league = await pending_completion_league(tmp_path, images=True)
    league.bot.image_config_service.is_aspect_enabled = AsyncMock(return_value=True)
    standings_pictures_are_due(monkeypatch)
    monkeypatch.setattr(image_standings_post, "render_png", AsyncMock(
        return_value=SimpleNamespace(
            notices=(), problem=Problem(PROBLEM_CONVERTER_ABSENT, absent),
            posts_image=False, png_paths=(),
        )
    ))
    if occasion is ClassificationOccasion.SEASON_OPENING:
        await press_approve(league)
    else:
        await complete_season(league)

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    lines = [
        line
        for sent in list(league.bot.log_channel.sent) + await queued_log_lines(league.db_path)
        for line in sent.splitlines()
        if absent in line
    ]
    assert lines, "no line names the converter's absence"
    for line in lines:
        assert f" | {_ASKED_BY[occasion]} | ⚠️ Standings image — " in line, line
        assert line.endswith(
            f"{absent} To put it right: Inkscape is not installed on the machine running the bot, "
            f"and the host must install it; no command posts the {word} again, and the text stands"
        ), line


#: What each occasion's job lines name the change by: the approval's button, or the completion.
_ASKED_BY = {
    ClassificationOccasion.SEASON_OPENING: "the ✅ Approve button of `/season placements-review`",
    ClassificationOccasion.SEASON_FINAL: "`/season complete`",
}


#: `_OCCASIONS` as the notice tests take them.
_NOTICE_OCCASIONS = [
    _OCCASIONS[0],
    pytest.param(*_OCCASIONS[1].values, id="final"),
]


#: The kinds of fault a stop names in the tests below, what it says of a picture Discord did not
#: take and of its text, and the change that posts each occasion's classification.
REFUSED = "Discord refused or failed a request from the bot"
UNREACHED = "Discord could not be reached or did not answer"
NOT_RECORDED = "the bot could not read or write its database"
_STOPPED_AS = {
    "refused": f"({REFUSED}; Discord did not take the picture, and the text sent in its place was "
               "refused too)",
    "dropped": f"({UNREACHED}; Discord did not take the picture, and Discord did not confirm the "
               "text sent in its place)",
    "not recorded": f"({NOT_RECORDED})",
}
_CHANGE = {
    ClassificationOccasion.SEASON_OPENING: "season.approve",
    ClassificationOccasion.SEASON_FINAL: "season.complete",
}


def _stop_notice(league: Any) -> str:
    """The one stop notice in the log channel."""
    [notice] = [line for line in league.bot.log_channel.sent
                if line.startswith("❌ The queue is stopped at job #")]
    return notice


#: What a case below fails for until a stop keeps its pictures' notices and speaks of the pictures.
_UNSAID = pytest.mark.xfail(
    strict=True,
    reason="#1178: a stop says nothing of its picture, whose notices only a refusal keeps")


@pytest.mark.parametrize("stopped", [
    pytest.param(None, id="posted"),
    pytest.param("refused", id="refused_then_retried", marks=_UNSAID),
    pytest.param("dropped", id="connection_dropped_then_retried", marks=_UNSAID),
    pytest.param("not recorded", id="not_recorded_then_retried", marks=_UNSAID),
])
@pytest.mark.parametrize("occasion, job, word", _NOTICE_OCCASIONS)
async def test_a_classification_s_notices_open_with_member_and_change_and_are_kept_for_the_reply(
    tmp_path, monkeypatch, occasion, job, word, stopped,  # noqa: ARG001 — word is the other tests'
):
    """Images and results on, the standings aspect on and its templates sound. Season 3 is
    approved (the opening classification) or completed (the final one), and every championship
    picture of Pro and Am draws as a PNG with one font substituted, a font of its own. Each
    division's job writes one log line holding both its pictures' notices: each picture's block
    opens with the member and the change ("| the ✅ Approve button of `/season placements-review`
    |" or "| `/season complete` |"), then "Image render notices — <picture>:" naming the division and the championship, and
    beneath it the notice grouped under "Font substituted", naming its field, every font once.
    The job keeps each picture's name and its grouped notices on its result, for the change's
    reply to list. Run four times: posted on the first try; with Discord taking Pro's drivers'
    table, then refusing its constructors' table and the text in its place (Missing Access); with
    the connection dropping at those two instead; and with both tables posted and the bot unable to
    record them. In the last three the queue stops at the job, its notice saying what became of the
    constructors' picture and its text, and nothing of a picture that went out; and a Retry posts
    the classification as text, which draws no picture. Every time the queue runs to the end, the
    log holds each block once and no raw error of the connection's, the job
    keeps every picture, the stopped try's included, and the change's reply ends in one "Image
    notices" section listing each of the four pictures once, linked to the log message holding
    its block, its notice beneath, once (issue #635; [IMG-PST-022, IMG-PST-025];
    code-1-1, owner decision 2026-11-25)."""
    from types import SimpleNamespace

    from leaguebot.framework.models.change import RESULT_DRAWN, RESULT_NOTICES, RESULT_PICTURES
    from leaguebot.image.models.image_module import RenderNotice
    from leaguebot.image.services.aspects import image_standings_post
    from tests.support.change_queue import step_rows
    from tests.support.season_league import standings_pictures_are_due

    if occasion is ClassificationOccasion.SEASON_OPENING:
        league = await season_league(tmp_path, monkeypatch=monkeypatch, results=True, images=True)
    else:
        league = await pending_completion_league(tmp_path, images=True)
    league.bot.image_config_service.is_aspect_enabled = AsyncMock(return_value=True)
    standings_pictures_are_due(monkeypatch)
    fonts: list[str] = []

    async def _drawn(*_args, **_kwargs):
        fonts.append(f"Font{len(fonts) + 1}")
        png = tmp_path / f"standings_{len(fonts)}.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\n")
        notice = RenderNotice(
            image_type="standings", notice_kind="FONT_SUBSTITUTED", field_id="driver_name_1",
            detail=f"{fonts[-1]} was unavailable, so a substitute was drawn",
        )
        return SimpleNamespace(notices=[notice], problem=None, posts_image=True, png_paths=[png])

    monkeypatch.setattr(image_standings_post, "render_png", _drawn)
    standings = league.channel(DIVISIONS[PRO][3].standings)
    taken: list[bool] = []

    def _refuses_after_the_first_table(_content: Any, kwargs: dict[str, Any]) -> bool:
        if kwargs.get("file") or kwargs.get("files"):
            taken.append(True)
        failing = len(taken) > 1 or not kwargs.get("file") and bool(taken)
        if failing and stopped == "dropped":
            raise aiohttp.ServerDisconnectedError()
        return failing

    if stopped == "not recorded":
        await refuse_the_job(league.db_path, _CHANGE[occasion], job, True)
    elif stopped is not None:
        standings.fail_when = _refuses_after_the_first_table
    if occasion is ClassificationOccasion.SEASON_OPENING:
        asked = await press_approve(league)
    else:
        asked = await complete_season(league)

    await run_queue(league.bot)
    if stopped is not None:
        assert (await stopped_job(league.db_path))["name"] == job
        assert f" failed {_STOPPED_AS[stopped]}. The bot tries again" in _stop_notice(league)
        if stopped == "not recorded":
            await refuse_the_job(league.db_path, _CHANGE[occasion], job, False)
        else:
            assert taken == [True, True], taken
            standings.fail_when = None
        await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len(fonts) == 2 * len(DIVISIONS), fonts
    opening = f" | {_ASKED_BY[occasion]} | Image render notices — "
    kept = [row["result"] for row in await step_rows(league.db_path) if row["name"] == job]
    assert len(kept) == len(DIVISIONS), kept
    pictures = {
        each[RESULT_DRAWN]: tuple(each[RESULT_NOTICES])
        for result in kept for each in result[RESULT_PICTURES]
    }
    assert len(pictures) == len(fonts), pictures
    linked: dict[str, int] = {}
    for name, *_rest in DIVISIONS.values():
        labels = {
            championship: [label for label in pictures
                           if f" {name} " in f" {label} " and championship in label]
            for championship in ("drivers", "constructors")
        }
        assert all(len(found) == 1 for found in labels.values()), (name, pictures)
        blocks = [
            f"{opening}{label}:\n" + "\n".join(pictures[label])
            for [label] in labels.values()
        ]
        held = [(n, line) for n, line in enumerate(league.bot.log_channel.sent, 1)
                if blocks[0] in line]
        assert len(held) == 1, (blocks[0], league.bot.log_channel.sent)
        [(n, line)] = held
        assert blocks[1] in line, line
        assert "<@77>" in line.split(" | ", 1)[0], line
        for [label] in labels.values():
            linked[label] = n
    for notices in pictures.values():
        assert notices[0] == "Font substituted", pictures
        [font] = [font for font in fonts if f"`driver_name_1` — {font} was" in notices[1]]
        assert notices[1:] == (
            f"- `driver_name_1` — {font} was unavailable, so a substitute was drawn",
        ), pictures
    every = "\n".join(league.bot.log_channel.sent)
    assert all(every.count(font + " ") == 1 for font in fonts), every
    assert "Server disconnected" not in every, every
    told = _last_told(asked)
    assert told.count("⚠️ **Image notices**") == 1, told
    for label, n in linked.items():
        assert told.count(f"**{label.replace('**', '')}**") == 1, told
        assert f"**{label.replace('**', '')}** ([see them in the log](https://discord.test/{n}))" in told, told
    assert all(told.count(font + " ") == 1 for font in fonts), told


@pytest.mark.parametrize(("kind", "detail", "why"), [
    pytest.param("MISSING_MANDATORY_FIELD", "the template has no rows",
                 "the template has no rows; correct the standings template",
                 id="the league's fault"),
    pytest.param("DRAWING_FAULT", "the bot hit an internal fault",
                 "the bot hit an internal fault; the fault is in the bot, and its detail is in "
                 "the host's log", id="the bot's fault"),
])
@pytest.mark.parametrize("occasion, job, word", _OCCASIONS)
@pytest.mark.xfail(
    strict=True, reason="#1178: a stop does not say why the classification could not be drawn")
async def test_a_classification_neither_drawn_nor_posted_as_text_stops_saying_why(
    tmp_path, monkeypatch, occasion, job, word, kind, detail, why,  # noqa: ARG001 — word is the other tests'
):
    """Images and results on, the standings aspect on. Season 3 is approved (the opening
    classification) or completed (the final one), and no championship's picture can be drawn, for a
    fault in the league's template or in the bot. Discord refuses every send in Pro's standings
    channel, so the queue stops at Pro's job. The stop notice says why there is no picture, with
    what puts it right by where the fault lies, and that the text was refused too. It names no
    command, and does not say that the text stands."""
    from types import SimpleNamespace

    from leaguebot.image.models.image_module import Problem
    from leaguebot.image.services.aspects import image_standings_post
    from tests.support.season_league import standings_pictures_are_due

    if occasion is ClassificationOccasion.SEASON_OPENING:
        league = await season_league(tmp_path, monkeypatch=monkeypatch, results=True, images=True)
    else:
        league = await pending_completion_league(tmp_path, images=True)
    league.bot.image_config_service.is_aspect_enabled = AsyncMock(return_value=True)
    standings_pictures_are_due(monkeypatch)
    monkeypatch.setattr(image_standings_post, "render_png", AsyncMock(
        return_value=SimpleNamespace(
            notices=(), problem=Problem(kind, detail), posts_image=False, png_paths=(),
        )
    ))
    league.channel(DIVISIONS[PRO][3].standings).fail_when = lambda _content, _kwargs: True
    if occasion is ClassificationOccasion.SEASON_OPENING:
        await press_approve(league)
    else:
        await complete_season(league)

    await run_queue(league.bot)

    assert (await stopped_job(league.db_path))["name"] == job
    reason = _stop_notice(league).split(" failed (", 1)[1].split(". The bot tries again", 1)[0]
    assert reason.startswith(f"{REFUSED}; "), reason
    assert f"({why})" in reason and "the text sent in its place was refused too" in reason, reason
    assert "no command" not in reason and "the text stands" not in reason, reason


def _last_told(press: Any) -> str:
    """What *press*'s reply says as last edited, which a stop's edit may have gone before."""
    from tests.support.change_queue import followup_edits

    edits = [str(call.args[0]) if call.args else str(call.kwargs.get("content") or "")
             for call in press.edit_original_response.await_args_list]
    edits += followup_edits(press)
    return edits[-1] if edits else ""
