"""A round's verdicts announced by the review's `announce_verdict` jobs (#439, slice 2).

`post_penalty_announcements` and `post_appeal_announcements` lose their callers to the queue, one
`announce_verdict` job for each penalty or correction an approval saves, and go. What their tests
held that still holds is pinned here, through the queue: what a verdict says, the driver named
rather than by their user id, the name the league recorded where the server no longer knows them,
no further action announced as no penalty, the message and channel a verdict was announced in
saved with it, a verdicts channel missing or gone stopping the queue rather than being
stepped over, and the heading over the verdicts: drawn in words where the banner cannot be drawn,
and, where it cannot be posted at all, a job like any other that stops the queue until it is
retried or discarded, a discarded heading letting the verdicts go out beneath none (decided with
the owner at Gate 2, 2026-10-05, overruling a best-effort heading).

The league is `tests.support.review_league`'s: round 3 of division 11 (Pro), Liam (101) its Feature
Race winner, image generation off unless `drawn` switches the verdict graphic on. The approvals are
asked as the review's controls ask them.
"""

from __future__ import annotations

import json
import re
from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import aiohttp
import discord
import pytest

from leaguebot.attendance.services.hooks.attendance_after_review import AttendanceAfterReview
from leaguebot.framework.db.database import get_connection
from leaguebot.results.services.review.penalty_service import StagedPenalty
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review.verdict_announcement_service import (
    NO_FURTHER_ACTION,
    describe_penalty,
)
from tests.support.change_queue import (
    SERVER_ID,
    discard_job,
    http_error,
    member_interaction,
    refuse_the_job,
    retry_job,
    run_queue,
    set_user,
    tier_member,
    updated_reply,
)
from tests.support.mentions import notified
from tests.support.review_league import (
    a_round_to_come,
    AMEND_CHANNEL,
    DIVISION_ID,
    HEADING,
    LATER_ROUND_ID,
    LIAM,
    LIAM_PROFILE,
    MARCO,
    MARCO_PROFILE,
    NOW,
    PROMPT,
    ROUND_ID,
    SUBMISSION_CHANNEL,
    VERDICTS_CHANNEL,
    ReviewLeague,
    candidate,
    channel,
    one,
    penalty,
    review_league,
    stopped_at,
    verdict_headings,
)
from tests.support.settings_league import unruled
from tests.support.switches import answer_switch
from tests.support.teams import reserve_team_has_a_role

APPEALS_PROMPT = 8902



def _nfa(driver: int) -> StagedPenalty:
    return StagedPenalty(
        driver_user_id=driver, session_type=SessionType.FEATURE_RACE, penalty_type="NFA",
        penalty_seconds=None, description="Contact at turn four",
        justification="Racing incident",
    )


async def _approve_reports(league: ReviewLeague, staged: list[StagedPenalty]) -> Any:
    """Alex, a league manager, presses Approve on round 3's review with *staged*. Gives his
    interaction, whose acknowledgement the queue updates with the outcome."""
    interaction = member_interaction(league.bot, user=tier_member("manager"))
    await league.bot.change_queue.ask(
        "results.reports.approve",
        {
            "round_id": ROUND_ID, "division_id": DIVISION_ID,
            "staged": [item.to_payload() for item in staged], "pardons": [],
            "prompt_message_id": PROMPT, "approval_message_id": None,
        },
        interaction=interaction,
        what="✅ Approve on round 3's penalty review",
    )
    return interaction


async def _appeals_league(tmp_path: Any, **options: Any) -> ReviewLeague:
    """Round 3 awaiting its appeal verdicts, its appeals prompt standing."""
    league = await review_league(
        tmp_path, round_status="AWAITING_APPEAL_VERDICTS", other_division=False,
        appeals_prompt=APPEALS_PROMPT, **options,
    )
    league.channel(SUBMISSION_CHANNEL).seed(APPEALS_PROMPT, "appeals review")
    return league


async def _approve_appeals(league: ReviewLeague, staged: list[StagedPenalty]) -> Any:
    """Alex, a league manager, presses Approve on round 3's appeals review with *staged*. Gives his
    interaction, whose acknowledgement the queue updates with the outcome."""
    interaction = member_interaction(league.bot, user=tier_member("manager"))
    await league.bot.change_queue.ask(
        "results.appeals.approve",
        {
            "round_id": ROUND_ID, "division_id": DIVISION_ID,
            "staged": [item.to_payload() for item in staged],
            "appeals_prompt_message_id": APPEALS_PROMPT,
        },
        interaction=interaction,
        what="✅ Approve on round 3's appeals review",
    )
    return interaction


def _verdicts(league: ReviewLeague) -> list[str]:
    """What the verdicts channel was sent that names Liam and still stands, in order."""
    channel = league.channel(VERDICTS_CHANNEL)
    return [
        channel.messages[mid].content for mid in league.sent_to(VERDICTS_CHANNEL)
        if mid in channel.messages and f"<@{LIAM}>" in (channel.messages[mid].content or "")
    ]


@pytest.fixture()
def drawn(monkeypatch: Any, tmp_path: Any) -> list[dict[str, Any]]:
    """Switch the verdict graphic on, and capture what each verdict asks it to draw without a
    rasteriser. Gives the list of the drawings' arguments, in order."""
    from leaguebot.image.services.aspects import image_verdict_post
    from leaguebot.image.services.aspects.image_verdict_post import VerdictRender
    from leaguebot.image.services.aspects.image_verdict_service import VerdictDrawing
    from leaguebot.image.services.render.image_drawing import ImageDrawing

    png = tmp_path / "verdict.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    built: list[dict[str, Any]] = []

    real_wanted = ImageDrawing.aspect_wanted

    async def _wanted(self: Any, aspect: str, template_key: str | None = None) -> bool:
        return True if aspect == "verdicts" else await real_wanted(self, aspect, template_key)

    async def _build(**kwargs: Any) -> Any:
        built.append(kwargs)
        return VerdictDrawing(
            kind=kwargs["kind"], season_number=kwargs["season_number"],
            division_name=kwargs["division_name"], round_number=kwargs["round_number"],
            session_name=kwargs["session_label"], driver_name=kwargs["driver_name"],
            team_name=kwargs.get("team_name"), penalty=kwargs["penalty_description"],
            description=kwargs["description_text"], justification=kwargs["justification_text"],
        )

    async def _render(_config: Any, _renderer: Any, _drawing: Any, **_kwargs: Any) -> Any:
        return VerdictRender(png=png, notices=[], problem=None)

    monkeypatch.setattr(ImageDrawing, "aspect_wanted", _wanted)
    monkeypatch.setattr(image_verdict_post, "build_drawing", _build)
    monkeypatch.setattr(image_verdict_post, "render_verdict", _render)
    return built


# ---------------------------------------------------------------------------
# What a verdict says
# ---------------------------------------------------------------------------


async def test_a_report_verdict_names_the_round_the_driver_the_penalty_and_the_incident(
    tmp_path,
):
    """Alex approves a five-second penalty for Liam in round 3. The verdict names the round,
    Liam, the penalty and the incident, and may notify the members it mentions, never
    @everyone nor a role."""
    league = await review_league(tmp_path)
    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    [verdict] = _verdicts(league)
    assert verdict.startswith("**Season 1 Pro Round 3")
    assert f"**Driver**: <@{LIAM}>" in verdict
    assert f"**Penalty**: {describe_penalty('TIME', 5)}" in verdict
    assert "**Description**: Corner cutting" in verdict
    assert "**Justification**: Turn 4, lap 12" in verdict
    [sent] = [call for call in league.channel(VERDICTS_CHANNEL).send.await_args_list
              if f"<@{LIAM}>" in (call.args[0] if call.args else "")]
    assert notified(sent.kwargs.get("allowed_mentions")) == {
        "everyone": False, "users": "any", "roles": set()
    }


async def test_no_further_action_is_announced_as_no_penalty(tmp_path):
    """Never "Disqualified", and never a number of seconds (#138)."""
    league = await review_league(tmp_path)
    await _approve_reports(league, [_nfa(LIAM)])
    await run_queue(league.bot)

    [verdict] = _verdicts(league)
    assert f"**Penalty**: {NO_FURTHER_ACTION}" in verdict
    assert "Disqualified" not in verdict
    assert "seconds" not in verdict


async def test_an_appeal_of_no_further_action_is_announced_as_no_penalty(tmp_path):
    league = await _appeals_league(tmp_path)
    await _approve_appeals(league, [_nfa(LIAM)])
    await run_queue(league.bot)

    [verdict] = _verdicts(league)
    assert f"**Penalty**: {NO_FURTHER_ACTION}" in verdict
    assert "Disqualified" not in verdict


CURRENT_ACCOUNT = 31337


async def test_a_verdict_on_a_result_under_a_past_account_names_the_current_one(tmp_path):
    """Core specification, driver accounts: everything posted from then on names the driver by
    their current account. Liam's result stands under 101; his profile has since moved to
    31337."""
    league = await review_league(tmp_path)
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE driver_profiles SET discord_user_id = ? WHERE id = ?",
            (str(CURRENT_ACCOUNT), LIAM_PROFILE),
        )
        await db.commit()
    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    channel = league.channel(VERDICTS_CHANNEL)
    sent = [channel.messages[mid].content or "" for mid in league.sent_to(VERDICTS_CHANNEL)]
    assert [content for content in sent if f"<@{CURRENT_ACCOUNT}>" in content]
    assert not [content for content in sent if f"<@{LIAM}>" in content]


# ---------------------------------------------------------------------------
# The verdict graphic names the driver, never their user id (#141)
# ---------------------------------------------------------------------------


async def test_a_report_verdict_is_drawn_under_the_driver_s_server_name(tmp_path, drawn):
    league = await review_league(tmp_path)
    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert [item["driver_name"] for item in drawn] == ["Liam"]


async def test_an_appeal_verdict_is_drawn_under_the_driver_s_server_name(tmp_path, drawn):
    league = await _appeals_league(tmp_path)
    await _approve_appeals(league, [penalty(LIAM, seconds=-5)])
    await run_queue(league.bot)

    assert [item["driver_name"] for item in drawn] == ["Liam"]


async def test_a_driver_the_server_no_longer_knows_is_drawn_under_their_signup_name(
    tmp_path, drawn,
):
    league = await review_league(tmp_path)
    league.guild.get_member = MagicMock(return_value=None)
    league.guild.fetch_member = AsyncMock(
        side_effect=http_error(discord.NotFound, status=404, text="Unknown Member"),
    )
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO signup_records (created_at, discord_user_id, discord_username, server_display_name) "
            "VALUES ('2026-01-01T00:00:00+00:00', ?, 'liam44', 'Signed Up Liam')",
            (str(LIAM),),
        )
        await db.commit()
    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert [item["driver_name"] for item in drawn] == ["Signed Up Liam"]


