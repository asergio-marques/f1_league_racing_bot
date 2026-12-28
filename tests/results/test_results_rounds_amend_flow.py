"""The collection loop of `/results rounds amend`, once its channel is open.

Issue #208. `test_results_rounds_amend_gates.py` covers everything in front of the amendment
channel. This file covers what happens inside it: the channel is created, a corrected paste is
waited for, and the paste is validated and written — or the manager cancels, or nothing comes.

**The channel is private to the people who may amend.** Everyone else is denied read access;
the bot, the manager role and the league admin role are let in. The league admin role is
opened on the same terms as the manager role because a league admin holds the manager tier
within their own, and a channel opened to one and not the other would leave them able to cancel
an amendment they cannot see (#116).

**The channel is recorded before anything is waited for.** A restart kills the `wait_for`, and
the `round_amend_channels` row is what the start-up sweep uses to find and delete the orphan.

**Every way out deletes the channel and its row.** Timed out, cancelled, rejected, failed or
succeeded — the amendment channel is a working space for one paste, and leaving it behind would
fill the category with dead channels that the sweep would not find either, because the row is
cleared at the same moment.

**A rejected paste writes nothing.** Validation errors go to the log channel, where a manager
can read all of them, rather than to an ephemeral reply that would have to be truncated. A
fastest-lap override naming a driver not in the paste, or one with no recorded lap, is its own
refusal, because it would otherwise award a bonus to somebody who did not set the lap.

**The points configuration is chosen without asking where it can be.** One configuration on the
season is used; the session's existing one is kept where it is still attached; only where
neither applies is the manager asked.

**Since #439's slice 6b the amendment runs on the change queue.** The command asks
`results.amend.open`, which opens the channel on the league lane; each paste typed in it is a
`results.amend.turn` on the amendment's lane, and stage one is handed to the league lane.
`test_amend_changes.py` pins those changes' jobs, lanes and timers, and its league, command and
typing are reused here: the channel's permissions, a good paste and a refused one are driven
through them. Every test here now drives them: the command's coroutine, its `wait_for` and its windows are
gone, the queue serialising what they raced.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.framework.db.database import get_connection
from leaguebot.results.services.submission import result_submission_service, paste_reading
from leaguebot.results.services.submission.paste_reading import DivisionValidationData
from tests.results.test_appeals_approval_change import _reply_errors, _told
from tests.results.test_amend_changes import (
    QUALI_PASTE,
    STALE_CHANNEL,
    RACE_PASTE,
    _amend_rows as _amendment_rows,
    _drafts,
    _ask_open,
    _deleted,
    _league,
    _press_cancel,
    _rows,
    _texts,
    _type,
    _winner,
)
from tests.support.change_queue import (
    ADMIN_ROLE_ID,
    MANAGER_ROLE_ID,
    MEMBER_ID,
    acknowledgement,
    change_rows,
    http_error,
    lapses_at_next_start,
    member,
    member_interaction,
    panel_closings,
    reply_lost,
    run_queue,
    settle_background,
    stopped_job,
    tier_member,
    updated_reply,
)
from tests.results.test_results_rounds_amend_gates import (
    LAPSED,
    NOT_AMENDED,
    OPEN,
    _amend as _command,
    _at_the_picker,
    _interaction as _command_interaction,
    _make_cog as _command_cog,
    _make_db as _command_db,
)
from tests.support.mentions import NOBODY, notified
from tests.support.teams import seed_team_instances
from tests.support.review_league import (
    AMEND_CHANNEL as LEAGUE_AMEND_CHANNEL,
    DIVISION_ID,
    LATER_ROUND_ID,
    LIAM,
    MARCO,
    ROUND_ID,
    ROUND_ID as LEAGUE_ROUND_ID,
    channel,
)
from tests.support.switches import answer_switch

# ---------------------------------------------------------------------------
# The channel (#439, slice 6b: opened by `results.amend.open` on the league lane)
# ---------------------------------------------------------------------------


def _staffed(league: Any, *, league_admin_role: bool = True) -> None:
    """The server as the amendment channel's permissions read it: every role found by its id,
    the bot's own member as 2, the command channel in the "Staff" category; with no
    *league_admin_role*, the league has no league admin role set."""
    league.guild.get_role = MagicMock(side_effect=lambda rid: MagicMock(id=rid))
    league.guild.me = MagicMock(id=2)
    league.bot.interaction_channel.category = "Staff"
    if not league_admin_role:
        config = league.bot.config_service.get_server_config.return_value
        config.league_admin_role_id = None


def _overwrites(league: Any) -> dict[Any, Any]:
    return league.guild.create_text_channel.await_args.kwargs["overwrites"]


def _admitted(league: Any) -> set[Any]:
    return {getattr(target, "id", None) for target, ow in _overwrites(league).items()
            if ow.read_messages}


async def test_the_amendment_channel_is_named_for_the_round(tmp_path, monkeypatch):
    """Alex amends round 3 of Pro in season 1. When the queue runs, the amendment channel is
    created as "amend-S1-pro-R3", in the command channel's category."""
    league = await _league(tmp_path, monkeypatch)
    _staffed(league)

    await _ask_open(league)

    assert league.channel(LEAGUE_AMEND_CHANNEL).name == "amend-S1-pro-R3"
    assert league.guild.create_text_channel.await_args.kwargs["category"] == "Staff"


async def test_the_channel_is_hidden_from_everyone_else(tmp_path, monkeypatch):
    """When the queue opens Alex's amendment, everyone is denied sight of its channel."""
    league = await _league(tmp_path, monkeypatch)
    _staffed(league)

    await _ask_open(league)

    assert _overwrites(league)[league.guild.default_role].read_messages is False


async def test_the_bot_and_both_staff_roles_are_let_in(tmp_path, monkeypatch):
    """#116: a league admin holds the manager tier within their own, and a channel opened
    to one role and not the other would leave them unable to see an amendment they may
    cancel. When the queue opens Alex's amendment, the bot, the manager role and the league
    admin role may all see its channel."""
    league = await _league(tmp_path, monkeypatch)
    _staffed(league)

    await _ask_open(league)

    assert {2, MANAGER_ROLE_ID, ADMIN_ROLE_ID} <= _admitted(league)


async def test_a_league_with_no_league_admin_role_opens_it_to_the_manager_role(
    tmp_path, monkeypatch,
):
    """The league has no league admin role set. When the queue opens Alex's amendment, its
    channel is opened to the manager role, and to no league admin role."""
    league = await _league(tmp_path, monkeypatch)
    _staffed(league, league_admin_role=False)
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE server_configs SET league_admin_role_id = NULL")
        await db.commit()

    await _ask_open(league)

    admitted = _admitted(league)
    assert MANAGER_ROLE_ID in admitted
    assert ADMIN_ROLE_ID not in admitted


