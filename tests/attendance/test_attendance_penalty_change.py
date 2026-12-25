"""A penalty changed while a season is ongoing applies to the whole season (#285).

`/attendance config no-rsvp-penalty`, `absent-penalty` and `no-show-penalty` set the points a
round's attendance gives. Changed while the season is ongoing, the new value used to reach only
the rounds approved after it, leaving every earlier round, and every total, at the old value.
The owner's rule (2026-11-13): such a change applies to the whole season exactly as
`/attendance sync` would. In the setting's own save, every approved round of every division of
the season is recalculated at the new value; each division recalculated has its sheet reposted
against its latest approved round, and the sanctions that latest round then owes are applied and
announced, as later jobs of the setting's change. The change is refused, with nothing changed,
wherever the sync of an affected division would be (an amendment open there, a channel the
recalculation posts to unreachable). A value already held, a season not ongoing or one with no
approved round, saves the value alone, as before.

Each test runs the command as a manager types it, on the league of `test_attendance_sync_change`
(Division 1 of season 1, ongoing, its full-time driver, profile 101, a test driver seated in
Alpha, accepting each approved round and racing none), with the real queue and "now" pinned.
"""
from __future__ import annotations

import dataclasses
import sqlite3
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.attendance.cogs.attendance_cog import AttendanceCog
from leaguebot.attendance.services.settings.attendance_settings import PENALTY_COLUMNS
from leaguebot.attendance.services.settings.penalty_recalculation import CHECK_CAPACITY
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.services.posting.open_confirmations import END as CONFIRMATION_END
from leaguebot.framework.services.posting.open_confirmations import OPEN as CONFIRMATION_OPEN
from tests.attendance.test_attendance_sync_change import (
    DIVISION_ID,
    ATTENDANCE_CHANNEL,
    DRIVER_PROFILE,
    MANAGER_ID,
    OTHER_ATTENDANCE_CHANNEL,
    OTHER_DIVISION,
    OTHER_LINEUP_CHANNEL,
    OTHER_TEAM,
    SEASON_ID,
    VERDICTS_CHANNEL,
    _amend_round_1,
    _attendance,
    _League,
    _league,
    _lose_the_attendance_channel,
    _seated,
    record_banners,
)
from tests.support.change_queue import (
    change_rows,
    discard_job,
    http_error,
    lapses_at_next_start,
    member,
    member_interaction,
    panel_closings,
    register,
    restart_queue,
    retry_job,
    run_queue,
    settle_background,
    stopped_job,
    text_channel,
    tier_member,
)
from tests.support.settings_league import audit_rows, last_said
from tests.support.settings_league import interaction as member_asks
from tests.support.switches import answer_switch
from tests.support.undecorate import undecorate

#: The manager asking, as a log line names them, the mention wrapped so it notifies nobody.
NAMED = f"`Manager` (`<@{MANAGER_ID}>`)"

#: Division 2's one round, approved: its id, as its number is 1.
OTHER_ROUND = 201

#: The heading over round 2's sanctions in Division 1's verdicts channel, images being off.
ROUND_2_HEADING = "**Season 1 Division 1 Round 2**"


async def _ask_penalty(league: _League, command: str, value: int, *, run: bool = True) -> Any:
    """Manager 77 runs `/attendance config <command> <value>`, then the queue is run unless *run*
    is False. Where the command answers with its private panel, as it does whenever the change
    would recalculate the season (#722), manager 77 presses its act button first, and the notes the
    panel makes of itself in the background are let finish. Returned is the interaction the
    change was asked through, the press's where there was a panel and the command's otherwise,
    its `panel` the panel's view, or None where there was none. That the panel is shown, and
    what it says, is pinned by the panel's own tests below."""
    cog = AttendanceCog.__new__(AttendanceCog)
    cog.bot = league.bot
    interaction = member_asks(
        league.bot, f"attendance config {command}",
        user=member(MANAGER_ID, "Manager", "Manager#0001"),
    )
    interaction.guild = league.guild
    method = "config_" + command.replace("-", "_")
    await undecorate(getattr(AttendanceCog, method))(cog, interaction, value)
    panel = _panel_of(interaction)
    asked = interaction
    if panel is not None:
        asked = _manager_press(league)
        await _act(panel).callback(asked)
        await settle_background()
    asked.panel = panel
    if run:
        await run_queue(league.bot)
    return asked


def _panel_of(interaction: Any) -> Any:
    """The view of the private panel *interaction* was answered with, or None where it was
    answered without one."""
    sent = (interaction.response.send_message.await_args_list
            + interaction.followup.send.await_args_list)
    return next((call.kwargs["view"] for call in sent if call.kwargs.get("view") is not None), None)


def _panel_call(interaction: Any) -> Any:
    """The call that sent *interaction*'s private panel."""
    sent = (interaction.response.send_message.await_args_list
            + interaction.followup.send.await_args_list)
    return next(call for call in sent if call.kwargs.get("view") is not None)


def _act(view: Any) -> Any:
    """The panel's act button, whatever it is labelled: the first of its two, "Keep it" the
    second."""
    return view.children[0]


def _manager_press(league: _League) -> Any:
    """Manager 77 pressing a button of a panel: an interaction of its own."""
    press = member_asks(league.bot, user=member(MANAGER_ID, "Manager", "Manager#0001"))
    press.guild = league.guild
    return press


async def _sync_in(league: _League, division: str, round_number: int) -> None:
    """Manager 77 runs `/attendance sync division:<division> round:<round_number>`; the queue is
    not run."""
    cog = AttendanceCog.__new__(AttendanceCog)
    cog.bot = league.bot
    interaction = member_interaction(
        league.bot,
        user=tier_member("manager", member_id=MANAGER_ID, display_name="Manager",
                         name="Manager#0001"),
    )
    interaction.guild = league.guild
    interaction.command = AttendanceCog.sync
    await undecorate(AttendanceCog.sync)(cog, interaction, division, round_number)


async def _penalty(db_path: str, column: str) -> int:
    async with get_connection(db_path) as db:
        cursor = await db.execute(f"SELECT {column} FROM attendance_config")  # noqa: S608
        return int((await cursor.fetchone())[0])


async def _rows(db_path: str) -> list[tuple[int, int, int | None, int | None, int | None]]:
    """Every attendance row of the driver: the round, the division, whether they attended, the
    points given and the total after the round, by round."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT round_id, division_id, attended, points_awarded, total_points_after "
            "FROM driver_round_attendance WHERE driver_profile_id = ? ORDER BY round_id",
            (DRIVER_PROFILE,),
        )
        return [tuple(row) for row in await cursor.fetchall()]


def _setting_lines(league: _League, command: str) -> list[str]:
    """Every line of the log channel's that records the setting *command*."""
    return [line for line in league.log_lines() if f"| /attendance config {command} |" in line]