async def test_a_test_driver_is_drawn_under_its_test_name(tmp_path, drawn):
    """A test driver is no member of the server, so the server names nobody: the driver is
    drawn under the name test mode gave it."""
    league = await review_league(tmp_path)
    league.guild.get_member = MagicMock(return_value=None)
    league.guild.fetch_member = AsyncMock(
        side_effect=http_error(discord.NotFound, status=404, text="Unknown Member"),
    )
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE driver_profiles SET is_test_driver = 1, test_display_name = 'Test Liam' "
            "WHERE id = ?",
            (LIAM_PROFILE,),
        )
        await db.commit()
    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert [item["driver_name"] for item in drawn] == ["Test Liam"]


async def test_no_further_action_is_drawn_as_no_penalty(tmp_path, drawn):
    league = await review_league(tmp_path)
    await _approve_reports(league, [_nfa(LIAM)])
    await run_queue(league.bot)

    assert [item["penalty_description"] for item in drawn] == [NO_FURTHER_ACTION]


# ---------------------------------------------------------------------------
# The verdict graphic names the team the driver drove for (#948)
# ---------------------------------------------------------------------------


async def _liam_stands_in(league: ReviewLeague) -> None:
    """Liam is seated in the Reserve team and drove round 3 for team 3001, `IND` by its shorthand
    and India Motorsport by its full name, in its Feature Qualifying as in its Feature
    Race."""
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE team_instances SET name = 'IND', full_name = 'India Motorsport' "
            "WHERE id = 3001"
        )
        reserve = await db.execute(
            "INSERT INTO team_instances (division_id, name, full_name, max_seats, is_reserve) "
            "VALUES (?, 'Reserve', 'Reserve', 2, 1)",
            (DIVISION_ID,),
        )
        seat = await db.execute(
            "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
            "VALUES (?, 1, ?)",
            (reserve.lastrowid, LIAM_PROFILE),
        )
        await db.execute(
            "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
            "team_seat_id) VALUES (?, 1, ?, ?)",
            (LIAM_PROFILE, DIVISION_ID, seat.lastrowid),
        )
        qualifying = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status, "
            "config_name) VALUES (?, ?, 'FEATURE_QUALIFYING', 'ACTIVE', 'Standard')",
            (ROUND_ID, DIVISION_ID),
        )
        await db.execute(
            "INSERT INTO qualifying_session_results (session_result_id, driver_user_id, "
            "team_instance_id, finishing_position, best_lap, driver_profile_id) "
            "VALUES (?, ?, 3001, 1, '1:23.456', ?)",
            (qualifying.lastrowid, LIAM, LIAM_PROFILE),
        )
        await db.commit()


@pytest.mark.parametrize(("stage", "session"), [
    pytest.param("reports", SessionType.FEATURE_RACE, id="report-race"),
    pytest.param("appeals", SessionType.FEATURE_RACE, id="appeal-race"),
    pytest.param("reports", SessionType.FEATURE_QUALIFYING, id="report-qualifying"),
])
async def test_a_verdict_is_drawn_with_the_team_the_driver_drove_for(
    tmp_path, drawn, stage, session,
):
    """[IMG-VER-011]: the team is the one the result records, so a
    reserve standing in is drawn under the team whose car they drove, by its full name and its
    badge's shorthand, and never under the Reserve team."""
    verdict = StagedPenalty(
        driver_user_id=LIAM, session_type=session, penalty_type="DSQ", penalty_seconds=None,
        description="Ignored blue flags", justification="Lap 12",
    )
    if stage == "reports":
        league = await review_league(tmp_path)
        await _liam_stands_in(league)
        await _approve_reports(league, [verdict])
    else:
        league = await _appeals_league(tmp_path)
        await _liam_stands_in(league)
        await _approve_appeals(league, [verdict])
    await run_queue(league.bot)

    assert [(item["team_name"], item["team_key"]) for item in drawn] == [
        ("India Motorsport", "IND")
    ]


# ---------------------------------------------------------------------------
# Where a verdict was announced is saved with it (#189)
# ---------------------------------------------------------------------------


async def test_a_report_verdict_saves_the_message_and_channel_it_was_announced_in(tmp_path):
    league = await review_league(tmp_path)
    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    channel = league.channel(VERDICTS_CHANNEL)
    [verdict_id] = [mid for mid in league.sent_to(VERDICTS_CHANNEL)
                    if f"<@{LIAM}>" in (channel.messages[mid].content or "")]
    async with get_connection(league.db_path) as db:
        cursor = await db.execute(
            "SELECT announcement_message_id, announcement_message_ids, announcement_channel_id "
            "FROM penalty_records"
        )
        row = dict(await cursor.fetchone())
    assert row["announcement_message_id"] == str(verdict_id)
    assert json.loads(row["announcement_message_ids"]) == [verdict_id]
    assert str(row["announcement_channel_id"]) == str(VERDICTS_CHANNEL)


#: The sixty sentences of a justification of some 3,000 characters.
SENTENCES = [f"Sentence {number} of the ruling, on the pass into turn four."
             for number in range(1, 61)]


def _long_verdict() -> StagedPenalty:
    """Five seconds for Liam in round 3's Feature Race, justified by `SENTENCES`: a verdict too
    long for one message."""
    return StagedPenalty(
        driver_user_id=LIAM, session_type=SessionType.FEATURE_RACE, penalty_type="TIME",
        penalty_seconds=5, description="Corner cutting", justification=" ".join(SENTENCES),
    )


async def test_a_text_verdict_too_long_for_one_message_records_every_message(tmp_path):
    """Alex approves five seconds for Liam in round 3 with a justification of 60 sentences, some
    3,000 characters. The verdict is posted as several messages, the driver named on the first and
    every word of the justification in order, nothing cut, and the penalty's record keeps them
    all."""
    league = await review_league(tmp_path)
    await _approve_reports(league, [_long_verdict()])
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    channel = league.channel(VERDICTS_CHANNEL)
    sent = league.sent_to(VERDICTS_CHANNEL)
    [first] = [mid for mid in sent if f"<@{LIAM}>" in (channel.messages[mid].content or "")]
    posted = sent[sent.index(first):]
    assert len(posted) > 1
    texts = [channel.messages[mid].content for mid in posted]
    assert all(len(text) <= 2000 for text in texts)
    assert " ".join(SENTENCES) in " ".join(" ".join(texts).split())
    assert json.loads(await one(
        league.db_path, "SELECT announcement_message_ids FROM penalty_records",
    )) == posted


async def test_a_long_text_verdict_refused_part_way_stands_once_after_a_retry(tmp_path):
    """Alex approves five seconds for Liam in round 3 with a justification of some 3,000
    characters. Discord takes the heading and the verdict's first message, refuses its second and
    will not delete the first: the queue stops with that message standing. Once Discord answers and
    a league manager presses Retry, it is deleted before the verdict is posted: under the heading
    the whole verdict stands once, and the penalty's record keeps its messages alone."""
    league = await review_league(tmp_path)
    channel = league.channel(VERDICTS_CHANNEL)
    channel.fail_when = lambda _content, _kwargs: len(league.sent_to(VERDICTS_CHANNEL)) >= 2
    channel.message_delete_fails = http_error(text="Discord is down")
    await _approve_reports(league, [_long_verdict()])
    await run_queue(league.bot)

    assert await stopped_at(league) == "announce_verdict"
    heading, first = league.sent_to(VERDICTS_CHANNEL)
    assert f"<@{LIAM}>" in channel.messages[first].content

    channel.fail_when = None
    channel.message_delete_fails = None
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    posted = league.sent_to(VERDICTS_CHANNEL)[2:]
    assert set(channel.messages) == {heading, *posted}
    assert league.events.index(("delete", VERDICTS_CHANNEL, first)) < league.events.index(
        ("send", VERDICTS_CHANNEL, posted[0]))
    texts = [channel.messages[mid].content for mid in posted]
    assert " ".join(SENTENCES) in " ".join(" ".join(texts).split())
    assert json.loads(await one(
        league.db_path, "SELECT announcement_message_ids FROM penalty_records",
    )) == posted


async def test_an_appeal_verdict_saves_the_message_it_was_announced_in(tmp_path):
    league = await _appeals_league(tmp_path)
    await _approve_appeals(league, [penalty(LIAM, seconds=-5)])
    await run_queue(league.bot)

    channel = league.channel(VERDICTS_CHANNEL)
    [verdict_id] = [mid for mid in league.sent_to(VERDICTS_CHANNEL)
                    if f"<@{LIAM}>" in (channel.messages[mid].content or "")]
    assert await one(
        league.db_path, "SELECT announcement_message_id FROM appeal_records",
    ) == str(verdict_id)


# ---------------------------------------------------------------------------
# A verdicts channel missing or gone is reported, not stepped over (#237)
# ---------------------------------------------------------------------------


async def test_a_division_with_no_verdicts_channel_stops_the_queue_at_its_report_verdict(
    tmp_path,
):
    """The heading over the verdicts has nowhere to go either, and stops the queue first; once a
    league admin discards it, the verdict stops it in turn rather than being stepped over."""
    league = await review_league(tmp_path, verdicts_channel=False)
    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) == "announce_heading"
    await discard_job(league.bot)
    assert await stopped_at(league) == "announce_verdict"
    assert await one(league.db_path, "SELECT COUNT(*) FROM penalty_records") == 1


async def test_a_deleted_verdicts_channel_stops_the_queue_at_its_verdict(tmp_path):
    """As with no verdicts channel: the heading stops the queue first, and once it is discarded
    the verdict stops it in turn."""
    league = await review_league(tmp_path)
    del league.channels[VERDICTS_CHANNEL]
    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) == "announce_heading"
    await discard_job(league.bot)
    assert await stopped_at(league) == "announce_verdict"
    assert await one(league.db_path, "SELECT COUNT(*) FROM penalty_records") == 1


# ---------------------------------------------------------------------------
# The heading over the verdicts is a job of its own (owner, Gate 2, 2026-10-05)
# ---------------------------------------------------------------------------


async def _announced(league: ReviewLeague) -> int:
    return await one(
        league.db_path,
        "SELECT COUNT(*) FROM penalty_records WHERE announcement_message_id IS NOT NULL",
    )


