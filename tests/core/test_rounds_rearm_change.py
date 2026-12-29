"""Arming the timed work of a division's rounds, or of the whole season's, again (#718).

A league manager's `/round rearm` for a division, or a league admin's `/season rearm`, asks one
change, `season.rounds.rearm`. It is judged against the season as `/round rearm` for one round
is, at the ask and again when it runs; when it runs, it reads the rounds, asks one re-arming
(`season.round.rearm`) of each round still owing timed work, and replies once, naming the rounds
being armed and those with nothing left. Each round's re-arming then logs its own line as it is
armed.

Every test drives the real queue through `tests/support/season_league.py`'s `ongoing_league`,
with "now" pinned, and asks the change directly as the command asks it. Pro's round 1 is final
and its round 2 awaits its report verdicts; its rounds 3 and 4, and Am's four, are Not run.
"""
from __future__ import annotations

from datetime import timedelta, timezone
from types import SimpleNamespace
from typing import Any

import pytest

from tests.support.change_queue import (
    change_rows,
    discard_job,
    member_interaction,
    run_queue,
    stopped_job,
    tier_member,
)
from tests.support.drawn_notices import (
    TRACK_NOTICE,
    drawn_with_a_notice,
    forecast_picture,
    linked_section,
)
from tests.support.season_league import (
    ADMIN_ID,
    AM,
    PRO,
    SEASON_CANCEL_KIND,
    SEASON_END_IN_HAND,
    SEASON_ID,
    SEASON_NUMBER,
    ongoing_league,
    pending_completion_league,
    reply,
    round_id,
    seed_season_end,
)

R1, R2, R3, R4 = (round_id(PRO, number) for number in range(1, 5))
AM_ROUNDS = tuple(round_id(AM, number) for number in range(1, 5))
ROUNDS_KIND = "season.rounds.rearm"
REARM_KIND = "season.round.rearm"
MANAGER_ID = 78
MANAGER_NAMED = "`Manager` (`<@78>`)"
ADMIN_NAMED = "`Admin` (`<@77>`)"
#: Each form's command, as the log channel names it, and who asks it.
COMMANDS = {"division": ("/round rearm", MANAGER_NAMED), "season": ("/season rearm", ADMIN_NAMED)}
#: What the reply says of a request whose reading of the rounds a league admin discarded.
NOT_ARMED_DISCARDED = (
    "the timed work of the rounds of **Pro** was not armed again, and a league admin discarded "
    "it; run `/round rearm` once the fault is cleared"
)


# ── Helpers ─────────────────────────────────────────────────────────────────────────


async def _ask_rounds(league: Any, form: str = "division") -> Any:
    """Ask, as the command asks it, for the rounds of Pro (*form* "division", league manager 78
    through `/round rearm`) or of season 3 (*form* "season", league admin 77 through `/season
    rearm`) to be armed again, named as the command names it. The queue is not run. Gives the
    interaction."""
    if form == "division":
        user = tier_member("manager", member_id=MANAGER_ID, display_name="Manager")
        command, division = "round rearm", (PRO, "Pro")
    else:
        user = tier_member("admin", member_id=ADMIN_ID, display_name="Admin")
        command, division = "season rearm", (None, None)
    interaction = member_interaction(league.bot, user=user)
    interaction.guild = league.guild
    interaction.command = SimpleNamespace(qualified_name=command)
    await league.bot.change_queue.ask(
        ROUNDS_KIND,
        {"season_id": SEASON_ID, "season_number": SEASON_NUMBER, "division_id": division[0],
         "division_name": division[1]},
        interaction=interaction, what=f"`/{command}`",
    )
    return interaction


async def _kind_rows(league: Any, kind: str) -> list[dict[str, Any]]:
    return [row for row in await change_rows(league.db_path) if row["kind"] == kind]