async def _second_division(league: _League) -> None:
    """Division 2 of the season: its own Alpha, where the driver also holds a confirmed seat, its
    lineup and attendance channels, its round 1 (id 201) approved, the driver having accepted it
    and not raced, and its round 2 (id 202) still to run, so that round 1 is not the division's
    last round, where no sanction applies (#722)."""
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id, "
            "lineup_channel_id) VALUES (?, ?, 'Division 2', 2, 556, ?)",
            (OTHER_DIVISION, SEASON_ID, OTHER_LINEUP_CHANNEL),
        )
        await db.execute(
            "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, "
            "is_reserve) VALUES (?, ?, 'Alpha', 'Alpha', 2, 0)",
            (OTHER_TEAM, OTHER_DIVISION),
        )
        await db.execute(
            "INSERT INTO team_seats (id, team_instance_id, seat_number, driver_profile_id) "
            "VALUES (30, ?, 1, ?)",
            (OTHER_TEAM, DRIVER_PROFILE),
        )
        await db.execute(
            "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
            "team_seat_id, committed) VALUES (?, ?, ?, 30, 1)",
            (DRIVER_PROFILE, SEASON_ID, OTHER_DIVISION),
        )
        await db.execute(
            "INSERT INTO attendance_division_config (division_id, attendance_channel_id) "
            "VALUES (?, ?)",
            (OTHER_DIVISION, str(OTHER_ATTENDANCE_CHANNEL)),
        )
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at, status) VALUES (?, ?, 1, 'NORMAL', 'Monza', "
            "'2026-09-01T18:00:00+00:00', 'FINAL')",
            (OTHER_ROUND, OTHER_DIVISION),
        )
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at, status) VALUES (?, ?, 2, 'NORMAL', 'Monza', "
            "'2026-09-15T18:00:00+00:00', 'NOT_RUN')",
            (OTHER_ROUND + 1, OTHER_DIVISION),
        )
        await db.execute(
            "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
            "rsvp_status, seat_kind) VALUES (?, ?, ?, 'ACCEPTED', 'FULL_TIME')",
            (OTHER_ROUND, OTHER_DIVISION, DRIVER_PROFILE),
        )
        await db.commit()
    for channel_id in (OTHER_LINEUP_CHANNEL, OTHER_ATTENDANCE_CHANNEL):
        league.channels[channel_id] = text_channel(channel_id)
        league.channels[channel_id].guild = league.guild


async def _two_divisions(tmp_path: Any, *, rsvp: str = "ACCEPTED") -> _League:
    """Division 1's rounds 1 (final) and 2 (awaiting its appeals' verdicts), both approved, and
    round 3 not yet run; Division 2's round 1 final. The driver answered every approved round
    *rsvp* and raced none, and none has been recalculated. Every penalty is 1 point; auto-sack and
    auto-reserve are off."""
    league = await _league(
        tmp_path, rounds={1: "FINAL", 2: "AWAITING_APPEAL_VERDICTS", 3: "NOT_RUN"},
        no_show_penalty=1, autosack=None,
    )
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
            "rsvp_status, seat_kind) VALUES (2, ?, ?, 'ACCEPTED', 'FULL_TIME')",
            (DIVISION_ID, DRIVER_PROFILE),
        )
        await db.commit()
    await _second_division(league)
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE driver_round_attendance SET rsvp_status = ?", (rsvp,))
        await db.commit()
    return league


#: Each penalty, the answer the driver gave every round, and the points each round then gives
#: once the penalty is 2: a no-show for an accepted round not raced, the absent penalty for a
#: declined one, and the no-RSVP penalty stacked with the absent penalty (1) for no answer.
PENALTIES = [
    ("no-show-penalty", "no_show_penalty", "ACCEPTED", 2),
    ("absent-penalty", "absent_penalty", "DECLINED", 2),
    ("no-rsvp-penalty", "no_rsvp_penalty", "NO_RSVP", 3),
]


@pytest.mark.parametrize("command,column,rsvp,per_round", PENALTIES,
                         ids=[case[0] for case in PENALTIES])
async def test_a_penalty_changed_mid_season_recalculates_every_approved_round_as_a_sync_would(
    tmp_path, command, column, rsvp, per_round,
):
    """Season 1 is ongoing. Division 1's rounds 1 (final) and 2 (awaiting its appeals' verdicts)
    are approved and round 3 is not yet run; Division 2's round 1 is final. The driver, seated in
    both divisions, answered every approved round *rsvp* and raced none; every penalty is 1 point
    and no round has been recalculated. Manager 77 runs `/attendance config <command> 2`, is
    answered with the private penalty panel, whichever of the three commands it is,
    presses its act button, and the queue is run. The penalty is 2; every approved round of both divisions is recalculated at it,
    the driver marked absent and given *per_round* points a round, and the totals carried
    (Division 1: *per_round* then twice it; Division 2: *per_round*); round 3 gains no row. Then
    `/attendance sync` from round 1 of each division is run: it changes none of those figures,
    being what the penalty's change already gave."""
    league = await _two_divisions(tmp_path, rsvp=rsvp)

    asked = await _ask_penalty(league, command, 2)

    assert asked.panel is not None, f"/attendance config {command} did not ask first"
    assert await stopped_job(league.db_path) is None
    assert await _penalty(league.db_path, column) == 2
    recalculated = await _rows(league.db_path)
    assert recalculated == [
        (1, DIVISION_ID, 0, per_round, per_round),
        (2, DIVISION_ID, 0, per_round, 2 * per_round),
        (OTHER_ROUND, OTHER_DIVISION, 0, per_round, per_round),
    ]

    await _sync_in(league, "Division 1", 1)
    await _sync_in(league, "Division 2", 1)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _rows(league.db_path) == recalculated


async def test_each_division_recalculated_has_its_sheet_reposted_and_the_reply_names_them(
    tmp_path,
):
    """As above, the no-show penalty raised from 1 to 2. Each division's attendance channel is
    sent one sheet, against its latest approved round: Division 1's gives the driver 4 attendance
    points, Division 2's 2. The manager's reply opens with the reply the command always gave and
    goes on to say the season's attendance was recalculated, naming both divisions; the setting's
    one Success line in the log channel carries the value and the one it replaced, and says the
    same."""
    league = await _two_divisions(tmp_path)

    interaction = await _ask_penalty(league, "no-show-penalty", 2)

    assert await stopped_job(league.db_path) is None
    [sheet] = league.sheets()
    assert "4 attendance points" in sheet
    [other_sheet] = league.channels[OTHER_ATTENDANCE_CHANNEL].sent
    assert "2 attendance points" in other_sheet
    assert "4 attendance points" not in other_sheet
    reply = last_said(interaction)
    told = "✅ No-show penalty set to **2** point(s)."
    assert reply.startswith(told)
    rest = reply[len(told):]
    assert "recalculated" in rest
    assert "Division 1" in rest and "Division 2" in rest
    [line] = _setting_lines(league, "no-show-penalty")
    assert f"{NAMED} | /attendance config no-show-penalty | Success" in line
    assert "no-show penalty: 2 point(s) (was 1 point(s))" in line
    assert "recalculated" in line
    assert "Division 1" in line and "Division 2" in line