async def test_a_heading_discord_refuses_stops_the_queue_before_the_verdicts(tmp_path):
    """The verdicts channel refuses the written heading alone. The heading is a job of its own,
    so the queue stops at it and no verdict goes out ahead of it (owner, Gate 2, 2026-10-05:
    "Heading stops the queue"), and the stop notice names the fault in the core specification's
    plain words, that Discord refused or failed a request. Once a league admin discards it, both
    verdicts are announced beneath no heading, and the approval is recorded as incomplete."""
    league = await review_league(tmp_path)
    league.channel(VERDICTS_CHANNEL).fail_when = lambda content, _kwargs: content == HEADING
    interaction = await _approve_reports(league, [penalty(LIAM), penalty(MARCO)])
    await run_queue(league.bot)

    assert await stopped_at(league) == "announce_heading"
    assert league.sent_to(VERDICTS_CHANNEL) == []
    assert await _announced(league) == 0
    assert "Discord refused or failed a request" in league.log(), league.log()

    # The channel would take the heading now, so a build that tried it again behind the
    # discarded job would show here.
    league.channel(VERDICTS_CHANNEL).fail_when = None
    await discard_job(league.bot)

    assert await stopped_at(league) is None
    assert verdict_headings(league) == []
    assert len(league.sent_to(VERDICTS_CHANNEL)) == 2
    assert await _announced(league) == 2
    assert "PENALTY_REVIEW_APPROVED | Incomplete" in league.log()
    assert "heading" in updated_reply(interaction).lower(), (
        "the reply does not name the heading that was not posted"
    )


async def test_a_heading_that_raises_stops_the_queue_before_the_verdicts(tmp_path, monkeypatch):
    """The banner's poster raising, a fault in the bot, stops the queue at the heading like any
    failure; no verdict goes out until it is cleared. A Retry once it works posts the heading
    first, then both verdicts beneath it."""
    from leaguebot.image.services.render.image_drawing import ImageDrawing

    real = ImageDrawing.draw_banner
    broken = {"on": True}

    async def _boom(*args: Any, **kwargs: Any) -> Any:
        if broken["on"]:
            raise RuntimeError("the banner could not be posted")
        return await real(*args, **kwargs)

    monkeypatch.setattr(ImageDrawing, "draw_banner", _boom)
    league = await review_league(tmp_path)
    await _approve_reports(league, [penalty(LIAM), penalty(MARCO)])
    await run_queue(league.bot)

    assert await stopped_at(league) == "announce_heading"
    assert league.sent_to(VERDICTS_CHANNEL) == []

    broken["on"] = False
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    sent = league.sent_to(VERDICTS_CHANNEL)
    assert verdict_headings(league) == sent[:1]
    assert len(sent) == 3
    assert await _announced(league) == 2


async def test_a_banner_that_cannot_be_drawn_heads_the_verdicts_in_words(tmp_path, monkeypatch):
    """The banner switched on, its render failing for want of a rasteriser: the verdicts are
    headed by the written heading instead, posted first, and the verdict follows it."""
    from leaguebot.image.services.aspects import image_verdict_banner_post as banner
    from leaguebot.image.services.render.image_drawing import ImageDrawing

    real_wanted = ImageDrawing.aspect_wanted

    async def _wanted(self: Any, aspect: str, template_key: str | None = None) -> bool:
        return True if aspect == "verdict_banner" else await real_wanted(self, aspect, template_key)

    async def _render(_config: Any, _renderer: Any, _drawing: Any, **_kwargs: Any) -> Any:
        return banner.BannerRender(png=None, problem="RASTERISER")

    monkeypatch.setattr(ImageDrawing, "aspect_wanted", _wanted)
    monkeypatch.setattr(banner, "render_banner", _render)
    league = await review_league(tmp_path)
    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    sent = league.sent_to(VERDICTS_CHANNEL)
    assert verdict_headings(league) == sent[:1]
    assert len(sent) == 2
    assert await _announced(league) == 1


async def test_a_mystery_round_s_banner_names_the_mystery_grand_prix_and_flies_its_flag(
    tmp_path, monkeypatch,
):
    """Round 3 is a mystery round holding no track. Alex approves a penalty for Liam: the banner
    heading its verdicts, its context read from the round as the job reads it, names the "Mystery
    Grand Prix" and the country "Mystery", the datum the banner's flag is resolved from."""
    from leaguebot.image.services.render.image_drawing import ImageDrawing

    real = ImageDrawing.draw_banner
    headings: list[Any] = []

    async def _kept(self: Any, heading: Any, *args: Any, **kwargs: Any) -> Any:
        headings.append(heading)
        return await real(self, heading, *args, **kwargs)

    monkeypatch.setattr(ImageDrawing, "draw_banner", _kept)
    league = await review_league(tmp_path)
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE rounds SET format = 'MYSTERY', track_name = NULL WHERE id = ?", (ROUND_ID,)
        )
        await db.commit()
    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    [heading] = headings
    assert heading.race_name == "Mystery Grand Prix"
    assert heading.country_name == "Mystery"


# ---------------------------------------------------------------------------
# A sheet or a sanction that stops the queue names what to repair
# ---------------------------------------------------------------------------

#: A channel the division was given and the server no longer holds.
GONE_ATTENDANCE_CHANNEL = 706


async def _no_attendance_channel(league: ReviewLeague) -> None:
    """Division 11 was given an attendance channel the server no longer holds."""
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO attendance_division_config (division_id, attendance_channel_id) "
            "VALUES (?, ?)",
            (DIVISION_ID, str(GONE_ATTENDANCE_CHANNEL)),
        )
        await db.commit()


async def _no_reserve_team(league: ReviewLeague) -> None:
    """Division 11 sets an autoreserve threshold of one point and has no Reserve team. Liam, in
    the seat of team 3001, raced round 4, the last final round and so where the division's totals
    stand, without an RSVP, which puts him on the threshold. The division has an attendance
    channel the server holds, for the sheet before the sanction to post to. Round 5 is still to
    run, so round 4 is not the division's last round."""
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
        await db.execute(
            "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
            "rsvp_status, attended, seat_kind) VALUES (?, ?, ?, 'NO_RSVP', 1, 'FULL_TIME')",
            (LATER_ROUND_ID, DIVISION_ID, LIAM_PROFILE),
        )
        await db.execute(
            "INSERT INTO attendance_division_config (division_id, attendance_channel_id) "
            "VALUES (?, ?)",
            (DIVISION_ID, str(ATTENDANCE_CHANNEL)),
        )
        await db.commit()
    league.channels[ATTENDANCE_CHANNEL] = channel(ATTENDANCE_CHANNEL, league.events)


@pytest.mark.parametrize(
    "seed, job, reason, fault",
    [
        pytest.param(_no_attendance_channel, "attendance_sheet", "is not in the server",
                     "StepFailedOnDiscord", id="sheet"),
        pytest.param(_no_reserve_team, "check_sanction", "the division has no Reserve team",
                     "SanctionNotApplicable", id="sanction"),
    ],
)
async def test_a_sheet_or_sanction_stop_names_what_to_repair(tmp_path, seed, job, reason, fault):
    """Attendance is on and its real hook, `AttendanceAfterReview`, is the one the change types
    are handed. Division 11's attendance channel is gone from the server, or it has an
    autoreserve threshold Liam reaches and no Reserve team to move him to. Alex approves round
    3's reports: the queue stops at the sheet, or at the check of Liam's sanction ahead of its
    save, and the stop line's fault
    is the reason the hook gave, which says what to repair, never the name of an exception."""
    league = await review_league(tmp_path, attendance=True, attendance_hook=_real_attendance_hook)
    await seed(league)

    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) == job
    [stop] = [line for line in league.bot.log_channel.sent
              if "The queue is stopped at job #" in line]
    assert reason in stop
    assert fault not in stop and "StepFailedOnDiscord" not in stop


# ---------------------------------------------------------------------------
# A sheet with no attendance channel set stops the queue (#439, slice 6b, fault 5)
# ---------------------------------------------------------------------------

#: The amendment's appeals prompt, in the amendment channel.
AMEND_APPEALS_PROMPT = 8952


def _real_attendance_hook(bot: Any, _db_path: str) -> Any:
    """Attendance's real hook, `AttendanceAfterReview`, for *bot*, with a placement service and a
    lineup poster that do nothing, so that the sheet is posted by `post_attendance_sheet` itself:
    handed to the league as it is built (`review_league`'s *attendance_hook*), so the change types
    hold it."""
    placement = MagicMock()
    for name in ("sack_driver", "move_driver", "guard_move", "sack_on", "move_on"):
        setattr(placement, name, AsyncMock(return_value=None))
    lineups = MagicMock()
    lineups.refresh_lineup = AsyncMock(return_value=None)
    return AttendanceAfterReview(
        bot, placement, lineups=lineups, drawing=bot.image_drawing
    )


def _sheet_stop(league: ReviewLeague) -> str:
    [stop] = [line for line in league.bot.log_channel.sent
              if "The queue is stopped at job #" in line]
    return stop


async def test_a_review_s_attendance_sheet_with_no_channel_stops_the_queue_naming_the_command(
    tmp_path,
):
    """Attendance is on, and division 11 (Pro) was never given an attendance channel. Alex
    approves round 3's reports: the queue stops at the sheet, its stop line naming the command
    that sets the channel, rather than the sheet completing having posted nothing."""
    league = await review_league(tmp_path, attendance=True, attendance_hook=_real_attendance_hook)

    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) == "attendance_sheet"
    assert "/attendance channel attendance" in _sheet_stop(league)


async def test_a_review_s_attendance_sheet_drawn_without_its_graphic_tells_the_log_channel(
    tmp_path,
):
    """Attendance is on. Alex approves round 3's reports, and Pro's attendance sheet is posted
    as text, its graphic having failed: attendance's posting hands back the fault as a line. The
    queue does not stop, and the log channel is told the fault on a line opening with Alex and the
    button he pressed, as it is for the sheet the sync and a season's approval and completion
    post."""
    league = await review_league(tmp_path, attendance=True)
    fault = (
        "Season 1 **Pro** — attendance after round 3: the graphic could not be drawn, so it is "
        "posted as text"
    )
    league.attendance.sheet_posted = {
        "new": 9001, "channel_id": 4242, "takes_slot": False, "faults": [fault],
    }

    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert ("post_sheet", DIVISION_ID, False) in league.attendance.calls
    assert any(
        f"{_JOB_OPENING}{fault}" in sent.splitlines() for sent in league.bot.log_channel.sent
    ), league.bot.log_channel.sent