async def test_the_channel_is_recorded_before_anything_is_waited_for(tmp_path, monkeypatch):
    """The row is how a restart finds the channel. Discord refuses the amendment's opening
    message: the queue stops at it, and the channel it created already stands recorded against
    round 3, still open."""
    league = await _league(tmp_path, monkeypatch)
    league.channel(LEAGUE_AMEND_CHANNEL).fail_when = (
        lambda content, _kwargs: "Amend Results" in str(content)
    )

    await _ask_open(league)

    assert await stopped_job(league.db_path) is not None
    [row] = await _amendment_rows(league)
    assert row["channel_id"] == LEAGUE_AMEND_CHANNEL
    assert row["closed_at"] is None


@pytest.mark.parametrize(
    ("round_format", "sessions"),
    [
        pytest.param(
            "NORMAL", "Sessions: Race.", id="normal",
        ),
        pytest.param("SPRINT", "Sessions: Feature Race.", id="sprint"),
    ],
)
@pytest.mark.xfail(
    strict=True, reason="#1027: the race prompt does not say when the `FL:` line is needed",
)
async def test_the_manager_is_pointed_at_the_channel(
    tmp_path, monkeypatch, round_format, sessions,
):
    """Once the queue opens Alex's amendment of round 3's Feature Race, his acknowledgement is
    updated to name the amendment channel, the opening there names the round, its division and
    the sessions amended, and the Feature Race's prompt says that where drivers share the fastest
    lap an `FL:` line, the first or the last, says whose it is, in the words of a first
    submission.

    The opening names the session as the round does (#720): "Race" on a normal round, "Feature
    Race" on a sprint round."""
    league = await _league(tmp_path, monkeypatch, round_format=round_format)

    interaction = await _ask_open(league)

    assert f"<#{LEAGUE_AMEND_CHANNEL}>" in updated_reply(interaction)
    [opening] = [text for text in _texts(league) if "Amend Results" in text]
    assert "Round 3 (Pro)" in opening
    assert sessions in opening.splitlines()
    [prompt] = [text for text in _texts(league) if text.startswith("📋 Submit **")]
    assert (
        "Where drivers share the fastest lap, add `FL: @Driver` as the first or last line, "
        "saying whose it is."
    ) in prompt


# ---------------------------------------------------------------------------
# A good paste (#439, slice 6b: a turn on the amendment's lane, stage one on the league's)
# ---------------------------------------------------------------------------


async def _active_race(league: Any) -> dict[str, Any]:
    """Round 3's Feature Race as it now stands."""
    [race] = await _rows(
        league,
        "SELECT * FROM session_results WHERE round_id = ? AND session_type = 'FEATURE_RACE' "
        "AND status = 'ACTIVE'",
        LEAGUE_ROUND_ID,
    )
    return race


async def test_a_valid_paste_is_written(tmp_path, monkeypatch):
    """The season has one points configuration, "Standard". Alex pastes the amended Feature Race,
    Marco ahead of Liam. Once the queue runs, the queue is not stopped, round 3's Feature Race
    stands amended with Marco first, and it is scored by "Standard". Stage one is not the amendment
    succeeding, and the log must not say it was: nothing in the log channel says AMEND_SUCCESS."""
    league = await _league(tmp_path, monkeypatch)
    await _ask_open(league)

    await _type(league, RACE_PASTE)

    assert await stopped_job(league.db_path) is None
    assert await _winner(league) == MARCO
    assert (await _active_race(league))["config_name"] == "Standard"
    assert "AMEND_SUCCESS" not in league.log()


async def test_an_accepted_paste_keeps_the_channel_open_for_the_review_stages(
    tmp_path, monkeypatch,
):
    """The paste is stage one of three, not the whole amendment (#345): the round's reports, then
    its appeals, follow in the same channel. Once Alex's paste has run, the amendment channel is
    not deleted and its row stays open."""
    league = await _league(tmp_path, monkeypatch)
    await _ask_open(league)

    await _type(league, RACE_PASTE)

    assert not _deleted(league)
    [row] = await _amendment_rows(league)
    assert row["closed_at"] is None


async def test_the_sessions_existing_configuration_is_kept_where_still_attached(
    tmp_path, monkeypatch,
):
    """The season has "Half" and "Standard" attached, and the Feature Race is scored by
    "Standard". Alex pastes it amended: no configuration is offered, and once the queue runs the
    amended Feature Race is still scored by "Standard"."""
    league = await _league(tmp_path, monkeypatch, configs=("Half", "Standard"))
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE session_results SET config_name = 'Standard'")
        await db.commit()
    await _ask_open(league)

    await _type(league, RACE_PASTE)

    assert not any("Half" in text for text in _texts(league))
    assert (await _active_race(league))["config_name"] == "Standard"


@pytest.mark.parametrize("paste", [
    pytest.param(f"FL: <@{MARCO}>\n{RACE_PASTE}", id="first line"),
    pytest.param(f"{RACE_PASTE}\nFL: <@{MARCO}>", id="last line"),
])
async def test_a_fastest_lap_override_in_the_paste_is_passed_on(tmp_path, monkeypatch, paste):
    """Alex's amended Feature Race carries "FL: <@102>", naming Marco, who finished, as its first
    line or as its last. Once the queue runs, the amended Feature Race carries Marco as its
    fastest-lap override."""
    league = await _league(tmp_path, monkeypatch)
    await _ask_open(league)

    await _type(league, paste)

    assert await stopped_job(league.db_path) is None
    assert (await _active_race(league))["fl_driver_override"] == MARCO


# ---------------------------------------------------------------------------
# A paste refused (#439, slice 6b: refused by its turn, which ends the amendment)
# ---------------------------------------------------------------------------

#: Liam, and a driver (103) outside the division.
OUTSIDER_PASTE = "1, <@103>, ECH, 1:30:00.000, 1:20.000, N/A\n2, <@101>, ECH, +5.000, 1:21.000, N/A"


#: Round 3's format, and what it names its Feature Race (#720).
ROUND_NAMES = [
    pytest.param("NORMAL", "Race", id="normal"),
    pytest.param("SPRINT", "Feature Race", id="sprint"),
]


@pytest.mark.parametrize(("round_format", "named"), ROUND_NAMES)
async def test_a_paste_that_fails_validation_writes_nothing(
    tmp_path, monkeypatch, round_format, named,
):
    """Alex's amended Feature Race names a driver (103) outside the division. Once its turn runs,
    nothing is written, Liam still ahead; the amendment channel is told validation errors were
    found, the log channel carries on one line what failed validation, that 103 held no confirmed
    seat when the round started (#947) and naming the session as round 3 names it,
    "session Race failed validation" on a normal round and "session Feature Race failed
    validation" on a sprint round, never the stored code (#720), and the channel is deleted and
    its row closed. The refusal going with its channel, the interaction channel is sent one
    message: round 3 of Pro's amendment by Alex was refused, nothing was changed, to re-run
    `/results rounds amend`, and the same reason (#949)."""
    league = await _league(tmp_path, monkeypatch, round_format=round_format)
    await _ask_open(league)

    await _type(league, OUTSIDER_PASTE)

    assert await _winner(league) == LIAM
    assert any("validation errors were found" in text for text in _texts(league))
    [refusal] = [line for line in league.bot.log_channel.sent if "failed validation" in line]
    assert (
        f"session {named} failed validation: Row 1: driver `<@103>` held no confirmed seat in this "
        "division when the round started."
    ) in refusal
    assert "FEATURE_RACE" not in refusal
    assert _deleted(league)
    [row] = await _amendment_rows(league)
    assert row["closed_at"] is not None
    assert len(league.bot.interaction_channel.sent) == 1, league.bot.interaction_channel.sent
    told = _told(league)
    assert told.startswith(
        f"❌ Round 3 (Pro)'s amendment by <@{MEMBER_ID}> was refused, and nothing was changed. "
        f"Re-run `/results rounds amend` to try again. Reason: session {named} failed validation: "
    ), told
    assert "<@103> held no confirmed seat in this division when the round started." in told, told


