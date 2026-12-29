"""Approving a season on the change queue (#439, slice 4a).

✅ Approve on `/season placements-review` runs its gates and, under test mode, the backup
question at the press, then asks the change queue for the season's approval. It is checked when
pressed and again when it runs; the sessions, the placements, the points and the season's state are
saved in one save; the arming of the timed work, each
driver's roles, the batch notice and each division's lineup, calendar, opening standings and
opening sheet follow as jobs, each of which stops the queue when it fails. While an approval is in
hand, a second is refused without naming its job. Where the outcome can no longer reach the member,
the review's channel is told, a refusal as the approval comes up to run included.

Every test drives the real cog and the real queue through `tests/support/season_league.py`, with
"now" pinned.
"""
from __future__ import annotations

import json
import logging
import re
from contextlib import ExitStack
from datetime import timedelta, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.image.services.aspects.image_standings_post import StandingsDrawn
from leaguebot.framework.services.switches.module_service import ModuleService
from leaguebot.core.services.seasons.season_service import SeasonService
from tests.support.calendar_drawing import CalendarDrawingStub, draw_calendars_with
from tests.support.change_queue import (
    change_rows,
    discard_job,
    http_error,
    member_interaction,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
    tier_member,
)
from tests.support.season_league import (
    ADMIN_ID,
    AM,
    CONOR,
    DRIVER_ROLE,
    ECHO_ROLE,
    LIAM,
    MARCO,
    GOLF_ROLE,
    PRO,
    PRO_ROLE,
    AM_ROLE,
    REVIEW_CHANNEL,
    SEASON_ID,
    SEASON_NUMBER,
    TEST_DRIVER,
    DIVISIONS,
    approval_changes,
    division_role_above_the_bot,
    leads_armed,
    post_review,
    press_approve,
    reply,
    round_id,
    season_league,
    signup_channel_set,
    standings_pictures_are_due,
)
from tests.support.mentions import NOBODY, notified
from tests.support.undecorate import undecorate


PRO_CH, AM_CH = DIVISIONS[PRO][3], DIVISIONS[AM][3]
APPROVED = "✅ **Season approved and activated!**\nSeason #3 (ID: 7)"
NOT_EVERYTHING = "⚠️ **Not everything could be done**"
CHANNEL_APPROVED = (
    f"✅ <@{ADMIN_ID}> — Season #3 is approved and ongoing. Your confirmation could not be sent "
    "to you privately; the log channel has what it said."
)
CHANNEL_NOT_APPROVED = (
    f"⛔ <@{ADMIN_ID}> — Season #3 was not approved. Your reply could not be updated; the log "
    "channel has why. Run `/season placements-review` again."
)
LATE_REFUSAL_HEAD = (
    f"⛔ <@{ADMIN_ID}> — Season #3 was not approved when its turn came on the queue, and your "
    "reply could no longer be updated:"
)
ALREADY = (
    "⏳ This season is already being approved, so this press approves nothing. If that approval "
    "has stopped, a league manager or admin can press Retry, or a league admin Discard, on its "
    "notice in the log channel."
)
NOT_SAVED = (
    "Nothing has been approved: the season is still in placements. Run `/season "
    "placements-review` again."
)


# ── Helpers ─────────────────────────────────────────────────────────────────────────



async def _pressed(league: Any, **kwargs: Any) -> Any:
    """Press ✅ Approve, the press raising nothing."""
    press = await press_approve(league, **kwargs)
    assert not league.errors, league.errors
    return press


async def _approval(league: Any) -> dict[str, Any]:
    rows = await approval_changes(league)
    assert len(rows) == 1, rows
    return rows[0]


async def _jobs(league: Any) -> list[dict[str, Any]]:
    return await step_rows(league.db_path, (await _approval(league))["id"])


async def _run_through(league: Any, name: str) -> None:
    """Run the queue a job at a time until the approval's first job called *name* is done."""
    for _ in range(100):
        if any(job["name"] == name and job["done_at"] for job in await _jobs(league)):
            return
        await run_queue(league.bot, steps=1)
    raise AssertionError(f"the approval's job {name} never finished: {await _jobs(league)}")


async def _stopped_at(league: Any) -> str | None:
    job = await stopped_job(league.db_path)
    return job["name"] if job else None


def _refused(league: Any, cid: int) -> None:
    """Channel *cid* refuses every send, as Discord refusing it would."""
    league.channel(cid).send_fails = http_error(discord.Forbidden, status=403,
                                                text="Missing Access")


def _refuse_starting(league: Any, cid: int, start: str) -> None:
    """Channel *cid* refuses every send whose text starts *start*."""
    league.channel(cid).fail_when = lambda content, _kwargs: (content or "").startswith(start)


def _everywhere(name: str, new: Any) -> ExitStack:
    """Patch season_service's *name* with *new*, and the change type's own reference to it."""
    from leaguebot.core.services.seasons import season_approval_change, season_service

    stack = ExitStack()
    for module in (season_service, season_approval_change):
        if hasattr(module, name):
            stack.enter_context(patch.object(module, name, new))
    return stack


def _failing_save() -> ExitStack:
    """The save's commitment of the placements raises, as a fault of the database would."""
    return _everywhere("commit_placements_on", AsyncMock(side_effect=RuntimeError("disk I/O error")))


async def _sessions(league: Any) -> dict[int, int]:
    rows = await league.rows("SELECT round_id, COUNT(*) AS n FROM sessions GROUP BY round_id")
    return {row["round_id"]: row["n"] for row in rows}


async def _committed(league: Any) -> int:
    rows = await league.rows(
        "SELECT COUNT(*) AS n FROM driver_season_assignments WHERE committed = 1"
    )
    return rows[0]["n"]


def _log_lines(league: Any) -> list[str]:
    return list(league.bot.log_channel.sent)


def _confirmed_lines(league: Any) -> list[str]:
    return [line for line in _log_lines(league)
            if "| /season placements-review | Placements confirmed" in line]


def _all_rounds() -> list[int]:
    return [round_id(division, n) for division in (PRO, AM) for n in range(1, 5)]


def _armed(league: Any) -> dict[str, list[int]]:
    """The rounds armed, by the kind of timed work: weather, results or attendance."""
    armed: dict[str, list[int]] = {}
    for which, rounds in league.armed:
        armed.setdefault(which, []).extend(rounds)
    return {which: sorted(rounds) for which, rounds in armed.items()}


def _not_done(text: str) -> list[str]:
    """The bullets of the reply's "Not everything could be done" section, in order."""
    assert NOT_EVERYTHING in text, text
    section = text.split(NOT_EVERYTHING, 1)[1]
    return [line[2:] for line in section.splitlines() if line.startswith("- ")]


async def _edit_round(league: Any) -> None:
    await league.write("UPDATE rounds SET track_name = 'Monza' WHERE id = ?", round_id(PRO, 2))


async def _leave_placements(league: Any) -> None:
    await league.write("UPDATE seasons SET status = 'ACTIVE' WHERE id = ?", SEASON_ID)


async def _pass_a_date(league: Any) -> None:
    league.clock.advance(days=31)


async def _delete_lineup_channel(league: Any) -> None:
    league.remove_channel(PRO_CH.lineup)


async def _delete_division_role(league: Any) -> None:
    """Delete Pro's role from the server; the stored role is untouched, so the season's
    fingerprint does not see it."""
    league.roles_gone.add(PRO_ROLE)


async def _lose_rasteriser(league: Any) -> None:
    league.rasteriser_on = False


async def _delete_signup_channel(league: Any) -> None:
    """Delete the signup channel (620) from the server; the stored setting is untouched, so the
    season's fingerprint does not see it."""
    from tests.support.season_league import SIGNUP_CHANNEL

    league.remove_channel(SIGNUP_CHANNEL)


#: Each way a season can change while its approval waits: what changes it, the league it needs,
#: and the reply's words for it.
_REFUSALS = {
    "the stage written to ongoing": (
        _leave_placements, {},
        "⛔ The season is no longer in placements. **Nothing has been approved.**",
    ),
    "a round edited": (
        _edit_round, {},
        "⛔ Your season has changed since this review, so the report above no longer describes it:",
    ),
    "a date passed": (
        _pass_a_date, {},
        "❌ Season cannot be approved — its calendar holds dates that have already gone by:",
    ),
    "a lineup channel deleted": (
        _delete_lineup_channel, {},
        "**Pro**'s lineup channel is no longer on the server — `/division lineup-channel`.",
    ),
    "a division's role deleted": (
        _delete_division_role, {},
        "**Pro**'s role is no longer on the server — `/division amend`.",
    ),
    "a division's role moved above the bot's": (
        division_role_above_the_bot, {},
        f"**Pro**'s role: <@&{PRO_ROLE}> sits at or above my own highest role, so Discord will "
        "not let me grant it. Move my role above it in the server's role list, then try again.",
    ),
    "the rasteriser gone": (
        _lose_rasteriser, {"images": True},
        "- Inkscape is not installed on this host.",
    ),
    "a signup channel deleted": (
        _delete_signup_channel, {"signup": True},
        "is no longer on the server — `/signup channel`",
    ),
}


def _changes(cases: Any) -> list[Any]:
    """The names of *cases*, each a case of a parametrised test, those of a division's role marked
    as failing until the approval judges it again."""
    return [
        pytest.param(change, marks=pytest.mark.xfail(
            strict=True, reason="#1111: a queued approval does not judge the divisions' roles",
        )) if change.startswith("a division's role") else change
        for change in sorted(cases)
    ]


async def _league_for(
    tmp_path: Any, monkeypatch: Any, *, signup: bool = False, **kwargs: Any
) -> Any:
    """`season_league`'s league; with *signup*, the signup module on and its signup channel
    (620) set and on the server."""
    league = await season_league(tmp_path, monkeypatch=monkeypatch, **kwargs)
    if signup:
        await signup_channel_set(league)
    return league


# ── The defects ─────────────────────────────────────────────────────────────────────


async def test_a_stop_after_the_season_is_saved_finishes_its_roles_lineups_calendars_and_sheets_on_restart(
    tmp_path, monkeypatch,
):
    league = await _league_for(tmp_path, monkeypatch, attendance=True)
    await _pressed(league)
    await _run_through(league, "apply")
    assert [job["name"] for job in await _jobs(league) if job["done_at"]] == ["apply"]

    await league.restart()
    await run_queue(league.bot)

    assert sorted(league.granted[LIAM]) == sorted([PRO_ROLE, ECHO_ROLE])
    assert sorted(league.granted[MARCO]) == sorted([PRO_ROLE, ECHO_ROLE])
    assert sorted(league.granted[CONOR]) == sorted([AM_ROLE, GOLF_ROLE])
    for chans in (PRO_CH, AM_CH):
        assert len(league.texts(chans.lineup)) == 1
        assert len(league.texts(chans.calendar)) == 1
        assert len(league.texts(chans.attendance)) == 1
    assert _armed(league) == {"results": sorted(_all_rounds()),
                              "attendance": sorted(_all_rounds())}
    assert len(_confirmed_lines(league)) == 1


BATCH_NOTICE = "🎨 Posting lineups, calendars and opening classifications — one moment."


def _posted_once(league: Any, cid: int) -> None:
    """Channel *cid* was sent something, and nothing it was sent was sent twice."""
    texts = league.texts(cid)
    assert texts and len(texts) == len(set(texts)), (cid, texts)


async def test_a_stop_after_the_season_is_saved_posts_the_opening_standings_and_the_batch_notice_once_on_restart(
    tmp_path, monkeypatch,
):
    """Results and attendance on. Season 3's approval stops just after its save, before any
    post, and the bot restarts. Once the queue runs, the "one moment" notice is posted once in
    the review's channel and taken down, and Pro's and Am's opening standings and opening
    attendance sheets are each posted, none of them twice."""
    league = await _league_for(tmp_path, monkeypatch, results=True, attendance=True)
    await _pressed(league)
    await _run_through(league, "apply")
    assert [job["name"] for job in await _jobs(league) if job["done_at"]] == ["apply"]

    await league.restart()
    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    assert league.texts(REVIEW_CHANNEL).count(BATCH_NOTICE) == 1
    assert not any(str(message.content) == BATCH_NOTICE
                   for message in league.review_channel.messages.values())
    for chans in (PRO_CH, AM_CH):
        _posted_once(league, chans.standings)
        _posted_once(league, chans.attendance)


async def test_a_restart_between_the_batch_notice_and_its_deletion_deletes_it_and_posts_nothing_twice(
    tmp_path, monkeypatch,
):
    """Results and attendance on. Season 3's approval stops just after its "one moment" notice
    is posted in the review's channel, and the bot restarts. Once the queue runs, that notice is
    not posted again and is deleted, and each division's lineup, calendar, opening standings and
    opening sheet are posted, none of them twice."""
    league = await _league_for(tmp_path, monkeypatch, results=True, attendance=True)
    await _pressed(league)
    await _run_through(league, "post_batch_notice")
    assert league.texts(REVIEW_CHANNEL).count(BATCH_NOTICE) == 1

    await league.restart()
    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    assert league.texts(REVIEW_CHANNEL).count(BATCH_NOTICE) == 1
    assert not any(str(message.content) == BATCH_NOTICE
                   for message in league.review_channel.messages.values())
    for chans in (PRO_CH, AM_CH):
        for cid in (chans.lineup, chans.calendar, chans.standings, chans.attendance):
            _posted_once(league, cid)


async def test_a_stop_before_the_save_leaves_no_timed_work_armed_for_a_season_in_placements(
    tmp_path, monkeypatch,
):
    league = await _league_for(tmp_path, monkeypatch, weather=True, attendance=True)
    await _pressed(league)

    with _failing_save():
        await run_queue(league.bot)

    assert await _stopped_at(league) == "apply"
    assert league.armed == []
    assert (await league.season())["stage"] == "PLACEMENTS"