async def test_an_amendment_s_attendance_sheet_with_no_channel_stops_the_queue(tmp_path):
    """Round 3 of Pro, final, is under an amendment of its Feature Race whose report stage is
    approved, its appeals prompt standing in the amendment channel. Attendance is on and Pro was
    never given an attendance channel. Alex approves the amendment's appeals stage with nothing
    staged: the rebuild stops the queue at the sheet, naming the command that sets the channel."""
    league = await review_league(tmp_path, attendance=True, round_status="FINAL",
                                 attendance_hook=_real_attendance_hook)
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE round_submission_channels SET closed = 1, in_penalty_review = 0"
        )
        await db.execute(
            "INSERT INTO round_amend_channels (round_id, channel_id, session_types, created_at, "
            "pre_amendment_state, expires_at, started_by, reports_approved_at) "
            "VALUES (?, ?, '[\"FEATURE_RACE\"]', ?, ?, ?, 77, ?)",
            (ROUND_ID, AMEND_CHANNEL, NOW.isoformat(),
             json.dumps({"sessions": [], "profiles_before": []}),
             (NOW + timedelta(minutes=30)).isoformat(), NOW.isoformat()),
        )
        await db.commit()
    league.channel(AMEND_CHANNEL).seed(AMEND_APPEALS_PROMPT, "the amendment's appeals")

    await league.bot.change_queue.ask(
        "results.amendment.appeals.approve",
        {
            "round_id": ROUND_ID, "division_id": DIVISION_ID,
            "session_types": ["FEATURE_RACE"], "staged": [], "pardons": [],
            "appeals_prompt_message_id": AMEND_APPEALS_PROMPT,
        },
        interaction=member_interaction(league.bot, user=tier_member("manager")),
        what="✅ Approve on round 3's amendment appeals",
    )
    await run_queue(league.bot)

    assert await stopped_at(league) == "attendance_sheet"
    assert "/attendance channel attendance" in _sheet_stop(league)


#: Pro's attendance channel, where the lineup test has one, so that its sheet is posted.
ATTENDANCE_CHANNEL = 707


#: The notice the review's attendance sheet is drawn with, a flag falling back.
REVIEW_SHEET_NOTICE = "no `flag` image for “Liam”"

#: The change that approves a round's reports, whose jobs post the pictures below.
APPROVAL = "results.reports.approve"
#: The kinds of fault a stop names in the tests below, and what it says became of the text sent in
#: a picture's place, by what stops the queue (`_stop_the_channel`).
REFUSED = "Discord refused or failed a request from the bot"
UNREACHED = "Discord could not be reached or did not answer"
NOT_RECORDED = "the bot could not read or write its database"
TEXT_BECAME = {
    "refused": (REFUSED, "the text sent in its place was refused too"),
    "dropped": (UNREACHED, "Discord did not confirm the text sent in its place"),
    "not recorded": (NOT_RECORDED, "the text sent in its place could not be recorded"),
}
#: What a stop says, by what stops it, of a picture whose text the next try posts, and of one that
#: went out and could not be recorded.
TEXT_NEXT = "it was posting the picture, and a further try posts the text instead"
PICTURE_STOPPED = {
    "refused": f" failed ({REFUSED}; {TEXT_NEXT}). The bot tries again",
    "dropped": f" failed ({UNREACHED}; {TEXT_NEXT}). The bot tries again",
    "not recorded": f" failed ({NOT_RECORDED}). The bot tries again",
}


async def _stop_the_channel(
    league: ReviewLeague, channel_id: int, job: str, stopped: str, stopping: bool = True, *,
    at: Any = None,
) -> None:
    """While *stopping*, Discord refuses every send in *channel_id* that *at*(content, kwargs)
    picks, or all where it is not given (*stopped* "refused"), or the connection drops at each
    ("dropped"), or each lands and the bot cannot save the approval's job *job* ("not recorded");
    otherwise the fault is lifted."""
    if stopped == "not recorded":
        await refuse_the_job(league.db_path, APPROVAL, job, stopping)
        return

    def _fails(content: Any, kwargs: dict[str, Any]) -> bool:
        if at is not None and not at(content, kwargs):
            return False
        if stopped == "dropped":
            raise aiohttp.ServerDisconnectedError()
        return True

    league.channel(channel_id).fail_when = _fails if stopping else None


@pytest.mark.parametrize("stopped", ["refused", "dropped", "not recorded"])
async def test_a_review_s_stopped_attendance_sheet_s_notice_reaches_the_log_once_when_retried(
    tmp_path, monkeypatch, stopped,
):
    """Attendance is on, with its real hook, and Pro has an attendance channel and Liam seated in
    it. The image module is asked to draw the sheet, and draws it with one notice, a flag falling
    back. Pro's attendance channel refuses every send (Missing Access), or the connection drops at
    each, or the sheet is sent and the bot cannot record it. Alex approves round 3's
    reports and the queue stops at the attendance sheet, its notice naming the kind of fault and,
    where the picture did not go out, saying that a further try posts the text; it shows no raw
    error. The fault is lifted and a Retry
    posts the sheet as text. The queue runs to the end, and the log channel carries the notice
    once, in a line naming the sheet drawn (season 1, Pro, attendance after the round), never lost
    with the stopped try; Alex's reply lists it once under "Image notices", linked to that
    line."""
    from leaguebot.framework.models.change import NoticeBlock
    from leaguebot.framework.utils.log_lines import notices_block
    from leaguebot.image.services.render.image_drawing import ImageDrawing

    picture = tmp_path / "sheet.png"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n")
    asked: list[str] = []

    async def _wanted(_self: Any) -> bool:
        return True

    async def _draw(_self: Any, _sheet: Any, *, what: str) -> Any:
        asked.append(what)
        return (discord.File(str(picture), filename=picture.name),
                (NoticeBlock(notices_block(what, _GROUPED_NOTICE)),))

    monkeypatch.setattr(ImageDrawing, "attendance_wanted", _wanted)
    monkeypatch.setattr(ImageDrawing, "draw_attendance_sheet", _draw)
    league = await review_league(tmp_path, attendance=True, attendance_hook=_real_attendance_hook)
    async with get_connection(league.db_path) as db:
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
        await db.execute(
            "INSERT INTO attendance_division_config (division_id, attendance_channel_id) "
            "VALUES (?, ?)",
            (DIVISION_ID, str(ATTENDANCE_CHANNEL)),
        )
        await db.commit()
    league.channels[ATTENDANCE_CHANNEL] = channel(ATTENDANCE_CHANNEL, league.events)
    await _stop_the_channel(league, ATTENDANCE_CHANNEL, "attendance_sheet", stopped)

    interaction = await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)
    assert await stopped_at(league) == "attendance_sheet"
    notice = _sheet_stop(league)
    assert PICTURE_STOPPED[stopped] in notice, notice
    assert "Missing Access" not in notice and "Server disconnected" not in notice, notice
    [what] = asked
    assert what.startswith("Season 1 Pro — attendance after round "), what
    await _stop_the_channel(league, ATTENDANCE_CHANNEL, "attendance_sheet", stopped, False)
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert league.sent_to(ATTENDANCE_CHANNEL)
    said = [line for line in league.bot.log_channel.sent if REVIEW_SHEET_NOTICE in line]
    assert len(said) == 1 and said[0].count(REVIEW_SHEET_NOTICE) == 1, league.log()
    assert what in said[0], said[0]
    _told_once(interaction, what, _held(league)[0])


async def test_a_review_s_lineup_with_no_channel_stops_the_queue_naming_the_command(tmp_path):
    """Attendance is on, with its real hook, the real placement service and the real lineup
    poster (roles granted and revoked by doubles on the real team-role service), and division 11
    (Pro) has an attendance channel but was never given a lineup channel. Pro sets an autoreserve
    threshold of one point and has a Reserve team with a role and a free seat; Liam, raced round 4 without
    an RSVP, is on the threshold, and round 5 is still to run. Alex approves round 3's reports:
    Liam is moved
    to the Reserve team, and the queue stops at the lineup the sanction owes, its stop line
    naming the command that sets the channel, rather than the lineup completing having posted
    nothing."""
    from leaguebot.core.services.drivers.lineup_posting import LineupPoster
    from leaguebot.core.services.drivers.placement_service import PlacementService
    from leaguebot.core.services.drivers.team_role_service import TeamRoleService

    def _hook(bot: Any, db_path: str) -> Any:
        roles = TeamRoleService(db_path)
        roles.grant_roles = AsyncMock()
        roles.revoke_roles = AsyncMock()
        placement = PlacementService(db_path, roles=roles)
        return AttendanceAfterReview(bot, placement, roles=roles,
                                     lineups=LineupPoster(db_path),
                                     drawing=bot.image_drawing)

    league = await review_league(tmp_path, attendance=True, attendance_hook=_hook)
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
        await db.execute(
            "INSERT INTO attendance_division_config (division_id, attendance_channel_id) "
            "VALUES (?, ?)",
            (DIVISION_ID, str(ATTENDANCE_CHANNEL)),
        )
        await db.commit()
    league.channels[ATTENDANCE_CHANNEL] = channel(ATTENDANCE_CHANNEL, league.events)
    set_user(league.bot, MagicMock(id=9000))
    league.bot.user.__str__.return_value = "LeagueBot"

    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) == "refresh_lineup"
    assert "/division lineup-channel" in _sheet_stop(league)


#: Pro's team 3001's role, and its Reserve team's.
TEAM_ROLE, RESERVE_ROLE = 5502, 5503


