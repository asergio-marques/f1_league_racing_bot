"""Confirming a season's placements mid-season on the change queue (#439, slice 8, Part B).

✅ Confirm placements on a mid-season `/season placements-review` is acknowledged at once and asks
the change queue for the confirmation, the review taken down ahead of it. It is checked when
pressed and again when it runs: another confirmation in hand, the season no longer placing
drivers, every division done, the season changed since the review, an unsettled signup, a missing
channel and an image fault each refuse it, and nothing is confirmed. The placements and the
season's return to Ongoing are saved in one save; each new driver's roles and each division's
lineup follow as jobs of their own, each stopping the queue when Discord refuses. Where the
outcome can no longer reach the manager, the review's channel is told. One log line and one audit
entry record it (core specification [COR-QUE-030, COR-CNF-046, COR-CNF-052]).

The league is `placing_league`'s: season 3 ongoing, placements; Liam committed at Echo in Pro;
Marco beside him and Conor at Golf in Am placed mid-season and not yet committed. Admin (77)
runs the review in channel 610 and presses. Every test drives the real cog and the real queue
through `tests/support/season_league.py`, with "now" pinned.
"""
from __future__ import annotations

import importlib
import json
from contextlib import ExitStack
from typing import Any
from unittest.mock import AsyncMock, patch

import discord
import pytest

from tests.support.change_queue import (
    change_rows,
    discard_job,
    followup_edits,
    http_error,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
)
from tests.support.drawn_notices import GROUPED_NOTICE, ZARA_FALLBACKS, logged_block
from tests.support.lineup_drawing import LineupDrawingStub, draw_lineups_with
from tests.support.season_league import (
    ADMIN_ID,
    AM,
    AM_ROLE,
    CONOR,
    DIVISIONS,
    DRIVER_ROLE,
    ECHO_ROLE,
    LIAM,
    MARCO,
    GOLF_ROLE,
    PLACEMENTS_CONFIRM_KIND as KIND,
    PRO,
    PRO_ROLE,
    REVIEW_CHANNEL,
    SEASON_ID,
    TEST_DRIVER,
    division_role_above_the_bot,
    placing_league,
    post_mid_season_review,
    press_approve,
    reply,
    round_id,
)
from tests.support.mentions import notified


PRO_CH, AM_CH = DIVISIONS[PRO][3], DIVISIONS[AM][3]
CONFIRMED = (
    "✅ 2 placement(s) confirmed, and the updated lineups posted in the lineup channel of each "
    "division that gained a driver."
)
#: How the reply opens where a lineup was not posted: what was not done follows at once.
CONFIRMED_WITHOUT_LINEUPS = "✅ 2 placement(s) confirmed.\n\n⚠️ **Not everything could be done**"
NOT_EVERYTHING = "⚠️ **Not everything could be done**"
NOT_CONFIRMED = (
    "Nothing has been confirmed: the season is still placing drivers. Run `/season "
    "placements-review` again."
)
ALREADY = (
    "⏳ This season's placements are already being confirmed, so this press confirms nothing. "
    "If that confirmation has stopped, a league manager or admin can press Retry, or a league "
    "admin Discard, on its notice in the log channel."
)
EVERY_DIVISION_DONE = (
    "⛔ Every division of season 3 is done, so there is nothing left to place drivers into. "
    "Run `/season complete`, which winds the season down. **Nothing has been confirmed.**"
)
NO_LONGER_PLACING = "⛔ The season is no longer placing drivers. **Nothing has been confirmed.**"
CHANGED = "⛔ The season has changed since this review"
CHANNEL_CONFIRMED = (
    f"✅ <@{ADMIN_ID}> — the placements are confirmed. Your confirmation could not be sent to you "
    "privately; the log channel has what it said."
)
CHANNEL_NOT_CONFIRMED = (
    f"⛔ <@{ADMIN_ID}> — Season #3's placements were not confirmed. Your reply could not be "
    "updated; the log channel has why. Run `/season placements-review` again."
)
LATE_REFUSAL_HEAD = (
    f"⛔ <@{ADMIN_ID}> — Season #3's placements were not confirmed when their turn came on the "
    "queue, and your reply could no longer be updated:"
)
CONFIRMED_LINE = (
    f"`Admin` (`<@{ADMIN_ID}>`) | /season placements-review | Confirmed\n"
    "  season: Season #3\n  placements: 2\n" + "―" * 36
)


# ── Helpers ─────────────────────────────────────────────────────────────────────────


async def _league(tmp_path: Any, monkeypatch: Any, **kwargs: Any) -> Any:
    return await placing_league(tmp_path, monkeypatch=monkeypatch, **kwargs)


async def _pressed(league: Any, review: Any = None) -> Any:
    """Press ✅ Confirm placements on *review*, or on one posted for the purpose; the queue is
    not run."""
    press = await press_approve(league, review or await post_mid_season_review(league))
    assert not league.errors, league.errors
    return press