#: The detail of the one render notice the division's attendance sheet below is drawn with.
SHEET_NOTICE = "no `team_badge` image for “Alpha”"


@pytest.mark.parametrize("refused", [
    pytest.param(False, id="first try"),
    pytest.param(True, id="retried as text"),
])
async def test_a_penalty_change_s_reply_names_the_sheet_drawn_with_notices(tmp_path, refused):
    """Division 1's round 1 is final, the driver accepted it and raced none, the no-show penalty
    is 1, and the image module is on with the attendance graphic switched on. The division's
    attendance sheet is drawn with one notice, a team badge falling back. Manager 77 runs
    `/attendance config no-show-penalty 2` and the queue is run. Either the sheet posts at the
    first try, or (*refused*) Discord refuses the picture, the queue stops at the sheet, and a
    Retry posts it as text. The notice reaches the log channel once, in a block opening with the
    manager and the command. The reply says the penalty was set and the season recalculated, and
    ends in one "Image notices" section listing the sheet under the name its log line gives it,
    linked to the log message holding it, and the notice beneath, once (image spec, Errors and
    the rejection of input, #550; issue #671)."""
    from leaguebot.image.models.image_module import RenderNotice, RenderOutcome
    from leaguebot.image.services.aspects.image_attendance_post import (
        ATTENDANCE_ASPECT,
        ATTENDANCE_TEMPLATE_KEY,
    )

    league = await _league(tmp_path, no_show_penalty=1, autosack=None)
    answer_switch(league.bot.module_service, "images", True)
    league.bot.image_config_service.get_toggles = AsyncMock(
        return_value={ATTENDANCE_ASPECT: True}
    )
    league.bot.image_validity_service.template_reports = AsyncMock(
        return_value={ATTENDANCE_TEMPLATE_KEY: MagicMock(valid=True)}
    )
    sheet = tmp_path / "sheet.png"

    async def _draw(image_type: str, *_args: Any, **_kwargs: Any) -> Any:
        sheet.write_bytes(b"\x89PNG")
        notices = [RenderNotice(
            image_type=ATTENDANCE_TEMPLATE_KEY, notice_kind="ASSET_FALLBACK_USED",
            detail=SHEET_NOTICE, field_id="team_badge",
        )] if image_type == ATTENDANCE_TEMPLATE_KEY else []
        return RenderOutcome(png_paths=[sheet], notices=notices)

    league.bot.image_render_service.render = AsyncMock(side_effect=_draw)
    channel = league.channels[ATTENDANCE_CHANNEL]
    post = channel.send.side_effect
    refusing = [refused]

    async def _refuse_a_picture(content: str = "", **kwargs: Any) -> Any:
        if refusing[0] and kwargs.get("file") is not None:
            raise http_error(discord.Forbidden, status=403, text="Missing Access")
        return await post(content, **kwargs)

    channel.send.side_effect = _refuse_a_picture

    asked = await _ask_penalty(league, "no-show-penalty", 2)
    if refused:
        assert await stopped_job(league.db_path) is not None
        refusing[0] = False
        await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    told = last_said(asked)
    assert told.startswith("✅ No-show penalty set to **2** point(s)."), told
    assert told.count("⚠️ **Image notices**") == 1, told
    assert "\n\n⚠️ **Image notices**\n" in told, told
    log = league.log_lines()
    held = [(n, line) for n, line in enumerate(log, 1) if SHEET_NOTICE in line]
    assert len(held) == 1, log
    [(n, line)] = held
    opening = f"{NAMED} | `/attendance config no-show-penalty` | Image render notices — "
    assert line.startswith(opening), line
    label = line.removeprefix(opening).split(":\n", 1)[0]
    assert f"**{label.replace('**', '')}** ([see them in the log](https://discord.test/{n}))" in told, told
    assert told.count(SHEET_NOTICE) == 1, told


async def _owed_a_sack_once_raised(tmp_path: Any) -> _League:
    """Division 1's rounds 1 and 2 final and round 3 still to run, the driver accepting both and
    racing neither; the no-show penalty 1 and auto-sack at 3, so the driver's 2 points owe nothing
    until the penalty is raised."""
    return await _league(tmp_path, rounds={1: "FINAL", 2: "FINAL", 3: "NOT_RUN"},
                         no_show_penalty=1)


#: The new no-show penalty, by the round at which it first takes the driver over auto-sack's 3:
#: 2 gives totals of 2 and 4, over at round 2; 4 gives 4 and 8, over at round 1 already.
OVER_THE_LIMIT_AT = {"round-2": 2, "round-1": 4}


@pytest.mark.parametrize("first_over", list(OVER_THE_LIMIT_AT), ids=list(OVER_THE_LIMIT_AT))
async def test_a_driver_the_new_penalty_takes_over_the_limit_is_sanctioned_at_the_latest_round(
    tmp_path, first_over,
):
    """Division 1's rounds 1 and 2 are final; the driver accepted both and raced neither. The
    no-show penalty is 1 and auto-sack is at 3, so their 2 points owe nothing. Manager 77 runs
    `/attendance config no-show-penalty <value>` and the queue is run, the value 2 (their total
    first over the limit after round 2) or 4 (over it after round 1 already). They are sacked
    once, no longer seated; the verdicts channel is sent round 2's heading, the latest round's,
    and the sack's one card, naming them, and nothing under round 1; the attendance channel is
    sent one sheet; the queue does not stop; and the reply lists the sack as `/attendance sync`
    lists one."""
    league = await _owed_a_sack_once_raised(tmp_path)

    interaction = await _ask_penalty(league, "no-show-penalty", OVER_THE_LIMIT_AT[first_over])

    assert await stopped_job(league.db_path) is None
    assert await _seated(league.db_path) == []
    heading, card = league.verdicts()
    assert heading == ROUND_2_HEADING
    assert "<@5101>" in card
    assert len(league.sheets()) == 1
    reply = last_said(interaction)
    assert "Sanctions applied:" in reply
    assert "- <@5101> (Full Timer) — autosack" in reply


async def test_a_penalty_change_s_card_raises_a_heading_where_another_round_s_banner_stands_last(
    tmp_path,
):
    """Division 1's rounds 1 and 2 are final; the driver accepted both and raced neither. Round
    2's banner is recorded in the verdicts channel, and round 1's after it, so round 1's stands
    last. The no-show penalty is 1 and auto-sack is at 3; Manager 77 runs `/attendance config
    no-show-penalty 2` and the queue is run. The driver is sacked at round 2, and the verdicts
    channel is sent round 2's heading and then the sack's card, so the card does not read as
    round 1's."""
    league = await _owed_a_sack_once_raised(tmp_path)
    await record_banners(league.db_path, (2, 9001), (1, 9002))

    await _ask_penalty(league, "no-show-penalty", 2)

    assert await stopped_job(league.db_path) is None
    assert await _seated(league.db_path) == []
    heading, card = league.verdicts()
    assert heading == ROUND_2_HEADING
    assert "<@5101>" in card