async def test_a_review_s_sanction_whose_role_change_discord_refuses_stops_the_queue(tmp_path):
    """Attendance is on, with its real hook, the real placement service, the real team-role
    service and the real lineup poster. Pro sets an
    autoreserve threshold of one point and has a Reserve team with a free seat; Liam, placed in
    Team 3001 and raced round 4 without an RSVP, is on the threshold. Team 3001 and the Reserve
    team each have a role, and Discord refuses every role change for Liam (Missing
    Permissions). Alex approves round 3's reports: Liam is moved to the Reserve team, and the
    queue stops at the job changing his roles, its notice naming it, rather than the approval
    going on as though his roles had been changed."""
    from leaguebot.core.services.drivers.lineup_posting import LineupPoster
    from leaguebot.core.services.drivers.placement_service import PlacementService
    from leaguebot.core.services.drivers.team_role_service import TeamRoleService

    def _hook(bot: Any, db_path: str) -> Any:
        roles = TeamRoleService(db_path)
        return AttendanceAfterReview(bot, PlacementService(db_path, roles=roles), roles=roles,
                                     lineups=LineupPoster(db_path),
                                     drawing=bot.image_drawing)

    league = await review_league(tmp_path, attendance=True, attendance_hook=_hook)
    await _no_reserve_team(league)
    async with get_connection(league.db_path) as db:
        reserve = await db.execute(
            "INSERT INTO team_instances (division_id, name, full_name, max_seats, is_reserve) "
            "VALUES (?, 'Reserve', 'Reserve', 2, 1)",
            (DIVISION_ID,),
        )
        await db.execute(
            "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, 1)",
            (reserve.lastrowid,),
        )
        await db.executemany(
            "INSERT INTO team_role_configs (team_name, role_id, updated_at) VALUES (?, ?, '2031-03-04T05:06:07+00:00')",
            [("Team 3001", TEAM_ROLE), ("Reserve", RESERVE_ROLE)],
        )
        await db.execute(
            "UPDATE driver_season_assignments SET committed = 1 WHERE driver_profile_id = ?",
            (LIAM_PROFILE,),
        )
        await db.commit()
    roles: dict[int, Any] = {}
    for role_id in (555, TEAM_ROLE, RESERVE_ROLE):
        role = MagicMock(spec=discord.Role)
        role.id = role_id
        roles[role_id] = role
    league.guild.get_role = MagicMock(side_effect=roles.get)
    refused = http_error(discord.Forbidden, status=403, text="Missing Permissions")
    liam = MagicMock(spec=discord.Member)
    liam.id = LIAM
    liam.display_name = "Liam"
    liam.mention = f"<@{LIAM}>"
    liam.guild = league.guild
    liam.roles = [roles[555], roles[TEAM_ROLE]]
    liam.add_roles = AsyncMock(side_effect=refused)
    liam.remove_roles = AsyncMock(side_effect=refused)
    member_of = league.guild.get_member.side_effect
    league.guild.get_member = MagicMock(
        side_effect=lambda uid: liam if uid == LIAM else member_of(uid)
    )
    league.guild.fetch_member = AsyncMock(
        side_effect=lambda uid: liam if uid == LIAM else member_of(uid)
    )
    set_user(league.bot, MagicMock(id=9000))
    league.bot.user.__str__.return_value = "LeagueBot"

    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) == "sanction_roles"
    async with get_connection(league.db_path) as db:
        row = await (await db.execute(
            "SELECT ti.is_reserve FROM driver_season_assignments dsa "
            "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
            "JOIN team_instances ti ON ti.id = ts.team_instance_id "
            "WHERE dsa.driver_profile_id = ?", (LIAM_PROFILE,),
        )).fetchone()
    assert row["is_reserve"] == 1, "Liam's autoreserve was not saved"
    # The stop notice is a log line, whose mentions are wrapped in code to name without notifying.
    assert f"changing `<@{LIAM}>`'s roles for their autoreserve in **Pro**" in _sheet_stop(league)


# ---------------------------------------------------------------------------
# A verdict whose picture fails says why in the log channel [RES-VER-021]
# ---------------------------------------------------------------------------


#: The words the render gives where Inkscape is not installed, which the log channel keeps.
CONVERTER_ABSENT_WORDS = "Inkscape is not installed on this host."
#: What the verdict's line says puts its picture right where Inkscape is not installed.
CONVERTER_ABSENT_REMEDY = (
    "Inkscape is not installed on the machine running the bot, and the host must install it; "
    "once it has and the round is final, amend the round with `/results rounds amend` to "
    "announce it again"
)


@pytest.mark.parametrize("fault", [
    pytest.param("bot"),
    pytest.param("converter absent"),
])
async def test_a_verdict_whose_picture_fails_is_announced_as_text_and_says_why_in_the_log(
    tmp_path, request, monkeypatch, fault,
):
    """Alex approves a five-second penalty for Liam in round 3, the verdict graphic switched on,
    and the verdict's picture is not drawn: ("bot") the image module's step that builds it raises
    a fault it does not catch itself (a file it reads cannot be opened), a fault in the bot;
    ("converter absent") the render comes back not drawn, as Inkscape is not installed on the
    host. The verdict is announced as text naming Liam and the queue runs to the end. For the
    fault in the bot, the log channel gains one line naming round 3 of Pro, the verdict picture,
    the fault by its kind alone and never in the words it was raised with, that the verdict went
    out as text, and that the fault is the bot's, its detail in the host's log, and that once it
    is cleared and the round is final, amending the round with `/results rounds amend` announces
    it again. Without Inkscape, the log channel keeps the render's words, and says the host must
    install it and that once it has and the round is final, amending the round announces it
    again. The fault line, formed already opened with Alex and the button he pressed, opens with
    them once, never twice."""
    from leaguebot.image.services.aspects import image_verdict_post

    raised = "the verdict picture's file could not be opened"
    league = await review_league(tmp_path)
    if fault == "bot":
        request.getfixturevalue("drawn")

        async def _fails(*_args: Any, **_kwargs: Any) -> Any:
            raise OSError(raised)

        monkeypatch.setattr(image_verdict_post, "build_drawing", _fails)
    else:
        from leaguebot.image.models.image_module import Problem, RenderOutcome

        answer_switch(league.bot.module_service, "images", True)
        league.bot.image_config_service.get_toggles = AsyncMock(return_value={"verdicts": True})
        league.bot.image_validity_service.template_reports = AsyncMock(
            return_value={"verdicts_template": MagicMock(valid=True)}
        )
        league.bot.image_render_service.render = AsyncMock(return_value=RenderOutcome(
            problem=Problem(kind="CONVERTER_ABSENT", detail=CONVERTER_ABSENT_WORDS,
                            template_key="verdicts_template"),
        ))
    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    [verdict] = _verdicts(league)
    assert f"<@{LIAM}>" in verdict
    if fault == "converter absent":
        lines = [line for line in league.bot.log_channel.sent if CONVERTER_ABSENT_WORDS in line]
        assert any(CONVERTER_ABSENT_REMEDY in line for line in lines), league.bot.log_channel.sent
        return
    assert f"**Driver**: <@{LIAM}>" in verdict
    assert not [line for line in league.bot.log_channel.sent if raised in line], (
        league.bot.log_channel.sent
    )
    faults = [line.lower() for line in league.bot.log_channel.sent
              if "Pro" in line and "round 3" in line.lower()]
    assert len(faults) == 1, league.bot.log_channel.sent
    [opened] = [sent for sent in league.bot.log_channel.sent if "Verdict posted as text" in sent]
    assert opened.startswith(f"{_JOB_OPENING}Verdict posted as text\n"), opened
    assert opened.count(_JOB_OPENING) == 1, opened
    [line] = faults
    assert "verdict" in line and ("picture" in line or "image" in line), line
    assert "text" in line and "the bot hit an internal fault" in line, line
    assert ("to put it right: the fault is in the bot, and its detail is in the host's log; "
            "once it is cleared and the round is final, amend the round with "
            "`/results rounds amend` to announce it again") in line, line


# ---------------------------------------------------------------------------
# A verdict's or a banner's render fault is named by its own picture in the log channel
# ---------------------------------------------------------------------------

#: The detail of the template fault the render below fails on.
RENDER_FAULT = "the template declares no `driver_name` field"

#: Each picture: the toggle `/images config toggle` offers it under, its template, and the name
#: its fault line is headed with.
_FAULTED_PICTURES = [
    ("verdicts", "verdicts_template", "Verdicts"),
    ("verdict_banner", "verdict_banner_template", "Verdict banner"),
]


@pytest.mark.parametrize(("aspect", "template", "name", "kind", "detail"), [
    *[pytest.param(aspect, template, name, "TEMPLATE_INVALID", RENDER_FAULT, id=aspect)
      for aspect, template, name in _FAULTED_PICTURES],
    pytest.param(
        "verdict_banner", "verdict_banner_template", "Verdict banner",
        "CONVERTER_ABSENT", CONVERTER_ABSENT_WORDS,
        id="verdict_banner-converter absent",
    ),
])
async def test_a_verdict_picture_s_render_fault_is_named_by_its_own_picture(
    tmp_path, aspect, template, name, kind, detail,
):
    """Image generation is on with the *aspect* picture alone switched on and its template
    valid. Alex approves a five-second penalty for Liam in round 3 of Pro, and the image
    module's render of that picture fails on a template fault, or, for the banner, for want of
    Inkscape. The verdict is announced naming Liam and the queue runs to the end; the log channel
    gives the fault on a line opening with Alex and the button he pressed, then "⚠️ <name>
    image", the name `/images config toggle` offers, and nothing in the log calls it a results
    image. Where Inkscape is not installed, the banner's
    line keeps the render's words and says that the host must install it, and that once it has
    and the round is final, amending the round with `/results rounds amend` announces it
    again."""
    from leaguebot.image.models.image_module import Problem, RenderOutcome

    league = await review_league(tmp_path)
    answer_switch(league.bot.module_service, "images", True)
    league.bot.image_config_service.get_toggles = AsyncMock(return_value={aspect: True})
    league.bot.image_validity_service.template_reports = AsyncMock(
        return_value={template: MagicMock(valid=True)}
    )
    league.bot.image_render_service.render = AsyncMock(return_value=RenderOutcome(
        problem=Problem(kind=kind, detail=detail, template_key=template),
    ))
    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    [verdict] = _verdicts(league)
    assert f"<@{LIAM}>" in verdict
    log = league.log()
    [line] = [line for line in log.splitlines() if detail in line]
    assert line.startswith(f"{_JOB_OPENING}⚠️ {name} image — "), line
    assert "Results image" not in log, log
    if kind == "CONVERTER_ABSENT":
        assert CONVERTER_ABSENT_REMEDY in line, line


#: The detail of the one render notice the drawing below comes back with.
NOTICE_DETAIL = "no `flag` image for “Liam”"

#: The job that posts each verdict picture.
_POSTED_BY = {"verdicts": "announce_verdict", "verdict_banner": "announce_heading"}

#: What every line of the review's jobs opens with: Alex, then the button he pressed.
_JOB_OPENING = "`Admin` (`<@4242>`) | ✅ Approve on round 3's penalty review | "

#: What a verdict picture's notice block opens with: the job's opening, then the block's heading.
_NOTICE_OPENING = f"{_JOB_OPENING}Image render notices — "