async def _confirmations(league: Any) -> list[dict[str, Any]]:
    return [row for row in await change_rows(league.db_path) if row["kind"] == KIND]


async def _confirmation(league: Any) -> dict[str, Any]:
    rows = await _confirmations(league)
    assert len(rows) == 1, rows
    return rows[0]


async def _jobs(league: Any) -> list[dict[str, Any]]:
    return await step_rows(league.db_path, (await _confirmation(league))["id"])


async def _run_through(league: Any, name: str) -> None:
    """Run the queue a job at a time until the confirmation's first job *name* is done."""
    for _ in range(100):
        if await _confirmations(league) and any(
            job["name"] == name and job["done_at"] for job in await _jobs(league)
        ):
            return
        await run_queue(league.bot, steps=1)
    raise AssertionError(f"the confirmation's job {name} never finished")


async def _stopped_at(league: Any) -> str | None:
    job = await stopped_job(league.db_path)
    return job["name"] if job else None


async def _uncommitted(league: Any) -> int:
    rows = await league.rows(
        "SELECT COUNT(*) AS n FROM driver_season_assignments WHERE committed = 0"
    )
    return rows[0]["n"]


async def _stage(league: Any) -> str:
    return (await league.season())["stage"]


def _refused(league: Any, cid: int) -> None:
    league.channel(cid).send_fails = http_error(discord.Forbidden, status=403,
                                                text="Missing Access")


def _log_lines(league: Any) -> list[str]:
    return list(league.bot.log_channel.sent)


def _confirmed_lines(league: Any) -> list[str]:
    return [line for line in _log_lines(league)
            if "| /season placements-review | Confirmed" in line]


def _refusal_lines(league: Any) -> list[str]:
    return [line for line in _log_lines(league) if "⛔" in line and "Confirm placements" in line]


def _not_done(text: str) -> list[str]:
    assert NOT_EVERYTHING in text, text
    section = text.split(NOT_EVERYTHING, 1)[1]
    return [line[2:] for line in section.splitlines() if line.startswith("- ")]


def _told(league: Any, text: str) -> int:
    return sum(text in sent for sent in league.texts(REVIEW_CHANNEL))


def _everywhere(name: str, new: Any) -> ExitStack:
    """Patch *name* in every module the confirmation may reach it through."""
    stack = ExitStack()
    for path in ("leaguebot.core.services.seasons.season_service",
                 "leaguebot.core.services.seasons.season_lifecycle_service",
                 "leaguebot.core.services.seasons.season_fingerprint_service",
                 "leaguebot.core.services.seasons.mid_season_confirm_change"):
        try:
            module = importlib.import_module(path)
        except ImportError:
            continue
        if hasattr(module, name):
            stack.enter_context(patch.object(module, name, new))
    return stack


def _failing_save(*, times: int | None = None) -> ExitStack:
    """The save commits the placements and then raises, as a fault of the database would,
    every time or the first *times* times."""
    from leaguebot.core.services.seasons import season_service

    real = season_service.commit_placements_on
    tries = {"n": 0}

    async def _then_fail(*args: Any, **kwargs: Any) -> Any:
        found = await real(*args, **kwargs)
        tries["n"] += 1
        if times is None or tries["n"] <= times:
            raise RuntimeError("disk I/O error")
        return found

    return _everywhere("commit_placements_on", _then_fail)


def _check_raises() -> ExitStack:
    """The confirmation's check raises as it runs: the fingerprint it takes raises."""
    return _everywhere("take_fingerprint", AsyncMock(side_effect=RuntimeError("disk I/O error")))


async def _edit_round(league: Any) -> None:
    await league.write("UPDATE rounds SET track_name = 'Monza' WHERE id = ?", round_id(PRO, 2))


async def _delete_lineup_channel(league: Any) -> None:
    league.remove_channel(PRO_CH.lineup)


async def _delete_division_role(league: Any) -> None:
    """Delete Pro's role from the server; the stored role is untouched, so the season's
    fingerprint does not see it."""
    league.roles_gone.add(PRO_ROLE)


async def _lose_rasteriser(league: Any) -> None:
    league.rasteriser_on = False


async def _finish_every_division(league: Any) -> None:
    await league.write("UPDATE divisions SET status = 'FINISHED' WHERE season_id = ?", SEASON_ID)


#: Each way the season can change while the confirmation waits: what changes it, the league it
#: needs, and the reply's words for it.
_REFUSALS = {
    "a round edited": (_edit_round, {}, CHANGED),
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
    "the rasteriser gone": (_lose_rasteriser, {"images": True},
                            "- Inkscape is not installed on this host."),
}


def _changes(cases: Any) -> list[Any]:
    """The names of *cases*, each a case of a parametrised test, in order."""
    return sorted(cases)


