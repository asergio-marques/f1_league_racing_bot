"""The notice a mystery round gets in place of its forecasts (#1206): posted as Phase 1 would have been,
kept while the round stays a mystery round, and taken down a day after it.

The league is `weather_league`'s, its round 3 a mystery round.
"""
from __future__ import annotations

import pytest

from tests.support.change_queue import discard_job, http_error, stopped_job
from tests.support.posts import only_a_picture, start_again
from tests.support.queue_jobs import missing_access
from tests.support.season_league import PRO
from tests.support.weather_posts import (
    ROUND,
    TITLES,
    amend,
    calculations,
    change,
    come_to,
    division_queue,
    drawn,
    fall_due,
    pictures_due,
    rearmed,
    said,
    showing,
    switch_off,
    weather_league,
)

OTHER_TRACK = "Bahrain International Circuit"


async def test_a_mystery_round_gets_its_notice_and_no_forecast(tmp_path):
    """Phase 1's moment comes, and the notice goes up, mentioning no role and notifying nobody. Nothing
    is drawn or logged, and the moments of Phases 2 and 3 bring nothing. It stays until 24 hours after
    the round's start, comes down then, and a restart does not bring it back."""
    env = await weather_league(tmp_path, mystery=True)
    await come_to(env, days=5, minutes=1)
    assert showing(env.pro) == []

    await fall_due(env, 1, 2, 3)
    await come_to(env, hours=-23, minutes=-59)
    assert showing(env.pro) == ["mystery"]
    assert "<@" not in env.pro.posted[0].content
    assert [this.notifies for this in env.pro.tries] == [[]]
    assert await drawn(env) == await calculations(env) == []

    await come_to(env, hours=-24)
    await start_again(env)
    assert showing(env.pro) == [] and len(env.pro.tries) == 1


@pytest.mark.parametrize("away", [
    pytest.param({"days": 8}, id="later"), pytest.param({"days": 1}, id="earlier"),
])
async def test_a_mystery_round_moved_and_staying_one_keeps_its_notice(tmp_path, away):
    """The notice is up, and the round is moved four days later, so that Phase 1's moment comes again,
    or three days earlier. The notice stays as it is: nothing is posted, edited or deleted, then or
    at any of the phases' new moments."""
    env = await weather_league(tmp_path, mystery=True)
    await fall_due(env, 1)
    await come_to(env, days=4)
    [notice] = env.pro.posted

    await amend(env, **away)
    for phase in (1, 2, 3):
        if env.race - env.before[phase] > env.clock.now:
            await fall_due(env, phase)

    assert env.pro.posted == [notice]
    assert [what for what, _channel, _message in env.events] == ["post"]


async def test_a_mystery_round_given_another_format_has_its_forecasts_instead(tmp_path):
    """A day before the race the notice is up, and the round is given the Normal format and a circuit.
    Phases 1 and 2 are drawn and logged, the forecast of Phase 2 goes up, the notice comes down, and
    nothing says that forecasts no longer stand. Moved to six days away and made a mystery round
    again, the round gets a mystery notice at Phase 1's moment once more."""
    env = await weather_league(tmp_path, mystery=True)
    await fall_due(env, 1)
    await come_to(env, days=1)
    assert showing(env.pro) == ["mystery"]

    await amend(env, format="NORMAL", track=OTHER_TRACK)
    assert showing(env.pro) == [2]
    assert await drawn(env) == await calculations(env) == [1, 2]
    assert not any(TITLES["withdrawn"] in this.content for this in env.pro.tries)

    await amend(env, format="MYSTERY", days=6)
    assert "mystery" not in showing(env.pro)
    await fall_due(env, 1)
    assert showing(env.pro) == ["mystery"]


async def test_a_round_made_a_mystery_round_within_phase_1_s_deadline_gets_its_notice_at_once(tmp_path):
    """Six days before the race nothing has been given. The round is made a mystery round and brought
    forward to four days away. Its notice goes up at once, and nothing else."""
    env = await weather_league(tmp_path)
    await come_to(env, days=6)

    await amend(env, format="MYSTERY", days=4)

    assert showing(env.pro) == ["mystery"] and len(env.pro.tries) == 1


async def test_a_discarded_mystery_notice_comes_back_only_with_a_rearming(tmp_path):
    """The notice is refused, and a league admin discards it. The round is moved later and stays a
    mystery round: neither that, nor the new moment of Phase 1, nor a restart puts the notice up. Armed
    again, the round has it."""
    env = await weather_league(tmp_path, mystery=True)
    env.pro.fails = missing_access()
    await fall_due(env, 1)
    await discard_job(env.bot, lane=division_queue(PRO))
    env.pro.fails = None

    await amend(env, days=8)
    await fall_due(env, 1)
    await start_again(env)
    assert showing(env.pro) == []

    await rearmed(env)
    assert showing(env.pro) == ["mystery"]