def _refusal_lines(messages: list[str]) -> list[str]:
    """The lines *messages* hold from the one saying a session failed validation, in order, the
    log channel's notes of a job dropped with the amendment (ℹ️) left out. A line cut between two
    messages comes back as two."""
    lines = [line for message in messages if not message.startswith("ℹ️ ")
             for line in _plain(message).splitlines()]
    [opening] = [n for n, line in enumerate(lines) if "failed validation" in line]
    return lines[opening:]


#: Twenty-five drivers from outside the division, their positions and times sound, each with a
#: Fastest Lap of their own, all in one team.
MANY_OUTSIDERS = "\n".join(
    f"{n}, <@{200 + n}>, ECH, {'1:30:00.000' if n == 1 else f'+{n}.000'}, 1:20.{n:03d}, N/A"
    for n in range(1, 26)
)
#: Twenty rows still carrying the two penalty columns an amendment used to take.
RETIRED_ROWS = [
    f"{n}, <@{200 + n}>, ECH, {'1:30:00.000' if n == 1 else f'+{n}.000'}, 1:20.000, N/A, N/A, N/A"
    for n in range(1, 21)
]


@pytest.mark.parametrize("paste, mistakes", [
    pytest.param(
        MANY_OUTSIDERS,
        [
            *(f"Row {n}: driver <@{200 + n}> held no confirmed seat in this division when the "
              "round started." for n in range(1, 26)),
            "Team **Team 3001** has 25 drivers submitted — maximum is 2.",
        ],
        id="drivers from outside the division",
    ),
    pytest.param(
        "\n".join(RETIRED_ROWS),
        [
            f"Row {n}: Expected 6 comma-separated fields, got 8: `{row}` "
            f"{paste_reading._RETIRED_SANCTION_COLUMNS}"
            for n, row in enumerate(RETIRED_ROWS, 1)
        ],
        id="the retired penalty columns",
    ),
])
async def test_a_refused_amendment_gives_every_mistake_in_both_channels(
    tmp_path, monkeypatch, paste, mistakes,
):
    """Alex amends round 3's Race with twenty-five drivers from outside the division, all in one
    team, or with twenty rows still carrying the two retired penalty columns, whose mistakes hold
    a line break. The list passes one Discord message. Once its turn runs, the log channel and the
    interaction channel each give every mistake in order, one per line beneath "session Race
    failed validation:", each whole in one message and led by "- ". The interaction channel's
    first message still names round 3, Pro and Alex, and none of its messages pings anybody."""
    league = await _league(tmp_path, monkeypatch)
    await _ask_open(league)

    await _type(league, paste)

    listed = [f"- {mistake}" for mistake in mistakes]
    logged = _refusal_lines(league.bot.log_channel.sent)
    assert logged[0].endswith(" — session Race failed validation:"), logged[0]
    assert logged[1:] == listed
    told = league.bot.interaction_channel.sent
    assert len(told) > 1
    assert _refusal_lines(told) == [
        f"❌ Round 3 (Pro)'s amendment by <@{MEMBER_ID}> was refused, and nothing was changed. "
        "Re-run `/results rounds amend` to try again. Reason: session Race failed validation:",
        *listed,
    ]
    assert all(len(message) <= 2000 for message in [*league.bot.log_channel.sent, *told])
    for sent in league.bot.interaction_channel.send.await_args_list:
        assert notified(sent.kwargs.get("allowed_mentions")) == NOBODY


@pytest.mark.parametrize("paste, fl_mistake", [
    pytest.param(
        f"FL: <@104>\n{OUTSIDER_PASTE}",
        "- FL override <@104> is not in the submitted results",
        id="not in the results",
    ),
    pytest.param(
        f"FL: <@{LIAM}>\n1, <@103>, ECH, 1:30:00.000, 1:20.000, N/A\n"
        f"2, <@{LIAM}>, ECH, +5.000, N/A, N/A",
        f"- FL override <@{LIAM}> has no recorded fastest lap",
        id="no recorded lap",
    ),
])
async def test_an_amendment_s_fl_mistake_is_listed_last_among_the_others(
    tmp_path, monkeypatch, paste, fl_mistake,
):
    """Alex amends round 3's Race with a driver (103) from outside the division, and an `FL:` line
    naming a driver (104) who is not in the results, or Liam, whose Fastest Lap is N/A. The one
    refusal lists both in the log channel and in the interaction channel: the driver from outside
    first, the `FL:` mistake last, its driver named by mention."""
    league = await _league(tmp_path, monkeypatch)
    await _ask_open(league)

    await _type(league, paste)

    for messages in (league.bot.log_channel.sent, league.bot.interaction_channel.sent):
        _opening, first, last = _refusal_lines(messages)
        assert first == (
            "- Row 1: driver <@103> held no confirmed seat in this division when the round started."
        )
        assert last.startswith(fl_mistake), last


#: The amended Feature Race, Marco ahead, with Marco's Fastest Lap given as N/A.
RACE_PASTE_MAX_NO_LAP = (
    "1, <@102>, ECH, 1:30:00.000, N/A, N/A\n2, <@101>, ECH, +5.000, 1:21.000, N/A"
)