# ── The defects ─────────────────────────────────────────────────────────────────────


async def test_a_stop_after_the_save_finishes_the_roles_and_lineups_on_restart(
    tmp_path, monkeypatch,
):
    league = await _league(tmp_path, monkeypatch)
    await _pressed(league)
    await _run_through(league, "apply")

    await league.restart()
    await run_queue(league.bot)

    assert league.granted == {MARCO: [PRO_ROLE, ECHO_ROLE], CONOR: [AM_ROLE, GOLF_ROLE]}
    assert len(league.texts(PRO_CH.lineup)) == 1
    assert len(league.texts(AM_CH.lineup)) == 1
    assert await _stage(league) == "ONGOING"
    assert len(_confirmed_lines(league)) == 1


@pytest.mark.parametrize(
    ("signup", "extra"),
    [
        pytest.param(
            False, [DRIVER_ROLE], id="signup-off",
        ),
        pytest.param(True, [], id="signup-on"),
    ],
)
async def test_the_driver_role_is_given_at_a_mid_season_confirmation_only_with_signup_off(
    tmp_path, monkeypatch, signup, extra,
):
    """#624. The season is placing drivers mid-season: Marco at Echo in Pro and Conor at
    Golf in Am are unconfirmed, Liam's placement confirmed; the league's driver role (820) is
    set, and the signup module off or on. A league admin presses Confirm placements and the queue
    runs. Marco is given Pro's and Echo's roles and Conor Am's and Golf's, each with the
    driver role only where the signup module is off; Liam, already confirmed, is given nothing."""
    from tests.support.season_league import driver_role_set

    league = await _league(tmp_path, monkeypatch)
    await league.switch("signup", signup)
    await driver_role_set(league)
    await _pressed(league)

    await run_queue(league.bot)

    assert {user: sorted(roles) for user, roles in league.granted.items()} == {
        MARCO: sorted([PRO_ROLE, ECHO_ROLE, *extra]),
        CONOR: sorted([AM_ROLE, GOLF_ROLE, *extra]),
    }


async def test_the_placements_and_the_season_s_move_are_saved_in_one_save(
    tmp_path, monkeypatch,
):
    """A save that fails leaves both placements uncommitted and the season placing; a retry
    with nothing changed confirms them."""
    league = await _league(tmp_path, monkeypatch)
    press = await _pressed(league)

    with _failing_save():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
    assert await _uncommitted(league) == 2
    assert await _stage(league) == "ONGOING_PLACEMENTS"

    await retry_job(league.bot)

    assert await _uncommitted(league) == 0
    assert await _stage(league) == "ONGOING"
    assert CONFIRMED in reply(press)
    assert len(_confirmed_lines(league)) == 1
    assert await _stopped_at(league) is None


@pytest.mark.parametrize("when", ["at the press", "when it runs"])
async def test_a_confirmation_with_every_division_done_is_refused_naming_season_complete(
    tmp_path, monkeypatch, when,
):
    """Pro and Am are finished before the review is posted, or after the press while the
    confirmation waits: the refusal names `/season complete`, and nothing is committed."""
    league = await _league(tmp_path, monkeypatch)
    if when == "at the press":
        await _finish_every_division(league)
    press = await _pressed(league)
    if when == "when it runs":
        await _finish_every_division(league)
        await run_queue(league.bot)
        assert (await _confirmation(league))["state"] == "REFUSED"
    else:
        assert await _confirmations(league) == []

    assert EVERY_DIVISION_DONE in reply(press)
    assert await _uncommitted(league) == 2
    assert await _stage(league) == "ONGOING_PLACEMENTS"
    assert league.granted == {}