async def _notice_is_framed_and_kept(
    league: ReviewLeague, aspect: str, interaction: Any
) -> None:
    """The log channel carries the one notice once, in a line opening with Alex and the button he
    pressed, then "Image render notices — <picture>:" naming Pro and round 3, and beneath it the
    notice under "Artwork not supplied by the league", naming its field `flag`, with no kind code
    and no template name; the job that posted the *aspect* picture keeps the picture's name and
    its grouped notices on its result; and Alex's reply, on *interaction*, ends in one "Image
    notices" section listing the picture under that name, linked to the log channel's message
    holding it, with its grouped notice beneath, told once."""
    from tests.support.change_queue import step_rows
    from tests.support.drawn_notices import told_section

    log = league.log()
    assert log.count(NOTICE_DETAIL) == 1, log
    [(held, block)] = [(n, message) for n, message in enumerate(league.bot.log_channel.sent, 1)
                       if NOTICE_DETAIL in message]
    assert block.startswith(_NOTICE_OPENING), block
    heading, *grouped = unruled(block).splitlines()
    assert "Pro" in heading and "round 3" in heading.lower(), block
    assert grouped == [
        "Artwork not supplied by the league", f"- `flag` — {NOTICE_DETAIL}",
    ], block
    assert "ASSET_FALLBACK_USED" not in block and "_template" not in block, block
    from leaguebot.framework.models.change import RESULT_DRAWN, RESULT_NOTICES, RESULT_PICTURES
    [kept] = [row["result"] for row in await step_rows(league.db_path)
              if row["name"] == _POSTED_BY[aspect]]
    label = heading.removeprefix(_NOTICE_OPENING).removesuffix(":")
    assert kept[RESULT_PICTURES] == [{RESULT_DRAWN: label, RESULT_NOTICES: grouped}], kept
    told = updated_reply(interaction)
    assert told.count("⚠️ **Image notices**") == 1, told
    listed = told_section(label, f"https://discord.test/{held}", tuple(grouped))
    assert listed.split("\n", 1)[1] in told, told
    assert told.count(NOTICE_DETAIL) == 1, told


@pytest.mark.parametrize(
    ("aspect", "template", "name"), _FAULTED_PICTURES,
    ids=[aspect for aspect, _t, _n in _FAULTED_PICTURES],
)
async def test_a_verdict_picture_s_render_notices_reach_the_log_once_naming_the_round(
    tmp_path, aspect, template, name,
):
    """Image generation is on with the *aspect* picture alone switched on and its template
    valid. Alex approves a five-second penalty for Liam in round 3 of Pro, and the image
    module's render of that picture is drawn with one notice, a flag falling back. The verdict is
    announced naming Liam and the queue runs to the end; the log channel carries the notice
    once, in a line opening with Alex and the button he pressed, then a heading naming Pro and
    round 3, and beneath it the notice grouped under its kind in plain words, naming its field;
    the job that posted the picture keeps its name and grouped notices, and Alex's reply ends in
    one "Image notices" section listing the picture under that name, linked to the log message,
    its notice told once (issue #635; [IMG-PST-022])."""
    from leaguebot.image.models.image_module import RenderNotice, RenderOutcome

    league = await review_league(tmp_path)
    answer_switch(league.bot.module_service, "images", True)
    league.bot.image_config_service.get_toggles = AsyncMock(return_value={aspect: True})
    league.bot.image_validity_service.template_reports = AsyncMock(
        return_value={template: MagicMock(valid=True)}
    )
    picture = tmp_path / f"{aspect}.png"
    picture.write_bytes(b"\x89PNG")
    league.bot.image_render_service.render = AsyncMock(return_value=RenderOutcome(
        png_paths=[picture], notices=[RenderNotice(
            image_type=template, notice_kind="ASSET_FALLBACK_USED", detail=NOTICE_DETAIL,
            field_id="flag",
        )],
    ))
    interaction = await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) is None
    assert any(f"<@{LIAM}>" in verdict for verdict in _verdicts(league))
    await _notice_is_framed_and_kept(league, aspect, interaction)


def _drawn_with_a_notice(league: ReviewLeague, aspect: str, template: str, tmp_path: Any) -> None:
    """Image generation on with the *aspect* picture alone switched on, its *template* valid, and
    each render of it drawn with one notice, a flag falling back."""
    from leaguebot.image.models.image_module import RenderNotice, RenderOutcome

    _switched_on(league, aspect, template)
    picture = tmp_path / f"{aspect}.png"

    async def _render(*_args: Any, **_kwargs: Any) -> Any:
        picture.write_bytes(b"\x89PNG")
        return RenderOutcome(png_paths=[picture], notices=[RenderNotice(
            image_type=template, notice_kind="ASSET_FALLBACK_USED", detail=NOTICE_DETAIL,
            field_id="flag",
        )])

    league.bot.image_render_service.render = AsyncMock(side_effect=_render)


def _switched_on(league: ReviewLeague, aspect: str, template: str) -> None:
    """Image generation on with the *aspect* picture alone switched on and its *template* valid."""
    answer_switch(league.bot.module_service, "images", True)
    league.bot.image_config_service.get_toggles = AsyncMock(return_value={aspect: True})
    league.bot.image_validity_service.template_reports = AsyncMock(
        return_value={template: MagicMock(valid=True)}
    )


def _carries_a_picture(_content: Any, kwargs: dict[str, Any]) -> bool:
    return kwargs.get("file") is not None


@pytest.mark.parametrize("stopped", ["refused", "dropped", "not recorded"])
@pytest.mark.parametrize(
    ("aspect", "template", "name"), _FAULTED_PICTURES,
    ids=[aspect for aspect, _t, _n in _FAULTED_PICTURES],
)
async def test_a_stopped_verdict_picture_s_notice_reaches_the_log_once_when_it_is_retried(
    tmp_path, aspect, template, name, stopped,
):
    """Image generation is on with the *aspect* picture alone switched on and its template valid.
    Alex approves a five-second penalty for Liam in round 3 of Pro; the picture is drawn with one
    notice, a flag falling back, and the verdicts channel refuses it, or the connection drops as it
    is sent, or it is sent and the bot cannot record it, stopping the queue. The stop notice names
    the kind of fault and, where the picture did not go out, says that a further try posts the
    text. The fault is lifted and a Retry posts it in words: the queue runs to
    the end, Liam's verdict is announced, and the log channel carries the notice once, in a line
    opening with Alex and the button he pressed, then a heading naming Pro and round 3, and the
    notice grouped beneath; the job keeps the picture's name and grouped notices across the stop,
    never lost with the stopped try, and Alex's reply, after the Retry, lists the picture under
    "Image notices" with its log link and its notice told once (issue #635; [IMG-PST-025],
    #550)."""
    league = await review_league(tmp_path)
    _drawn_with_a_notice(league, aspect, template, tmp_path)
    job = _POSTED_BY[aspect]
    await _stop_the_channel(league, VERDICTS_CHANNEL, job, stopped, at=_carries_a_picture)
    interaction = await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) == job
    assert PICTURE_STOPPED[stopped] in _sheet_stop(league)
    await _stop_the_channel(league, VERDICTS_CHANNEL, job, stopped, False)
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert any(f"<@{LIAM}>" in verdict for verdict in _verdicts(league))
    await _notice_is_framed_and_kept(league, aspect, interaction)


async def test_a_banner_s_notice_survives_a_retry_that_cannot_remove_the_earlier_copy(tmp_path):
    """Image generation is on with the verdict banner alone switched on. Alex approves a
    five-second penalty for Liam in round 3 of Pro; the banner is drawn with one notice, a flag
    falling back, and sent, and the bot cannot record it, stopping the queue. On the first Retry
    Discord refuses to delete that first banner, and the queue stops again; on the second it is
    deleted and the heading posted in words. One heading stands over Liam's verdict, and the
    notice is in the log channel once and in Alex's reply once."""
    league = await review_league(tmp_path)
    _drawn_with_a_notice(league, "verdict_banner", "verdict_banner_template", tmp_path)
    verdicts = league.channel(VERDICTS_CHANNEL)
    await _stop_the_channel(league, VERDICTS_CHANNEL, "announce_heading", "not recorded")
    interaction = await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)
    assert await stopped_at(league) == "announce_heading"
    [banner] = verdicts.messages
    await _stop_the_channel(league, VERDICTS_CHANNEL, "announce_heading", "not recorded", False)

    verdicts.message_delete_fails = http_error(status=403, text="Missing Access")
    await retry_job(league.bot)
    assert await stopped_at(league) == "announce_heading"
    assert list(verdicts.messages) == [banner]

    verdicts.message_delete_fails = None
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert banner not in verdicts.messages and len(verdict_headings(league)) == 1
    await _notice_is_framed_and_kept(league, "verdict_banner", interaction)


@pytest.mark.parametrize(("source", "stopped"), [
    pytest.param("league", "refused", id="the league's fault, the text refused"),
    pytest.param("league", "dropped", id="the league's fault, the connection dropped on the text"),
    pytest.param("league", "not recorded", id="the league's fault, the text not recorded"),
    pytest.param("bot", "refused", id="the bot's fault, the text refused"),
])
@pytest.mark.parametrize(
    ("aspect", "template", "name"), _FAULTED_PICTURES,
    ids=[aspect for aspect, _t, _n in _FAULTED_PICTURES],
)
async def test_a_verdict_picture_that_could_not_be_drawn_keeps_its_fault_line_when_its_text_post_stops(
    tmp_path, aspect, template, name, source, stopped,
):
    """Image generation is on with the *aspect* picture alone switched on and its template valid,
    and its render fails on a fault in the template or in the bot, so the verdict, or the heading
    over it, is to be posted as text. The verdicts channel refuses that text on the first try, or
    the connection drops as it is sent, or it is sent and not recorded, stopping the queue. The
    stop notice says why there is no picture, with what puts it right by where the fault lies, and
    what became of the text; it names no command. The fault is lifted and a Retry announces the
    verdict. The log channel carries the picture's fault line, opening with Alex and the button he
    pressed, then "⚠️ <name> image", once: it is not lost with the stopped try."""
    from leaguebot.image.models.image_module import Problem, RenderOutcome

    if source == "league":
        kind, detail, remedy = "TEMPLATE_INVALID", RENDER_FAULT, r"correct the [^()`]*template"
    else:
        kind, detail = "DRAWING_FAULT", "the bot hit an internal fault"
        remedy = "the fault is in the bot, and its detail is in the host's log"
    league = await review_league(tmp_path)
    _switched_on(league, aspect, template)
    league.bot.image_render_service.render = AsyncMock(return_value=RenderOutcome(
        problem=Problem(kind=kind, detail=detail, template_key=template),
    ))
    job = _POSTED_BY[aspect]
    await _stop_the_channel(
        league, VERDICTS_CHANNEL, job, stopped,
        at=lambda content, _kwargs: aspect == "verdict_banner" or f"<@{LIAM}>" in (content or ""),
    )
    await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)

    assert await stopped_at(league) == job
    fault, became = TEXT_BECAME[stopped]
    assert re.search(
        rf" failed \({fault}; the picture could not be drawn \({re.escape(detail)}; {remedy}\), "
        rf"and {became}\)\. The bot tries again", _sheet_stop(league),
    ), _sheet_stop(league)
    await _stop_the_channel(league, VERDICTS_CHANNEL, job, stopped, False)
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert any(f"<@{LIAM}>" in verdict for verdict in _verdicts(league))
    log = league.log()
    lines = [line for line in log.splitlines() if detail in line and not line.startswith("❌")]
    assert len(lines) == 1, log
    assert lines[0].startswith(f"{_JOB_OPENING}⚠️ {name} image — "), lines[0]