async def _rearmed_rounds(league: Any) -> list[int]:
    """The round of each re-arming asked, in the order asked."""
    import json

    return [json.loads(row["payload"])["round_id"]
            for row in await _kind_rows(league, REARM_KIND)]


def _armed_rounds(league: Any) -> set[int]:
    return {rid for _which, ids in league.armed for rid in ids}


def _lines(league: Any, head: str) -> list[str]:
    return [line for line in league.bot.log_channel.sent if line.startswith(head)]


async def _called_off(league: Any, *round_ids: int) -> None:
    """*round_ids* called off, their sessions never entered as not held: nothing left to arm."""
    for rid in round_ids:
        await league.write("UPDATE rounds SET status = 'CANCELLED', not_held = 0 WHERE id = ?", rid)


# ── A division's rounds, and the season's ───────────────────────────────────────────

async def test_re_arming_a_division_asks_one_re_arming_for_each_round_that_owes_work(tmp_path):
    """Results on. Pro's rounds 1 and 2 are called off; its rounds 3 and 4 are Not run. A league
    manager's `/round rearm` for Pro runs: it asks one re-arming of round 3 and one of round 4,
    none of rounds 1 and 2 and none of Am's, and replies once, "✅ Arming the timed work of 2
    rounds of **Pro** again: round 3, round 4. Nothing was left to arm for round 1, round 2.",
    with no further reply for each round. The log channel gets one line for the request, "Manager
    | /round rearm | Success" naming both lists, then one line for each round as it is armed,
    naming the round by its number and division, "round 3 in **Pro**", and "armed: timed work";
    no line names a round's database id ("round_id"). Both re-armings run to their end, rounds 3
    and 4 alone are armed, and nothing stops the queue."""
    league = await ongoing_league(tmp_path)
    await _called_off(league, R1, R2)

    interaction = await _ask_rounds(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert ("✅ Arming the timed work of 2 rounds of **Pro** again: round 3, round 4. Nothing was "
            "left to arm for round 1, round 2.") in reply(interaction)
    assert "is armed again." not in reply(interaction)
    assert [row["state"] for row in await _kind_rows(league, ROUNDS_KIND)] == ["DONE"]
    assert await _rearmed_rounds(league) == [R3, R4]
    assert [row["state"] for row in await _kind_rows(league, REARM_KIND)] == ["DONE", "DONE"]
    assert _armed_rounds(league) == {R3, R4}
    [summary] = [line for line in _lines(league, f"{MANAGER_NAMED} | /round rearm | Success")
                 if "round 3, round 4" in line]
    assert "round 1, round 2" in summary
    for number in (3, 4):
        armed = [line for line in league.bot.log_channel.sent
                 if f"\n  round {number} in **Pro**\n" in line and "armed: timed work" in line]
        assert len(armed) == 1, league.bot.log_channel.sent
    assert not [line for line in league.bot.log_channel.sent if "round_id" in line]


async def test_re_arming_the_season_arms_every_division_s_rounds(tmp_path):
    """Results on. Pro's rounds 1 and 2 are called off; Pro's rounds 3 and 4 and Am's four are
    Not run. A league admin's `/season rearm` runs: it asks one re-arming of each of the six
    rounds still to be run, across both divisions, and replies once, beginning "✅ Arming the
    timed work of 6 rounds of season 3 again". The log channel gets one line for the request,
    "Admin | /season rearm | Success" naming the season's rounds, then one line for each of the six
    rounds as it is armed, also "Admin | /season rearm | Success", naming the round by its number
    and division, "round 3 in **Pro**" or "round 1 in **Am**", and "armed: timed work"; no line
    names a round's database id ("round_id"), and none says "/round rearm | Success". All six rounds are armed, none of
    the called-off ones, and nothing stops the queue."""
    league = await ongoing_league(tmp_path)
    await _called_off(league, R1, R2)

    interaction = await _ask_rounds(league, "season")
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert "✅ Arming the timed work of 6 rounds of season 3 again" in reply(interaction)
    assert sorted(await _rearmed_rounds(league)) == sorted((R3, R4, *AM_ROUNDS))
    assert _armed_rounds(league) == {R3, R4, *AM_ROUNDS}
    sent = league.bot.log_channel.sent
    season_lines = _lines(league, f"{ADMIN_NAMED} | /season rearm | Success")
    assert len([line for line in season_lines if "\n  rounds of " in line]) == 1, sent
    for number, division in ((3, "Pro"), (4, "Pro"), *((n, "Am") for n in range(1, 5))):
        armed = [line for line in season_lines
                 if f"\n  round {number} in **{division}**\n" in line
                 and "armed: timed work" in line]
        assert len(armed) == 1, sent
    assert not [line for line in sent if "round_id" in line], sent
    assert len(season_lines) == 7, sent
    assert not [line for line in sent if "/round rearm | Success" in line], sent


@pytest.mark.parametrize("form", ["division", "season"])
@pytest.mark.xfail(strict=True, reason="#572: a round's re-arming tells its notices to no reply")
async def test_a_division_s_re_arming_adds_each_round_s_image_notices_to_its_reply(
    tmp_path, monkeypatch, form,
):
    """Weather on, Phase 1 five days before a round. Pro's rounds 1 and 2 are called off, its
    rounds 3 and 4 are three and four days out with no phase drawn, and Am's four are months away.
    Each forecast is drawn with a notice, the track's name set smaller. A league manager's `/round
    rearm` for Pro, or a league admin's `/season rearm`, runs. The reply first names the rounds
    being armed. Once round 3 is armed and its Phase 1 forecast posted, the reply gains, after a
    blank line, an "Image notices" section with that forecast's notice, linked to the log message
    holding it; once round 4 is, a second section of its own follows. The words above them stay as
    they were, and Am's rounds, which drew nothing, add nothing ([IMG-PST-040, COR-REA-009])."""
    league = await ongoing_league(tmp_path, weather=True, horizons=(5, 2, 2))
    drawn_with_a_notice(league, monkeypatch)
    await _called_off(league, R1, R2)
    for rid, days in ((R3, 3), (R4, 4)):
        await league.write(
            "UPDATE rounds SET track_name = 'Silverstone Circuit', scheduled_at = ? WHERE id = ?",
            (league.clock.now + timedelta(days=days)).astimezone(timezone.utc).isoformat(), rid,
        )

    interaction = await _ask_rounds(league, form)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    words, *noted = [str(call.kwargs["content"])
                     for call in interaction.edit_original_response.await_args_list]
    assert words.startswith("✅ Arming the timed work of ")
    third, fourth = (linked_section(league.bot.log_channel,
                                    {forecast_picture(number, 1): TRACK_NOTICE})
                     for number in (3, 4))
    assert noted == [f"{words}\n\n{third}", f"{words}\n\n{third}\n\n{fourth}"]


async def test_re_arming_a_division_in_pending_completion_arms_its_rounds_clean_ups(tmp_path):
    """Weather and attendance on. Every round of season 3 is final and the season is pending
    completion; Pro's round 4 was raced two hours ago, its rounds 1 to 3 weeks before. A league
    manager's `/round rearm` for Pro goes through: it asks one re-arming of each of Pro's four
    rounds, which owe their next-day clean-ups, and none of Am's, and replies once, "✅ Arming
    the timed work of 4 rounds of **Pro** again: round 1, round 2, round 3, round 4.". Each
    re-arming runs to its end, round 4's clean-ups are armed, and nothing stops the queue."""
    league = await pending_completion_league(tmp_path, weather=True, attendance=True)
    await league.write(
        "UPDATE rounds SET scheduled_at = ? WHERE id = ?",
        (league.clock.now - timedelta(hours=2)).astimezone(timezone.utc).isoformat(), R4,
    )

    interaction = await _ask_rounds(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert ("✅ Arming the timed work of 4 rounds of **Pro** again: round 1, round 2, round 3, "
            "round 4.") in reply(interaction)
    assert await _rearmed_rounds(league) == [R1, R2, R3, R4]
    assert [row["state"] for row in await _kind_rows(league, REARM_KIND)] == ["DONE"] * 4
    assert ("cleanups", [R4]) in league.armed


# ── Refused by the season ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("form", ["division", "season"])
@pytest.mark.parametrize("case", [
    "season's cancellation in hand", "season not yet racing",
    "season completed while waiting", "season cancelled while waiting",
])
async def test_a_request_to_re_arm_rounds_is_refused_by_the_season(tmp_path, case, form):
    """A league manager's `/round rearm` for Pro, or a league admin's `/season rearm`. (season's
    cancellation in hand) Season 3's cancellation waits on the queue: the request is refused at
    once in the season's own words naming the job, and nothing is asked; the queue is not run,
    which would take the waiting cancellation up. (season not yet racing)
    Season 3 is still having its drivers placed: the request is refused at once. Otherwise it is
    asked and, before it runs, season 3 is completed or cancelled (archived): it is refused when
    it comes up. Either way the reply is a refusal (a line of it begins ⛔ or ❌, or for the
    season's end in hand ⏳) and does not say any round is being armed, one refusal line naming
    the command and the member is logged, no round's re-arming is asked, the queue is not
    stopped and nothing is armed."""
    league = await ongoing_league(tmp_path)
    command, named = COMMANDS[form]
    job = None
    if case == "season's cancellation in hand":
        job = await seed_season_end(league.db_path, SEASON_CANCEL_KIND)
    elif case == "season not yet racing":
        await league.write("UPDATE seasons SET status = 'SETUP', stage = 'PLACEMENTS' WHERE id = ?",
                           SEASON_ID)

    interaction = await _ask_rounds(league, form)
    if case.endswith("while waiting"):
        ended = "COMPLETED" if "completed" in case else "CANCELLED"
        await league.write("UPDATE seasons SET status = ?, stage = ? WHERE id = ?",
                           ended, ended, SEASON_ID)
    if job is None:
        await run_queue(league.bot)

    if job is not None:
        assert reply(interaction) == SEASON_END_IN_HAND[SEASON_CANCEL_KIND].format(job=job)
    else:
        assert any(line.startswith(("⛔", "❌")) for line in reply(interaction).splitlines()), (
            reply(interaction)
        )
    if not case.endswith("while waiting"):
        assert await _kind_rows(league, ROUNDS_KIND) == []
    assert "Arming the timed work" not in reply(interaction)
    assert len(_lines(league, f"⛔ `{command}` refused for {named} — ")) == 1, (
        league.bot.log_channel.sent
    )
    assert await _kind_rows(league, REARM_KIND) == []
    assert await stopped_job(league.db_path) is None
    assert league.armed == []


# ── Discarded ───────────────────────────────────────────────────────────────────────


async def test_a_discarded_request_to_re_arm_rounds_is_answered_that_nothing_was_armed(
    tmp_path, monkeypatch,
):
    """A league manager's `/round rearm` for Pro stops the queue when it comes to read Pro's
    rounds: the judging of what each round owes fails on a fault of the bot's own. A league
    admin's Discard goes through: the queue moves on, no round's re-arming is asked and nothing
    is armed, and the manager's reply says the timed work of the rounds of **Pro** was not armed
    again, a league admin having discarded it, and to run `/round rearm` once the fault is
    cleared."""
    from leaguebot.core.services.rounds import round_rearm_requests

    def _faulty(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("rounds could not be judged")

    monkeypatch.setattr(round_rearm_requests, "rearm_owed", _faulty)
    league = await ongoing_league(tmp_path)
    interaction = await _ask_rounds(league)
    await run_queue(league.bot)
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _kind_rows(league, REARM_KIND) == []
    assert league.armed == []
    assert NOT_ARMED_DISCARDED in reply(interaction)