async def test_a_role_discord_refuses_stops_the_queue_and_once_discarded_is_named(
    tmp_path, monkeypatch,
):
    league = await _league(tmp_path, monkeypatch)
    league.grant_fails[MARCO] = http_error(discord.Forbidden, status=403,
                                         text="Missing Permissions")
    press = await _pressed(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "grant_roles"
    assert f"granting `<@{MARCO}>` the roles of **Pro** and Echo Racing" in league.log()
    await discard_job(league.bot)

    line = (f"<@{MARCO}> — their roles could not be granted. Give them their division's and "
            "team's roles by hand.")
    assert CONFIRMED in reply(press)
    assert line in _not_done(reply(press))
    assert f"not done: {line.replace(f'<@{MARCO}>', f'`<@{MARCO}>`')}" in league.log()
    assert CONOR in league.granted
    assert await _stage(league) == "ONGOING"


async def test_a_driver_discord_cannot_fetch_for_another_reason_stops_the_queue(
    tmp_path, monkeypatch,
):
    """Discord answers 500 for Marco: today the confirmation passes him over in silence."""
    league = await _league(tmp_path, monkeypatch)
    league.fetch_fails[MARCO] = http_error(status=500, text="Internal Server Error")
    await _pressed(league)

    await run_queue(league.bot)

    assert await _stopped_at(league) == "grant_roles"
    assert MARCO not in league.granted
    assert await _uncommitted(league) == 0


async def test_a_lineup_discord_refuses_stops_the_queue_and_once_discarded_is_named(
    tmp_path, monkeypatch,
):
    league = await _league(tmp_path, monkeypatch)
    _refused(league, PRO_CH.lineup)
    press = await _pressed(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "post_lineup"
    await discard_job(league.bot)

    line = ("**Pro** — its lineup could not be posted. No command posts it again; it is posted "
            "with the next change to its drivers.")
    assert followup_edits(press)[-1].startswith(CONFIRMED_WITHOUT_LINEUPS)
    assert line in _not_done(reply(press))
    assert f"not done: {line}" in league.log()
    assert await _uncommitted(league) == 0


async def test_a_lineup_sent_but_not_recorded_and_discarded_is_not_claimed_as_posted(
    tmp_path, monkeypatch,
):
    """#936. Pro's lineup is sent, but saving its message fails and a league admin discards the
    job; Am's is posted. The discarded job keeps the message it sent, and the reply still claims
    no lineup, listing Pro's as not posted."""
    from leaguebot.core.services.drivers import lineup_posting

    league = await _league(tmp_path, monkeypatch)
    press = await _pressed(league)
    real = lineup_posting.record_lineup_on

    async def _pro_fails(db: Any, ctx: Any, result: Any, **kwargs: Any) -> None:
        if ctx.step_payload["division_id"] == PRO:
            raise RuntimeError("disk I/O error")
        await real(db, ctx, result, **kwargs)

    with patch.object(lineup_posting, "record_lineup_on", _pro_fails):
        await run_queue(league.bot)
        assert await _stopped_at(league) == "post_lineup"
        await discard_job(league.bot)

    [pro, _am] = [job for job in await _jobs(league) if job["name"] == "post_lineup"]
    assert pro["result"]["new"] is not None
    assert len(league.texts(AM_CH.lineup)) == 1
    assert followup_edits(press)[-1].startswith(CONFIRMED_WITHOUT_LINEUPS)
    assert any("**Pro** — its lineup could not be posted" in each
               for each in _not_done(reply(press)))


async def test_a_confirmation_of_no_placement_claims_no_lineup(tmp_path, monkeypatch):
    """#936. Every driver of the window was turned down, so the review has no placement to
    confirm. Confirming it posts no lineup, and the reply claims none."""
    league = await _league(tmp_path, monkeypatch)
    await league.write("UPDATE team_seats SET driver_profile_id = NULL WHERE driver_profile_id IN "
                       "(SELECT driver_profile_id FROM driver_season_assignments "
                       "WHERE committed = 0)")
    await league.write("DELETE FROM driver_season_assignments WHERE committed = 0")
    press = await _pressed(league)

    await run_queue(league.bot)

    assert followup_edits(press)[-1] == "✅ 0 placement(s) confirmed."
    assert league.texts(PRO_CH.lineup) == league.texts(AM_CH.lineup) == []
    assert await _stage(league) == "ONGOING"


# ── A second press ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("first", ["waiting", "stopped at apply", "stopped at a role"])
async def test_a_second_press_while_the_confirmation_is_in_hand_is_refused_at_once_without_a_job_number(
    tmp_path, monkeypatch, first,
):
    """Two reviews stand; the second is pressed while the first's confirmation waits on the
    queue, is stopped at its save, or is stopped at a driver's roles after it. Once the first
    confirmation has committed the placements, the season no longer fingerprints as the second
    review saw it; the second press is still told what is true, that one is in hand, and not
    that the season has changed. Refused before the season is compared, it leaves the second
    review as it was (#940): only the first review's take-down was ever asked, and the second
    still stands, its button free to be pressed again."""
    from leaguebot.core.services.seasons.season_review_changes import TAKE_DOWN, standing_review

    league = await _league(tmp_path, monkeypatch)
    review, other = await post_mid_season_review(league), await post_mid_season_review(league)
    await _pressed(league, review)
    stack = ExitStack()
    if first == "stopped at apply":
        stack = _failing_save()
        with stack:
            await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
    elif first == "stopped at a role":
        league.grant_fails[MARCO] = http_error(discord.Forbidden, status=403)
        await run_queue(league.bot)
        assert await _stopped_at(league) == "grant_roles"

    second = await _pressed(league, other)

    assert ALREADY in reply(second)
    assert "job #" not in reply(second)
    assert "has changed since this review" not in reply(second)
    assert len(await _confirmations(league)) == 1
    assert [json.loads(row["payload"])["question_id"]
            for row in await change_rows(league.db_path)
            if row["kind"] == TAKE_DOWN] == [review.prompt.id]
    standing = await standing_review(league.db_path, other.prompt.id)
    assert standing is not None and standing.press is None

    league.grant_fails.clear()
    if first == "waiting":
        await run_queue(league.bot)
    else:
        await retry_job(league.bot)
    assert await _stage(league) == "ONGOING"
    assert len(_confirmed_lines(league)) == 1


# ── What it does ────────────────────────────────────────────────────────────────────


async def test_the_manager_is_told_at_once_and_the_reply_is_updated_when_the_placements_are_confirmed(
    tmp_path, monkeypatch,
):
    league = await _league(tmp_path, monkeypatch)
    press = await _pressed(league)
    first_job = (await _jobs(league))[0]["id"]

    assert reply(press) == (
        "⏳ Confirming season 3's placements. This message will be updated when it is done; if "
        f"it takes longer, the log channel will say so. It begins with job #{first_job}."
    )

    await run_queue(league.bot)

    assert CONFIRMED in reply(press)
    assert NOT_EVERYTHING not in reply(press)
    # The outcome arrives as an edit of the acknowledgement, the follow-up that took the
    # deferred press's place, with no section on what could not be done.
    updated = "\n".join(followup_edits(press))
    assert CONFIRMED in updated
    assert "Not everything could be done" not in updated


async def test_the_press_is_deferred_and_the_acknowledgement_takes_its_place(
    tmp_path, monkeypatch,
):
    """A manager presses ✅ Confirm placements on a standing mid-season review. The press is
    deferred at once, privately, before its checks run (#627), and the queue's acknowledgement is
    the private follow-up that takes the deferral's place, kept to be updated; the press is never
    answered by a response of its own."""
    league = await _league(tmp_path, monkeypatch)

    press = await _pressed(league)

    press.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    press.response.send_message.assert_not_awaited()
    [ack] = press.followup.send.await_args_list
    assert str(ack.args[0] if ack.args else ack.kwargs["content"]).startswith(
        "⏳ Confirming season 3's placements."
    )
    assert ack.kwargs["ephemeral"] is True and ack.kwargs["wait"] is True


async def test_one_line_records_the_confirmation_after_the_last_job(tmp_path, monkeypatch):
    league = await _league(tmp_path, monkeypatch)
    await _pressed(league)

    await _run_through(league, "tell_review_channel")
    assert _confirmed_lines(league) == []
    await run_queue(league.bot)

    assert _confirmed_lines(league) == [CONFIRMED_LINE]


async def test_each_driver_s_roles_and_each_division_s_lineup_are_jobs_of_their_own(
    tmp_path, monkeypatch,
):
    league = await _league(tmp_path, monkeypatch)
    await _pressed(league)

    await run_queue(league.bot)

    names = [job["name"] for job in await _jobs(league)]
    assert names[0] == "apply"
    assert names[-2:] == ["tell_review_channel", "close"]
    assert names.count("grant_roles") == 2
    assert names.count("post_lineup") == 2
    assert list(league.granted) == [MARCO, CONOR]
    assert LIAM not in league.granted
    sends = [cid for kind, cid, _mid in league.events if kind == "send"]
    assert sends.index(PRO_CH.lineup) < sends.index(AM_CH.lineup)


async def test_only_a_division_a_new_driver_joins_has_its_lineup_posted(tmp_path, monkeypatch):
    """#865. Conor's placement in Am is already confirmed, so Marco, placed in Pro, is the only
    new driver. A league admin presses ✅ Confirm placements and the queue runs. Pro's lineup is
    posted in its lineup channel and Am's lineup channel is left alone: one lineup job, Pro's."""
    from tests.support.season_league import profile_id

    league = await _league(tmp_path, monkeypatch)
    await league.write("UPDATE driver_season_assignments SET committed = 1 "
                       "WHERE driver_profile_id = ?", profile_id(CONOR))
    await _pressed(league)

    await run_queue(league.bot)

    assert [job["name"] for job in await _jobs(league)].count("post_lineup") == 1
    assert len(league.texts(PRO_CH.lineup)) == 1
    assert league.texts(AM_CH.lineup) == []


async def test_a_driver_discord_reports_absent_is_passed_over_and_the_queue_runs_on(
    tmp_path, monkeypatch,
):
    league = await _league(tmp_path, monkeypatch)
    league.absent.add(MARCO)
    await _pressed(league)

    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    assert MARCO not in league.granted
    assert CONOR in league.granted
    assert (await _confirmation(league))["state"] == "DONE"


async def test_a_test_driver_is_granted_nothing(tmp_path, monkeypatch):
    """The test driver (104), placed at Golf in Am beside Conor, is committed with the
    others and granted nothing."""
    league = await _league(tmp_path, monkeypatch, extra_drivers=True)
    await _pressed(league)

    await run_queue(league.bot)

    assert TEST_DRIVER not in league.granted
    assert [job["name"] for job in await _jobs(league)].count("grant_roles") == 2
    assert await _uncommitted(league) == 0


async def test_the_confirmation_is_audited(tmp_path, monkeypatch):
    league = await _league(tmp_path, monkeypatch)
    await _pressed(league)

    await run_queue(league.bot)

    rows = await league.rows(
        "SELECT * FROM audit_entries WHERE change_type = 'PLACEMENTS_CONFIRMED'"
    )
    assert len(rows) == 1
    assert rows[0]["actor_id"] == ADMIN_ID
    assert json.loads(rows[0]["old_value"])["stage"] == "ONGOING_PLACEMENTS"
    new = json.loads(rows[0]["new_value"])
    assert (new["season_id"], new["stage"]) == (SEASON_ID, "ONGOING")
    assert 2 in new.values()


# ── The checks when it runs ─────────────────────────────────────────────────────────


async def test_the_confirmation_s_check_takes_the_fingerprint_with_the_image_module_s_drawing(
    tmp_path, monkeypatch,
):
    """Season 3 is placing drivers mid-season and its review stands. The admin presses Confirm
    placements and the queue runs. Each time the confirmation's check compares the season with
    the review, it takes the season's fingerprint of season 3 with the bot's image drawing, its
    module service and the hook each module hands its own areas through, which the builder hands
    the confirmation, so the artwork on disk is judged as the image module signs it, which modules
    are on as each module's switch says, and each module's configuration as that module hands
    it."""
    from leaguebot.core.services.seasons import mid_season_confirm_change
    from tests.support.season_league import fingerprints_taken

    league = await _league(tmp_path, monkeypatch)
    taken = fingerprints_taken(monkeypatch, mid_season_confirm_change)

    await _pressed(league)
    await run_queue(league.bot)

    assert taken, "the confirmation's check took no fingerprint"
    for each in taken:
        assert each.get("drawing") is league.bot.image_drawing, each
        assert each.get("module_service") is league.bot.module_service, each
        assert each.get("fingerprint_areas_read") is league.bot.fingerprint_areas_read, each
        assert SEASON_ID in (*each["args"], each.get("season_id")), each


@pytest.mark.parametrize("change", _changes(_REFUSALS))
async def test_a_refusal_found_when_the_confirmation_runs_updates_the_reply_and_the_queue_goes_on(
    tmp_path, monkeypatch, change,
):
    alter, kwargs, words = _REFUSALS[change]
    league = await _league(tmp_path, monkeypatch, **kwargs)
    press = await _pressed(league)
    await alter(league)

    await run_queue(league.bot)

    assert words in reply(press)
    assert (await _confirmation(league))["state"] == "REFUSED"
    assert len(_refusal_lines(league)) == 1
    assert await _uncommitted(league) == 2
    assert league.granted == {}
    assert await _stopped_at(league) is None


async def test_an_unsettled_driver_who_has_left_is_said_to_have_left_as_the_confirmation_runs(
    tmp_path, monkeypatch,
):
    """Victor (106), who has left the server, is approved and never placed just after the running
    confirmation has found the season unchanged since the review. It is refused for him: the reply
    names him in code, not yet placed, and says that he has left the server [COR-REV-073], and so
    does the log channel's one refusal. No placement is confirmed, and the queue goes on."""
    from leaguebot.core.services.seasons.season_fingerprint_service import take_fingerprint
    from tests.support.season_league import approved_unplaced

    league = await _league(tmp_path, monkeypatch)
    press = await _pressed(league)
    league.absent.add(106)

    async def _then_victor_is_approved(*args: Any, **kwargs: Any) -> Any:
        found = await take_fingerprint(*args, **kwargs)
        await approved_unplaced(league)
        return found

    with _everywhere("take_fingerprint", _then_victor_is_approved):
        await run_queue(league.bot)

    said = "Unsettled signup: **`Victor`** — not yet placed, and has left the server"
    assert f"- {said}" in reply(press).splitlines()
    [refused] = _refusal_lines(league)
    assert said in refused.splitlines()
    assert (await _confirmation(league))["state"] == "REFUSED"
    assert await _uncommitted(league) == 2
    assert await _stopped_at(league) is None


async def test_a_season_no_longer_placing_when_the_confirmation_runs_is_refused_and_nothing_committed(
    tmp_path, monkeypatch,
):
    league = await _league(tmp_path, monkeypatch)
    press = await _pressed(league)
    await league.write("UPDATE seasons SET stage = 'ONGOING' WHERE id = ?", SEASON_ID)

    await run_queue(league.bot)

    assert NO_LONGER_PLACING in reply(press)
    assert (await _confirmation(league))["state"] == "REFUSED"
    assert await _uncommitted(league) == 2
    assert league.granted == {}


@pytest.mark.parametrize("change", _changes([
    "a round edited", "a division's role deleted", "a division's role moved above the bot's",
]))
async def test_a_retried_save_judges_the_confirmation_again_and_refuses_what_changed_while_it_was_stopped(
    tmp_path, monkeypatch, change,
):
    """The save fails once and the queue stops at it; while it is stopped a round is edited, or
    Pro's role is deleted from the server or moved above the bot's highest; then Retry. The retry
    judges the confirmation again before it saves, and refuses it with the check's own words,
    writing nothing."""
    alter, _, words = _REFUSALS[change]
    league = await _league(tmp_path, monkeypatch)
    press = await _pressed(league)
    with _failing_save(times=1):
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        await alter(league)

        await retry_job(league.bot)

    assert words in reply(press)
    assert "placement(s) confirmed" not in reply(press)
    assert "judge" in [job["name"] for job in await _jobs(league)]
    assert len(_refusal_lines(league)) == 1
    assert _confirmed_lines(league) == []
    assert await _uncommitted(league) == 2
    assert await _stage(league) == "ONGOING_PLACEMENTS"
    assert await _stopped_at(league) is None


async def test_a_discarded_save_confirms_nothing_and_says_to_review_again(tmp_path, monkeypatch):
    league = await _league(tmp_path, monkeypatch)
    press = await _pressed(league)

    with _failing_save():
        await run_queue(league.bot)
        await discard_job(league.bot)

    assert NOT_CONFIRMED in reply(press)
    assert "placement(s) confirmed" not in reply(press)
    assert await _stage(league) == "ONGOING_PLACEMENTS"
    assert await _uncommitted(league) == 2
    assert _confirmed_lines(league) == []
    assert league.granted == {}


async def test_a_discarded_rejudgement_confirms_nothing(tmp_path, monkeypatch):
    league = await _league(tmp_path, monkeypatch)
    press = await _pressed(league)
    with _failing_save(times=1):
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        with _check_raises():
            await retry_job(league.bot)
        assert await _stopped_at(league) == "judge"

        await discard_job(league.bot)

    assert NOT_CONFIRMED in reply(press)
    assert await _stage(league) == "ONGOING_PLACEMENTS"
    assert await _uncommitted(league) == 2
    assert league.granted == {}
    assert await _stopped_at(league) is None


# ── The review's channel ────────────────────────────────────────────────────────────


async def test_the_confirmation_s_review_channel_line_notifies_only_the_member_it_names(
    tmp_path, monkeypatch,
):
    """The league admin confirms season 3's mid-season placements, and the bot restarts before
    their reply is updated. The line telling the review's channel the placements are confirmed
    mentions the admin, and may notify them alone: no role, no other member, and not
    @everyone."""
    league = await _league(tmp_path, monkeypatch)
    await _pressed(league)
    await league.restart()

    await run_queue(league.bot)

    [call] = [call for call in league.channels[REVIEW_CHANNEL].send.await_args_list
              if call.args and CHANNEL_CONFIRMED in str(call.args[0])]
    assert notified(call.kwargs.get("allowed_mentions")) == {
        "everyone": False, "users": {int(ADMIN_ID)}, "roles": set()
    }


@pytest.mark.parametrize("cut_off", [
    "fourteen minutes passed",
    "a restart",
])
async def test_a_confirmation_whose_reply_can_no_longer_be_updated_tells_the_review_s_channel(
    tmp_path, monkeypatch, cut_off,
):
    """Lineups are drawn as pictures, Pro's with two notices and Am's with one. The league admin
    confirms season 3's mid-season placements, and the reply can no longer be updated once the
    confirmation is done: the bot restarted, or the queue stood stopped at Pro's lineup for
    fifteen minutes. The review's channel is told once that the placements are confirmed, and
    nothing in it lists an image notice: the log channel alone holds each lineup's
    ([COR-CNF-053, IMG-PST-021])."""
    league = await _league(tmp_path, monkeypatch)
    png = tmp_path / "lineup.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    notices = {PRO: ZARA_FALLBACKS, AM: GROUPED_NOTICE}
    draw_lineups_with(league.bot, monkeypatch, LineupDrawingStub(
        picture=png, by_division={each: {"notices": told} for each, told in notices.items()}))
    await _pressed(league)
    if cut_off == "a restart":
        await league.restart()
        await run_queue(league.bot)
    else:
        _refused(league, PRO_CH.lineup)
        await run_queue(league.bot)
        assert await _stopped_at(league) == "post_lineup"
        league.clock.advance(minutes=15)
        league.channel(PRO_CH.lineup).send_fails = None
        await retry_job(league.bot)

    assert _told(league, CHANNEL_CONFIRMED) == 1
    assert "tell_review_channel" in [job["name"] for job in await _jobs(league)]
    for division, told in notices.items():
        block = logged_block(f"lineup — {DIVISIONS[division][0]}", told)
        assert any(block in line for line in _log_lines(league)), _log_lines(league)
        assert not _told(league, told[0]) and not _told(league, told[1])
    assert not _told(league, "Image notices")


async def test_a_confirmation_whose_reply_is_updated_tells_the_channel_nothing(
    tmp_path, monkeypatch,
):
    league = await _league(tmp_path, monkeypatch)
    press = await _pressed(league)

    await run_queue(league.bot)

    assert CONFIRMED in reply(press)
    assert _told(league, f"<@{ADMIN_ID}> —") == 0
    assert "tell_review_channel" in [job["name"] for job in await _jobs(league)]


async def test_a_confirmation_s_told_line_posted_but_not_recorded_stands_once_after_a_retry(
    tmp_path, monkeypatch,
):
    """The bot restarts after Confirm placements is pressed, so the review's channel is told how
    the confirmation ended. The line is posted, saving that it was posted fails once, as a fault of
    the database would, and the queue stops at `tell_review_channel`. Retried, the line of the
    first try is deleted before it is posted again, so it stands once."""
    import dataclasses

    from leaguebot.core.services.seasons.mid_season_confirm_change import KIND

    league = await _league(tmp_path, monkeypatch)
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
    assert sum(CHANNEL_CONFIRMED in (m.content or "") for m in standing) == 1


async def test_a_refusal_at_run_after_the_reply_expired_is_told_in_the_review_s_channel(
    tmp_path, monkeypatch,
):
    league = await _league(tmp_path, monkeypatch)
    await _pressed(league)
    league.clock.advance(minutes=15)
    await _edit_round(league)

    await run_queue(league.bot)

    assert (await _confirmation(league))["state"] == "REFUSED"
    notices = [text for text in league.texts(REVIEW_CHANNEL)
               if text.startswith(LATE_REFUSAL_HEAD)]
    assert len(notices) == 1
    assert CHANGED in notices[0]
    told = [row for row in await change_rows(league.db_path) if row["kind"] == "channel.tell"]
    assert [(row["origin"], row["actor_id"]) for row in told] == [("BOT", ADMIN_ID)]


async def test_a_discard_of_the_confirmation_stopped_at_its_check_after_the_reply_expired_is_told_in_the_review_s_channel(
    tmp_path, monkeypatch,
):
    league = await _league(tmp_path, monkeypatch)
    press = await _pressed(league)
    with _check_raises():
        await run_queue(league.bot)
    assert await _stopped_at(league) == "apply"
    assert (await _confirmation(league))["state"] == "QUEUED"
    league.clock.advance(minutes=15)

    await discard_job(league.bot)

    assert (await _confirmation(league))["state"] == "DISCARDED"
    assert _told(league, CHANNEL_NOT_CONFIRMED) == 1
    assert await _stage(league) == "ONGOING_PLACEMENTS"
    assert "was discarded by a league admin" not in reply(press)


async def test_a_channel_notice_discord_refuses_stops_the_queue_and_once_discarded_is_named_in_the_line(
    tmp_path, monkeypatch,
):
    league = await _league(tmp_path, monkeypatch)
    await _pressed(league)
    await league.restart()
    league.channel(REVIEW_CHANNEL).fail_when = (
        lambda content, _kwargs: CHANNEL_CONFIRMED in (content or "")
    )

    await run_queue(league.bot)
    assert await _stopped_at(league) == "tell_review_channel"
    assert (f"telling <#{REVIEW_CHANNEL}> how the confirmation of season 3's placements ended"
            in league.log())
    await discard_job(league.bot)

    assert _told(league, CHANNEL_CONFIRMED) == 0
    assert (f"not done: <#{REVIEW_CHANNEL}> was not told how the confirmation ended"
            in league.log())


# ── The review ──────────────────────────────────────────────────────────────────────


async def test_the_review_is_taken_down_ahead_of_the_confirmation_and_stays_up_for_a_refused_request(
    tmp_path, monkeypatch,
):
    """Admin's review is pressed: the take-down is asked before the confirmation and, run,
    deletes the report and the prompt and forgets the row. A second review pressed while the
    confirmation waits is refused at once and stays standing."""
    from leaguebot.core.services.seasons.season_review_changes import TAKE_DOWN

    league = await _league(tmp_path, monkeypatch)
    review, other = await post_mid_season_review(league), await post_mid_season_review(league)

    await _pressed(league, review)
    await _pressed(league, other)

    assert [row["kind"] for row in await change_rows(league.db_path)] == [TAKE_DOWN, KIND]
    await run_queue(league.bot)
    for message in [*review.report, review.prompt]:
        assert ("delete", REVIEW_CHANNEL, message.id) in league.events
    for message in [*other.report, other.prompt]:
        assert ("delete", REVIEW_CHANNEL, message.id) not in league.events
    [standing] = await league.rows("SELECT * FROM season_review_prompts")
    assert int(standing["message_id"]) == other.prompt.id