async def test_a_mystery_notice_still_stuck_as_the_race_starts_is_never_posted(tmp_path):
    """The notice is refused until the race has started. It is then dropped, and nothing is stuck."""
    env = await weather_league(tmp_path, mystery=True)
    env.pro.fails = missing_access()
    await fall_due(env, 1)
    assert await stopped_job(env.db_path, division_queue(PRO)) is not None

    env.pro.fails = None
    await come_to(env, minutes=0)

    assert await stopped_job(env.db_path) is None
    assert showing(env.pro) == []


@pytest.mark.parametrize("then, shows", [
    pytest.param("another format", [1], id="the round is given another format"),
    pytest.param("weather off", [], id="weather is switched off"),
])
async def test_a_stuck_mystery_notice_no_longer_due_is_never_posted(tmp_path, then, shows):
    """Pro's forecast channel refuses the notice. Four days before the race the round is given the Normal
    format and a circuit, or weather is switched off. The channel takes posts again: the notice is not
    posted, the round's forecast is where it now has one, and nothing is stuck."""
    env = await weather_league(tmp_path, mystery=True)
    env.pro.fails = missing_access()
    await fall_due(env, 1)
    await come_to(env, days=4)
    assert await stopped_job(env.db_path, division_queue(PRO)) is not None
    if then == "another format":
        await amend(env, format="NORMAL", track=OTHER_TRACK)
    else:
        await switch_off(env)

    env.pro.fails = None
    await come_to(env, days=3)

    assert showing(env.pro) == shows
    assert await stopped_job(env.db_path) is None


@pytest.mark.parametrize("why", ["it cannot be drawn", "Discord refuses it"])
async def test_a_mystery_notice_without_its_picture_goes_up_as_text_at_once(
    tmp_path, monkeypatch, why,
):
    """The notice's picture cannot be drawn, or Discord refuses it as too large. The text goes up in the
    same try. One line in the log channel names it the mystery round notice, and never a phase, and
    gives the reason: what the drawing gave, or that the picture is too large."""
    env = await weather_league(tmp_path, mystery=True)
    if why == "it cannot be drawn":
        pictures_due(env, monkeypatch, line="⚠️ Weather image — round 3 in **Pro**, the mystery "
                                            "round notice: the template file is too small")
    else:
        pictures_due(env, monkeypatch)
        env.pro.fails = only_a_picture(
            http_error(status=413, text="Request entity too large", code=40005))

    await fall_due(env, 1)

    assert showing(env.pro) == ["mystery"]
    [line] = await said(env)
    assert "round 3" in line and "mystery round notice" in line
    assert "phase" not in line.lower()
    assert ("the template file is too small" if why == "it cannot be drawn" else "too large") in line


async def test_a_mystery_notice_up_is_edited_where_the_round_s_number_changes(tmp_path, monkeypatch):
    """The notice is up as a picture, which shows the round's number, and its message says nothing. The
    number changes from 3 to 7. The same message is edited, its picture drawn afresh."""
    env = await weather_league(tmp_path, mystery=True)
    handed = pictures_due(env, monkeypatch)
    await fall_due(env, 1)
    [up] = env.pro.posted
    assert (up.content, up.file) == ("", f"{ROUND}-0.png")

    await change(env, "UPDATE rounds SET round_number = 7 WHERE id = ?", ROUND)

    assert env.pro.posted == [up]
    assert [what for what, _channel, _message in env.events] == ["post", "edit"]
    assert [each["phase"] for each in handed] == [0, 0]


async def test_a_mystery_notice_given_early_stays_once_the_round_is_brought_well_forward(tmp_path):
    """Test mode's advance gives the notice of a mystery round thirty days away, and the round is then
    moved to ten days away, so that a day after it falls before the moment the notice was reached for.
    The notice stays: nothing is posted again or deleted."""
    from tests.core.test_test_mode_advance import _advance_weather

    env = await weather_league(tmp_path, days=30, mystery=True)
    await _advance_weather(env, 0)
    await come_to(env, days=30)
    [notice] = env.pro.posted

    await amend(env, days=10)

    assert showing(env.pro) == ["mystery"]
    assert env.pro.posted == [notice]
    assert [what for what, _channel, _message in env.events] == ["post"]