@pytest.mark.parametrize(
    ("paste", "told"),
    [
        pytest.param(
            f"FL: <@103>\n{RACE_PASTE}",
            ("**`Conor`** is not in the submitted results", "`Conor` not in submitted results"),
            id="not-in-the-paste",
        ),
        pytest.param(
            f"FL: <@{MARCO}>\n{RACE_PASTE_MAX_NO_LAP}",
            ("**`Marco`** has no recorded fastest lap", "`Marco` has no recorded fastest lap"),
            id="no-recorded-lap",
        ),
    ],
)
@pytest.mark.parametrize(("round_format", "named"), ROUND_NAMES)
async def test_a_fastest_lap_override_the_paste_cannot_support_is_refused(
    tmp_path, monkeypatch, paste, told, round_format, named,
):
    """It would award a bonus to somebody who did not set the lap. Alex's amended Feature Race,
    Marco ahead, opens with "FL: <@103>", Conor, a member not in it, or "FL: <@102>", Marco, whose Fastest
    Lap is N/A. Once its turn runs, nothing is written, Liam still ahead; the amendment channel
    is told the reason, and the log channel carries one refusal line in the standard form,
    refused for Alex, giving the override as the reason ([RES-PAS-057, RES-AMD-041]; #769). The
    reason names the session as round 3 names it, "session Race: FL override …" on a normal round
    and "session Feature Race: FL override …" on a sprint round, never the stored code (#720). Both
    the channel and the log line give the driver's name in code. The interaction channel is sent
    one message, ending with the reason the log line gives (#949)."""
    league = await _league(tmp_path, monkeypatch, round_format=round_format)
    known = league.guild.get_member.side_effect
    league.guild.get_member.side_effect = lambda user_id: (
        MagicMock(spec=discord.Member, id=103, display_name="Conor")
        if user_id == 103 else known(user_id)
    )
    in_channel, in_log = told
    await _ask_open(league)

    await _type(league, paste)

    assert await _winner(league) == LIAM
    assert any(f"FL override {in_channel}" in text for text in _texts(league))
    refusals = [line for line in league.bot.log_channel.sent if line.startswith("⛔ ")]
    assert len(refusals) == 1
    assert "refused for `Alex`" in refusals[0]
    assert f"session {named}: FL override {in_log}" in refusals[0]
    assert "FEATURE_RACE" not in refusals[0]
    assert "AMEND_REJECTED" not in league.log()
    assert len(league.bot.interaction_channel.sent) == 1, league.bot.interaction_channel.sent
    assert _told(league).endswith(f" Reason: session {named}: FL override {in_log}"), _told(league)


@pytest.mark.parametrize("session, paste, reason", [
    pytest.param(
        "FEATURE_RACE",
        f"FL: <@{LIAM}>\n{RACE_PASTE}\nFL: <@{MARCO}>",
        "Only one `FL:` line may be given — the first line or the last, not both.",
        id="race-fl-at-both-ends",
    ),
    pytest.param(
        "FEATURE_QUALIFYING",
        f"FL: <@{MARCO}>\n{QUALI_PASTE}",
        "An `FL:` line is only for race sessions; remove it from the qualifying paste.",
        id="fl-line-in-qualifying",
    ),
    pytest.param(
        "FEATURE_RACE",
        f"1, <@{MARCO}>, ECH, 1:30:00.000, 1:20.000, N/A\n"
        f"2, <@{LIAM}>, ECH, +5.000, 1:20.000, N/A",
        f"session Race failed validation: <@{MARCO}> and <@{LIAM}> share the fastest lap, "
        '1:20.000. Add a line "FL: @Driver", the first or the last, saying whose it is.',
        id="fastest-lap-shared-and-no-fl-line",
        marks=pytest.mark.xfail(
            strict=True, reason="#1027: a shared fastest lap with no `FL:` line is not refused",
        ),
    ),
])
async def test_an_amendment_paste_refused_over_its_fl_line_is_rejected(
    tmp_path, monkeypatch, session, paste, reason,
):
    """Alex amends round 3's Feature Race with "FL: <@101>" as its first line and "FL: <@102>"
    as its last, or its Feature Qualifying with "FL: <@102>" as its first line (#758: the line
    is only for race sessions), or its Feature Race with no `FL:` line where Marco and Liam share
    the fastest lap, its only mistake [RES-PAS-052, RES-PAS-054]. Once its turn runs, nothing is
    written, Liam still ahead; the amendment channel is told validation errors were found, the log
    channel gives the reason, both drivers who share the lap named in it, and the amendment is
    ended: its channel deleted and its row closed [RES-AMD-041]."""
    league = await _league(tmp_path, monkeypatch, qualifying=session == "FEATURE_QUALIFYING")
    await _ask_open(league, sessions=(session,))

    await _type(league, paste)

    assert await _winner(league) == LIAM
    assert any("validation errors were found" in text for text in _texts(league))
    assert reason in _plain(league.log())
    assert _deleted(league)
    [row] = await _amendment_rows(league)
    assert row["closed_at"] is not None


@pytest.mark.parametrize(
    "paste, told",
    [
        (
            OUTSIDER_PASTE,
            "Check the log channel for details, then re-run `/results rounds amend`.",
        ),
        (
            f"FL: <@103>\n{RACE_PASTE}",
            "Re-run `/results rounds amend` to try again.",
        ),
    ],
    ids=["validation", "fastest-lap-override"],
)
async def test_a_rejected_paste_says_to_re_run_results_rounds_amend(
    tmp_path, monkeypatch, paste, told,
):
    """The admin is sent back to the command they now type. Alex's paste is refused, by
    validation or by its fastest-lap override; the refusal in the amendment channel ends by
    telling him to re-run `/results rounds amend`."""
    league = await _league(tmp_path, monkeypatch)
    await _ask_open(league)

    await _type(league, paste)

    assert any(text.endswith(told) for text in _texts(league))


# ---------------------------------------------------------------------------
# Cancelling (#439, slice 6b: Cancel Amendment asks `results.amend.cancel` on the league lane)
# ---------------------------------------------------------------------------


def _plain(line: str) -> str:
    """A log channel's line as written: the mentions the router wraps in backticks unwrapped,
    and the rule it closes each entry with dropped."""
    kept = [part for part in line.splitlines() if part.strip("―")]
    return "\n".join(kept).replace("`<@", "<@").replace(">`", ">")


def _cancel_line(league: Any) -> str:
    """The one line in the standard cancel form the log channel holds."""
    [line] = [_plain(line) for line in league.bot.log_channel.sent if line.startswith("↩️ ")]
    return line


async def test_cancelling_writes_nothing_and_tidies_up(tmp_path, monkeypatch, caplog):
    """Alex opens the amendment and, before pasting anything, presses ❌ Cancel Amendment. Once
    the queue runs, nothing is written, Liam still ahead; the amendment channel is deleted; and
    the log channel holds one line in the standard cancel form, naming `/results rounds amend`
    cancelled by Alex, saying beneath it that nothing was written and to re-run the command.
    Alex's reply went with the channel and is never edited, no error logged for it; the
    interaction channel is told round 3 of Pro's amendment is cancelled by Alex, the line ending
    that nothing was written and to re-run `/results rounds amend`."""
    league = await _league(tmp_path, monkeypatch)
    await _ask_open(league)

    press = await _press_cancel(league)
    reply_lost(press)
    with caplog.at_level(logging.INFO):
        await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _winner(league) == LIAM
    assert _deleted(league)
    head, *beneath = _cancel_line(league).splitlines()
    below = "\n".join(beneath)
    assert "/results rounds amend" in head
    assert "cancelled by " in head and f"(<@{MEMBER_ID}>)" in head
    assert "nothing was written" in below.lower()
    assert "Re-run `/results rounds amend` to try again" in below
    assert "AMEND_CANCELLED" not in league.log()
    assert press.edit_original_response.await_count == 0
    assert _reply_errors(caplog) == []
    told = _told(league)
    assert told.startswith(f"↩️ Round 3 (Pro)'s amendment is cancelled by <@{MEMBER_ID}>. "), told
    assert told.endswith(
        "Nothing was written. Re-run `/results rounds amend` to try again."
    ), told