@pytest.mark.parametrize("value, sacked", [
    pytest.param(4, True, id="over-at-the-round-before-the-last"),
    pytest.param(2, False, id="over-only-at-the-last-round"),
])
async def test_a_penalty_change_after_a_division_s_last_round_is_judged_at_the_round_before_it(
    tmp_path, value, sacked,
):
    """Division 1's rounds 1 and 2 are final and no round is left to run, so round 2 is the
    division's last; the driver accepted both and raced neither. The no-show penalty is 1 and
    auto-sack at 3, so their 2 points owe nothing. Manager 77 runs `/attendance config
    no-show-penalty <value>` and the queue is run. The change is judged at round 1, the round
    before the last: at 4 the driver is over the limit there (4 points) and is sacked, carded
    once, and the reply lists the sack; at 2 they reach it only at round 2 (4 points after 2), the
    last round, and stay seated, with no card and no sanction in the reply."""
    league = await _league(tmp_path, rounds={1: "FINAL", 2: "FINAL"}, no_show_penalty=1)

    interaction = await _ask_penalty(league, "no-show-penalty", value)

    assert await stopped_job(league.db_path) is None
    assert await _penalty(league.db_path, "no_show_penalty") == value
    reply = last_said(interaction)
    if sacked:
        assert await _seated(league.db_path) == []
        _heading, card = league.verdicts()
        assert "<@5101>" in card
        assert "- <@5101> (Full Timer) — autosack" in reply
    else:
        assert await _seated(league.db_path) == [DRIVER_PROFILE]
        assert league.verdicts() == []
        assert "Sanctions applied:" not in reply


async def test_the_same_penalty_again_mid_season_changes_nothing_and_announces_nothing(tmp_path):
    """As above: the no-show penalty raised from 1 to 2 sacks the driver at round 2, carded once
    and the sheet posted once. Manager 77 then runs `/attendance config no-show-penalty 2` again
    and the queue is run. The reply says nothing changed; no audit entry is added; the figures
    of both rounds stand as they were; no heading, card or sheet is posted again; and the
    setting's second line is its "Nothing changed" line."""
    league = await _owed_a_sack_once_raised(tmp_path)
    await _ask_penalty(league, "no-show-penalty", 2)
    assert len(league.sheets()) == 1
    figures, audits = await _rows(league.db_path), await audit_rows(league.db_path)

    interaction = await _ask_penalty(league, "no-show-penalty", 2)

    assert await stopped_job(league.db_path) is None
    assert last_said(interaction) == (
        "ℹ️ Nothing changed: the no-show penalty is already **2 point(s)**."
    )
    assert await audit_rows(league.db_path) == audits
    assert await _rows(league.db_path) == figures
    assert len(league.verdicts()) == 2
    assert len(league.sheets()) == 1
    _first, again = _setting_lines(league, "no-show-penalty")
    assert "| /attendance config no-show-penalty | Nothing changed" in again


async def test_a_sanction_already_applied_stands_when_the_penalty_is_lowered(tmp_path):
    """As above: the no-show penalty raised from 1 to 2 sacks the driver at round 2, carded once,
    their rounds giving 2 points each (totals 2 and 4). Manager 77 then runs `/attendance config
    no-show-penalty 1`, which would take their total after round 2 back to 2, under auto-sack's 3,
    and the queue is run. The penalty is 1; the driver stays sacked, not seated again, and their
    rows are re-scored at it (1 point a round, totals 1 and 2); no further heading or card is
    posted; the queue does not stop; and the reply lists no sanction."""
    league = await _owed_a_sack_once_raised(tmp_path)
    await _ask_penalty(league, "no-show-penalty", 2)
    assert await _seated(league.db_path) == []
    assert len(league.verdicts()) == 2

    interaction = await _ask_penalty(league, "no-show-penalty", 1)

    assert await stopped_job(league.db_path) is None
    assert await _penalty(league.db_path, "no_show_penalty") == 1
    assert [(round_id, points, total) for round_id, _, _, points, total
            in await _rows(league.db_path)] == [(1, 1, 1), (2, 1, 2)]
    assert await _seated(league.db_path) == []
    assert len(league.verdicts()) == 2
    assert "Sanctions applied:" not in last_said(interaction)


async def test_a_sanction_the_penalty_change_cannot_apply_is_logged_incomplete_with_the_sync_to_run(
    tmp_path,
):
    """Season 1 is ongoing; Division 1's round 1 and Division 2's round 1 are final, the driver,
    seated in both, accepted each and raced neither. Neither division has a Reserve team; the
    no-show penalty is 1, auto-sack is off and auto-reserve is at 3. Manager 77 runs `/attendance
    config no-show-penalty 5` and the queue is run, so in each division the driver is owed an
    auto-reserve that cannot be applied. The penalty is 5, the rounds are recalculated at it and
    the driver stays in Alpha; the queue does not stop. The setting's one line in the log channel
    reads Incomplete, names the driver (their mention wrapped so it notifies no one) and the
    auto-reserve with its reason, and ends with the `/attendance sync` command that finishes the
    job, one for each division, Division 1's then Division 2's. The reply's "Still not applied"
    lists the auto-reserve with its reason and gives the same two commands."""
    league = await _league(tmp_path, no_show_penalty=1, autosack=None, autoreserve=3,
                           reserve=False)
    await _second_division(league)

    interaction = await _ask_penalty(league, "no-show-penalty", 5)

    assert await stopped_job(league.db_path) is None
    assert await _penalty(league.db_path, "no_show_penalty") == 5
    assert [(round_id, points) for round_id, _, _, points, _ in await _rows(league.db_path)] == [
        (1, 5), (OTHER_ROUND, 5),
    ]
    assert await _seated(league.db_path) == [DRIVER_PROFILE]
    failure = "(Full Timer) — autoreserve: the division has no Reserve team"
    commands = [f"`/attendance sync division:Division {number} round:1`" for number in (1, 2)]
    [line] = _setting_lines(league, "no-show-penalty")
    assert f"{NAMED} | /attendance config no-show-penalty | Incomplete" in line
    assert f"`<@5101>` {failure}" in line
    assert [each.strip() for each in line.rstrip().splitlines()[-2:]] == [
        f"Repair the cause, then run {command}." for command in commands
    ]
    _, _, not_applied = last_said(interaction).partition("Still not applied")
    assert f"- <@5101> {failure}" in not_applied
    assert all(command in not_applied for command in commands)


async def _pending_completion(league: _League) -> None:
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE seasons SET stage = 'PENDING_COMPLETION' WHERE id = ?", (SEASON_ID,)
        )
        await db.commit()


#: A season the penalty's change does not recalculate: Division 1's rounds, and what else stands.
VALUE_ALONE = {
    "season-pending-completion": ({1: "FINAL"}, _pending_completion),
    "no-approved-round": ({1: "NOT_RUN"}, None),
}