@pytest.mark.parametrize("first", ["waiting", "stopped at apply", "stopped at a post"])
async def test_a_second_approval_from_another_review_is_refused_at_once_without_a_job_number(
    tmp_path, monkeypatch, first,
):
    """Both reviews stand before either is pressed; the second is pressed while the first's
    approval waits on the queue, is stopped at its save, or is stopped at a post after it."""
    league = await _league_for(tmp_path, monkeypatch, test_mode=True)
    review, other = await post_review(league), await post_review(league)
    await _pressed(league, review=review, backup="skip")
    if first == "stopped at apply":
        with _failing_save():
            await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
    elif first == "stopped at a post":
        _refused(league, PRO_CH.lineup)
        await run_queue(league.bot)
        assert await _stopped_at(league) == "refresh_lineup"
    refusals_before = sum(line.startswith("⛔") for line in _log_lines(league))

    second = await _pressed(league, review=other, backup="save")

    assert ALREADY in reply(second)
    assert "job #" not in reply(second)
    assert sum(line.startswith("⛔") for line in _log_lines(league)) == refusals_before + 1
    assert len(await approval_changes(league)) == 1
    assert [answer for answer, _asked in league.backup_answers] == ["skip"]

    league.channel(PRO_CH.lineup).send_fails = None
    if first == "waiting":
        await run_queue(league.bot)
    else:
        await retry_job(league.bot)
    assert (await league.season())["stage"] == "ONGOING"
    assert len(_confirmed_lines(league)) == 1


async def test_the_opening_standings_are_posted_in_each_division_s_standings_channel(
    tmp_path, monkeypatch,
):
    """Results on and attendance off, Pro's standings channel 602 and Am's 702 set in
    `division_results_config`: each is sent the opening classification, the drivers' and the
    teams' championships. Pro's and Am's attendance channels, set too, are sent no opening
    sheet while attendance is off. The message each division's classification went out as is
    recorded against the division as its opening classification, with the channel it was posted
    in, as a round's standings are recorded, so that switching results off can find it where it
    stands; posted as text, both championships share that one message and no constructors'
    message, nor its channel, is recorded."""
    league = await _league_for(tmp_path, monkeypatch, results=True)
    await _pressed(league)

    await run_queue(league.bot)

    assert league.texts(PRO_CH.standings)
    assert league.texts(AM_CH.standings)
    assert league.texts(PRO_CH.attendance) == []
    assert league.texts(AM_CH.attendance) == []
    assert await _stopped_at(league) is None
    recorded = {row["division_id"]: row for row in await league.rows(
        "SELECT * FROM classification_posts WHERE occasion = 'SEASON_OPENING'"
    )}
    assert set(recorded) == {PRO, AM}
    for division, chans in ((PRO, PRO_CH), (AM, AM_CH)):
        posted = [message_id for message_id, message in league.channel(chans.standings)
                  .messages.items() if "Opening Classification" in message.content]
        assert len(posted) == 1, posted
        assert recorded[division]["standings_message_id"] == posted[0]
        assert json.loads(recorded[division]["standings_message_ids"]) == posted
        assert recorded[division]["standings_message_channel_id"] == chans.standings
        assert recorded[division]["constructor_standings_message_id"] is None
        assert recorded[division]["constructor_standings_message_channel_id"] is None