async def test_a_refused_channel_deletion_on_a_cancellation_stops_the_queue(
    tmp_path, monkeypatch,
):
    """Cancel Amendment is the league's change, so a deletion of its channel Discord refuses
    stops the league lane (decision 25), rather than being passed over. Stage one of Alex's
    amendment is recorded, Marco ahead; Discord refuses to delete the amendment channel; Alex
    presses Cancel. Once the queue runs, the round is put back, Liam ahead again, and the league
    lane stands stopped at the deletion, the channel still there."""
    league = await _league(tmp_path, monkeypatch)
    await _ask_open(league)
    await _type(league, RACE_PASTE)
    league.channel(LEAGUE_AMEND_CHANNEL).delete_fails = http_error(
        discord.Forbidden, status=403, text="Missing Permissions"
    )

    await _press_cancel(league)
    await run_queue(league.bot)

    assert await _winner(league) == LIAM
    assert await stopped_job(league.db_path, "league") is not None
    assert not _deleted(league)


async def test_there_is_one_format_and_the_amendment_uses_it(tmp_path, monkeypatch):
    """The retired eight-column format is gone, not merely unused (#345).

    `apply_penalties_on` adds to the stored penalty columns, and the replay re-inserts the driver
    rows at zero before running the round's report and appeal stages over them. A paste that
    also carried the sanctions would have each applied twice — so there is no switch left that
    could ask for it, and the amendment validates exactly as a first submission does: Alex's
    amended Feature Race, in a first submission's six columns, is taken and written.
    """
    import inspect

    from leaguebot.results.services.submission.paste_reading import validate_submission_block

    assert "amend_format" not in inspect.signature(validate_submission_block).parameters

    league = await _league(tmp_path, monkeypatch)
    await _ask_open(league)
    await _type(league, RACE_PASTE)

    assert await stopped_job(league.db_path) is None
    assert await _winner(league) == MARCO


# ---------------------------------------------------------------------------
# An amendment already open, and undoing one after its first stage (#345)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("round_format", "sessions"),
    [
        pytest.param(
            "NORMAL", "— round 3, Race —", id="normal",
        ),
        pytest.param("SPRINT", "— round 3, Feature Race —", id="sprint"),
    ],
)
async def test_a_second_amendment_of_an_open_session_is_refused(
    tmp_path, monkeypatch, round_format, sessions,
):
    """**The record of the first held its snapshot.** Replacing it — which the old
    `INSERT OR REPLACE` did — threw away the only way back to the classification raced, and left
    the first channel's stages live over rows the second was rewriting. Round 3 is already being
    amended in channel 6666, its snapshot held. Alex asks to amend round 3 again: the queue's
    check at the ask refuses him at once, naming <#6666>; once it runs, no channel is created and
    the first amendment's snapshot is untouched.

    The refusal names the open amendment's sessions as its round does (#720): "round 3, Race" on
    a normal round, "round 3, Feature Race" on a sprint round."""
    league = await _league(tmp_path, monkeypatch, round_format=round_format)
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO round_amend_channels (round_id, channel_id, session_types, created_at, "
            "pre_amendment_state) VALUES (?, 6666, '[\"FEATURE_RACE\"]', '2026-02-02T00:00:00', "
            "'{}')",
            (LEAGUE_ROUND_ID,),
        )
        await db.commit()

    interaction = await _ask_open(league)

    assert league.created == []
    assert "<#6666>" in acknowledgement(interaction)
    assert sessions in acknowledgement(interaction)
    [row] = await _amendment_rows(league)
    assert row["pre_amendment_state"] == "{}"


async def test_cancelling_too_late_says_so(tmp_path, monkeypatch):
    """The appeal stage may already have committed it; nothing is undone then. Stage one of Alex's
    amendment is recorded, Marco ahead, and the amendment is then finished and its row closed. Alex
    presses Cancel Amendment: he is told it is too late, and once the queue runs Marco is still
    ahead."""
    league = await _league(tmp_path, monkeypatch)
    await _ask_open(league)
    await _type(league, RACE_PASTE)
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE round_amend_channels SET closed_at = ?, pre_amendment_state = NULL",
            ("2026-10-05T12:10:00+00:00",),
        )
        await db.commit()

    press = await _press_cancel(league)
    await run_queue(league.bot)

    told = "\n".join([acknowledgement(press), updated_reply(press)])
    assert "Too late" in told
    assert await _winner(league) == MARCO


async def _stage_in_hand(db_path, *, stopped: bool) -> None:
    """Round 3's report-stage approval on the change queue: waiting its turn, or stopped at its
    save after a failed try."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, actor_id, what) "
            "VALUES ('results.amendment.reports.approve', ?, ?, 'MEMBER', ?, ?, "
            "'Approve on round 3''s amendment')",
            (f"results.amendment.reports.approve:{ROUND_ID}",
             json.dumps({"round_id": ROUND_ID, "division_id": DIVISION_ID}),
             "RUNNING" if stopped else "QUEUED", MEMBER_ID),
        )
        if stopped:
            await db.execute(
                "INSERT INTO queued_change_steps (change_id, position, name, tries, next_try_at, "
                "failing_since, last_failure) VALUES (?, 0, 'apply', 1, "
                "'2026-02-01T21:01:00+00:00', '2026-02-01T21:00:00+00:00', 'database is locked')",
                (cursor.lastrowid,),
            )
        await db.commit()


@pytest.mark.parametrize(
    "stopped",
    [
        pytest.param(False, id="queued"),
        pytest.param(True, id="stopped"),
    ],
)
async def test_cancelling_while_a_stage_is_being_approved_says_so_and_puts_nothing_back(
    tmp_path, monkeypatch, stopped,
):
    """"Leave it while stuck": while a stage's approval is on the queue, queued or stopped, the
    amendment cannot be cancelled. Stage one of Alex's amendment is recorded, and round 3's
    report-stage approval is then on the queue, waiting or stopped. Alex presses Cancel Amendment:
    he is told the stage is being approved, not that the round is being put back; the amendment's
    snapshot and expiry are as they were and its channel is not deleted."""
    league = await _league(tmp_path, monkeypatch)
    await _ask_open(league)
    await _type(league, RACE_PASTE)
    await _stage_in_hand(league.db_path, stopped=stopped)
    before = {key: row[key] for row in await _amendment_rows(league)
              for key in ("pre_amendment_state", "expires_at")}

    press = await _press_cancel(league)

    told = "\n".join([acknowledgement(press), updated_reply(press)])
    assert "being approved" in told
    assert "putting the round back" not in told.lower()
    after = {key: row[key] for row in await _amendment_rows(league)
             for key in ("pre_amendment_state", "expires_at")}
    assert after == before
    assert not _deleted(league)




# ---------------------------------------------------------------------------
# A stale channel, and one amendment to a division (#345), judged when the change runs
# ---------------------------------------------------------------------------


async def test_a_stale_channel_that_will_not_delete_stops_the_queue_keeping_its_row(
    tmp_path, monkeypatch,
):
    """The row is the only record of that channel: dropping it while the channel stands would leak
    a private channel nothing could find again. An earlier amendment of round 3 has finished, but
    its channel (706) survived with its row, and Discord refuses to delete it. Alex amends round 3
    again: once the queue runs, the league lane stands stopped at the stale channel's deletion, no
    new channel is created, and the stale channel's row is still there."""
    league = await _league(tmp_path, monkeypatch)
    stale = channel(STALE_CHANNEL, league.events)
    stale.delete_fails = http_error(discord.Forbidden, status=403, text="Missing Permissions")
    league.channels[STALE_CHANNEL] = stale
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO round_amend_channels (round_id, channel_id, session_types, created_at, "
            "started_by, closed_at) VALUES (?, ?, '[\"FEATURE_RACE\"]', "
            "'2026-10-05T11:00:00+00:00', 77, '2026-10-05T11:10:00+00:00')",
            (ROUND_ID, STALE_CHANNEL),
        )
        await db.commit()

    await _ask_open(league)

    assert await stopped_job(league.db_path, "league") is not None
    assert league.created == []
    assert [row["channel_id"] for row in await _amendment_rows(league)] == [STALE_CHANNEL]