@pytest.mark.parametrize("case", list(VALUE_ALONE), ids=list(VALUE_ALONE))
async def test_a_penalty_changed_with_no_season_to_recalculate_saves_the_value_alone(
    tmp_path, case,
):
    """Season 1 has moved on to Pending completion, its round 1 final; or it is ongoing but its
    round 1 is not yet run, so no round is approved. The no-show penalty is 1 and auto-sack at 3.
    Manager 77 runs `/attendance config no-show-penalty 5` and the queue is run. The penalty is 5
    and nothing else changes: the round is not recalculated, the driver is still seated, no sheet
    or card is posted, the reply is the one the command always gave, and the log channel's only
    line is the setting's Success line, with the value and the one it replaced."""
    rounds, meanwhile = VALUE_ALONE[case]
    league = await _league(tmp_path, rounds=rounds, no_show_penalty=1)
    if meanwhile is not None:
        await meanwhile(league)
    before = await _rows(league.db_path)

    interaction = await _ask_penalty(league, "no-show-penalty", 5)

    assert interaction.panel is None, "a change that recalculates nothing asked first"
    assert await _penalty(league.db_path, "no_show_penalty") == 5
    assert await _rows(league.db_path) == before
    assert await _seated(league.db_path) == [DRIVER_PROFILE]
    assert league.sheets() == []
    assert league.verdicts() == []
    assert last_said(interaction) == "✅ No-show penalty set to **5** point(s)."
    assert league.log_lines() == [
        f"{NAMED} | /attendance config no-show-penalty | Success\n"
        "  no-show penalty: 5 point(s) (was 1 point(s))"
    ]


async def test_a_penalty_change_warns_of_nothing_where_attendance_holds_no_configuration(
    tmp_path,
):
    """Season 1 is ongoing with round 1 of Division 1 final and the no-show penalty at 5. Asked
    what a change of the no-show penalty to 6 would sanction, attendance answers with the lines
    of a change that recalculates; once its configuration row is gone, it answers None: the
    change recalculates nothing and owes no confirmation. Pins what the penalty change's warning
    does where no penalties are stored, which reading them through one function shared with the
    other readers must not change."""
    from leaguebot.attendance.services.settings.penalty_recalculation import (
        penalty_change_warnings,
    )

    league = await _league(tmp_path)

    configured = await penalty_change_warnings(league.db_path, SEASON_ID, "no-show-penalty", 6)
    async with get_connection(league.db_path) as db:
        await db.execute("DELETE FROM attendance_config")
        await db.commit()
    unconfigured = await penalty_change_warnings(league.db_path, SEASON_ID, "no-show-penalty", 6)

    assert configured is not None
    assert unconfigured is None


# ---------------------------------------------------------------------------
# A penalty change mid-season asks first (#722)
#
# The owner's rule (2026-12-04): a penalty change that recalculates the season always asks first,
# on a private panel naming each driver the new value would sanction, where any. Since #830 it is
# the bot's shared confirm-or-keep panel: "⚖️ Change the penalty" asks for the change, which judges
# again when it runs, so the panel is advisory; "Keep it" changes nothing. The panel closes in
# place, and a cancel or a lapse is recorded.
# ---------------------------------------------------------------------------


#: The change a penalty command asks of the queue.
NO_SHOW_SETTING = "attendance.setting.no_show_penalty"

#: The penalty panel's two buttons: its act, and the shared "Keep it" (#830).
CHANGE_IT = "\u2696\ufe0f Change the penalty"
KEEP = "Keep it"
#: What the panel reads once manager 77 presses Keep it on `/attendance config no-show-penalty`.
KEPT = "\u21a9\ufe0f Kept. Nothing was done from this confirmation."
#: What it reads once nobody has answered it in time.
LAPSED = (
    "⏱️ This confirmation lapsed. Nothing was done from it. "
    "Run `/attendance config no-show-penalty` again if it is still needed."
)


async def _settings_asked(db_path: str) -> list[Any]:
    """Every change of the no-show penalty asked of the queue."""
    return [row for row in await change_rows(db_path) if row["kind"] == NO_SHOW_SETTING]


async def _changes_asked(db_path: str) -> list[Any]:
    """Every change asked of the queue, but the notes a panel makes of itself being open or over."""
    return [row for row in await change_rows(db_path)
            if row["kind"] not in (CONFIRMATION_OPEN, CONFIRMATION_END)]


async def _opened_panel(
    league: _League, value: int, command: str = "no-show-penalty", *, user: Any = None,
) -> tuple[Any, Any]:
    """Manager 77, or *user*, runs `/attendance config <command> <value>` and the queue is run; the
    command's interaction and its panel's view are returned."""
    cog = AttendanceCog.__new__(AttendanceCog)
    cog.bot = league.bot
    interaction = member_asks(
        league.bot, f"attendance config {command}",
        user=user or member(MANAGER_ID, "Manager", "Manager#0001"),
    )
    interaction.guild = league.guild
    method = "config_" + command.replace("-", "_")
    await undecorate(getattr(AttendanceCog, method))(cog, interaction, value)
    await run_queue(league.bot)
    return interaction, _panel_of(interaction)


#: Each case: the auto-sack threshold, the new value, and the drivers the panel names: at 4 the
#: driver's 2 points become 8 and they would be sacked; with no threshold nobody would be.
ASKS_FIRST = {
    "naming-the-driver": (3, 4, ["<@5101>"]),
    "naming-nobody": (None, 2, []),
}


@pytest.mark.parametrize("case", list(ASKS_FIRST), ids=list(ASKS_FIRST))
async def test_a_penalty_change_mid_season_always_asks_first_naming_each_driver_it_would_sanction(
    tmp_path, case,
):
    """Division 1's rounds 1 and 2 are final and round 3 is still to run; the driver accepted both
    and raced neither, so the no-show penalty of 1 has given them 2 points. Auto-sack is at 3, or
    off. Manager 77 runs `/attendance config no-show-penalty <value>` and the queue is run. They
    are answered privately with the bot's shared confirm-or-keep panel (`AskOnConfirmView`),
    carrying "⚖️ Change the penalty" and "Keep it" (#830), saying the change
    recalculates the season and naming the driver where the new value would sack them, and nobody
    where it would sanction no one. Nothing is changed yet: the penalty is still 1, no change of
    it is asked, the driver is still seated and no card is posted."""
    autosack, value, named = ASKS_FIRST[case]
    league = await _league(tmp_path, rounds={1: "FINAL", 2: "FINAL", 3: "NOT_RUN"},
                           no_show_penalty=1, autosack=autosack)

    interaction, panel = await _opened_panel(league, value)

    assert panel is not None, "the command did not ask first"
    call = _panel_call(interaction)
    assert call.kwargs.get("ephemeral") is True
    text = str(call.args[0] if call.args else call.kwargs.get("content"))
    assert f"Changing the no-show penalty to {value} recalculates the season" in text
    assert [mention for mention in ("<@5101>",) if mention in text] == named
    from leaguebot.framework.services.posting.one_shot_view import AskOnConfirmView

    assert isinstance(panel, AskOnConfirmView)
    assert [button.label for button in panel.children] == [CHANGE_IT, KEEP]
    assert await _penalty(league.db_path, "no_show_penalty") == 1
    assert await _settings_asked(league.db_path) == []
    assert await _seated(league.db_path) == [DRIVER_PROFILE]
    assert league.verdicts() == []