@pytest.mark.parametrize(
    ("signup", "driver_role", "give"),
    [
        pytest.param(False, False, "their division's and team's roles", id="signup-off"),
        pytest.param(
            False, True, "the driver role and their division's and team's roles",
            id="signup-off-driver-role-set",
        ),
        pytest.param(True, True, "their division's and team's roles", id="signup-on"),
    ],
)
async def test_a_role_discord_refuses_stops_the_queue_and_once_discarded_is_named(
    tmp_path, monkeypatch, signup, driver_role, give,
):
    """The season is in Placements, the signup module off or on and the league's driver role
    (820) set or not. Discord refuses Liam's roles. A league admin presses Approve and the queue
    runs: it stops at Liam's grant. Once the admin discards the job, the reply and the log line
    tell the league to give Liam his roles by hand: with the signup module off and a driver role
    set, "the driver role and their division's and team's roles" (#624); otherwise their
    division's and team's, as today. Marco's roles are granted."""
    from tests.support.season_league import driver_role_set

    league = await _league_for(tmp_path, monkeypatch, signup=signup)
    if driver_role:
        await driver_role_set(league)
    league.grant_fails[LIAM] = http_error(discord.Forbidden, status=403, text="Missing Permissions")
    press = await _pressed(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "grant_roles"
    assert f"granting `<@{LIAM}>` the roles of **Pro** and Echo Racing" in league.log()
    await discard_job(league.bot)

    line = f"<@{LIAM}> — their roles could not be granted. Give them {give} by hand."
    assert line in _not_done(reply(press))
    logged = line.replace(f"<@{LIAM}>", f"`<@{LIAM}>`")
    assert f"not done: {logged}" in league.log()
    assert MARCO in league.granted


# ── The checks ──────────────────────────────────────────────────────────────────────


async def test_the_approval_s_check_takes_the_fingerprint_with_the_image_module_s_drawing(
    tmp_path, monkeypatch,
):
    """Season 3 is in placements and its review stands. The admin presses Approve and the queue
    runs. Each time the approval's check compares the season with the review, it takes the
    season's fingerprint of season 3 with the bot's image drawing, its module service and the
    hook each module hands its own areas through, which the builder hands the approval, so the
    artwork on disk is judged as the image module signs it, which modules are on as each module's
    switch says, and each module's configuration as that module hands it."""
    from leaguebot.core.services.seasons import season_approval_change
    from tests.support.season_league import fingerprints_taken

    league = await _league_for(tmp_path, monkeypatch)
    taken = fingerprints_taken(monkeypatch, season_approval_change)

    await _pressed(league)
    await run_queue(league.bot)

    assert taken, "the approval's check took no fingerprint"
    for each in taken:
        assert each.get("drawing") is league.bot.image_drawing, each
        assert each.get("module_service") is league.bot.module_service, each
        assert each.get("fingerprint_areas_read") is league.bot.fingerprint_areas_read, each
        assert SEASON_ID in (*each["args"], each.get("season_id")), each


async def test_the_press_runs_every_gate_before_asking_and_asks_nothing_when_one_refuses(
    tmp_path, monkeypatch,
):
    from leaguebot.core.services.seasons import approval_checks

    league = await _league_for(tmp_path, monkeypatch)
    monkeypatch.setattr(
        approval_checks, "team_name_problems",
        AsyncMock(return_value=["**Pro** — Echo has no driver"]),
    )

    refused = await _pressed(league)

    assert "Echo has no driver" in reply(refused)
    assert await change_rows(league.db_path) == []

    monkeypatch.setattr(approval_checks, "team_name_problems", AsyncMock(return_value=[]))
    await _pressed(league)

    assert (await _approval(league))["state"] == "QUEUED"
    assert (await league.season())["stage"] == "PLACEMENTS"


@pytest.mark.parametrize("change", _changes(_REFUSALS))
async def test_a_refusal_found_when_the_approval_runs_updates_the_reply_and_the_queue_goes_on(
    tmp_path, monkeypatch, change,
):
    alter, kwargs, words = _REFUSALS[change]
    league = await _league_for(tmp_path, monkeypatch, attendance=True, **kwargs)
    press = await _pressed(league)
    await alter(league)

    await run_queue(league.bot)

    refusals = [line for line in _log_lines(league) if "⛔" in line and "Approve" in line]
    if change == "a date passed":
        # The clock has moved 31 days, far past the 14 minutes the reply can be updated in, so
        # the refusal is read from its line in the log channel, which gives it without its mark.
        assert words.removeprefix("❌ ") in refusals[0]
    else:
        assert words in reply(press)
    assert (await _approval(league))["state"] == "REFUSED"
    assert len(refusals) == 1
    assert await _sessions(league) == {}
    assert await _committed(league) == 0
    assert league.armed == []
    assert await _stopped_at(league) is None
    from leaguebot.core.services.seasons.season_approval_change import TELL_KIND
    from leaguebot.core.services.seasons.season_review_changes import TAKE_DOWN

    # Past the 14 minutes, the approval asks the change that tells the review's channel (2.1b).
    told = [TELL_KIND] if change == "a date passed" else []
    # The review came down ahead of the approval, and stays down whatever became of it.
    assert [row["kind"] for row in await change_rows(league.db_path)] == [
        TAKE_DOWN, (await _approval(league))["kind"], *told
    ]


async def test_the_save_refuses_writing_nothing_where_the_season_left_placements_after_the_check(
    tmp_path, monkeypatch,
):
    """The season leaves Placements between the check and the save: the last thing the check
    reads, the channels, moves it as it is read."""
    from leaguebot.core.services.seasons import approval_checks, season_approval_change

    league = await _league_for(tmp_path, monkeypatch)
    press = await _pressed(league)
    real = approval_checks.division_channel_faults

    async def _and_leave(*args: Any, **kwargs: Any) -> Any:
        found = await real(*args, **kwargs)
        await _leave_placements(league)
        return found

    for module in (approval_checks, season_approval_change):
        if hasattr(module, "division_channel_faults"):
            monkeypatch.setattr(module, "division_channel_faults", _and_leave)

    await run_queue(league.bot)

    assert "⛔ The season is no longer in placements. **Nothing has been approved.**" in reply(press)
    assert await _sessions(league) == {}
    assert await _committed(league) == 0
    assert league.armed == []
    assert _confirmed_lines(league) == []


@pytest.mark.parametrize("gate, modules", [
    pytest.param("team_name_problems", {}, id="team names"),
    pytest.param("lineup_problems", {}, id="lineup"),
    pytest.param("image_configuration_faults", {"images": True}, id="image configuration"),
])
async def test_the_backup_question_is_put_after_every_gate_and_before_the_approval_is_asked(
    tmp_path, monkeypatch, gate, modules,
):
    """Earlier, the question saves a season that may prove unapprovable; later, one already
    committed. Each of the last gates refusing puts no question; none refusing puts it before the
    approval is asked of the change queue, which makes every write."""
    from leaguebot.core.services.seasons import approval_checks

    league = await _league_for(tmp_path, monkeypatch, test_mode=True, **modules)
    monkeypatch.setattr(
        approval_checks, gate, AsyncMock(return_value=["**Pro** — Echo is short"]))
    refused = await _pressed(league, backup="save")
    assert "Echo is short" in reply(refused)
    assert league.backup_answers == []

    monkeypatch.setattr(approval_checks, gate, AsyncMock(return_value=[]))
    await _pressed(league, backup="save")

    assert league.backup_answers == [("save", 0)]
    assert (await _approval(league))["state"] == "QUEUED"


async def test_cancelling_at_the_backup_question_asks_nothing(tmp_path, monkeypatch):
    league = await _league_for(tmp_path, monkeypatch, test_mode=True)

    await _pressed(league, backup="cancel")

    assert any("Nothing was approved or saved from this question." in line
               for line in _log_lines(league))
    # The question's own bookkeeping (`confirmation.open`) is no change of the season's.
    assert [row for row in await change_rows(league.db_path)
            if not row["kind"].startswith("confirmation.")] == []
    assert (await league.season())["stage"] == "PLACEMENTS"


# ── What it does ────────────────────────────────────────────────────────────────────


async def test_the_manager_is_told_at_once_and_the_reply_is_updated_when_the_season_is_approved(
    tmp_path, monkeypatch,
):
    league = await _league_for(tmp_path, monkeypatch)
    press = await _pressed(league)
    first_job = (await _jobs(league))[0]["id"]

    assert reply(press) == (
        "⏳ Approving season 3. This message will be updated when it is done; if it takes "
        f"longer, the log channel will say so. It begins with job #{first_job}."
    )

    await run_queue(league.bot)

    assert APPROVED in reply(press)
    assert NOT_EVERYTHING not in reply(press)


def _failing_placements(league: Any) -> ExitStack:
    """The save's commitment of the placements raises, as a fault of the database would."""
    return _failing_save()


def _failing_subscriber(league: Any) -> ExitStack:
    """A subscriber to the season approved hook raises, after results' points snapshot."""
    async def failing(db: Any, season_id: int) -> None:
        raise RuntimeError("disk I/O error")

    league.bot.season_approved.subscribe(failing)
    return ExitStack()


@pytest.mark.parametrize("fault", [
    pytest.param(_failing_placements, id="the placements' commitment"),
    pytest.param(_failing_subscriber, id="a season approved subscriber"),
])
async def test_the_sessions_placements_points_and_season_are_saved_in_one_save(
    tmp_path, monkeypatch, fault,
):
    """Results on. A fault in the save, in the placements' commitment or in a module's part of
    the season approved, stops the queue at the save, and none of the save is kept: no sessions,
    no points on the season, no placements committed, and the season still in Placements."""
    league = await _league_for(tmp_path, monkeypatch, results=True)
    await _pressed(league)

    with fault(league):
        await run_queue(league.bot)

    assert await _stopped_at(league) == "apply"
    assert await _sessions(league) == {}
    assert await league.rows("SELECT * FROM season_points_entries WHERE season_id = ?",
                             SEASON_ID) == []
    assert await _committed(league) == 0
    season = await league.season()
    assert (season["status"], season["stage"]) == ("SETUP", "PLACEMENTS")


async def test_the_save_calls_season_approved_once_on_its_connection_before_the_placements(
    tmp_path, monkeypatch,
):
    """Results on, Pro and Am with four rounds each. As the approval's save runs, the season
    approved hook is called once, on the save's own connection with its transaction still open,
    handed the season's id, after every round has its sessions and before any placement is
    committed or the season moved on: where results' points snapshot ran by name until now."""
    league = await _league_for(tmp_path, monkeypatch, results=True)
    handed: list[tuple[Any, ...]] = []

    async def watching(db: Any, season_id: int) -> None:
        cursor = await db.execute("SELECT COUNT(*) AS n FROM sessions")
        sessions = (await cursor.fetchone())["n"]
        cursor = await db.execute(
            "SELECT COUNT(*) AS n FROM driver_season_assignments WHERE committed = 1"
        )
        committed = (await cursor.fetchone())["n"]
        cursor = await db.execute("SELECT stage FROM seasons WHERE id = ?", (season_id,))
        stage = (await cursor.fetchone())["stage"]
        handed.append((db.in_transaction, season_id, sessions, committed, stage))

    league.bot.season_approved.subscribe(watching)
    await _pressed(league)

    await run_queue(league.bot)

    assert handed == [(True, SEASON_ID, 2 * len(_all_rounds()), 0, "PLACEMENTS")]
    assert (await league.season())["stage"] == "ONGOING"


async def test_the_save_reads_nothing_but_its_own_connection(tmp_path, monkeypatch):
    """From its first write on, every module flag and every season reader that opens a
    connection of its own raises: the save goes through all the same."""
    league = await _league_for(tmp_path, monkeypatch, results=True, attendance=True)
    await _pressed(league)
    reading = {"forbidden": False}

    def _guarded(real: Any) -> Any:
        async def _read(*args: Any, **kwargs: Any) -> Any:
            if reading["forbidden"]:
                raise AssertionError(f"the save read {real.__name__} outside its connection")
            return await real(*args, **kwargs)
        return _read

    for cls, names in (
        (ModuleService, ("is_enabled",)),
        (SeasonService, ("get_divisions", "get_division_rounds", "get_stage")),
    ):
        for name in names:
            monkeypatch.setattr(cls, name, _guarded(getattr(cls, name)))
    from leaguebot.core.services.seasons import season_service

    real_sessions = season_service.create_sessions_for_round_on

    async def _first_write(*args: Any, **kwargs: Any) -> Any:
        reading["forbidden"] = True
        return await real_sessions(*args, **kwargs)

    with _everywhere("create_sessions_for_round_on", _first_write):
        await _run_through(league, "apply")
    reading["forbidden"] = False

    apply = (await _jobs(league))[0]
    assert apply["name"] == "apply" and apply["done_at"] is not None
    assert (await league.season())["stage"] == "ONGOING"


async def test_each_round_gets_its_sessions_once_however_often_the_save_is_tried(
    tmp_path, monkeypatch,
):
    league = await _league_for(tmp_path, monkeypatch)
    await _pressed(league)
    from leaguebot.core.services.seasons import season_service

    real = season_service.commit_placements_on
    tries = {"n": 0}

    async def _fails_twice(*args: Any, **kwargs: Any) -> Any:
        tries["n"] += 1
        if tries["n"] <= 2:
            raise RuntimeError("disk I/O error")
        return await real(*args, **kwargs)

    with _everywhere("commit_placements_on", _fails_twice):
        await run_queue(league.bot)
        await retry_job(league.bot)
        await retry_job(league.bot)

    assert tries["n"] == 3
    assert await _sessions(league) == {rid: 2 for rid in _all_rounds()}


@pytest.mark.parametrize("results", [True, False])
async def test_the_points_configurations_are_copied_onto_the_season_only_with_results_on(
    tmp_path, monkeypatch, results,
):
    """Results on or off, Pro's and Am's standings channels set either way. Once the approval
    has run, the season carries the points configurations only where results is on, and with
    results off neither division's standings channel has been sent any opening standings."""
    league = await _league_for(tmp_path, monkeypatch, results=results)
    await _pressed(league)

    await run_queue(league.bot)

    copied = await league.rows(
        "SELECT config_name, position, points FROM season_points_entries WHERE season_id = ? "
        "ORDER BY position", SEASON_ID,
    )
    expected = [{"config_name": "Standard", "position": 1, "points": 25},
                {"config_name": "Standard", "position": 2, "points": 18}]
    assert copied == (expected if results else [])
    if not results:
        assert league.texts(PRO_CH.standings) == []
        assert league.texts(AM_CH.standings) == []
    assert (await _approval(league))["state"] == "DONE"


async def test_the_approval_is_audited_with_the_season_and_the_placements_committed(
    tmp_path, monkeypatch,
):
    league = await _league_for(tmp_path, monkeypatch)
    await _pressed(league)

    await run_queue(league.bot)

    rows = await league.rows("SELECT * FROM audit_entries WHERE change_type = 'SEASON_APPROVED'")
    assert len(rows) == 1
    assert rows[0]["actor_id"] == ADMIN_ID
    assert json.loads(rows[0]["old_value"]) == {"season_id": SEASON_ID, "stage": "PLACEMENTS"}
    assert json.loads(rows[0]["new_value"]) == {
        "season_id": SEASON_ID, "season_number": 3, "stage": "ONGOING",
        "placements_committed": 3,
    }


async def test_each_driver_s_roles_division_s_lineup_calendar_and_opening_posts_are_jobs_of_their_own(
    tmp_path, monkeypatch,
):
    """Results and attendance on, Pro (tier 1) and Am (tier 2), Liam and Marco seated in Pro and
    Conor in Am. Once the approval has run, its jobs are, in order: the save, the arming, each
    driver's roles, the batch notice, then for Pro and then for Am its lineup, its calendar, its
    opening standings and its opening sheet, then the notice's deletion, the review's channel told
    and the closing line. The modules' jobs are planned through the placements confirmed hook,
    called inside the save, on its connection, once for each division in tier order and handed the
    division's id and name; a further subscriber signed up to it sees the season already Ongoing on
    that connection, before it is committed."""
    league = await _league_for(tmp_path, monkeypatch, results=True, attendance=True)
    handed: list[tuple[Any, ...]] = []

    async def watching(db: Any, division_id: int, division_name: str) -> tuple[()]:
        cursor = await db.execute("SELECT stage FROM seasons WHERE id = ?", (SEASON_ID,))
        stage = (await cursor.fetchone())["stage"]
        handed.append((db.in_transaction, stage, division_id, division_name))
        return ()

    league.bot.placements_confirmed.subscribe(watching)
    await _pressed(league)

    await run_queue(league.bot)

    names = [job["name"] for job in await _jobs(league)]
    assert names == (
        ["apply", "arm"] + ["grant_roles"] * 3 + ["post_batch_notice"]
        + ["refresh_lineup", "post_calendar", "opening_standings", "opening_sheet"] * 2
        + ["delete_batch_notice", "tell_review_channel", "close"]
    )
    assert handed == [(True, "ONGOING", PRO, "Pro"), (True, "ONGOING", AM, "Am")]
    assert list(league.granted) == [LIAM, MARCO, CONOR]
    sends = [cid for kind, cid, _mid in league.events if kind == "send"]
    for pro, am in ((PRO_CH.lineup, AM_CH.lineup), (PRO_CH.calendar, AM_CH.calendar),
                    (PRO_CH.standings, AM_CH.standings),
                    (PRO_CH.attendance, AM_CH.attendance)):
        assert sends.index(pro) < sends.index(am)


async def test_a_driver_discord_reports_absent_is_passed_over_and_the_queue_runs_on(
    tmp_path, monkeypatch,
):
    league = await _league_for(tmp_path, monkeypatch)
    league.absent.add(LIAM)
    await _pressed(league)

    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    assert LIAM not in league.granted
    assert sorted(league.granted) == [MARCO, CONOR]
    assert (await _approval(league))["state"] == "DONE"


async def test_a_driver_discord_cannot_fetch_for_another_reason_stops_the_queue(
    tmp_path, monkeypatch,
):
    league = await _league_for(tmp_path, monkeypatch)
    league.fetch_fails[LIAM] = http_error(status=503, text="Service Unavailable")
    await _pressed(league)

    await run_queue(league.bot)

    assert await _stopped_at(league) == "grant_roles"
    assert LIAM not in league.granted


async def test_a_test_driver_is_granted_nothing(tmp_path, monkeypatch):
    """A test driver (104) placed at Golf in Am beside Conor."""
    league = await _league_for(tmp_path, monkeypatch, extra_drivers=True)
    await _pressed(league)

    await run_queue(league.bot)

    assert CONOR in league.granted
    assert TEST_DRIVER not in league.granted
    assert [job["name"] for job in await _jobs(league)].count("grant_roles") == 3


async def test_a_seat_with_no_team_role_grants_the_division_role_alone(tmp_path, monkeypatch):
    """Golf has no team role configured: Conor, seated there in Am, is granted Am's role
    alone, and the queue runs on."""
    from tests.support.season_league import GOLF

    league = await _league_for(tmp_path, monkeypatch)
    await league.write(
        "DELETE FROM team_role_configs WHERE team_name = "
        "(SELECT name FROM team_instances WHERE id = ?)", GOLF,
    )
    await _pressed(league)

    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    assert league.granted[CONOR] == [AM_ROLE]


@pytest.mark.parametrize(
    ("signup", "driver_role", "extra"),
    [
        pytest.param(
            False, True, [DRIVER_ROLE], id="signup-off-driver-role-set",
        ),
        pytest.param(False, False, [], id="signup-off-no-driver-role"),
        pytest.param(True, True, [], id="signup-on"),
    ],
)
async def test_the_driver_role_is_given_at_approval_only_with_signup_off(
    tmp_path, monkeypatch, signup, driver_role, extra,
):
    """#624. With the signup module off a driver is placed straight from Not Signed Up, and is
    given the league's driver role, where one is set, when the placements are confirmed, beside
    their division's and team's; with it on, the driver role was given at signup approval and the
    approval gives none. The season is in Placements: Liam and Marco at Echo in Pro, Conor and
    a fake driver (104) at Golf in Am. The signup module is off or on, and the league's driver
    role (820) set or not. A league admin presses Approve and the queue runs. Liam and Marco are
    given Pro's and Echo's roles, Conor Am's and Golf's, each with the driver role only
    where the signup module is off and a driver role set; the fake driver is given nothing."""
    from tests.support.season_league import driver_role_set

    league = await _league_for(tmp_path, monkeypatch, signup=signup, extra_drivers=True)
    if driver_role:
        await driver_role_set(league)
    await _pressed(league)

    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    assert {user: sorted(roles) for user, roles in league.granted.items()} == {
        LIAM: sorted([PRO_ROLE, ECHO_ROLE, *extra]),
        MARCO: sorted([PRO_ROLE, ECHO_ROLE, *extra]),
        CONOR: sorted([AM_ROLE, GOLF_ROLE, *extra]),
    }


@pytest.mark.parametrize(
    ("modules", "armed"),
    [
        pytest.param({"weather": True}, ["weather"], id="weather on"),
        pytest.param({"weather": False, "results": True}, ["results"],
                     id="weather off and results on"),
        pytest.param({"weather": False, "results": True, "test_mode": True}, [],
                     id="weather off and results on under test mode"),
        pytest.param({"weather": True, "results": True, "test_mode": True}, ["weather"],
                     id="weather and results on under test mode"),
        pytest.param({"weather": False, "results": True, "attendance": True},
                     ["results", "attendance"], id="weather off, results and attendance on"),
        pytest.param({"weather": False, "results": False}, ["results"],
                     id="weather and results off"),
        pytest.param({"weather": False, "results": False, "test_mode": True}, ["results"],
                     id="weather and results off under test mode"),
    ],
)
async def test_the_timed_work_is_armed_by_the_module_rules(tmp_path, monkeypatch, modules, armed):
    """Each round's result submission is armed whatever the modules, save under test mode with
    results on and weather off, where `/test-mode advance` opens it by hand (owner, "Fold them in"). A check-in
    is armed through attendance's leads against the queue's clock, never the wall clock, and only
    where attendance is on."""
    league = await _league_for(tmp_path, monkeypatch, **modules)
    await _pressed(league)

    await run_queue(league.bot)

    assert _armed(league) == {which: sorted(_all_rounds()) for which in armed}
    check_in = [each for each in leads_armed(league.bot.round_jobs)
                if any(lead.kind.startswith("rsvp_") for lead in each["leads"])]
    assert {each["now"] for each in check_in} == (
        {league.clock.now} if "attendance" in armed else set()
    )
    assert (await _approval(league))["state"] == "DONE"


@pytest.mark.parametrize("test_mode", [False, True], ids=["test mode off", "test mode on"])
async def test_a_season_with_weather_and_results_off_arms_a_result_submission_for_each_round(
    tmp_path, monkeypatch, test_mode,
):
    league = await _league_for(tmp_path, monkeypatch, weather=False, results=False,
                               test_mode=test_mode)
    await _pressed(league)

    await run_queue(league.bot)

    armed = leads_armed(league.bot.round_jobs)
    assert sorted(each["rnd"].id for each in armed) == sorted(_all_rounds()), league.armed
    for each in armed:
        assert [lead.kind for lead in each["leads"]] == ["results"]
        assert (each["season_number"], each["division_tier"]) == (
            SEASON_NUMBER, DIVISIONS[each["rnd"].division_id][1]
        )
    assert {each["now"] for each in armed} == {league.clock.now}


async def test_the_armed_submission_with_results_off_moves_each_round_on_so_the_division_finishes(
    tmp_path, monkeypatch,
):
    """Each armed job fired as the scheduler would fire it at its round's moment: each asks the
    change queue to open its round's submission, as the bot, and the queue is run. With results
    off every round is made FINAL, each division finishes, no channel is created and nothing is
    posted."""
    from leaguebot.framework.models.change import ChangeOrigin

    league = await _league_for(tmp_path, monkeypatch, weather=False, results=False)
    await _pressed(league)
    await run_queue(league.bot)
    fired = _armed(league).get("results", [])
    assert fired == sorted(_all_rounds())
    before = {cid: league.texts(cid) for cid in league.channels}

    for each in fired:
        await league.bot.change_queue.ask(
            "results.submission.open", {"round_id": each}, what="opening a results submission",
            origin=ChangeOrigin.BOT,
        )
    await run_queue(league.bot)

    rounds = await league.rows("SELECT status FROM rounds")
    assert {row["status"] for row in rounds} == {"FINAL"}
    divisions = await league.rows("SELECT status FROM divisions")
    assert {row["status"] for row in divisions} == {"FINISHED"}
    league.guild.create_text_channel.assert_not_awaited()
    assert {cid: league.texts(cid) for cid in league.channels} == before


#: The refusal of a Discard on the season's arming, privately and in the log channel.
CANNOT_DISCARD_ARMING = (
    "⛔ This job can't be discarded: without it no round of season 3 would ever run. Fix what "
    "stopped it and press **Retry**."
)


def _said_to(interaction: Any) -> list[str]:
    """What the presser was told."""
    calls = (interaction.response.send_message.await_args_list
             + interaction.followup.send.await_args_list)
    return [str(call.args[0] if call.args else call.kwargs.get("content", "")) for call in calls]


async def test_the_season_s_arming_cannot_be_discarded_and_once_retried_arms_every_round(
    tmp_path, monkeypatch,
):
    """The arming fails and stops the queue. A league admin's Discard on it is refused, privately
    and with one line in the log channel, and the queue stays stopped at the arming, the season
    left Ongoing. Once the arming is mended, Retry arms every round, and the reply names no timed
    work left unarmed."""
    league = await _league_for(tmp_path, monkeypatch, results=True)
    press = await _pressed(league)
    await _fail_arm(league)
    await run_queue(league.bot)
    assert await _stopped_at(league) == "arm"
    assert "arming the timed work of season 3" in league.log()
    assert (await league.season())["stage"] == "ONGOING"

    discarding = await discard_job(league.bot)

    assert CANNOT_DISCARD_ARMING in _said_to(discarding)
    refusals = [line for line in _log_lines(league)
                if line.startswith("⛔") and "can't be discarded" in line]
    assert len(refusals) == 1
    assert await _stopped_at(league) == "arm"
    assert league.armed == []

    league.arming_fails = None
    await retry_job(league.bot)

    assert _armed(league) == {"results": sorted(_all_rounds())}
    assert await stopped_job(league.db_path) is None
    assert APPROVED in reply(press)
    assert "timed work was not armed" not in reply(press)


async def test_a_stored_job_letting_go_of_the_setup_stops_the_queue_until_discarded(
    tmp_path, monkeypatch,
):
    """Season 3's approval was stored by a bot from before the setup was read from the database:
    its save has run, and its next job is the `forget_setup` the bot no longer defines. The queue
    stops at that job; a league admin's Discard drops it, and the approval goes on: the season's
    timed work is armed, nothing is left stopped, and the manager is told the season is
    approved."""
    league = await _league_for(tmp_path, monkeypatch, results=True)
    press = await _pressed(league)
    await _run_through(league, "apply")
    change_id = (await _approval(league))["id"]
    [apply_at] = [job["position"] for job in await _jobs(league) if job["name"] == "apply"]
    await league.write("UPDATE queued_change_steps SET position = -position - 1 "
                       "WHERE change_id = ? AND position > ?", change_id, apply_at)
    await league.write("UPDATE queued_change_steps SET position = -position "
                       "WHERE change_id = ? AND position < 0", change_id)
    await league.write("INSERT INTO queued_change_steps (change_id, position, name) "
                       "VALUES (?, ?, 'forget_setup')", change_id, apply_at + 1)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "forget_setup"

    await discard_job(league.bot)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert any(job["name"] == "arm" and job["done_at"] for job in await _jobs(league))
    assert APPROVED in reply(press)


async def test_a_round_amended_while_the_posts_wait_is_amended_on_the_ongoing_season(
    tmp_path, monkeypatch,
):
    """Stopped at Pro's lineup, `/round amend` moving Pro's round 1 a week later is offered as
    an amendment of the running season (decided 2026-09-22)."""
    from leaguebot.core.cogs.round_cog import RoundCog, _ConfirmView

    league = await _league_for(tmp_path, monkeypatch)
    _refused(league, PRO_CH.lineup)
    await _pressed(league)
    await run_queue(league.bot)
    assert await _stopped_at(league) == "refresh_lineup"

    amend = member_interaction(league.bot, user=tier_member("admin", member_id=ADMIN_ID))
    amend.guild = league.guild
    later = league.clock.now + timedelta(days=37)
    await undecorate(RoundCog.round_amend)(
        league.round_cog, amend, division_name="Pro", round_number=1,
        scheduled_at=later.strftime("%Y-%m-%dT%H:%M:%S"),
    )

    assert any(
        "**Amend Round 1** in division **Pro**" in str(call.args[0])
        and isinstance(call.kwargs.get("view"), _ConfirmView)
        for call in amend.followup.send.await_args_list if call.args
    )


async def test_the_calendar_is_posted_with_the_season_number_and_its_rounds_as_they_stand_when_it_runs(
    tmp_path, monkeypatch,
):
    """Images on with the calendar aspect: the drawing is handed season 3, and the rounds read
    when the calendar job runs, Pro's round 2 moved to Monza after the save."""
    league = await _league_for(tmp_path, monkeypatch, images=True)
    drawn = draw_calendars_with(league.bot, monkeypatch, CalendarDrawingStub()).asked

    await _pressed(league)
    await _run_through(league, "apply")
    await _edit_round(league)

    await run_queue(league.bot)

    pro = [each for each in drawn if each["division"] == "Pro"]
    assert pro and pro[-1]["season_number"] == 3
    assert pro[-1]["tracks"][1] == "Monza"
    assert "Monza" in league.texts(PRO_CH.calendar)[-1]


async def test_a_season_numbered_zero_is_drawn_as_zero_and_logged(tmp_path, monkeypatch, caplog):
    """A season number of 0 is a malformed row, `seasons.season_number` counting from one. The
    calendar is drawn with 0, never hidden, and the bot logs that it will draw "SEASON 0" (#213).
    The number is 0 in the database, where the approval reads the setup from.
    It replaces the deleted
    `test_do_approve_posting.py::test_a_season_with_no_number_still_draws_and_is_logged`."""
    league = await _league_for(tmp_path, monkeypatch, images=True)
    drawn = draw_calendars_with(league.bot, monkeypatch, CalendarDrawingStub()).asked
    await league.write("UPDATE seasons SET season_number = 0 WHERE id = ?", SEASON_ID)

    with caplog.at_level(logging.WARNING):
        await _pressed(league)
        await run_queue(league.bot)

    pro = [each for each in drawn if each["division"] == "Pro"]
    assert pro and pro[-1]["season_number"] is not None and pro[-1]["season_number"] == 0
    assert "SEASON 0" in caplog.text


async def test_the_approval_s_reply_names_a_calendar_s_notices_and_not_its_fallback(
    tmp_path, monkeypatch,
):
    """Season 3 approved with its calendars and lineups drawn as pictures: Pro's calendar drawing
    fails, Am's calendar draws with a notice, and Am's lineup draws with a notice of its own, each
    grouped by kind as the drawing hands it back. The log channel holds each in its job's line as
    it came, never bulleted again. The reply ends in one "Image notices" section listing Am's
    calendar and Am's lineup, each labelled as its log line names it, linked to the log channel's
    message holding its notice and listing it grouped, and not
    Pro's fallback, which is its job's own line [IMG-PST-025].
    No line of the approval's own in the log channel names a notice or the fallback: the
    drawing reports its notices itself (`tests/image/test_image_drawing_calendar.py`), and the job
    its fallback."""
    from tests.support.drawn_notices import logged_block, told_section
    from tests.support.lineup_drawing import LineupDrawingStub, draw_lineups_with

    league = await _league_for(tmp_path, monkeypatch, images=True)
    notice = "a fallback flag stood in for Monaco's"
    lineup_notice = "a fallback portrait stood in for Conor's"
    grouped = ("Artwork not supplied by the league", f"- `round_1_flag` — {notice}")
    lineup_grouped = (
        "Artwork not supplied by the league", f"- `driver_portrait_1` — {lineup_notice}"
    )
    png = tmp_path / "lineup.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")

    class _ProFails(CalendarDrawingStub):
        """Pro's drawing raises; Am's draws with the notice."""

        async def draw_calendar(self, division: Any, *args: Any, **kwargs: Any) -> Any:
            self.fault = RuntimeError("the template has no rows") if division.name == "Pro" else None
            return await super().draw_calendar(division, *args, **kwargs)

    draw_calendars_with(league.bot, monkeypatch, _ProFails(notices=grouped))
    draw_lineups_with(league.bot, monkeypatch, LineupDrawingStub(
        by_division={AM: {"picture": png, "notices": lineup_grouped}},
    ))
    press = await _pressed(league)

    await run_queue(league.bot)

    def _link(words: str, drawn: str, notices: tuple[str, ...]) -> str:
        [(held, line)] = [(n, line) for n, line in enumerate(_log_lines(league), 1)
                          if words in line and drawn in line]
        assert f"| {logged_block(drawn, notices)}" in line, line
        return f"https://discord.test/{held}"

    def _listed(drawn: str, words: str, notices: tuple[str, ...]) -> str:
        section = told_section(drawn, _link(words, drawn, notices), notices)
        return section.removeprefix("⚠️ **Image notices**\n")

    told = reply(press)
    assert told.count("⚠️ **Image notices**") == 1, told
    assert "\n\n⚠️ **Image notices**\n" in told, told
    am_calendar = "calendar — Season 3 Am"
    assert _listed(am_calendar, notice, grouped) in told, told
    assert _listed("lineup — Am", lineup_notice, lineup_grouped) in told, told
    assert "Calendar images" not in told
    assert "the template has no rows" not in told
    assert "calendar — Season 3 Pro" not in told
    assert not [line for line in _log_lines(league)
                if "| /season placements-review |" in line
                and (notice in line or lineup_notice in line or "the template has no rows" in line)]