async def _open_elsewhere(league: Any, *, division_id: int) -> None:
    """An amendment of another round stands open in channel 5151: of round 4 (Spa) of Pro, or,
    with another *division_id*, of a round of that division."""
    round_id = LATER_ROUND_ID
    async with get_connection(league.db_path) as db:
        if division_id != DIVISION_ID:
            round_id = 99
            await db.execute(
                "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
                "VALUES (?, 1, 'Other', 2, 556)",
                (division_id,),
            )
            await db.execute(
                "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, status) "
                "VALUES (?, ?, 5, '2026-03-01T18:00:00+00:00', 'NORMAL', 'FINAL')",
                (round_id, division_id),
            )
        await db.execute(
            "INSERT INTO round_amend_channels (round_id, channel_id, session_types, created_at) "
            "VALUES (?, 5151, '[\"FEATURE_RACE\"]', '2026-10-05T11:00:00+00:00')",
            (round_id,),
        )
        await db.commit()


async def test_an_amendment_open_in_another_division_is_no_obstacle(tmp_path, monkeypatch):
    """A round of another division is being amended in channel 5151. Alex asks to amend round 3 of
    Pro: once the queue runs, its amendment channel is created and recorded as usual."""
    league = await _league(tmp_path, monkeypatch)
    await _open_elsewhere(league, division_id=99)

    await _ask_open(league)

    assert await stopped_job(league.db_path) is None
    assert league.created == [LEAGUE_AMEND_CHANNEL]
    [row] = await _amendment_rows(league)
    assert row["channel_id"] == LEAGUE_AMEND_CHANNEL


AMEND_REFUSALS = [
    pytest.param("module-off", "not enabled", id="module-off"),
    pytest.param("not-final", "FINAL", id="round-not-final"),
    pytest.param("no-results", "No results found", id="no-results"),
    pytest.param(
        "session-missing", "No Race session found", id="session-missing",
    ),
    pytest.param(
        "session-missing-sprint", "No Feature Race session found", id="session-missing-sprint",
    ),
    pytest.param("open-elsewhere", "<#5151>", id="open-elsewhere-in-the-division"),
]


@pytest.mark.parametrize("case, said", AMEND_REFUSALS)
async def test_every_results_rounds_amend_refusal_reaches_the_log_channel(
    tmp_path, monkeypatch, case, said,
):
    """Each refusal of `/results rounds amend`'s check is told to Alex and writes exactly one line
    in the standard refusal form, its detail as the reason: the results module off; round 3 not
    FINAL; round 3 with no results standing; round 3 with no Feature Race; or round 4 of Pro already
    being amended in channel 5151. No channel is created and round 3 has no amendment.

    The missing session is named as round 3 names it (#720): "No Race session found" on a normal
    round, "No Feature Race session found" on a sprint round, never the stored code.
    `AMEND_REJECTED` and `AMEND_REFUSED` are gone. **The last stage reposts the whole division from
    the database**, so a second amendment open beside another would have its unapproved
    classification published by the first: the division's open amendment refuses Alex's."""
    league = await _league(tmp_path, monkeypatch)
    if case == "module-off":
        answer_switch(league.bot.module_service, "results", False)
    elif case == "open-elsewhere":
        await _open_elsewhere(league, division_id=DIVISION_ID)
    else:
        sql = {
            "not-final": "UPDATE rounds SET status = 'AWAITING_REPORT_VERDICTS' WHERE id = ?",
            "no-results": "UPDATE session_results SET status = 'SUPERSEDED' WHERE round_id = ?",
            "session-missing":
                "UPDATE session_results SET session_type = 'SPRINT_RACE' WHERE round_id = ?",
            "session-missing-sprint":
                "UPDATE session_results SET session_type = 'SPRINT_RACE' WHERE round_id = ?",
        }[case]
        async with get_connection(league.db_path) as db:
            await db.execute(sql, (ROUND_ID,))
            if case == "session-missing-sprint":
                await db.execute("UPDATE rounds SET format = 'SPRINT' WHERE id = ?", (ROUND_ID,))
            await db.commit()

    interaction = await _ask_open(league)

    told = "\n".join([acknowledgement(interaction), updated_reply(interaction)])
    assert said in told
    assert league.created == []
    assert await _amendment_rows(league) == []
    [line] = [line for line in league.bot.log_channel.sent if line.startswith("⛔ ")]
    assert "/results rounds amend" in line
    assert "refused for `Alex`" in line
    assert "AMEND_REJECTED" not in line and "AMEND_REFUSED" not in line


# ---------------------------------------------------------------------------
# Several sessions in one amendment (#345, decided 2026-09-21)
# ---------------------------------------------------------------------------


async def test_the_chosen_sessions_are_pasted_in_turn_and_written_together(tmp_path, monkeypatch):
    """A round's reports and appeals are reviewed together, so the sessions being corrected are
    re-entered one after another, in running order whatever order they were ticked in, and written
    in one go once every paste is in. Alex amends round 3's Feature Race and Qualifying, ticked in
    that order. Once the queue runs, the amendment records them Qualifying first, and the first
    prompt asks for the Qualifying. After his Qualifying paste nothing is written, Liam still
    ahead, and the Feature Race is asked for, as the normal round names it, "**Race**" (#720);
    after his Feature Race paste, Marco is ahead."""
    league = await _league(tmp_path, monkeypatch, qualifying=True)

    await _ask_open(league, sessions=("FEATURE_RACE", "FEATURE_QUALIFYING"))

    [row] = await _amendment_rows(league)
    assert json.loads(row["session_types"]) == ["FEATURE_QUALIFYING", "FEATURE_RACE"]
    assert "Qualifying" in _texts(league)[-1]

    await _type(league, QUALI_PASTE)

    assert await _winner(league) == LIAM
    assert await _drafts(league) == ["FEATURE_QUALIFYING"]
    assert _texts(league)[-1].startswith("**Race** — "), _texts(league)[-1]

    await _type(league, RACE_PASTE)

    assert await stopped_job(league.db_path) is None
    assert await _winner(league) == MARCO