#: The notice the review's attendance sheet and its refreshed lineup are each drawn with, grouped
#: as the drawing hands it back: its kind in plain words, then the notice naming its field.
_GROUPED_NOTICE = (
    "Artwork not supplied by the league", f"- `flag` — {NOTICE_DETAIL}",
)

#: Pro's sheet after round 3, as the sheet's notice block names it.
_SHEET_DRAWN = "Season 1 Pro — attendance after round 3"


def _held(league: ReviewLeague) -> tuple[int, str]:
    """The one log channel message carrying the notice, and its place among those sent, which
    the reply's link names."""
    [(held, message)] = [(n, message) for n, message in enumerate(league.bot.log_channel.sent, 1)
                         if NOTICE_DETAIL in message]
    return held, message


def _told_once(interaction: Any, label: str, held: int) -> None:
    """Alex's reply ends in one "Image notices" section listing the picture *label* linked to the
    log message *held*, its grouped notice beneath, told once."""
    from tests.support.drawn_notices import told_section

    told = updated_reply(interaction)
    assert told.count("⚠️ **Image notices**") == 1, told
    listed = told_section(label, f"https://discord.test/{held}", _GROUPED_NOTICE)
    assert listed.split("\n", 1)[1] in told, told
    assert told.count(NOTICE_DETAIL) == 1, told


@pytest.mark.parametrize("refused", [False, True], ids=["posted", "refused_then_retried"])
async def test_a_review_s_attendance_sheet_drawn_with_notices_is_framed_kept_and_listed_in_the_reply(
    tmp_path, refused,
):
    """Attendance is on, and Marco is owed an autoreserve. Alex approves round 3's reports with a
    five-second penalty for Liam, so the sanction applies and Pro's attendance sheet is posted
    twice by the review's own sheet jobs: plain before the sanction, and after it drawn with one
    notice, a flag falling back, which attendance's posting hands back marked as the drawing marks
    it: "Image render notices — Season 1 Pro — attendance after round 3:" over the notice grouped
    under its kind. Run twice: posted on the first try; and refused by Discord on the first try
    (Missing Access), the stop keeping the notice, then posted as text by a Retry. Either way the
    queue runs to the end, and the log channel carries the notice once, in one message opening
    with Alex and the button he pressed, then the heading and the grouped notice beneath, never a
    bare block; the sheet job after the sanction keeps the sheet's name and its grouped notice on
    its result and no raw fault list, the one before it no pictures; and Alex's reply ends in one
    "Image notices" section listing the sheet under that name, linked to that log message, its
    notice told once (issue #635; owner decision 2026-11-25)."""
    from leaguebot.framework.models.change import (
        RESULT_DRAWN,
        RESULT_NOTICES,
        RESULT_PICTURES,
        NoticeBlock,
        StepFailedOnDiscord,
    )
    from leaguebot.framework.utils.log_lines import notices_block
    from tests.support.change_queue import step_rows

    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    block = NoticeBlock(notices_block(_SHEET_DRAWN, _GROUPED_NOTICE))
    posted = {"new": 9001, "channel_id": 4242, "takes_slot": False, "faults": []}

    sheets_asked: list[bool] = []

    async def _post_sheet(_round_id: int, _division_id: int, *,
                          as_text: bool) -> dict[str, Any]:
        # The sheet before the sanctions, the first asked for, is posted plain; the one after
        # them is drawn.
        sheets_asked.append(as_text)
        if len(sheets_asked) == 1:
            return posted
        if refused and not as_text:
            raise StepFailedOnDiscord(
                "the attendance sheet could not be posted: 403 Forbidden: Missing Access"
            ).carrying((block,))
        return posted if refused else {**posted, "faults": [block]}

    league.attendance.post_sheet = _post_sheet
    interaction = await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)
    if refused:
        assert await stopped_at(league) == "attendance_sheet"
        await retry_job(league.bot)

    assert await stopped_at(league) is None
    held, message = _held(league)
    assert message.count(NOTICE_DETAIL) == 1, league.log()
    assert unruled(message) == _NOTICE_OPENING + "\n".join(
        [f"{_SHEET_DRAWN}:", *_GROUPED_NOTICE]
    ), message
    before, kept = [row["result"] for row in await step_rows(league.db_path)
                    if row["name"] == "attendance_sheet"]
    assert RESULT_PICTURES not in before, before
    assert kept[RESULT_PICTURES] == [
        {RESULT_DRAWN: _SHEET_DRAWN, RESULT_NOTICES: list(_GROUPED_NOTICE)},
    ], kept
    assert "faults" not in kept, kept
    _told_once(interaction, _SHEET_DRAWN, held)


#: Pro's lineup channel, where the tests below give it one.
LINEUP_CHANNEL = 708


async def _lineup_drawn_with_a_notice(league: ReviewLeague, tmp_path: Any) -> list[bool]:
    """Marco is owed an autoreserve, and Pro has a lineup channel, where the review's
    refresh-lineup job posts its lineup afresh through the real lineup poster: drawn with one
    notice, a flag falling back, unless it is asked as text. Gives whether each was, in order."""
    from leaguebot.core.services.drivers.lineup_posting import LineupPoster, posted_result
    from tests.support.lineup_drawing import LineupDrawingStub

    picture = tmp_path / "lineup.png"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n")
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE divisions SET lineup_channel_id = ? WHERE id = ?",
            (LINEUP_CHANNEL, DIVISION_ID),
        )
        await db.commit()
    league.channels[LINEUP_CHANNEL] = channel(LINEUP_CHANNEL, league.events)
    league.attendance.candidates = [candidate(MARCO_PROFILE, MARCO)]
    poster = LineupPoster(
        league.db_path, drawing=LineupDrawingStub(picture=picture, notices=_GROUPED_NOTICE)
    )
    asked: list[bool] = []

    async def _refresh(division_id: int, *, as_text: bool = False) -> dict[str, Any]:
        asked.append(as_text)
        return posted_result(
            await poster.refresh_lineup(league.guild, division_id, as_text=as_text)
        )

    league.attendance.refresh_lineup = _refresh
    return asked


@pytest.mark.parametrize(("stopped", "failed"), [
    pytest.param(None, None, id="posted"),
    pytest.param("refused", f" failed ({REFUSED}; Discord did not take the picture, and the text "
                 "sent in its place was refused too). The bot tries again",
                 id="refused_then_retried"),
    pytest.param("dropped", PICTURE_STOPPED["dropped"], id="connection_dropped_then_retried"),
    pytest.param("not recorded", PICTURE_STOPPED["not recorded"], id="not_recorded_then_retried"),
])
async def test_a_review_s_refreshed_lineup_drawn_with_notices_keeps_them_across_a_retry_and_links_them(
    tmp_path, stopped, failed,
):
    """Attendance is on, and Marco is owed an autoreserve. Alex approves round 3's reports with a
    five-second penalty for Liam, so the sanction applies and the review's refresh-lineup job
    posts Pro's lineup afresh. The lineup is drawn with one notice, a flag falling back. Run
    four times: posted as a picture on the first try; and on the first try Discord refusing the
    picture and then the text (Missing Access), or the connection dropping as the picture is sent,
    or the picture sent and the bot unable to record it, each stopping the queue with a notice
    saying what became of the picture and its text, and nothing of a picture that went out; and a
    Retry posting the
    lineup as text, which draws no picture. Every time the queue runs to the end and one lineup
    stands; the log
    channel carries the notice once, in one message opening with Alex and the button he pressed,
    then "Image render notices — lineup — Pro:" and the grouped notice beneath, the stopped try's
    included; and Alex's reply ends in one "Image notices"
    section listing "lineup — Pro" linked to that log message, its notice told once (issue #635;
    owner decision 2026-11-25)."""
    league = await review_league(tmp_path, attendance=True)
    asked = await _lineup_drawn_with_a_notice(league, tmp_path)
    if stopped is not None:
        await _stop_the_channel(league, LINEUP_CHANNEL, "refresh_lineup", stopped)
    interaction = await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)
    if stopped is not None:
        assert await stopped_at(league) == "refresh_lineup"
        assert failed in _sheet_stop(league)
        await _stop_the_channel(league, LINEUP_CHANNEL, "refresh_lineup", stopped, False)
        await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert asked == ([False] if stopped is None else [False, True])
    assert len(league.channel(LINEUP_CHANNEL).messages) == 1
    held, message = _held(league)
    assert message.count(NOTICE_DETAIL) == 1, league.log()
    assert unruled(message) == _NOTICE_OPENING + "\n".join(
        ["lineup — Pro:", *_GROUPED_NOTICE]
    ), message
    _told_once(interaction, "lineup — Pro", held)


async def test_a_review_s_lineup_with_nothing_to_post_on_a_retry_hands_back_its_kept_notices(
    tmp_path,
):
    """The review's refresh-lineup job draws Pro's lineup with one notice, a flag falling back, and
    Discord refuses the picture and its text, so the queue stops. By the Retry there is no lineup
    to post. The queue runs to the end, no lineup stands, and the notice is in the log channel once
    and in Alex's reply once, linked to its line."""
    league = await review_league(tmp_path, attendance=True)
    await _lineup_drawn_with_a_notice(league, tmp_path)
    await _stop_the_channel(league, LINEUP_CHANNEL, "refresh_lineup", "refused")
    interaction = await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)
    assert await stopped_at(league) == "refresh_lineup"
    await _stop_the_channel(league, LINEUP_CHANNEL, "refresh_lineup", "refused", False)
    league.attendance.refresh_lineup = AsyncMock(return_value={})
    await retry_job(league.bot)

    assert await stopped_at(league) is None
    assert league.channel(LINEUP_CHANNEL).messages == {}
    _told_once(interaction, "lineup — Pro", _held(league)[0])


# ---------------------------------------------------------------------------
# A post that reached Discord unrecorded is named as still standing once discarded (#1204)
# ---------------------------------------------------------------------------


async def _verdicts_league(tmp_path: Any) -> ReviewLeague:
    """Round 3 awaiting its report verdicts, attendance off."""
    return await review_league(tmp_path)


async def _sanction_league(tmp_path: Any) -> ReviewLeague:
    """Round 3 awaiting its report verdicts, attendance on, Liam owed an autosack whose card is
    posted for real."""
    from tests.results.test_report_approval_change import _cards_posted_for_real

    league = await review_league(tmp_path, attendance=True)
    league.attendance.candidates = [candidate(LIAM_PROFILE, LIAM, "AUTOSACK")]
    _cards_posted_for_real(league)
    return league