async def test_the_approval_s_reply_names_the_opening_standings_and_sheet_drawn_with_notices(
    tmp_path, monkeypatch,
):
    """Season 3 approved with images, results and attendance on, the standings and attendance
    graphics switched on and their templates sound, and the calendars and lineups posted as text.
    Each opening standings picture (the drivers' and the teams' championships of Pro and of Am)
    and each opening attendance sheet (Pro's and Am's) draws as a PNG with one font substituted,
    a font of its own. In the log channel, every picture's notice is held once, in a block that
    opens with the member and the change ("| the ✅ Approve button of `/season
    placements-review` |") and then "Image render notices — <picture>:". The reply ends in one "Image notices" section listing every one of the
    six pictures under the name its log line gives it, each linked to the log channel's message
    holding it, and its notice beneath ([IMG-PST-025]; issue
    #635)."""
    from leaguebot.image.models.image_module import RenderNotice
    from leaguebot.image.services.aspects import image_attendance_post, image_standings_post
    from leaguebot.image.services.aspects.image_attendance_post import SheetRender
    from tests.support.lineup_drawing import LineupDrawingStub, draw_lineups_with

    league = await _league_for(
        tmp_path, monkeypatch, images=True, results=True, attendance=True,
    )
    league.bot.image_config_service.is_aspect_enabled = AsyncMock(return_value=True)
    standings_pictures_are_due(monkeypatch)
    draw_calendars_with(league.bot, monkeypatch, CalendarDrawingStub(wanted=False))
    draw_lineups_with(league.bot, monkeypatch, LineupDrawingStub(wanted=False))
    monkeypatch.setattr(league.bot.image_drawing, "attendance_wanted",
                        AsyncMock(return_value=True))
    fonts: list[str] = []

    def _drawn(stem: str) -> tuple[Any, RenderNotice]:
        fonts.append(f"Font{len(fonts) + 1}")
        png = tmp_path / f"{stem}_{len(fonts)}.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\n")
        return png, RenderNotice(
            image_type=stem, notice_kind="FONT_SUBSTITUTED", field_id="driver_name_1",
            detail=f"{fonts[-1]} was unavailable, so a substitute was drawn",
        )

    async def _standings(*_args: Any, **_kwargs: Any) -> Any:
        png, notice = _drawn("standings_drivers")
        return SimpleNamespace(notices=[notice], problem=None, posts_image=True, png_paths=[png])

    async def _sheet(*_args: Any, **_kwargs: Any) -> Any:
        png, notice = _drawn("attendance_sheet")
        return SheetRender(png=png, notices=[notice])

    monkeypatch.setattr(image_standings_post, "render_png", _standings)
    monkeypatch.setattr(image_attendance_post, "render_sheet", _sheet)
    press = await _pressed(league)

    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    assert len(fonts) == 6, fonts
    told = reply(press)
    assert told.count("⚠️ **Image notices**") == 1, told
    assert "\n\n⚠️ **Image notices**\n" in told, told
    opening = "| the ✅ Approve button of `/season placements-review` | Image render notices — "
    for font in fonts:
        held = [(n, line) for n, line in enumerate(_log_lines(league), 1) if font + " " in line]
        assert len(held) == 1, (font, _log_lines(league))
        n, line = held[0]
        block = line[line.rindex(opening, 0, line.index(font + " ")):]
        label = block.removeprefix(opening).split(":\n", 1)[0]
        assert f"**{label}** ([see them in the log](https://discord.test/{n}))" in told, told
        assert told.count(font + " ") == 1, told


#: Each post retried: its job, its channel, the modules it needs, and where it reaches for its
#: picture, stubbed to stand aside so that the text follows on every host, whether or not it
#: carries the rasteriser: the module (for the lineup and the calendar, the drawing the builder
#: handed the league's bot, read from the league), the function, what the stub returns, and the
#: gates on the same target answered as given, so that the first try reaches for the picture.
_RETRIED_POSTS = {
    "the lineup": (
        "refresh_lineup", lambda chans: chans.lineup, {},
        (lambda league: league.bot.image_drawing, "draw_lineup",
         SimpleNamespace(path=None, problem=None, notices=()), {"lineup_wanted": True}),
    ),
    "the calendar": (
        "post_calendar", lambda chans: chans.calendar, {},
        (lambda league: league.bot.image_drawing, "draw_calendar",
         SimpleNamespace(path=None, problem=None, notices=()), {}),
    ),
    "the opening standings": (
        "opening_standings", lambda chans: chans.standings, {"results": True},
        (lambda league: league.bot.image_drawing, "draw_standings",
         StandingsDrawn(), {}),
    ),
    "the opening sheet": (
        "opening_sheet", lambda chans: chans.attendance, {"attendance": True},
        (lambda league: league.bot.image_drawing, "attendance_wanted", False, {}),
    ),
}