#: Liam has moved to team 3002 (IND) since round 3, which his round-3 rows still give as 3001.
_LIAM_MOVED = DivisionValidationData(
    division_driver_ids={LIAM, MARCO}, team_of_role={}, reserve_team_role_id=None,
    driver_team_map={LIAM: 3002, MARCO: 3001}, reserve_driver_ids=set(),
    team_names={3001: "Team 3001", 3002: "Team 3002"},
    team_of_shorthand={"ech": 3001, "ind": 3002},
)


async def _liam_moved(league: Any, monkeypatch: Any) -> None:
    async with get_connection(league.db_path) as db:
        await seed_team_instances(db, DIVISION_ID, 3002)
        await db.commit()
    monkeypatch.setattr(
        paste_reading, "_build_division_validation_data",
        AsyncMock(return_value=_LIAM_MOVED),
    )


async def test_a_later_paste_is_checked_against_the_earlier_one_not_the_old_rows(
    tmp_path, monkeypatch,
):
    """**A correction must not be held against the classification it corrects.** A driver's team
    must agree across the round's sessions; where both are being replaced, the second paste is
    checked against the first one's, and neither against their old rows. Alex amends round 3's
    Qualifying and Feature Race, both pasted with Liam at IND, where round 3's rows still have him
    at ECH. Both are taken: once the queue runs, the amendment is recorded, Marco ahead, and nothing
    is refused."""
    league = await _league(tmp_path, monkeypatch, qualifying=True)
    await _liam_moved(league, monkeypatch)
    await _ask_open(league, sessions=("FEATURE_QUALIFYING", "FEATURE_RACE"))

    await _type(league, QUALI_PASTE.replace("<@101>, ECH", "<@101>, IND"))
    await _type(league, RACE_PASTE.replace("<@101>, ECH", "<@101>, IND"))

    assert await stopped_job(league.db_path) is None
    assert not _deleted(league)
    assert await _winner(league) == MARCO
    assert not [line for line in league.bot.log_channel.sent if line.startswith("⛔ ")]


@pytest.mark.parametrize(("round_format", "recorded_in"), [
    pytest.param(
        "NORMAL", "Qualifying", id="normal",
    ),
    pytest.param("SPRINT", "Feature Qualifying", id="sprint"),
])
async def test_a_later_paste_disagreeing_with_the_earlier_one_ends_the_amendment(
    tmp_path, monkeypatch, round_format, recorded_in,
):
    """The other half of the same rule. Alex's amended Qualifying has Liam at IND; his Feature
    Race paste has Liam at ECH, as round 3's old rows do. The Feature Race is checked against the
    Qualifying just pasted, so it is refused: the whole amendment ends [RES-AMD-041], nothing
    written, Liam still ahead, the drafts dropped and the channel deleted. The refusal, in the
    log channel, names the qualifying as the round does (#720): "in Qualifying of this round" on
    a normal round, "in Feature Qualifying" on a sprint round."""
    league = await _league(tmp_path, monkeypatch, qualifying=True, round_format=round_format)
    await _liam_moved(league, monkeypatch)
    await _ask_open(league, sessions=("FEATURE_QUALIFYING", "FEATURE_RACE"))

    await _type(league, QUALI_PASTE.replace("<@101>, ECH", "<@101>, IND"))
    await _type(league, RACE_PASTE)

    assert await _winner(league) == LIAM
    assert await _drafts(league) == []
    assert _deleted(league)
    refusal = (
        f"Row 2: driver `<@{LIAM}>` was recorded under **Team 3002** in {recorded_in} of this "
        "round, but is submitted here as ECH."
    )
    lines = [str(line) for line in league.bot.log_channel.sent]
    assert any(refusal in line for line in lines), lines


# ---------------------------------------------------------------------------
# The command's own presses are recorded (#482), through the command as it stands under #439's
# slice 6b: the session picker stays the command's, before it asks the queue
# ---------------------------------------------------------------------------


def _log_lines(bot: Any) -> list[str]:
    return [str(line) for line in bot.log_channel.sent]


def _picker_press(bot: Any) -> Any:
    """Manager's press on the session picker (member 77)."""
    return member_interaction(bot, user=member(77, "Manager", "Manager#0001"))


async def _left_at_the_picker(tmp_path: Any, *, lapse: bool) -> tuple[str, Any, Any]:
    """Manager runs `/results rounds amend` of round 3 of Pro naming no session, and at the session
    picker either presses its Cancel (*lapse* False) or leaves it five minutes (*lapse* True).
    Gives the database, the cog and the command's interaction."""
    db_path = await _command_db(tmp_path, name="amend_picker_" + ("lapse" if lapse else "cancel"))
    cog = await _command_cog(db_path)
    interaction = _command_interaction(cog)
    await _at_the_picker(cog, interaction, act="lapse" if lapse else "cancel")
    return db_path, cog, interaction


def _one_line(bot: Any, mark: str) -> tuple[str, str]:
    """The one log line starting with *mark*, as its head and what stands beneath it."""
    [line] = [text for text in _log_lines(bot) if text.startswith(mark)]
    head, *beneath = line.splitlines()
    return head, "\n".join(beneath)


async def _nothing_opened(db_path: str) -> bool:
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM round_amend_channels")
        rows = (await cursor.fetchone())[0]
    asked = [row for row in await change_rows(db_path) if row["kind"] == OPEN]
    return rows == 0 and asked == []


async def test_cancelling_the_session_picker_is_recorded(tmp_path):
    """Manager runs `/results rounds amend` of round 3 of Pro without naming a session and presses
    Cancel on the session picker: one cancel line naming them, with beneath it that nothing was
    amended from this choice and the command to run again if it is still needed (#979), and no lapse line; no amendment is asked of the queue,
    none recorded and no channel created."""
    db_path, cog, interaction = await _left_at_the_picker(tmp_path, lapse=False)

    head, below = _one_line(cog.bot, "↩️ ")
    assert "/results rounds amend" in head
    assert "cancelled by `Manager` (`<@77>`)" in head
    assert below.splitlines()[0] == f"  {NOT_AMENDED}"
    assert not any(text.startswith("⌛ ") for text in _log_lines(cog.bot))
    interaction.guild.create_text_channel.assert_not_awaited()
    assert await _nothing_opened(db_path)