@pytest.mark.parametrize("press", [
    "Apply",
    pytest.param("Cancel", marks=pytest.mark.xfail(
        strict=True, reason="#979: the closing words still claim how things stand")),
])
async def test_apply_carries_the_change_and_cancel_changes_nothing(tmp_path, press):
    """As above, auto-sack at 3: manager 77 runs `/attendance config no-show-penalty 4`, is shown
    the panel naming the driver, presses its act button, "⚖️ Change the penalty" ("Apply"), or
    "Keep it" ("Cancel"), and the queue is run. The panel is closed in place, its buttons taken
    away. Applied, it reads "✅ Confirmed. The outcome follows." and the penalty is 4; the sack the
    change then applies is pinned by the round-1 case of the latest-round sanction test above,
    which presses the act button the same way. Kept, it reads "↩️ Kept. Nothing was done from
    this confirmation." (#830), the penalty is still 1,
    no change of it was asked, no audit entry is written, the driver is still seated with no card,
    and one line in the log channel records the cancel, naming the command and the manager, and
    says beneath it what to run again if it is still needed (#979)."""
    league = await _league(tmp_path, rounds={1: "FINAL", 2: "FINAL", 3: "NOT_RUN"},
                           no_show_penalty=1)
    _interaction, panel = await _opened_panel(league, 4)
    pressing = _manager_press(league)

    await panel.children[0 if press == "Apply" else 1].callback(pressing)
    await run_queue(league.bot)

    [closed] = panel_closings(pressing.response.edit_message)
    if press == "Apply":
        assert closed == "✅ Confirmed. The outcome follows."
        assert await _penalty(league.db_path, "no_show_penalty") == 4
    else:
        assert closed == KEPT
        assert await _penalty(league.db_path, "no_show_penalty") == 1
        assert await _settings_asked(league.db_path) == []
        assert await audit_rows(league.db_path) == []
        assert await _seated(league.db_path) == [DRIVER_PROFILE]
        assert league.verdicts() == []
        cancels = [line for line in league.log_lines() if line.startswith("↩️ ")]
        assert len(cancels) == 1
        assert "/attendance config no-show-penalty" in cancels[0]
        assert f"cancelled by {NAMED}" in cancels[0]
        assert cancels[0].splitlines()[1] == (
            "  Nothing was done from this confirmation. "
            "Run `/attendance config no-show-penalty` again if it is still needed."
        )


#: Another member of the server, who did not open the panel.
OTHER_ID = 88


@pytest.mark.parametrize("button", ["act", "keep"])
async def test_only_the_manager_who_asked_may_answer_the_penalty_change_panel(tmp_path, button):
    """As above, auto-sack at 3: manager 77 runs `/attendance config no-show-penalty 4` and is
    shown the panel naming the driver. Other (88), another member, presses "⚖️ Change the
    penalty" ("act") or "Keep it" ("keep") on it, and the queue is run. Other is told "⛔ Not your
    action.", and one line in the log channel records the refusal, naming the command and Other,
    as the shared confirm-or-keep panel names them (#830). Nothing else happens: the penalty is
    still 1, nothing is asked of the queue and nothing audited, the driver is still seated with no
    card, and the panel stands as it was, buttons and all."""
    league = await _league(tmp_path, rounds={1: "FINAL", 2: "FINAL", 3: "NOT_RUN"},
                           no_show_penalty=1)
    _interaction, panel = await _opened_panel(league, 4)
    before = len(league.log_lines())
    pressing = member_asks(league.bot, user=member(OTHER_ID, "Other", "Other#0001"))
    pressing.guild = league.guild

    await panel.children[0 if button == "act" else 1].callback(pressing)
    await run_queue(league.bot)

    assert "⛔ Not your action." in last_said(pressing)
    assert league.log_lines()[before:] == [
        f"⛔ `/attendance config no-show-penalty` refused for `Other` (`<@{OTHER_ID}>`) — "
        "Not your action."
    ]
    assert await _penalty(league.db_path, "no_show_penalty") == 1
    assert await _changes_asked(league.db_path) == []
    assert await audit_rows(league.db_path) == []
    assert await _seated(league.db_path) == [DRIVER_PROFILE]
    assert league.verdicts() == []
    assert panel_closings(pressing.response.edit_message) == []
    assert not panel.is_finished()


@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_a_penalty_change_panel_left_to_lapse_changes_nothing_and_is_recorded(tmp_path):
    """As above: manager 77 runs `/attendance config no-show-penalty 4` and nobody answers the
    panel before it lapses; the queue is run. The penalty is still 1, no change of it was asked,
    the driver is still seated; the panel is closed in place through the message it was posted
    as, reading "⏱️ This confirmation lapsed. Nothing was done from it. Run `/attendance config
    no-show-penalty` again if it is still needed."; one line in the log channel records the lapse,
    naming the command and the manager, and says beneath it that nothing was done from this
    confirmation and what to run again if it is still needed (#979); and the panel was noted open,
    so that a stop while it stood would be recorded as the same lapse at the next start."""
    league = await _league(tmp_path, rounds={1: "FINAL", 2: "FINAL", 3: "NOT_RUN"},
                           no_show_penalty=1)
    interaction, panel = await _opened_panel(league, 4)

    await panel.on_timeout()
    await run_queue(league.bot)

    assert await _penalty(league.db_path, "no_show_penalty") == 1
    assert await _settings_asked(league.db_path) == []
    assert await _seated(league.db_path) == [DRIVER_PROFILE]
    edits = [interaction.edit_original_response,
             *[message.edit for message in interaction.followup_messages]]
    assert panel_closings(*edits) == [LAPSED]
    lapses = [line for line in league.log_lines() if line.startswith("⌛ ")]
    assert len(lapses) == 1
    assert "/attendance config no-show-penalty" in lapses[0]
    assert f"lapsed unconfirmed (started by {NAMED})" in lapses[0]
    assert lapses[0].splitlines()[1] == (
        "  Nothing was done from this confirmation. "
        "Run `/attendance config no-show-penalty` again if it is still needed."
    )
    [at_next_start] = lapses_at_next_start(await change_rows(league.db_path))
    # The log channel's line carries the mention in backticks, as the output router writes it.
    lapse = lapses[0].splitlines()[0].replace(f"`<@{MANAGER_ID}>`", f"<@{MANAGER_ID}>")
    assert at_next_start.splitlines()[0] == lapse