@pytest.mark.parametrize("post", [
    pytest.param("the calendar"),
    pytest.param("the lineup"),
    pytest.param("the opening sheet"),
    pytest.param("the opening standings"),
])
async def test_a_retried_post_is_posted_as_text(tmp_path, monkeypatch, post):
    """Images on, every aspect on: Pro's channel refuses the first send. The first try reaches
    for the picture, Pro's retry does not and posts the text, and Am's post, a first try of its
    own, reaches for it again."""
    import importlib

    job, which, modules, (module, name, returned, gates) = _RETRIED_POSTS[post]
    league = await _league_for(tmp_path, monkeypatch, images=True, **modules)
    league.bot.image_config_service.is_aspect_enabled = AsyncMock(return_value=True)
    cid = which(PRO_CH)
    league.channel(cid).send_fails = http_error(status=503, text="Service Unavailable")
    await _pressed(league)
    draw = AsyncMock(return_value=returned)
    if post == "the opening standings":
        standings_pictures_are_due(monkeypatch)
    target = importlib.import_module(module) if isinstance(module, str) else module(league)
    # The drawing gains the lineup with the build, so its part is set where it is not there yet.
    monkeypatch.setattr(target, name, draw, raising=isinstance(module, str))
    for gate, answer in gates.items():
        monkeypatch.setattr(target, gate, AsyncMock(return_value=answer), raising=False)

    await run_queue(league.bot)
    assert await _stopped_at(league) == job
    assert draw.await_count == 1, "the first try did not reach for the picture"

    league.channel(cid).send_fails = None
    await retry_job(league.bot)

    assert league.texts(cid), "nothing was posted on the retry"
    assert league.channel(cid).files[-1] is None
    assert league.texts(which(AM_CH)), "Am's post did not follow the retry"
    assert draw.await_count == 2, "the retry reached for the picture"