async def test_a_session_picker_left_to_lapse_is_recorded_and_answered_as_a_lapse(tmp_path):
    """Manager runs `/results rounds amend` of round 3 of Pro without naming a session and leaves
    the session picker five minutes: the picker itself reads "⌛ The choice of sessions lapsed.
    Nothing was amended from it. Run `/results rounds amend` again if it is still needed.", its
    buttons gone and no separate message sent (#750), and one lapse line names them as its starter,
    saying beneath that nothing was amended from this choice and the same next step (#979); no cancel line; no amendment is asked of the queue or recorded
    and no channel row made; and the picker noted itself open on the queue once, naming Manager
    and the picker as its lapse line does, so that a stop while it stood would have the next start
    record the same lapse, "It lapsed when the bot stopped." beneath (#750)."""
    db_path, cog, interaction = await _left_at_the_picker(tmp_path, lapse=True)

    head, below = _one_line(cog.bot, "⌛ ")
    assert "/results rounds amend" in head
    assert "lapsed unconfirmed (started by `Manager` (`<@77>`))" in head
    assert below.splitlines()[0] == f"  {NOT_AMENDED}"
    message = interaction.followup.send.return_value
    assert panel_closings(message.edit) == [LAPSED]
    assert interaction.followup.send.await_count == 1, "a separate message was sent"
    assert not any(text.startswith("↩️ ") for text in _log_lines(cog.bot))
    assert await _nothing_opened(db_path)
    # The line as the router writes it, its mention wrapped in backticks and a rule beneath.
    lapse = "\n".join(
        part for part in f"{head}\n{below}".splitlines() if part.strip("―")
    ).replace("`<@77>`", "<@77>")
    assert lapses_at_next_start(await change_rows(db_path)) == [
        f"{lapse}\n  It lapsed when the bot stopped."
    ]


async def _continue_with_nothing_ticked(tmp_path: Any) -> tuple[Any, Any]:
    """Round 3 of Pro has a Feature Qualifying and a Feature Race. Manager runs
    `/results rounds amend` naming no session and presses Continue on the picker before ticking
    any; the picker is then cancelled. Gives the bot and the press."""
    from leaguebot.results.cogs.rounds_commands import _AmendSessionsView

    db_path = await _command_db(
        tmp_path, name="amend_press_continue",
        sessions=(("FEATURE_RACE", "ACTIVE"), ("FEATURE_QUALIFYING", "ACTIVE")),
    )
    cog = await _command_cog(db_path)
    interaction = _command_interaction(cog)
    pressed: dict[str, Any] = {}

    async def _send(*_args: Any, **kwargs: Any) -> Any:
        view = kwargs.get("view")
        if isinstance(view, _AmendSessionsView) and "press" not in pressed:
            press = _picker_press(cog.bot)
            [go] = [item for item in view.children if getattr(item, "label", None) == "Continue"]
            await go.callback(press)
            pressed["press"] = press
            view.cancelled = True
            view.wait = AsyncMock(return_value=False)
        return MagicMock()

    interaction.followup.send = AsyncMock(side_effect=_send)
    await _command(cog, interaction, session=None)
    return cog.bot, pressed["press"]


async def _cancel_by_a_non_manager(tmp_path: Any, monkeypatch: Any) -> tuple[Any, Any]:
    """Alex's amendment of round 3 is opened on the queue; Driver (member 88), who neither opened
    it nor holds the league manager tier, presses Cancel Amendment on its opening. Gives the bot
    and the press."""
    league = await _league(tmp_path, monkeypatch)
    await _ask_open(league)
    [opening] = [message for message in league.channel(LEAGUE_AMEND_CHANNEL).messages.values()
                 if "Amend Results — Round 3" in str(message.content)]
    [button] = [item for item in opening.view.children
                if "Cancel" in str(getattr(item, "label", ""))]
    press = member_interaction(
        league.bot, user=tier_member(None, member_id=88, display_name="Driver", name="Driver#0001"),
    )
    press.guild = league.guild
    press.channel_id = LEAGUE_AMEND_CHANNEL
    press.message = opening
    await button.callback(press)
    await run_queue(league.bot)
    assert await _amendment_rows(league), "the refused press ended the amendment"
    return league.bot, press


@pytest.mark.parametrize(
    "case, reply, who",
    [
        pytest.param(
            "continue-with-no-session-chosen", "Choose at least one session first.",
            "`Manager` (`<@77>`)", id="continue-with-no-session-chosen",
        ),
        pytest.param(
            "cancel-by-a-non-manager", "⛔ Only league managers can cancel.",
            "`Driver` (`<@88>`)", id="cancel-by-a-non-manager",
        ),
    ],
)
async def test_every_refused_press_of_results_rounds_amend_is_recorded(
    tmp_path, monkeypatch, case, reply, who,
):
    """Manager presses Continue on the session picker with no session ticked, or Driver, who is not
    a league manager, presses Cancel Amendment on an amendment the queue has opened: each is
    answered privately as today, and one line records the refusal, naming the button, the
    amendment, the presser and the reason; the amendment stands."""
    if case == "continue-with-no-session-chosen":
        bot, press = await _continue_with_nothing_ticked(tmp_path)
    else:
        bot, press = await _cancel_by_a_non_manager(tmp_path, monkeypatch)

    press.response.send_message.assert_awaited_once_with(reply, ephemeral=True)
    [line] = [text.splitlines()[0] for text in _log_lines(bot) if text.startswith("⛔ ")]
    assert line.endswith(f" refused for {who} — {reply.removeprefix('⛔ ')}")
    if case == "cancel-by-a-non-manager":
        assert line.startswith(
            "⛔ the “Cancel Amendment” button of `/results rounds amend` of round 3 (Pro)"
        )
    else:
        assert "Continue" in line and "`/results rounds amend`" in line


async def test_a_replaced_session_picker_starts_no_amendment_even_with_sessions_ticked(tmp_path):
    """Manager runs `/results rounds amend` of round 3 of Pro naming no session, and ticks the
    race at the session picker without pressing Continue; then Sam runs the command. Manager's
    picker closes in place saying a newer confirmation has replaced it, and its command ends
    there: no amendment is asked of the queue for the session ticked. Sam's picker stays live
    (#922)."""
    from tests.support.change_queue import another_manager, assert_only_the_newer_stands

    db_path = await _command_db(tmp_path, name="amend_picker_again")
    cog = await _command_cog(db_path)
    ran = [_command_interaction(cog), _command_interaction(cog)]
    ran[1].user = another_manager()
    messages, commands = [MagicMock(edit=AsyncMock()) for _ in ran], []
    try:
        for interaction, message in zip(ran, messages):
            interaction.followup.send = AsyncMock(return_value=message)
            commands.append(asyncio.create_task(_command(cog, interaction, session=None)))
            for _ in range(200):
                if interaction.followup.send.await_args is not None:
                    break
                await asyncio.sleep(0.01)
            await settle_background()
            interaction.followup.send.await_args.kwargs["view"].selected = ["FEATURE_RACE"]
        older, newer = (i.followup.send.await_args.kwargs["view"] for i in ran)
        await settle_background()

        assert_only_the_newer_stands(older, newer, messages[0].edit)
        await asyncio.wait_for(commands[0], 5)
        assert await _nothing_opened(db_path)
    finally:
        for command in commands:
            command.cancel()
        await asyncio.gather(*commands, return_exceptions=True)