async def _sheet_league(tmp_path: Any) -> ReviewLeague:
    """Round 3 awaiting its report verdicts, attendance on, and Pro's sheet posted to its
    attendance channel."""
    league = await review_league(tmp_path, attendance=True)
    _posts_its_sheet(league)
    return league


async def _lineup_league(tmp_path: Any) -> ReviewLeague:
    """Round 3 awaiting its report verdicts, attendance on, Marco owed an autoreserve and Pro's
    lineup posted afresh to its lineup channel."""
    league = await review_league(tmp_path, attendance=True)
    await _lineup_drawn_with_a_notice(league, tmp_path)
    return league


def _posts_its_sheet(league: ReviewLeague) -> None:
    """Give Pro an attendance channel, where the review's sheet job sends one message."""
    league.channels[ATTENDANCE_CHANNEL] = channel(ATTENDANCE_CHANNEL, league.events)

    async def _post_sheet(_round_id: int, _division_id: int, *, as_text: bool) -> dict[str, Any]:
        message = await league.channel(ATTENDANCE_CHANNEL).send("Pro's attendance sheet")
        return {"new": [message.id], "channel_id": ATTENDANCE_CHANNEL, "takes_slot": False,
                "faults": []}

    league.attendance.post_sheet = _post_sheet


def _link(channel_id: int, message_id: int) -> str:
    return f"https://discord.com/channels/{SERVER_ID}/{channel_id}/{message_id}"


def _discard_line(league: ReviewLeague) -> str:
    """The one line of the log channel recording the Discard."""
    [line] = [sent for sent in league.bot.log_channel.sent if "| Discard job #" in sent]
    return line


def _incomplete_line(league: ReviewLeague) -> str:
    """The log channel from the line recording the approval as incomplete on, which runs over
    several messages where it is long, its mentions as the reply writes them: a log line wraps
    each in code, so that it notifies nobody."""
    log = league.log()
    return re.sub(r"`(<@\d+>)`", r"\1", log[log.index("_APPROVED | Incomplete"):])


@pytest.mark.xfail(
    strict=True, reason="#1204: a discarded post still standing is told as not posted",
)
@pytest.mark.parametrize(("build", "appeals", "staged", "job", "channel_id", "told"), [
    pytest.param(
        _verdicts_league, False, [penalty(LIAM)], "announce_heading", VERDICTS_CHANNEL,
        "⚠️ The heading over round 3's verdicts was posted, but the bot has no record of the post. "
        "It still stands ({link}): delete it by hand.",
        id="the heading over the verdicts",
    ),
    pytest.param(
        _verdicts_league, False, [penalty(LIAM)], "announce_verdict", VERDICTS_CHANNEL,
        f"⚠️ The penalty verdict for <@{LIAM}> was posted, in whole or in part, but the bot has no "
        "record of the post. It still stands ({link}): delete it by hand, then post it in the "
        "verdicts channel yourself.",
        id="a penalty verdict",
    ),
    pytest.param(
        _appeals_league, True, [penalty(LIAM, seconds=-5)], "announce_verdict", VERDICTS_CHANNEL,
        f"⚠️ The appeal verdict for <@{LIAM}> was posted, in whole or in part, but the bot has no "
        "record of the post. It still stands ({link}): delete it by hand, then post it in the "
        "verdicts channel yourself.",
        id="an appeal verdict",
    ),
    pytest.param(
        _sanction_league, False, [], "announce_heading", VERDICTS_CHANNEL,
        "⚠️ The heading over round 3's attendance sanctions was posted, but the bot has no record "
        "of the post. It still stands ({link}): delete it by hand.",
        id="the heading over the sanction cards",
    ),
    pytest.param(
        _sanction_league, False, [], "announce_sanction", VERDICTS_CHANNEL,
        f"⚠️ The autosack of <@{LIAM}> was applied. Its card was posted, in whole or in part, but "
        "the bot has no record of the post. It still stands ({link}): delete it by hand, then post "
        "it in the verdicts channel yourself.",
        id="a sanction card",
    ),
    pytest.param(
        _sheet_league, False, [penalty(LIAM)], "attendance_sheet", ATTENDANCE_CHANNEL,
        "⚠️ The attendance sheet of Pro was posted, in whole or in part, but the bot has no record "
        "of the post. It still stands ({link}): delete it by hand. Run `/attendance sync` to "
        "finish it.",
        id="the attendance sheet",
    ),
    pytest.param(
        _lineup_league, False, [penalty(LIAM)], "refresh_lineup", LINEUP_CHANNEL,
        "⚠️ The lineup of Pro was posted, in whole or in part, but the bot has no record of the "
        "post. It still stands ({link}): delete it by hand. It is posted with the next change to "
        "that division's drivers.",
        id="the lineup",
    ),
])
async def test_a_review_post_sent_but_not_recorded_is_named_as_standing_once_discarded(
    tmp_path, build, appeals, staged, job, channel_id, told,
):
    """Alex approves round 3's review of Pro. One of its posts reaches its channel and the bot
    cannot save that it did, so the queue stops with the message standing; a league admin discards
    the job. The Discard's line in the log channel links the message, for deletion by hand. Alex's
    reply and the approval's `Incomplete` line say that it was posted and still stands, link it and
    say what to do, never that it was not posted or not announced. The message stays up and the
    approval's other jobs run to the end."""
    league = await build(tmp_path)
    await refuse_the_job(
        league.db_path, "results.appeals.approve" if appeals else APPROVAL, job, True,
    )
    interaction = await (_approve_appeals if appeals else _approve_reports)(league, staged)
    await run_queue(league.bot)
    assert await stopped_at(league) == job
    standing = league.sent_to(channel_id)[-1]

    await discard_job(league.bot)

    assert await stopped_at(league) is None
    assert standing in league.channel(channel_id).messages
    link = _link(channel_id, standing)
    assert f"left standing, to delete by hand: {link}" in _discard_line(league)
    for said in (updated_reply(interaction), _incomplete_line(league)):
        assert told.format(link=link) in said, said
        assert "not posted" not in said and "not announced" not in said, said


@pytest.mark.xfail(
    strict=True, reason="#1204: a discarded verdict still standing is told as not announced",
)
async def test_a_verdict_left_standing_in_several_messages_links_each_once_discarded(tmp_path):
    """Alex approves five seconds for Liam in round 3 with a justification of some 3,000
    characters. The verdict goes out in several messages, the bot cannot save that it did, and a
    league admin discards it. The Discard's line, Alex's reply and the approval's `Incomplete` line
    link every message, in order, and the reply and that line ask for "them" to be deleted by
    hand."""
    league = await review_league(tmp_path)
    await _stop_the_channel(league, VERDICTS_CHANNEL, "announce_verdict", "not recorded")
    interaction = await _approve_reports(league, [_long_verdict()])
    await run_queue(league.bot)
    assert await stopped_at(league) == "announce_verdict"
    _heading, *verdict = league.sent_to(VERDICTS_CHANNEL)
    assert len(verdict) > 1

    await discard_job(league.bot)

    links = ", ".join(_link(VERDICTS_CHANNEL, message_id) for message_id in verdict)
    assert f"left standing, to delete by hand: {links}" in _discard_line(league)
    told = (
        f"They still stand ({links}): delete them by hand, then post it in the verdicts channel "
        "yourself."
    )
    for said in (updated_reply(interaction), _incomplete_line(league)):
        assert told in said, said


async def test_a_heading_a_retry_took_down_is_named_as_not_posted_once_discarded(tmp_path):
    """Alex approves a five-second penalty for Liam in round 3. The heading over the verdicts is
    posted and the bot cannot save that it was, so the queue stops. On a Retry the bot deletes that
    heading and Discord refuses the new one; a league admin then discards the job. No heading
    stands, so the Discard's line links nothing, and Alex's reply and the approval's `Incomplete`
    line say that the heading was not posted."""
    league = await review_league(tmp_path)
    verdicts = league.channel(VERDICTS_CHANNEL)
    await _stop_the_channel(league, VERDICTS_CHANNEL, "announce_heading", "not recorded")
    interaction = await _approve_reports(league, [penalty(LIAM)])
    await run_queue(league.bot)
    assert await stopped_at(league) == "announce_heading"
    [heading] = verdicts.messages
    await _stop_the_channel(league, VERDICTS_CHANNEL, "announce_heading", "not recorded", False)
    verdicts.fail_when = lambda content, _kwargs: content == HEADING
    await retry_job(league.bot)
    assert await stopped_at(league) == "announce_heading"
    assert heading not in verdicts.messages

    await discard_job(league.bot)

    assert await stopped_at(league) is None
    assert verdict_headings(league) == []
    assert "left standing" not in _discard_line(league)
    told = (
        "⚠️ The heading over round 3's verdicts was not posted: the verdicts stand beneath none."
    )
    for said in (updated_reply(interaction), _incomplete_line(league)):
        assert told in said, said


@pytest.mark.xfail(
    strict=True,
    reason="#1204: a sheet posted and not recorded is told as not posted and names the sync",
)
async def test_a_sheet_not_recorded_while_the_season_is_pending_completion_names_the_amendment(
    tmp_path,
):
    """The season is pending completion, attendance on, and round 3 of Pro is under an amendment
    whose reports are approved. Alex approves its appeals stage. Pro's attendance sheet is posted
    and the bot cannot save that it was; a league admin discards the job. The reply and the
    amendment's `Incomplete` line say that the sheet still stands, link it, and name amending round
    3 of Pro again, never `/attendance sync`, which is refused while the season is pending
    completion."""
    from tests.results import test_amendment_stage_changes as amendment

    league = await amendment._amend_league(
        tmp_path, reports_approved=True, attendance=True, season_stage="PENDING_COMPLETION",
    )
    _posts_its_sheet(league)
    await refuse_the_job(league.db_path, amendment.APPEALS, "attendance_sheet", True)
    interaction = await amendment._approve_appeals(league)
    await run_queue(league.bot)
    assert await stopped_at(league) == "attendance_sheet"
    [sheet] = league.sent_to(ATTENDANCE_CHANNEL)

    await discard_job(league.bot)

    assert await stopped_at(league) is None
    told = (
        "⚠️ The attendance sheet of Pro was posted, in whole or in part, but the bot has no record "
        f"of the post. It still stands ({_link(ATTENDANCE_CHANNEL, sheet)}): delete it by hand. "
    )
    [incomplete] = [sent for sent in league.bot.log_channel.sent if "| Incomplete" in sent]
    for said in (updated_reply(interaction), incomplete):
        [line] = [each for each in said.splitlines() if "attendance sheet of Pro" in each]
        assert told in line, line
        assert "`/results rounds amend division_name:Pro round_number:3`" in line, line
        assert "/attendance sync" not in said, said