@pytest.mark.parametrize(("command", "value"), [
    pytest.param("no-show-penalty", 4, id="same-penalty-same-value"),
    pytest.param("no-show-penalty", 6, id="same-penalty-another-value"),
    pytest.param("absent-penalty", 4, id="another-penalty"),
])
async def test_a_penalty_change_asked_again_replaces_only_the_same_penalty_s_panel(
    tmp_path, command, value,
):
    """As above: manager 77 runs `/attendance config no-show-penalty 4` and answers nothing, and
    another manager, Sam, runs a second penalty command. For the no-show penalty again, at 4 or at
    6, the first panel closes in place saying a newer confirmation has replaced it, and Sam's stays
    live; for the absent penalty, both stay live. The no-show penalty is still 1 (#922)."""
    from tests.support.change_queue import (
        another_manager,
        assert_both_stand,
        assert_only_the_newer_stands,
    )

    league = await _league(tmp_path, rounds={1: "FINAL", 2: "FINAL", 3: "NOT_RUN"},
                           no_show_penalty=1)
    first, older = await _opened_panel(league, 4)

    second, newer = await _opened_panel(league, value, command, user=another_manager())
    await settle_background()

    if command == "no-show-penalty":
        assert_only_the_newer_stands(older, newer, first.edit_original_response)
    else:
        assert_both_stand(
            older, newer, first.edit_original_response, second.edit_original_response)
    assert await _penalty(league.db_path, "no_show_penalty") == 1


#: What stands in the way of the season's recalculation, each changing the league and returning
#: the words its refusal carries.
#: The team of the crowd of drivers below, and the first id of each of their rows.
BRAVO, CROWD_PROFILE, CROWD_SEAT, CROWD_USER = 13, 1000, 1000, 6000

#: How many drivers beside the full-time driver the crowd holds: enough that the panel naming
#: each of them runs past one message.
CROWD = 40


async def _a_crowd_seated(league: _League) -> list[str]:
    """Forty more test drivers, each in a seat of Division 1's Bravo, each accepting rounds 1
    and 2 and racing neither, as the full-time driver does; given are their mentions."""
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, "
            "is_reserve) VALUES (?, ?, 'Bravo', 'Bravo', ?, 0)",
            (BRAVO, DIVISION_ID, CROWD),
        )
        for n in range(CROWD):
            profile, seat, user = CROWD_PROFILE + n, CROWD_SEAT + n, CROWD_USER + n
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state, "
                "is_test_driver, test_display_name) VALUES (?, ?, 'ASSIGNED', 1, ?)",
                (profile, str(user), f"Crowd Driver Number {n:02d}"),
            )
            await db.execute(
                "INSERT INTO team_seats (id, team_instance_id, seat_number, driver_profile_id) "
                "VALUES (?, ?, ?, ?)",
                (seat, BRAVO, n + 1, profile),
            )
            await db.execute(
                "INSERT INTO driver_season_assignments (driver_profile_id, season_id, "
                "division_id, team_seat_id, committed) VALUES (?, ?, ?, ?, 1)",
                (profile, SEASON_ID, DIVISION_ID, seat),
            )
            for round_id in (1, 2):
                await db.execute(
                    "INSERT INTO driver_round_attendance (round_id, division_id, "
                    "driver_profile_id, rsvp_status, seat_kind) VALUES (?, ?, ?, 'ACCEPTED', 'FULL_TIME')",
                    (round_id, DIVISION_ID, profile),
                )
        await db.commit()
    return [f"<@{CROWD_USER + n}>" for n in range(CROWD)]


async def test_a_penalty_change_panel_longer_than_one_message_is_sent_in_parts(tmp_path):
    """Division 1's rounds 1 and 2 are final and round 3 is still to run; auto-sack is at 3 and
    the no-show penalty 1. Beside the full-time driver, forty more drivers are seated in Bravo,
    each having accepted both rounds and raced neither, so each holds 2 points. Manager 77 runs
    `/attendance config no-show-penalty 4`, which would take all forty-one to 8 and sack them, and
    the queue is run. The panel naming them is too long for one message, so it is sent privately
    as several, each within Discord's limit and none cut: every driver's mention stands, whole,
    in one part, and the opening in the first. The panel's two buttons are on the last part alone.
    Nothing is changed yet: the penalty is still 1 and no change of it is asked."""
    from leaguebot.utils.messages import DISCORD_MESSAGE_LIMIT

    league = await _league(tmp_path, rounds={1: "FINAL", 2: "FINAL", 3: "NOT_RUN"},
                           no_show_penalty=1)
    mentions = ["<@5101>", *await _a_crowd_seated(league)]

    interaction, panel = await _opened_panel(league, 4)
    await settle_background()

    sent = (interaction.response.send_message.await_args_list
            + interaction.followup.send.await_args_list)
    parts = [str(call.args[0] if call.args else call.kwargs.get("content")) for call in sent]
    assert len(parts) > 1, "the panel was sent as one message"
    assert all(call.kwargs.get("ephemeral") is True for call in sent)
    assert all(len(part) <= DISCORD_MESSAGE_LIMIT for part in parts)
    assert "Changing the no-show penalty to 4 recalculates the season" in parts[0]
    for mention in mentions:
        assert sum(mention in part for part in parts) == 1, mention
    assert [call.kwargs.get("view") is not None for call in sent] == [False] * (len(sent) - 1) + [True]
    assert len(panel.children) == 2
    assert await _penalty(league.db_path, "no_show_penalty") == 1
    assert await _settings_asked(league.db_path) == []


IN_THE_WAY = {
    "amended": _amend_round_1,
    "channel-gone": _lose_the_attendance_channel,
}


@pytest.mark.parametrize("when", ["at-the-ask", "as-it-starts"])
@pytest.mark.parametrize("in_the_way", list(IN_THE_WAY), ids=list(IN_THE_WAY))
async def test_a_penalty_change_is_refused_where_the_season_cannot_be_recalculated(
    tmp_path, in_the_way, when,
):
    """Season 1 is ongoing and Division 1's round 1 is final; the driver accepted it and did not
    race, the no-show penalty is 1 and auto-sack at 3; the bot can see and post in the division's
    channels. Something stands in the way of recalculating it (*in_the_way*): an amendment of
    round 1 is open, or the attendance channel has been deleted. It stands as manager 77 runs
    `/attendance config no-show-penalty 5`, or comes about after the change is asked and before
    the queue takes it up (*when*). The queue is run. The change is refused, the reply giving the
    reason and, for the amendment, naming Division 1; the log channel has the one refusal line,
    with the reason. Nothing is changed: the penalty stays 1, no audit entry is written, round 1
    is not recalculated, the driver is still seated and no sheet or card is posted."""
    league = await _league(tmp_path, rounds={1: "FINAL"}, no_show_penalty=1)
    # The bot's own member in the server, so that its channels are judged.
    league.guild.get_member = MagicMock(return_value=MagicMock())

    if when == "at-the-ask":
        reason = await IN_THE_WAY[in_the_way](league)
        interaction = await _ask_penalty(league, "no-show-penalty", 5)
        assert await _changes_asked(league.db_path) == []
    else:
        interaction = await _ask_penalty(league, "no-show-penalty", 5, run=False)
        reason = await IN_THE_WAY[in_the_way](league)
        await run_queue(league.bot)
        assert [row["state"] for row in await _changes_asked(league.db_path)] == ["REFUSED"]

    reply = last_said(interaction)
    assert reason in reply
    if in_the_way == "amended":
        assert "**Division 1**" in reply
    refused = [line for line in league.log_lines()
               if "`/attendance config no-show-penalty` refused" in line]
    assert len(refused) == 1
    assert reason in refused[0]
    assert await _penalty(league.db_path, "no_show_penalty") == 1
    assert await audit_rows(league.db_path) == []
    assert await _attendance(league.db_path, 1) == {"attended": None, "points_awarded": None}
    assert await _seated(league.db_path) == [DRIVER_PROFILE]
    assert league.sheets() == []
    assert league.verdicts() == []