async def test_a_failed_opening_standings_post_leaves_one_copy_once_retried(
    tmp_path, monkeypatch,
):
    """Images and results on, the standings aspect on, and neither graphic drawn, so Pro's
    opening standings go out as one table per championship. Pro's standings channel accepts the
    drivers' table and refuses the teams', so the queue stops at the job; Retry, the channel
    accepting everything. Afterwards the channel holds one drivers' table and one teams' table,
    not a second drivers' copy beside the first (#439). Only the outcome is pinned: whether the
    first copy comes down with the failure or at the start of the next try is the build's to
    choose."""
    from leaguebot.image.services.aspects.image_standings_post import StandingsDrawn

    league = await _league_for(tmp_path, monkeypatch, images=True, results=True)
    league.bot.image_config_service.is_aspect_enabled = AsyncMock(return_value=True)
    standings_pictures_are_due(monkeypatch)
    monkeypatch.setattr(league.bot.image_drawing, "draw_standings", AsyncMock(
        return_value=StandingsDrawn(applicable=True)
    ))
    standings = league.channel(PRO_CH.standings)
    standings.fail_when = lambda content, _kwargs: "**Team Standings**" in (content or "")
    await _pressed(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "opening_standings"

    standings.fail_when = None
    await retry_job(league.bot)

    standing = [message.content or "" for message in standings.messages.values()]
    assert sum(text.count("**Driver Standings**") for text in standing) == 1, standing
    assert sum(text.count("**Team Standings**") for text in standing) == 1, standing


async def _opening_standings_posted_in_part(league: Any, monkeypatch: Any) -> list[int]:
    """Images and results on, the standings aspect on, neither graphic drawn: Pro's standings
    channel takes the drivers' table and refuses the teams', so the queue stops at
    `opening_standings`. The refusal is then cleared. Returns the ids standing in the channel,
    the drivers' table alone."""
    from leaguebot.image.services.aspects.image_standings_post import StandingsDrawn

    league.bot.image_config_service.is_aspect_enabled = AsyncMock(return_value=True)
    standings_pictures_are_due(monkeypatch)
    monkeypatch.setattr(league.bot.image_drawing, "draw_standings", AsyncMock(
        return_value=StandingsDrawn(applicable=True)
    ))
    standings = league.channel(PRO_CH.standings)
    standings.fail_when = lambda content, _kwargs: "**Team Standings**" in (content or "")

    await run_queue(league.bot)
    assert await _stopped_at(league) == "opening_standings"
    standings.fail_when = None
    standing = sorted(standings.messages)
    texts = [standings.messages[mid].content or "" for mid in standing]
    assert sum("**Driver Standings**" in text for text in texts) == 1, texts
    assert not any("**Team Standings**" in text for text in texts), texts
    return standing


def _tables(channel: Any) -> tuple[int, int]:
    """How many drivers' and teams' tables stand in *channel*."""
    texts = [message.content or "" for message in channel.messages.values()]
    return (sum(text.count("**Driver Standings**") for text in texts),
            sum(text.count("**Team Standings**") for text in texts))


async def test_an_earlier_opening_standings_copy_that_will_not_delete_stops_the_queue_again(
    tmp_path, monkeypatch,
):
    """Pro's drivers' table went out and its teams' table was refused, so the queue stopped at
    the opening standings. The drivers' table is made to refuse deletion, then Retry: the earlier
    copy cannot come down, so the job stops again, keeping the id still to remove, and posts no
    second drivers' table beside it. Once deletion is allowed, Retry takes the copy down and
    posts both: one drivers' and one teams' table stand (#439, issue-2-2)."""
    league = await _league_for(tmp_path, monkeypatch, images=True, results=True)
    await _pressed(league)
    earlier = await _opening_standings_posted_in_part(league, monkeypatch)
    standings = league.channel(PRO_CH.standings)
    deleting = {mid: standings.messages[mid].delete for mid in earlier}
    for mid in earlier:
        standings.messages[mid].delete = AsyncMock(
            side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
        )

    await retry_job(league.bot)

    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "opening_standings"
    assert sorted(stopped["result"]["new"]) == earlier
    assert sorted(standings.messages) == earlier
    assert _tables(standings) == (1, 0)

    for mid, delete in deleting.items():
        standings.messages[mid].delete = delete
    await retry_job(league.bot)

    assert await _stopped_at(league) is None
    assert not set(earlier) & set(standings.messages)
    assert _tables(standings) == (1, 1)


def _names_for_deletion_by_hand(line: str, cid: int, ids: list[int]) -> bool:
    """Whether *line* names the messages *ids* left standing in channel *cid* for deletion by
    hand, by the channel and the message ids, as slice 2's part-posted table is named, or by each
    message's link, in any form ending in the channel and message ids (`message_link`'s
    `https://discord.com/channels/{server}/{channel}/{message}`, or a message's `jump_url`)."""
    linked = all(re.search(rf"https?://\S+/{cid}/{mid}\b", line) for mid in ids)
    named = f"<#{cid}>" in line and all(str(mid) in line for mid in ids)
    return "by hand" in line and (linked or named)


async def test_a_discarded_part_posted_opening_standings_names_the_table_left_standing(
    tmp_path, monkeypatch,
):
    """Pro's drivers' table went out and its teams' table was refused, so the queue stopped at
    the opening standings; a league admin discards it. The drivers' table still stands in Pro's
    standings channel, so the reply's not-done section and the "Placements confirmed" line's
    "not done:" lines name it, by its link or by its channel and message id, for deletion by hand,
    as slice 2 names a part-posted table (#439)."""
    league = await _league_for(tmp_path, monkeypatch, images=True, results=True)
    press = await _pressed(league)
    standing = await _opening_standings_posted_in_part(league, monkeypatch)

    await discard_job(league.bot)

    assert sorted(league.channel(PRO_CH.standings).messages) == standing
    assert APPROVED in reply(press)
    # The standings not posted and the table left standing are two lines of their own, in the
    # reply's bullets and in the log line's "not done:" entries alike: never run together.
    not_posted = _DISCARDED["opening_standings"][1]
    confirmed = _confirmed_lines(league)
    assert len(confirmed) == 1
    for lines, shown in (
        (_not_done(reply(press)), reply(press)),
        (confirmed[0].split("\n  not done: ")[1:], confirmed[0]),
    ):
        assert not_posted in lines, shown
        left = [line for line in lines
                if _names_for_deletion_by_hand(line, PRO_CH.standings, standing)]
        assert len(left) == 1, shown
        assert left[0].startswith("**Pro** — a part of its opening standings was posted"), shown
        assert "could not be posted" not in left[0], shown


async def test_a_discard_after_the_kept_table_was_removed_names_nothing_for_deletion_by_hand(
    tmp_path, monkeypatch,
):
    """Pro's drivers' table went out and its teams' table was refused, so the queue stopped at
    the opening standings. Retry, the channel now refusing the drivers' table outright: the try
    takes the kept table down, posts nothing, and the queue stops again; a league admin
    discards. No table stands in the channel, so neither the reply's not-done section nor the
    "Placements confirmed" line's "not done:" lines name one for deletion by hand, while the
    standings are still named as not posted (#439)."""
    league = await _league_for(tmp_path, monkeypatch, images=True, results=True)
    press = await _pressed(league)
    earlier = await _opening_standings_posted_in_part(league, monkeypatch)
    standings = league.channel(PRO_CH.standings)
    standings.fail_when = lambda content, _kwargs: "**Driver Standings**" in (content or "")

    await retry_job(league.bot)
    assert await _stopped_at(league) == "opening_standings"
    assert not set(earlier) & set(standings.messages), "the kept drivers' table still stands"
    assert _tables(standings) == (0, 0)

    await discard_job(league.bot)

    assert APPROVED in reply(press)
    not_posted = _DISCARDED["opening_standings"][1]
    bullets = _not_done(reply(press))
    assert any(bullet.startswith(not_posted) for bullet in bullets), reply(press)
    assert not any("by hand" in bullet and "opening standings" in bullet
                   for bullet in bullets), reply(press)
    confirmed = _confirmed_lines(league)
    assert len(confirmed) == 1
    not_done = confirmed[0].split("\n  not done: ")[1:]
    assert any(line.startswith(not_posted) for line in not_done), confirmed[0]
    assert not any("by hand" in line and "opening standings" in line
                   for line in not_done), confirmed[0]


async def test_a_discard_after_the_standings_channel_was_deleted_names_nothing_for_deletion_by_hand(
    tmp_path, monkeypatch,
):
    """Pro's drivers' table went out and its teams' table was refused, so the queue stopped at
    the opening standings. Pro's standings channel is then deleted from the server, the kept
    table with it, and Retry: the try finds no standings channel to post in, and the queue stops
    again; a league admin discards. No table stands anywhere, so neither the reply's not-done
    section nor the "Placements confirmed" line's "not done:" lines name one for deletion by
    hand, while the standings are still named as not posted (#439)."""
    league = await _league_for(tmp_path, monkeypatch, images=True, results=True)
    press = await _pressed(league)
    await _opening_standings_posted_in_part(league, monkeypatch)
    league.remove_channel(PRO_CH.standings)

    await retry_job(league.bot)
    assert await _stopped_at(league) == "opening_standings"

    await discard_job(league.bot)

    assert APPROVED in reply(press)
    not_posted = _DISCARDED["opening_standings"][1]
    bullets = _not_done(reply(press))
    assert any(bullet.startswith(not_posted) for bullet in bullets), reply(press)
    assert not any("by hand" in bullet and "opening standings" in bullet
                   for bullet in bullets), reply(press)
    confirmed = _confirmed_lines(league)
    assert len(confirmed) == 1
    not_done = confirmed[0].split("\n  not done: ")[1:]
    assert any(line.startswith(not_posted) for line in not_done), confirmed[0]
    assert not any("by hand" in line and "opening standings" in line
                   for line in not_done), confirmed[0]


async def test_kept_opening_standings_are_removed_from_the_channel_they_were_posted_in(
    tmp_path, monkeypatch,
):
    """Pro's drivers' table went out and its teams' table was refused, so the queue stopped at
    the opening standings. Pro's standings channel is then set to another channel, and Retry.
    The kept drivers' table comes down from the channel it was posted in, and the channel set
    since gets one drivers' and one teams' table and has nothing deleted (#439)."""
    from tests.support.review_league import channel

    league = await _league_for(tmp_path, monkeypatch, images=True, results=True)
    await _pressed(league)
    earlier = await _opening_standings_posted_in_part(league, monkeypatch)
    moved_to = 699
    league.channels[moved_to] = league._recording(channel(moved_to, league.events))
    league.channels[moved_to].guild = league.guild
    await league.write(
        "UPDATE division_results_config SET standings_channel_id = ? WHERE division_id = ?",
        moved_to, PRO,
    )

    await retry_job(league.bot)

    assert await _stopped_at(league) is None
    first = league.channel(PRO_CH.standings)
    assert not set(earlier) & set(first.messages), "the kept drivers' table still stands"
    assert _tables(first) == (0, 0)
    assert _tables(league.channel(moved_to)) == (1, 1)
    assert not [event for event in league.events
                if event[0] == "delete" and event[1] == moved_to]


async def test_the_opening_sheet_with_no_channel_stops_the_queue(tmp_path, monkeypatch):
    """Attendance is on, and Approve is pressed with every channel set, Am's attendance channel
    included, and the season is saved. Am's attendance channel is then cleared before the rest of
    the queue runs: Pro's opening sheet is posted, and the queue stops at Am's, its stop line
    naming the command that sets the channel, rather than Am's sheet completing having posted
    nothing."""
    league = await _league_for(tmp_path, monkeypatch, attendance=True)
    await _pressed(league)
    await _run_through(league, "apply")
    await league.write(
        "UPDATE attendance_division_config SET attendance_channel_id = NULL WHERE division_id = ?",
        AM,
    )

    await run_queue(league.bot)

    job = await stopped_job(league.db_path)
    assert job is not None and job["name"] == "opening_sheet"
    assert json.loads(job["payload"])["division_id"] == AM
    assert len(league.texts(PRO_CH.attendance)) == 1
    assert "/attendance channel attendance" in league.log()


async def test_the_approval_s_lineup_with_no_channel_stops_the_queue(tmp_path, monkeypatch):
    """Approve is pressed with every channel set, Am's lineup channel included. Am's lineup
    channel is cleared once the season is saved, before the rest of the queue runs: Pro's lineup
    is posted, and the queue stops at Am's, its stop line naming the command that sets the
    channel, rather than Am's lineup completing having posted nothing."""
    league = await _league_for(tmp_path, monkeypatch)
    await _pressed(league)
    await _run_through(league, "apply")
    await league.write("UPDATE divisions SET lineup_channel_id = NULL WHERE id = ?", AM)

    await run_queue(league.bot)

    job = await stopped_job(league.db_path)
    assert job is not None and job["name"] == "refresh_lineup"
    assert json.loads(job["payload"])["division_id"] == AM
    assert len(league.texts(PRO_CH.lineup)) == 1
    assert "/division lineup-channel" in league.log()


async def test_the_batch_notice_brackets_the_posts_in_the_review_s_channel(
    tmp_path, monkeypatch,
):
    league = await _league_for(tmp_path, monkeypatch, results=True, attendance=True)
    await _pressed(league)

    await run_queue(league.bot)

    review_sends = [mid for kind, cid, mid in league.events
                    if kind == "send" and cid == REVIEW_CHANNEL]
    texts = league.texts(REVIEW_CHANNEL)
    notice = review_sends[texts.index(
        "🎨 Posting lineups, calendars and opening classifications — one moment."
    )]
    division_channels = set(vars(PRO_CH).values()) | set(vars(AM_CH).values())
    posts = [i for i, (kind, cid, _mid) in enumerate(league.events)
             if kind == "send" and cid in division_channels]
    posted = league.events.index(("send", REVIEW_CHANNEL, notice))
    deleted = league.events.index(("delete", REVIEW_CHANNEL, notice))
    assert posts and posted < min(posts) and deleted > max(posts)


def _mentions_of(league: Any, cid: int, text: str) -> Any:
    """Whom the one post to channel *cid* holding *text* was let notify."""
    [call] = [call for call in league.channels[cid].send.await_args_list
              if text in str(call.args[0] if call.args else call.kwargs.get("content", ""))]
    return notified(call.kwargs.get("allowed_mentions"))


async def test_the_season_approval_drawing_notice_notifies_nobody(tmp_path, monkeypatch):
    """Season 3 is approved with results and attendance on. The notice that its lineups,
    calendars and opening classifications are being posted, in the review's channel, notifies
    nobody."""
    league = await _league_for(tmp_path, monkeypatch, results=True, attendance=True)
    await _pressed(league)

    await run_queue(league.bot)

    assert _mentions_of(league, REVIEW_CHANNEL, "🎨 Posting lineups") == NOBODY


async def _fail_the_notice_post(league: Any) -> None:
    _refuse_starting(league, REVIEW_CHANNEL, "🎨")


async def _fail_the_notice_delete(league: Any) -> None:
    await _run_through(league, "post_batch_notice")
    for message in league.review_channel.messages.values():
        if str(message.content).startswith("🎨"):
            message.delete = AsyncMock(
                side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
            )


async def test_a_discarded_save_approves_nothing_and_says_to_review_again(tmp_path, monkeypatch):
    league = await _league_for(tmp_path, monkeypatch)
    press = await _pressed(league)

    with _failing_save():
        await run_queue(league.bot)
        await discard_job(league.bot)

    assert NOT_SAVED in reply(press)
    assert APPROVED not in reply(press)
    assert (await league.season())["stage"] == "PLACEMENTS"
    assert _confirmed_lines(league) == []
    assert league.armed == [] and league.granted == {}


async def _fail_arm(league: Any) -> None:
    league.arming_fails = RuntimeError("the job store is locked")


async def _fail_grant(league: Any) -> None:
    league.grant_fails[LIAM] = http_error(discord.Forbidden, status=403,
                                           text="Missing Permissions")


async def _fail_lineup(league: Any) -> None:
    _refused(league, PRO_CH.lineup)


async def _fail_calendar(league: Any) -> None:
    _refused(league, PRO_CH.calendar)


async def _fail_standings(league: Any) -> None:
    _refused(league, PRO_CH.standings)


async def _fail_sheet(league: Any) -> None:
    _refused(league, PRO_CH.attendance)


#: Each job after the save, made to fail; the line naming it once discarded. Neither the arming
#: nor the letting go of the setup is among them: neither can be discarded (#439, slice 4b,
#: amendment A; slice 8).
_DISCARDED = {
    "grant_roles": (_fail_grant, f"<@{LIAM}> — their roles could not be granted. Give them "
                    "their division's and team's roles by hand."),
    "post_batch_notice": (_fail_the_notice_post, "The notice that the season's posts were being "
                          "made could not be posted."),
    "refresh_lineup": (_fail_lineup, "**Pro** — its lineup could not be posted. No command posts "
                       "it again; it is posted with the next change to its drivers."),
    "post_calendar": (_fail_calendar, "**Pro** — its calendar could not be posted. Run "
                      "`/division calendar-sync`."),
    "opening_standings": (_fail_standings, "**Pro** — its opening standings could not be "
                          "posted. No command posts them again; the first round's results post "
                          "the standings as usual."),
    "opening_sheet": (_fail_sheet, "**Pro** — its opening attendance sheet could not be posted. "
                      "No command posts it again; the first round's attendance posts the sheet "
                      "as usual."),
    "delete_batch_notice": (_fail_the_notice_delete, "The notice that the season's posts were "
                            "being made could not be deleted"),
}


#: How the stop notice names each module's opening post, as it always has.
_MODULE_STOP_LINES = {
    "opening_standings": "posting the opening standings of **Pro**",
    "opening_sheet": "posting the opening attendance sheet of **Pro**",
}


@pytest.mark.parametrize("job", list(_DISCARDED))
async def test_each_discarded_post_is_named_under_not_everything_could_be_done(
    tmp_path, monkeypatch, job,
):
    """Results and attendance on: each job after the save is made to fail in Pro, the queue
    stops at it, and a league admin discards it. The approval still succeeds, and the job is
    named, word for word, under "Not everything could be done" in the reply and as a "not done"
    line on the approval's log line. A module's opening post is named in the stop notice as it
    always has been."""
    fail, line = _DISCARDED[job]
    league = await _league_for(tmp_path, monkeypatch, results=True, attendance=True)
    press = await _pressed(league)
    await fail(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == job
    if job in _MODULE_STOP_LINES:
        assert _MODULE_STOP_LINES[job] in league.log()
    await discard_job(league.bot)

    assert APPROVED in reply(press)
    if job == "delete_batch_notice":
        # The bullet goes on to link the notice that stands and to bid it be deleted by hand.
        whole = re.escape(line) + r" \(https://discord\.test/\d+/\d+\): delete it by hand\."
        assert any(re.fullmatch(whole, bullet) for bullet in _not_done(reply(press)))
    else:
        assert line in _not_done(reply(press))
    confirmed = _confirmed_lines(league)
    logged = line.replace(f"<@{LIAM}>", f"`<@{LIAM}>`")  # the log's mentions are in backticks
    assert len(confirmed) == 1 and f"\n  not done: {logged}" in confirmed[0]
    assert (await _approval(league))["state"] == "DONE"


@pytest.mark.parametrize(
    ("job", "division"),
    [("opening_standings", "Pro"), ("opening_sheet", "Am")],
    ids=["results' opening standings", "attendance's opening sheet"],
)
async def test_an_opening_post_stops_where_the_league_s_server_is_not_in_the_cache(
    job: str, division: str, tmp_path: Any
) -> None:
    """The opening post's job, as the builder signs its module up (results' standings,
    attendance's sheet), runs while the league's server is set up but not in the bot's cache. It
    raises GuildUnavailable, a failure on Discord's side the queue stops on, rather than ending
    as done with nothing posted."""
    from datetime import datetime

    from leaguebot.__main__ import _sign_up_to_placements_confirmed
    from leaguebot.framework.models.change import GuildUnavailable
    from leaguebot.framework.services.queue.change_types import StepContext

    settings = SimpleNamespace(get_league_server_id=AsyncMock(return_value=1))
    bot = SimpleNamespace(
        module_service=MagicMock(spec=ModuleService),
        config_service=settings,
        league_settings=settings,
        get_guild=lambda _server_id: None,
        image_drawing=MagicMock(),
        driver_names_read=AwaitedHook(),
    )
    _sign_up_to_placements_confirmed(bot)
    steps = {name: step for defined in bot.placements_confirmed_steps.call()
             for name, step in defined.items()}
    ctx = StepContext(
        bot=bot, db_path=str(tmp_path / "bot.db"), change_id=1, kind="season.approve", payload={},
        what="approving the season", actor_id=None, actor_name=None, named="Tester",
        steps=(), now=datetime(2026, 10, 1, 12, tzinfo=timezone.utc), step_name=job,
        step_payload={"division_id": 7, "division_name": division},
    )

    with pytest.raises(GuildUnavailable):
        await steps[job].run(ctx)


@pytest.mark.parametrize(
    ("job", "owner", "fail"),
    [
        ("opening_standings", "leaguebot.results.services.standings.season_standings_posts",
         _fail_standings),
        ("opening_sheet", "leaguebot.attendance.services.sheet.sheet_posting", _fail_sheet),
    ],
    ids=["results' opening standings", "attendance's opening sheet"],
)
async def test_a_discarded_module_job_is_named_in_its_own_step_s_words(
    tmp_path, monkeypatch, job, owner, fail,
):
    """Results and attendance on. The module that owns the job defines its step with words of its
    own for a discard ("<job> of Pro, in its own words"); Pro's post fails, the queue stops at it,
    and a league admin discards it. Those words, and no others core keeps, are what the reply's
    "Not everything could be done" and the approval's log line name."""
    import dataclasses
    import importlib

    module = importlib.import_module(owner)
    defined = module.opening_steps

    def reworded(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return {
            name: dataclasses.replace(
                step,
                not_done=lambda view: f"{view.name} of {view.payload['division_name']}, in its "
                "own words",
            )
            for name, step in defined(*args, **kwargs).items()
        }

    monkeypatch.setattr(module, "opening_steps", reworded)
    league = await _league_for(tmp_path, monkeypatch, results=True, attendance=True)
    press = await _pressed(league)
    await fail(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == job
    await discard_job(league.bot)

    line = f"{job} of Pro, in its own words"
    assert line in _not_done(reply(press))
    assert _DISCARDED[job][1] not in _not_done(reply(press))
    confirmed = _confirmed_lines(league)
    assert len(confirmed) == 1 and f"\n  not done: {line}" in confirmed[0]


async def test_no_separate_opening_classification_line_is_written(tmp_path, monkeypatch):
    """Each opening post is a job of the approval, and one discarded is named on the approval's
    own line (the test above). The separate "| Opening classification" report line goes with
    `post_opening_classifications` (plan 2.3): it is not written when Pro's opening standings and
    sheet fail and are discarded. It replaces what the deleted
    `test_do_approve_posting.py::test_the_opening_classification_report_names_the_member_who_approved`
    pinned as present."""
    league = await _league_for(tmp_path, monkeypatch, results=True, attendance=True)
    await _pressed(league)
    await _fail_standings(league)
    await _fail_sheet(league)

    await run_queue(league.bot)
    discarded: list[str] = []
    for _ in range(10):
        job = await _stopped_at(league)
        if job is None:
            break
        discarded.append(job)
        await discard_job(league.bot)

    assert sorted(discarded) == ["opening_sheet", "opening_standings"]
    assert len(_confirmed_lines(league)) == 1
    assert not any("| Opening classification" in line for line in _log_lines(league))


async def test_one_line_records_the_approval_after_the_last_job(tmp_path, monkeypatch):
    """The approval's one line is written after its last job, and names the season by its number
    alone: no `season_id:` line gives its database id (#803)."""
    league = await _league_for(tmp_path, monkeypatch)
    await _pressed(league)

    await _run_through(league, "tell_review_channel")
    assert _confirmed_lines(league) == []
    await run_queue(league.bot)

    # As the log channel carries every line: its mentions in backticks, the separator beneath.
    assert _confirmed_lines(league) == [
        f"`Admin` (`<@{ADMIN_ID}>`) | /season placements-review | Placements confirmed\n"
        "  season: 3\n" + "―" * 36
    ]


async def test_a_stop_before_the_save_approves_once_on_restart(tmp_path, monkeypatch):
    league = await _league_for(tmp_path, monkeypatch)
    await _pressed(league)
    with _failing_save():
        await run_queue(league.bot)
    assert await _stopped_at(league) == "apply"

    await league.restart()
    await retry_job(league.bot)

    assert (await league.season())["stage"] == "ONGOING"
    assert len(_confirmed_lines(league)) == 1
    assert sorted(league.granted[LIAM]) == sorted([PRO_ROLE, ECHO_ROLE])


# ── A save stopped and tried again is judged again ──────────────────────────────────
#
# The queue judges a change only before it starts, and the save reads nothing but its own
# connection, so a save stopped and retried would otherwise commit the season as it stands at
# the retry. Core specification: what can change while the confirmation waits is judged again
# when it is carried out (#439, code-1-2).


def _save_fails_once() -> ExitStack:
    """The save's commitment of the placements raises the first time only, as a passing fault
    of the database would; every later save goes through."""
    from leaguebot.core.services.seasons import season_service

    real = season_service.commit_placements_on
    tries = {"n": 0}

    async def _once(*args: Any, **kwargs: Any) -> Any:
        tries["n"] += 1
        if tries["n"] == 1:
            raise RuntimeError("disk I/O error")
        return await real(*args, **kwargs)

    return _everywhere("commit_placements_on", _once)


async def _window_opening_soon(league: Any) -> None:
    """Pro's round 1 is moved so that its check-in notice (five days before it, attendance on)
    opens five minutes after "now": the press and the first try find nothing gone by."""
    soon = league.clock.now + timedelta(days=5, minutes=5)
    await league.write(
        "UPDATE rounds SET scheduled_at = ? WHERE id = ?",
        soon.astimezone(timezone.utc).isoformat(), round_id(PRO, 1),
    )


async def _pass_the_window(league: Any) -> None:
    """Ten minutes on: the check-in notice has opened, and the reply can still be updated."""
    league.clock.advance(minutes=10)


#: What changes while the save is stopped: what sets the league up before the press, what
#: changes it, and the reply's words for the refusal.
_WHILE_STOPPED = {
    "a round edited": (None, _edit_round, _REFUSALS["a round edited"][2]),
    "a division's role deleted": (
        None, _delete_division_role, _REFUSALS["a division's role deleted"][2],
    ),
    "a division's role moved above the bot's": (
        None, division_role_above_the_bot,
        _REFUSALS["a division's role moved above the bot's"][2],
    ),
    "a window passed": (_window_opening_soon, _pass_the_window, _REFUSALS["a date passed"][2]),
    "a signup channel deleted": (
        signup_channel_set, _delete_signup_channel, _REFUSALS["a signup channel deleted"][2],
    ),
}


async def _points_copied(league: Any) -> list[dict[str, Any]]:
    return await league.rows("SELECT * FROM season_points_entries WHERE season_id = ?", SEASON_ID)


@pytest.mark.parametrize("change", _changes(_WHILE_STOPPED))
async def test_a_retried_save_judges_the_approval_again_and_refuses_what_changed_while_it_was_stopped(
    tmp_path, monkeypatch, change,
):
    """The save fails once and the queue stops at it; while it is stopped the season changes;
    then Retry. The retry judges the approval again before it saves, and refuses it with the
    check's own words, writing nothing."""
    before, alter, words = _WHILE_STOPPED[change]
    league = await _league_for(tmp_path, monkeypatch, attendance=True)
    if before is not None:
        await before(league)
    press = await _pressed(league)
    with _save_fails_once():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        await alter(league)

        await retry_job(league.bot)

    assert words in reply(press)
    assert APPROVED not in reply(press)
    assert "judge" in [job["name"] for job in await _jobs(league)]
    assert len([line for line in _log_lines(league) if "⛔" in line and "Approve" in line]) == 1
    assert _confirmed_lines(league) == []
    assert (await league.season())["stage"] == "PLACEMENTS"
    assert await _sessions(league) == {}
    assert await _committed(league) == 0
    assert await _points_copied(league) == []
    assert league.armed == [] and league.granted == {}
    assert await _stopped_at(league) is None
    assert (await _approval(league))["state"] not in ("QUEUED", "RUNNING")


async def test_a_retried_save_with_nothing_changed_while_it_was_stopped_approves(
    tmp_path, monkeypatch,
):
    """The control: the save fails once and is retried with nothing changed; judged again, the
    approval still stands, and the season is approved once."""
    league = await _league_for(tmp_path, monkeypatch, attendance=True)
    press = await _pressed(league)
    with _save_fails_once():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"

        await retry_job(league.bot)

    assert APPROVED in reply(press)
    assert (await league.season())["stage"] == "ONGOING"
    assert len(_confirmed_lines(league)) == 1
    assert await _sessions(league) == {rid: 2 for rid in _all_rounds()}
    assert await _stopped_at(league) is None


async def test_a_discarded_rejudgement_approves_nothing_and_says_to_review_again(
    tmp_path, monkeypatch,
):
    """The save fails once and the queue stops at it; Retry plans the approval judged again
    (`judge`), and that judgement stops too, its check raising; a league admin discards it.
    Nothing was judged, so nothing is approved: the reply is the discarded save's, the season
    stays in Placements and nothing is armed."""
    league = await _league_for(tmp_path, monkeypatch)
    press = await _pressed(league)
    with _save_fails_once():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        with _check_raises():
            await retry_job(league.bot)
        assert await _stopped_at(league) == "judge"

        await discard_job(league.bot)

    assert NOT_SAVED in reply(press)
    assert APPROVED not in reply(press)
    assert (await league.season())["stage"] == "PLACEMENTS"
    assert _confirmed_lines(league) == []
    assert await _sessions(league) == {}
    assert league.armed == [] and league.granted == {}
    assert await _stopped_at(league) is None


async def test_a_points_configuration_edited_out_of_order_while_the_approval_waits_is_refused_at_run(
    tmp_path, monkeypatch,
):
    """Results on; the approval waits behind a stopped blocker while the server entries of
    `Standard`, the configuration the season scores on, are edited so P2 outscores P1. Released,
    the approval is refused as it comes up to run, naming the points, and nothing of it is
    written: the misordered points are never copied onto the season (#439, code-1-3)."""
    from tests.support.review_league import block_queue

    league = await _league_for(tmp_path, monkeypatch, results=True)
    holder = await block_queue(league)
    press = await _pressed(league)
    assert (await _approval(league))["state"] == "QUEUED"
    await league.write(
        "UPDATE points_config_entries SET points = 30 WHERE position = 2 AND config_id = "
        "(SELECT id FROM points_config_store WHERE config_name = 'Standard')"
    )

    holder["fail"] = False
    await retry_job(league.bot)

    assert _REFUSALS["a round edited"][2] in reply(press)
    assert "- the points configurations" in reply(press)
    assert (await _approval(league))["state"] == "REFUSED"
    assert len([line for line in _log_lines(league) if "⛔" in line and "Approve" in line]) == 1
    assert (await league.season())["stage"] == "PLACEMENTS"
    assert await _sessions(league) == {}
    assert await _committed(league) == 0
    assert await _points_copied(league) == []
    assert league.armed == [] and league.granted == {}
    assert await _stopped_at(league) is None


# ── The public notice ───────────────────────────────────────────────────────────────


def _told(league: Any, text: str) -> int:
    return sum(text in sent for sent in league.texts(REVIEW_CHANNEL))


@pytest.mark.parametrize("cut_off", [
    "fourteen minutes passed",
    "a restart",
])
async def test_an_approval_whose_reply_can_no_longer_be_updated_tells_the_review_s_channel(
    tmp_path, monkeypatch, cut_off,
):
    league = await _league_for(tmp_path, monkeypatch)
    await _pressed(league)
    if cut_off == "a restart":
        await league.restart()
        await run_queue(league.bot)
    else:
        _refused(league, PRO_CH.lineup)
        await run_queue(league.bot)
        assert await _stopped_at(league) == "refresh_lineup"
        league.clock.advance(minutes=15)
        league.channel(PRO_CH.lineup).send_fails = None
        await retry_job(league.bot)

    assert _told(league, CHANNEL_APPROVED) == 1
    assert not any("expired while the bot was restarting" in text
                   for text in league.texts(REVIEW_CHANNEL))
    if cut_off == "a restart":
        # The approval was in hand at the restart, so nothing says it was not confirmed.
        assert "nothing has been confirmed" not in league.log().lower()
        assert (await league.season())["stage"] == "ONGOING"


async def test_an_approval_whose_reply_is_updated_tells_the_channel_nothing(
    tmp_path, monkeypatch,
):
    league = await _league_for(tmp_path, monkeypatch)
    press = await _pressed(league)

    await run_queue(league.bot)

    assert APPROVED in reply(press)
    assert _told(league, f"<@{ADMIN_ID}> — Season #3") == 0
    assert "tell_review_channel" in [job["name"] for job in await _jobs(league)]


async def test_a_not_approved_outcome_that_cannot_reach_the_member_is_told_in_the_channel(
    tmp_path, monkeypatch,
):
    league = await _league_for(tmp_path, monkeypatch)
    press = await _pressed(league)
    with _failing_save():
        await run_queue(league.bot)
        league.clock.advance(minutes=15)
        await discard_job(league.bot)

    assert _told(league, CHANNEL_NOT_APPROVED) == 1
    assert NOT_SAVED not in reply(press)


async def test_a_channel_notice_discord_refuses_stops_the_queue_and_once_discarded_is_named_in_the_line(
    tmp_path, monkeypatch,
):
    league = await _league_for(tmp_path, monkeypatch)
    await _pressed(league)
    await league.restart()
    _refuse_starting(league, REVIEW_CHANNEL, f"✅ <@{ADMIN_ID}> — Season #3")

    await run_queue(league.bot)
    assert await _stopped_at(league) == "tell_review_channel"
    assert f"telling <#{REVIEW_CHANNEL}> how the approval of season 3 ended" in league.log()
    await discard_job(league.bot)

    assert _told(league, CHANNEL_APPROVED) == 0
    assert f"not done: <#{REVIEW_CHANNEL}> was not told how the approval ended" in league.log()


async def test_an_approval_s_told_line_posted_but_not_recorded_stands_once_after_a_retry(
    tmp_path, monkeypatch,
):
    """The bot restarts after Approve is pressed, so the review's channel is told how the approval
    ended. The line is posted, saving that it was posted fails once, as a fault of the database
    would, and the queue stops at `tell_review_channel`. Retried, the line of the first try is
    deleted before it is posted again, so it stands once."""
    import dataclasses

    from leaguebot.core.services.seasons.season_approval_change import KIND

    league = await _league_for(tmp_path, monkeypatch)
    await _pressed(league)
    await league.restart()
    queue = league.bot.change_queue
    change_type = queue._type(KIND)
    failed: list[bool] = []

    async def _record_fails_once(db: Any, ctx: Any, result: Any) -> None:
        if not failed:
            failed.append(True)
            raise RuntimeError("disk I/O error")

    queue.register(dataclasses.replace(change_type, steps={
        **change_type.steps,
        "tell_review_channel": dataclasses.replace(
            change_type.steps["tell_review_channel"], record=_record_fails_once,
        ),
    }))

    await run_queue(league.bot)
    assert await _stopped_at(league) == "tell_review_channel"

    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    standing = league.channel(REVIEW_CHANNEL).messages.values()
    assert sum(CHANNEL_APPROVED in (m.content or "") for m in standing) == 1


# ── A refusal at run, told in the channel ───────────────────────────────────────────


async def _tell_changes(league: Any) -> list[dict[str, Any]]:
    from leaguebot.core.services.seasons.season_approval_change import TELL_KIND

    return [row for row in await change_rows(league.db_path) if row["kind"] == TELL_KIND]


def _late_notices(league: Any) -> list[str]:
    return [text for text in league.texts(REVIEW_CHANNEL) if text.startswith(LATE_REFUSAL_HEAD)]


@pytest.mark.parametrize("change", _changes(_REFUSALS))
async def test_a_refusal_at_run_after_the_reply_expired_is_told_in_the_review_s_channel(
    tmp_path, monkeypatch, change,
):
    """The approval waits fourteen minutes and more on the queue while the season changes, then
    is refused as it comes up to run."""
    alter, kwargs, words = _REFUSALS[change]
    league = await _league_for(tmp_path, monkeypatch, attendance=True, **kwargs)
    await _pressed(league)
    league.clock.advance(minutes=15)
    await alter(league)

    await run_queue(league.bot)

    assert (await _approval(league))["state"] == "REFUSED"
    assert sum("⛔" in line and "Approve" in line for line in _log_lines(league)) == 1
    told = await _tell_changes(league)
    assert len(told) == 1
    assert (told[0]["origin"], told[0]["actor_id"]) == ("BOT", ADMIN_ID)
    notices = _late_notices(league)
    assert len(notices) == 1
    assert words in notices[0]


async def test_a_refusal_at_run_while_the_reply_can_be_updated_tells_the_channel_nothing(
    tmp_path, monkeypatch,
):
    league = await _league_for(tmp_path, monkeypatch)
    press = await _pressed(league)
    league.clock.advance(minutes=5)
    await _edit_round(league)

    await run_queue(league.bot)

    assert "⛔ Your season has changed since this review" in reply(press)
    assert await _tell_changes(league) == []
    assert _late_notices(league) == []


async def test_a_refusal_at_run_after_a_restart_is_told_in_the_channel(tmp_path, monkeypatch):
    league = await _league_for(tmp_path, monkeypatch)
    await _pressed(league)
    await league.restart()
    await _edit_round(league)

    await run_queue(league.bot)

    assert (await _approval(league))["state"] == "REFUSED"
    notices = _late_notices(league)
    assert len(notices) == 1
    assert "⛔ Your season has changed since this review" in notices[0]


async def test_a_late_refusal_s_line_posted_but_not_recorded_stands_once_after_a_retry(
    tmp_path, monkeypatch,
):
    """The bot restarts and the season changes while the approval waits, so it is refused as it
    comes up to run and the review's channel is told why by a change of its own. The line is
    posted, saving that it was posted fails once, as a fault of the database would, and the queue
    stops at that change's job. Retried, the line of the first try is deleted before it is posted
    again, so it stands once."""
    import dataclasses

    from leaguebot.core.services.seasons.season_approval_change import TELL_KIND

    league = await _league_for(tmp_path, monkeypatch)
    await _pressed(league)
    await league.restart()
    await _edit_round(league)
    queue = league.bot.change_queue
    change_type = queue._type(TELL_KIND)
    failed: list[bool] = []

    async def _record_fails_once(db: Any, ctx: Any, result: Any) -> None:
        if not failed:
            failed.append(True)
            raise RuntimeError("disk I/O error")

    queue.register(dataclasses.replace(change_type, steps={
        "tell_review_channel": dataclasses.replace(
            change_type.steps["tell_review_channel"], record=_record_fails_once,
        ),
    }))

    await run_queue(league.bot)
    job = await stopped_job(league.db_path)
    assert job is not None and job["name"] == "tell_review_channel"

    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    standing = league.channel(REVIEW_CHANNEL).messages.values()
    assert sum((m.content or "").startswith(LATE_REFUSAL_HEAD) for m in standing) == 1


async def test_a_stop_between_the_refusal_and_its_notice_posts_the_notice_on_restart(
    tmp_path, monkeypatch,
):
    league = await _league_for(tmp_path, monkeypatch)
    await _pressed(league)
    league.clock.advance(minutes=15)
    await _edit_round(league)
    _refused(league, REVIEW_CHANNEL)

    await run_queue(league.bot)
    assert (await _approval(league))["state"] == "REFUSED"
    assert await _stopped_at(league) == "tell_review_channel"

    league.channel(REVIEW_CHANNEL).send_fails = None
    await league.restart()
    await retry_job(league.bot)

    assert len(_late_notices(league)) == 1
    assert await _stopped_at(league) is None


async def test_a_late_refusal_notice_discord_refuses_stops_the_queue_and_a_discard_drops_it(
    tmp_path, monkeypatch,
):
    league = await _league_for(tmp_path, monkeypatch)
    await _pressed(league)
    league.clock.advance(minutes=15)
    await _edit_round(league)
    _refuse_starting(league, REVIEW_CHANNEL, LATE_REFUSAL_HEAD)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "tell_review_channel"
    named = f"telling <#{REVIEW_CHANNEL}> that season 3 was not approved"
    assert named in league.log()

    await discard_job(league.bot)

    discards = [line for line in _log_lines(league) if "| Discard job #" in line]
    assert len(discards) == 1 and named in discards[0]
    assert _late_notices(league) == []
    assert await _stopped_at(league) is None
    # The follow-on started as its check passed, so its one job is discarded and the change is
    # done, as any started change whose job is discarded is (call p5).
    told = (await _tell_changes(league))[0]
    assert told["state"] == "DONE"
    jobs = await step_rows(league.db_path, told["id"])
    assert len(jobs) == 1 and "discarded" in jobs[0]["result"]


async def test_a_retried_save_refused_after_the_reply_expired_tells_the_review_s_channel_why(
    tmp_path, monkeypatch,
):
    """The save fails once and the queue stops at it; while it is stopped Pro's round 2 is
    edited, and the clock passes fifteen minutes from the press, so the reply can no longer be
    updated; then Retry. The re-judgement refuses, and the review's channel is told so once, with
    the refusal's own reason beneath the late-refusal line, not the short "not approved" line
    (call p8)."""
    league = await _league_for(tmp_path, monkeypatch)
    await _pressed(league)
    with _save_fails_once():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        await _edit_round(league)
        league.clock.advance(minutes=15)

        await retry_job(league.bot)

    assert (await league.season())["stage"] == "PLACEMENTS"
    assert await _stopped_at(league) is None
    assert _told(league, CHANNEL_NOT_APPROVED) == 0
    notices = _late_notices(league)
    assert len(notices) == 1, league.texts(REVIEW_CHANNEL)
    assert _REFUSALS["a round edited"][2] in notices[0]


# ── A discard of the approval before it started, told in the channel ────────────────
#
# The owner's answer r1-2 ("Tell the review's channel"): every outcome of a season approval that
# cannot reach the member is told in the review's channel, a Discard of the approval stopped at
# its own check included. The hook that asks it is `ChangeType.on_discarded`, beside the refusal
# hook `ChangeType.on_refused`. The channel is told `CHANNEL_NOT_APPROVED`, plan 2.1's "Not approved (`apply` discarded…)" notice: a Discard at
# the check leaves what a discarded `apply` leaves, nothing approved and no refusal to quote, and
# the log channel has the Discard's line for why. 2.1b's `LATE_REFUSAL_HEAD` frames a refusal's own
# reply, which a Discard does not have.

def _check_raises() -> ExitStack:
    """The approval's check raises as it runs, as a fault reading the season would: the
    fingerprint it takes raises. The press, already made, is not affected."""
    return _everywhere("take_fingerprint", AsyncMock(side_effect=RuntimeError("disk I/O error")))


async def _stopped_at_its_check(league: Any) -> None:
    with _check_raises():
        await run_queue(league.bot)
    assert await _stopped_at(league) == "apply"
    assert (await _approval(league))["state"] == "QUEUED"


async def test_a_discard_of_the_approval_stopped_at_its_check_after_the_reply_expired_is_told_in_the_review_s_channel(
    tmp_path, monkeypatch,
):
    """The approval's check raises as it comes up to run, so the queue stops at it before it
    starts; fifteen minutes on, the reply past updating, a league admin discards it. The approval's
    discard hook (`on_discarded`, by analogy with `on_refused`) asks the change that tells the
    review's channel the season was not approved, as the bot's for the approver."""
    league = await _league_for(tmp_path, monkeypatch)
    press = await _pressed(league)
    await _stopped_at_its_check(league)
    league.clock.advance(minutes=15)

    await discard_job(league.bot)

    assert (await _approval(league))["state"] == "DISCARDED"
    assert (await league.season())["stage"] == "PLACEMENTS"
    told = await _tell_changes(league)
    assert [(row["origin"], row["actor_id"], row["state"]) for row in told] == [
        ("BOT", ADMIN_ID, "DONE")
    ]
    assert _told(league, CHANNEL_NOT_APPROVED) == 1
    assert "was discarded by a league admin" not in reply(press)
    assert await _stopped_at(league) is None


async def test_a_discard_of_the_approval_stopped_at_its_check_while_the_reply_can_be_updated_tells_the_channel_nothing(
    tmp_path, monkeypatch,
):
    """The same, discarded five minutes on: the member's reply says the approval was discarded,
    and nothing is asked or posted in the review's channel. Passes already, and is left unmarked:
    the queue updates the reply of a change discarded before it started today, and the discard
    hook (`on_discarded`, by analogy with `on_refused`) must ask nothing where it still can."""
    league = await _league_for(tmp_path, monkeypatch)
    press = await _pressed(league)
    await _stopped_at_its_check(league)
    league.clock.advance(minutes=5)

    await discard_job(league.bot)

    assert (await _approval(league))["state"] == "DISCARDED"
    assert "was discarded by a league admin: nothing of it was done." in reply(press)
    assert await _tell_changes(league) == []
    assert _told(league, f"<@{ADMIN_ID}> — Season #3") == 0


async def test_a_discard_of_the_approval_stopped_at_its_check_after_a_restart_is_told_in_the_channel(
    tmp_path, monkeypatch,
):
    """The press, a restart, then the approval's check raising as it runs; a league admin
    discards it at once. Nothing being held after a restart, the reply cannot be updated, so the
    discard hook (`on_discarded`, by analogy with `on_refused`) asks the channel's notice."""
    league = await _league_for(tmp_path, monkeypatch)
    await _pressed(league)
    with _check_raises():
        await league.restart()
        await run_queue(league.bot)
    assert await _stopped_at(league) == "apply"

    await discard_job(league.bot)

    assert (await _approval(league))["state"] == "DISCARDED"
    assert _told(league, CHANNEL_NOT_APPROVED) == 1


async def test_an_opening_sheet_replaces_a_sheet_already_standing_by_a_job(tmp_path, monkeypatch):
    """Attendance is on, and Pro's attendance channel already holds a sheet, 6200, recorded as
    its live one. Once the season is approved, Pro's opening sheet is posted and recorded as the
    live sheet with the old one still standing; then a job of its own deletes the old sheet."""
    old_sheet = 6200
    league = await _league_for(tmp_path, monkeypatch, attendance=True)
    await league.write(
        "UPDATE attendance_division_config SET attendance_message_ids = ? WHERE division_id = ?",
        json.dumps([old_sheet]), PRO,
    )
    league.channel(PRO_CH.attendance).seed(old_sheet, "Pro's attendance sheet")
    await _pressed(league)

    def _sheet_events() -> list[tuple[str, int]]:
        return [(kind, mid) for kind, cid, mid in league.events if cid == PRO_CH.attendance]

    for _ in range(100):
        if _sheet_events():
            break
        await run_queue(league.bot, steps=1)
    (sent, new), *_ = _sheet_events()
    assert sent == "send"
    assert old_sheet in league.channel(PRO_CH.attendance).messages, "the old sheet went too soon"
    [row] = await league.rows(
        "SELECT attendance_message_ids FROM attendance_division_config WHERE division_id = ?", PRO,
    )
    assert row["attendance_message_ids"] == json.dumps([new])

    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    assert _sheet_events() == [("send", new), ("delete", old_sheet)]
    assert [job["name"] for job in await _jobs(league)].count("delete_replaced") == 1


# ── A refused standings picture: its text in the same try (owner, 2026-10-13) ──────────────


@pytest.mark.parametrize("refused", [
    "the picture",
    "everything",
])
async def test_a_refused_opening_standings_picture_is_posted_as_text_in_the_same_try(
    tmp_path, monkeypatch, refused,
):
    """Images and results on, the standings aspect on, and both championships drawn. Pro's
    standings channel refuses (the picture) every send carrying a picture: the opening
    standings go out as text in the same try, and the job is done without stopping the queue,
    as a refused round's standings, lineup or results table picture is ("No, same try
    everywhere"); nothing is recorded of them, as before, and the log channel says the picture
    was refused, with Discord's reason, and went out as text. Where it refuses (everything) the
    text too, the queue stops at the job, as a refused post does."""
    from tests.support.change_queue import queued_log_lines
    from tests.support.season_league import draw_standings_pictures, refuses_pictures

    league = await _league_for(tmp_path, monkeypatch, images=True, results=True)
    league.bot.image_config_service.is_aspect_enabled = AsyncMock(return_value=True)
    render = draw_standings_pictures(monkeypatch, tmp_path)
    standings = league.channel(PRO_CH.standings)
    if refused == "the picture":
        standings.fail_when = refuses_pictures
    else:
        _refused(league, PRO_CH.standings)
    await _pressed(league)

    await run_queue(league.bot)

    assert render.await_count >= 1, "the picture was never drawn"
    assert any(call.kwargs.get("file") for call in standings.send.await_args_list), \
        "no picture was sent to be refused"
    if refused == "everything":
        assert await _stopped_at(league) == "opening_standings"
        return
    assert await _stopped_at(league) is None
    texts = league.texts(PRO_CH.standings)
    assert any("**Driver Standings**" in text for text in texts), texts
    assert any("**Team Standings**" in text for text in texts), texts
    assert all(not files for files in standings.files), "a picture was posted"
    lines = list(league.bot.log_channel.sent) + await queued_log_lines(league.db_path)
    refusals = [line for line in lines
                if "refused" in line.lower() and "missing access" in line.lower()]
    assert refusals, lines
    assert all("standings" in line.lower() and "text" in line.lower() for line in refusals), \
        refusals
    assert len(refusals) == len(set(refusals)), refusals
    jobs = [job for job in await _jobs(league) if job["name"] == "opening_standings"]
    assert jobs and all(job["done_at"] and job["tries"] == 0 for job in jobs), jobs


@pytest.mark.parametrize("told_by", [
    "the approval",
    "the tell change",
])
async def test_the_review_channel_line_notifies_only_the_member_it_names(
    tmp_path, monkeypatch, told_by,
):
    """The league admin approves season 3, and their reply can no longer be updated. Told by
    the approval: the bot restarts, and the approval tells the review's channel it went
    through. Told by the tell change: a round is edited while the approval waits fifteen
    minutes, and the refusal is told in the channel. Either line mentions the admin, and may
    notify them alone: no role, no other member, and not @everyone."""
    league = await _league_for(tmp_path, monkeypatch, attendance=True)
    await _pressed(league)
    if told_by == "the approval":
        await league.restart()
        line = CHANNEL_APPROVED
    else:
        league.clock.advance(minutes=15)
        await _edit_round(league)
        line = LATE_REFUSAL_HEAD

    await run_queue(league.bot)

    assert _mentions_of(league, REVIEW_CHANNEL, line) == {
        "everyone": False, "users": {int(ADMIN_ID)}, "roles": set()
    }


async def test_a_refused_opening_standings_picture_s_line_survives_a_retry_that_cannot_remove_the_part_posted_text(
    tmp_path, monkeypatch,
):
    """Images and results on, the standings aspect on, and both championships drawn. Pro's
    standings channel refuses every send carrying a picture, and the teams' table besides: both
    pictures are refused, the drivers' table goes out as text and the teams' table is refused, so
    the queue stops at the opening standings with the drivers' table standing. That table is made
    to refuse deletion, so the first Retry cannot take it down and stops again; once deletion is
    allowed and the channel accepts everything, a second Retry takes it down and posts both. The
    log channel says each picture was refused, with Discord's reason, and once."""
    from tests.support.change_queue import queued_log_lines
    from tests.support.season_league import draw_standings_pictures, refuses_pictures

    league = await _league_for(tmp_path, monkeypatch, images=True, results=True)
    league.bot.image_config_service.is_aspect_enabled = AsyncMock(return_value=True)
    draw_standings_pictures(monkeypatch, tmp_path)
    standings = league.channel(PRO_CH.standings)
    standings.fail_when = lambda content, kwargs: (
        refuses_pictures(content, kwargs) or "**Team Standings**" in (content or "")
    )
    await _pressed(league)
    await run_queue(league.bot)
    assert await _stopped_at(league) == "opening_standings"
    earlier = sorted(standings.messages)
    assert _tables(standings) == (1, 0)

    standings.fail_when = None
    deleting = {mid: standings.messages[mid].delete for mid in earlier}
    for mid in earlier:
        standings.messages[mid].delete = AsyncMock(
            side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
        )
    await retry_job(league.bot)
    assert await _stopped_at(league) == "opening_standings"

    for mid, delete in deleting.items():
        standings.messages[mid].delete = delete
    await retry_job(league.bot)

    assert await _stopped_at(league) is None
    assert _tables(standings) == (1, 1)
    lines = list(league.bot.log_channel.sent) + await queued_log_lines(league.db_path)
    refusals = [line for line in lines
                if "refused" in line.lower() and "missing access" in line.lower()
                and "picture" in line.lower()]
    assert refusals, lines
    assert len(refusals) == len(set(refusals)), refusals


async def test_a_refused_opening_standings_picture_s_line_survives_a_retry_that_fails_after_removing_the_part_posted_text(
    tmp_path, monkeypatch,
):
    """Images and results on, the standings aspect on, and both championships drawn. Pro's
    standings channel refuses every send carrying a picture, and the teams' table besides, so the
    queue stops at the opening standings with the drivers' table standing. On the first Retry the
    channel accepts everything and the drivers' table is taken down, but reading the teams'
    standings then fails on a fault in the bot, not Discord's, and the queue stops again; a second
    Retry posts both. The log channel says each picture was refused, with Discord's reason, and
    once."""
    from leaguebot.results.services.standings import standings_service
    from tests.support.change_queue import queued_log_lines
    from tests.support.season_league import draw_standings_pictures, refuses_pictures

    league = await _league_for(tmp_path, monkeypatch, images=True, results=True)
    league.bot.image_config_service.is_aspect_enabled = AsyncMock(return_value=True)
    draw_standings_pictures(monkeypatch, tmp_path)
    standings = league.channel(PRO_CH.standings)
    standings.fail_when = lambda content, kwargs: (
        refuses_pictures(content, kwargs) or "**Team Standings**" in (content or "")
    )
    await _pressed(league)
    await run_queue(league.bot)
    assert await _stopped_at(league) == "opening_standings"
    earlier = sorted(standings.messages)

    standings.fail_when = None
    reading = standings_service.opening_team_standings
    monkeypatch.setattr(standings_service, "opening_team_standings",
                        AsyncMock(side_effect=RuntimeError("the teams could not be read")))
    await retry_job(league.bot)
    assert await _stopped_at(league) == "opening_standings"
    assert not set(earlier) & set(standings.messages), "the earlier copy was not taken down"

    monkeypatch.setattr(standings_service, "opening_team_standings", reading)
    await retry_job(league.bot)

    assert await _stopped_at(league) is None
    assert _tables(standings) == (1, 1)
    lines = list(league.bot.log_channel.sent) + await queued_log_lines(league.db_path)
    refusals = [line for line in lines
                if "refused" in line.lower() and "missing access" in line.lower()
                and "picture" in line.lower()]
    assert refusals, lines
    assert len(refusals) == len(set(refusals)), refusals