async def test_a_stop_between_the_penalty_s_save_and_its_jobs_finishes_on_restart(tmp_path):
    """Division 1's rounds 1 and 2 are final; the driver accepted both and raced neither, the
    no-show penalty is 1 and auto-sack at 3. Manager 77 runs `/attendance config no-show-penalty
    2`, and the queue runs one job at a time: at no point is the penalty seen saved without the
    rounds recalculated, the two being one save. The bot stops just after that save, before any
    sheet or card is posted; it comes back and its queue runs on. The change finishes: the driver
    stays sacked, the verdicts channel is sent round 2's heading and the sack's one card, the
    attendance channel one sheet, and the setting's line is written once."""
    league = await _owed_a_sack_once_raised(tmp_path)

    await _ask_penalty(league, "no-show-penalty", 2, run=False)

    for _ in range(40):
        await run_queue(league.bot, steps=1)
        saved = await _penalty(league.db_path, "no_show_penalty") == 2
        recalculated = (await _attendance(league.db_path, 2))["attended"] is not None
        assert saved == recalculated, "the penalty and the recalculation were saved apart"
        if saved:
            break
    else:
        raise AssertionError("the penalty was never saved")
    assert league.sheets() == []
    assert league.verdicts() == []

    await restart_queue(league.bot)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _seated(league.db_path) == []
    heading, _card = league.verdicts()
    assert heading == ROUND_2_HEADING
    assert len(league.sheets()) == 1
    assert len(_setting_lines(league, "no-show-penalty")) == 1


async def test_a_penalty_change_s_card_discord_refuses_stops_the_queue_and_a_discard_names_it(
    tmp_path,
):
    """Division 1's rounds 1 and 2 are final; the driver accepted both and raced neither; the
    no-show penalty is 1 and auto-sack at 3. Manager 77 runs `/attendance config no-show-penalty
    2` and the queue is run: the save stands (the penalty 2, both rounds recalculated at 2 points,
    totals 2 and 4, the driver sacked) and round 2's heading is posted in the verdicts channel,
    but Discord refuses the sack's card (Missing Access). The queue stops at the card, for Retry
    or Discard, and nothing behind it runs: the sheet is not posted, and `/attendance config
    absent-penalty 3`, asked meanwhile, waits with the absent penalty still 1. A league admin
    discards the card: the queue goes on, the sheet is posted, then the absent penalty becomes 3,
    its own recalculation posting the sheet again; the driver stays sacked, and the log channel
    names the driver's auto-sack as applied but not announced, as `/attendance sync` names one."""
    league = await _owed_a_sack_once_raised(tmp_path)
    verdicts = league.channels[VERDICTS_CHANNEL]
    post = verdicts.send.side_effect

    async def _refuse_the_card(content: str = "", **kwargs: Any) -> Any:
        if verdicts.sent:  # the heading stands, so this is the card
            raise http_error(discord.Forbidden, status=403, text="Missing Access")
        return await post(content, **kwargs)

    verdicts.send.side_effect = _refuse_the_card

    asked = await _ask_penalty(league, "no-show-penalty", 2)

    assert await stopped_job(league.db_path) is not None
    assert await _penalty(league.db_path, "no_show_penalty") == 2
    assert [(round_id, points, total) for round_id, _, _, points, total
            in await _rows(league.db_path)] == [(1, 2, 2), (2, 2, 4)]
    assert await _seated(league.db_path) == []
    assert league.verdicts() == [ROUND_2_HEADING]
    assert league.sheets() == []
    await _ask_penalty(league, "absent-penalty", 3)
    assert await _penalty(league.db_path, "absent_penalty") == 1

    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len(league.sheets()) == 2
    assert await _penalty(league.db_path, "absent_penalty") == 3
    assert await _seated(league.db_path) == []
    assert ("⚠️ The autosack of <@5101> was applied but not announced. Post its card in the "
            "verdicts channel yourself.") in last_said(asked)
    [discarded] = [line for line in league.log_lines() if "| Discard job #" in line]
    assert "not done: announcing the autosack of `<@5101>` in the verdicts channel" in discarded


def _capacity_read_faults(league: _League) -> None:
    """The no-show penalty's change reads the Reserve capacity with a database that faults
    (`OperationalError`), whatever the season holds."""
    kind = next(kind for kind, column in PENALTY_COLUMNS.items() if column == "no_show_penalty")
    change = next(each for each in league.bot.change_queue.types if each.kind == kind)

    async def _unreadable(_ctx: Any) -> Any:
        raise sqlite3.OperationalError("disk I/O error")

    read = dataclasses.replace(change.steps[CHECK_CAPACITY], run=_unreadable)
    register(league.bot, dataclasses.replace(change, steps={**change.steps, CHECK_CAPACITY: read}))


@pytest.mark.parametrize("ongoing", [True, False], ids=["season-ongoing", "no-season-ongoing"])
async def test_a_capacity_read_that_faults_ends_on_a_fault_and_never_stops_the_lane(
    tmp_path, ongoing,
):
    """Division 1's round 1 is final; the driver accepted it and did not race; the no-show
    penalty is 1 and auto-sack at 3. Season 1 is ongoing, or has moved on to Pending completion
    (*ongoing*). Reading the Reserve teams' capacity, the change's job before its save, faults.
    Manager 77 runs `/attendance config no-show-penalty 5` and the queue is run. The queue does
    not stop, and the log channel has the read's failure line, naming the manager and the kind of
    fault.
    With the season ongoing the save refuses to recalculate on a capacity nobody read and is
    undone whole: the penalty stays 1, no audit entry is written, round 1 is not recalculated,
    the driver is still seated, and the manager is told nothing was saved. With no season ongoing
    the value is saved alone: the penalty is 5 and round 1 is not recalculated."""
    league = await _league(tmp_path, rounds={1: "FINAL"}, no_show_penalty=1)
    if not ongoing:
        await _pending_completion(league)
    _capacity_read_faults(league)

    interaction = await _ask_penalty(league, "no-show-penalty", 5)

    assert await stopped_job(league.db_path) is None
    assert any(
        line.startswith("❌")
        and f"failed for {NAMED} — the bot could not read or write its database" in line
        for line in league.log_lines()
    )
    assert await _attendance(league.db_path, 1) == {"attended": None, "points_awarded": None}
    assert await _seated(league.db_path) == [DRIVER_PROFILE]
    if ongoing:
        assert await _penalty(league.db_path, "no_show_penalty") == 1
        assert await audit_rows(league.db_path) == []
        assert "Nothing was saved." in last_said(interaction)
    else:
        assert await _penalty(league.db_path, "no_show_penalty") == 5
