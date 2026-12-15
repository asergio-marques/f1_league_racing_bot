"""`AddPenaltyModal` — the form a steward types a penalty into.

Issue #208. This is the one place a penalty enters the bot, and it serves both review passes:
the same modal stages a penalty in the penalty pass and a correction in the appeals pass,
switched by `use_appeals_staging`. That sharing is why it is worth testing as one thing — a
change made for one pass reaches the other.

**A driver must actually be in the session's results.** The form lists every driver of the
round, from any session, and the session is chosen beside the driver (#720): a steward choosing
a driver who did not race the session chosen would otherwise stage a penalty against somebody
who did not race it, and it would be applied on approval against a row that does not exist. The
check runs against the *active* results for that exact session, and race and qualifying are
separate queries against separate tables.

**Qualifying takes only a disqualification or no further action.** There is no race time to add
seconds to, so `validate_penalty_input` refuses a time penalty outright for a qualifying session —
the modal is shared between the two and the difference lives in the validator.

**No further action is typed as `NFA`, and a penalty of no seconds is refused** (#138). The one
clears a driver and alters nothing; the other was the only way to say so before it existed, and
published a cleared driver as sanctioned.

**The staged adjustment is the rule worth the file.** A negative penalty removes time already
applied, and cannot remove more than was applied. Penalties are held in memory until the pass is
approved, so the driver's stored figure does not yet reflect them — a second reduction has to be
measured against what *remains* after the first, or two reductions that each look legal alone
would together remove more penalty than the driver ever had.
`test_a_second_reduction_is_measured_against_the_remaining_headroom` is what holds it, and the
summing is filtered by driver, session **and** penalty type, so a DSQ staged against the same
driver does not distort the arithmetic.

**The two passes stage into different lists**, and the reply names which. A correction staged
onto the penalty list would be applied a pass too early, against results the appeal was lodged
about.

**Neither text may mention a group, carry an emoji or use Discord markup** (#204). The
description and the justification are both published in the verdict, where a role mention,
`@everyone` or `@here` would notify everybody it covers, and the graphic can draw neither an emoji
nor markup as the text verdict shows it. A mention of a driver stands.

The modal is constructed inside `async def` tests, as `CLAUDE.md` requires of anything building
a `Modal`: apt's discord.py calls `asyncio.get_running_loop()` in the constructor.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
# The results pipeline's session types, not the weather module's — `penalty_service`
# and `result_submission_service` both import this one, and these are the values
# `session_results.session_type` actually holds.
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review.penalty_service import StagedPenalty
from leaguebot.results.services.review.penalty_review_views import AddPenaltyModal
from leaguebot.results.services.review.review_state import PenaltyReviewState
from tests.support.review_league import attendance_after_review_of
from tests.support.change_queue import (
    acknowledgement,
    attach_queue,
    league_double,
    member_interaction,
    run_queue,
    updated_reply,
)
from tests.support.teams import seed_team_instances

SERVER_ID = 11208
SEASON_ID = 1
DIVISION_ID = 11
ROUND_ID = 5
DRIVER = 4001
STRANGER = 4099
NOW = datetime(2026, 6, 1, 20, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


#: Why a test fails until #593 is built: every driver a form offers carries the accounts
#: they have held, which `DriverChoice` does not yet take.
_ACCOUNTS = "#593: a driver offered carries no accounts"


async def _make_db(
    tmp_path,
    *,
    base_time_ms: int | None = 3_600_000,
    ingame_ms: int = 0,
    qualifying: bool = False,
    round_status: str = "AWAITING_REPORT_VERDICTS",
) -> str:
    db_path = os.path.join(str(tmp_path), "add_penalty.db")
    await run_migrations(db_path)
    session_type = "FEATURE_QUALIFYING" if qualifying else "FEATURE_RACE"
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, 900, 100, 101)",
            (SERVER_ID,),
        )
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status) "
            "VALUES (?, 1, '2026-01-01', 'ACTIVE')",
            (SEASON_ID,),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (?, ?, 'Division 1', 1, 555)",
            (DIVISION_ID, SEASON_ID),
        )
        await seed_team_instances(db, DIVISION_ID, 0)
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at, status) "
            "VALUES (?, ?, 3, 'NORMAL', 'Silverstone Circuit', '2026-06-01T00:00:00+00:00', ?)",
            (ROUND_ID, DIVISION_ID, round_status),
        )
        # The submission channel the review runs in. A penalty is staged only while the review
        # is the round's current one, which this row says (#402).
        await db.execute(
            "INSERT INTO round_submission_channels (round_id, channel_id, created_at, "
            "in_penalty_review, results_posted) "
            "VALUES (?, 1, '2026-06-01T00:00:00+00:00', 1, 1)",
            (ROUND_ID,),
        )
        await db.execute(
            "INSERT INTO session_results (id, round_id, division_id, session_type, status) "
            "VALUES (1, ?, ?, ?, 'ACTIVE')",
            (ROUND_ID, DIVISION_ID, session_type),
        )
        if qualifying:
            await db.execute(
                "INSERT INTO qualifying_session_results "
                "(id, session_result_id, driver_user_id, team_instance_id, finishing_position, "
                " outcome) VALUES (1, 1, ?, 0, 1, 'CLASSIFIED')",
                (DRIVER,),
            )
        else:
            await db.execute(
                "INSERT INTO race_session_results "
                "(id, session_result_id, driver_user_id, team_instance_id, finishing_position, "
                " outcome, base_time_ms, ingame_time_penalties_ms) "
                "VALUES (1, 1, ?, 0, 1, 'CLASSIFIED', ?, ?)",
                (DRIVER, base_time_ms, ingame_ms),
            )
        await db.commit()
    return db_path


def _state(db_path: str, *, staged=(), appeals=()):
    state = PenaltyReviewState(
        round_id=ROUND_ID,
        division_id=DIVISION_ID,
        submission_channel_id=1,
        session_types_present=[SessionType.FEATURE_RACE],
        db_path=db_path,
        bot=MagicMock(),
        queue=MagicMock(), server_config=AsyncMock(return_value=None), router=MagicMock(), attendance=attendance_after_review_of(db_path),
    )
    state.round_number = 3
    state.division_name = "Division 1"
    state.staged = list(staged)
    state.staged_appeals = list(appeals)
    return state


def _interaction(db_path: str):
    """A submission by the league manager Alex (id 77) in the review's submission channel (1),
    answering as Discord's does — not done until it replies or defers. Its bot carries a real
    change queue on *db_path* and the league's log channel, so a staging asked of the queue
    (#439, slice 6b, C54) runs when `_submit` runs the queue, and every line the form or its
    change writes lands in `bot.log_channel`."""
    bot = league_double(db_path)
    attach_queue(bot, db_path, now=NOW)
    user = MagicMock()
    user.id = 77
    user.display_name = "Alex"
    user.mention = "<@77>"
    user.bot = False
    interaction = member_interaction(bot, user=user)
    interaction.channel_id = 1
    return interaction


def _replied(interaction) -> str:
    """Everything Alex was answered: the acknowledgement, its updates and any follow-ups."""
    return "\n".join(
        part for part in (acknowledgement(interaction), updated_reply(interaction)) if part
    )


def _lines(interaction) -> list[str]:
    """The lines written to the log channel, as the router writes them: the mentions it wraps in
    backticks unwrapped and the rule closing each entry dropped."""
    lines = []
    for sent in interaction.client.log_channel.sent:
        kept = [part for part in str(sent).splitlines() if part.strip("―")]
        lines.append("\n".join(kept).replace("`<@", "<@").replace(">`", ">"))
    return [line for line in lines if line]


def _drivers(*user_ids: int, count: int = 0):
    """The drivers the form lists, as the press reads them: Rafael Rossi (4001), the driver the
    round's results hold, and any other driver named by *user_ids*; or, where *count* is given,
    that many, Rafael Rossi among them, so many that the form types the driver's name instead."""
    from leaguebot.results.services.review.review_driver_choices import DriverChoice

    rossi = DriverChoice(
        user_id=DRIVER, label="Rafael Rossi", account_name="rrossi",
        accounts=frozenset({DRIVER}),
    )
    if count:
        return [rossi, *(
            DriverChoice(
                user_id=5000 + n, label=f"Driver {n}", account_name=f"driver{n}",
                accounts=frozenset({5000 + n}),
            )
            for n in range(1, count)
        )]
    return [rossi, *(
        DriverChoice(
            user_id=user_id, label=str(user_id), account_name=None,
            accounts=frozenset({user_id}),
        )
        for user_id in user_ids if user_id != DRIVER
    )]


async def _submit(
    state,
    *,
    driver: int = DRIVER,
    typed_driver: str | None = None,
    penalty: str = "+5s",
    session: SessionType = SessionType.FEATURE_RACE,
    appeals: bool = False,
    description: str = "Contact at turn one",
    justification: str = "Reviewed the footage",
):
    """Build the modal, fill it in, and submit, then run the change queue: a staging is a change
    of its own (#439, slice 6b, C54), applied when its turn comes. The prompt refresh is stubbed.

    The session and the driver are chosen from the form's lists. Where *typed_driver* is given
    the round has 26 drivers, more than a list holds, and the driver's name is typed instead."""
    if typed_driver is None:
        modal = AddPenaltyModal(state, _drivers(driver), use_appeals_staging=appeals)
        modal.driver_input._values = [str(driver)]
    else:
        modal = AddPenaltyModal(state, _drivers(count=26), use_appeals_staging=appeals)
        modal.driver_input._value = typed_driver
    modal.session_input._values = [session.value]
    modal.penalty_input._value = penalty
    modal.description_input._value = description
    modal.justification_input._value = justification
    interaction = _interaction(state.db_path)
    state.bot = interaction.client
    state.queue = interaction.client.change_queue

    with patch(
        "leaguebot.results.services.review.penalty_review_views._refresh_prompt", new=AsyncMock(return_value=None)
    ), patch(
        "leaguebot.results.services.review.appeals_review_views._refresh_appeals_prompt", new=AsyncMock(return_value=None)
    ):
        await modal.on_submit(interaction)
        await run_queue(interaction.client)
    return interaction


def _penalty(seconds: int, *, driver: int = DRIVER, session=SessionType.FEATURE_RACE,
             penalty_type: str = "TIME") -> StagedPenalty:
    return StagedPenalty(
        driver_user_id=driver,
        session_type=session,
        penalty_type=penalty_type,  # type: ignore[arg-type]
        penalty_seconds=seconds,
    )


# ---------------------------------------------------------------------------
# Naming the driver
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_driver_not_in_the_session_s_results_is_refused(tmp_path):
    """Otherwise the penalty is applied on approval against a row that does not exist."""
    state = _state(await _make_db(tmp_path))

    interaction = await _submit(state, driver=STRANGER)

    assert "was not found" in _replied(interaction)
    assert state.staged == []


@pytest.mark.parametrize("is_sprint, named, test_name, who", [
    pytest.param(False, "**Race**", None, f"<@{STRANGER}>", id="normal-round"),
    pytest.param(True, "**Feature Race**", None, f"<@{STRANGER}>", id="sprint-round"),
    pytest.param(
        False, "**Race**", "Test Max", f"<@{STRANGER}> (Test Max)", id="test-driver",
    ),
])
@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_the_refusal_names_the_session_looked_in(tmp_path, is_sprint, named, test_name, who):
    """A steward penalising the wrong session needs to know which one was searched. Alex
    chooses driver 4099, who is not in round 3's race results, and the race: the refusal names
    the session as the round names it (#720), "Race" on a normal round and "Feature Race" on a
    sprint round. A driver test mode created, who has no Discord account, is named by its test
    name beside the mention, a real driver by mention alone, and the log line names either by
    the mention alone (#706)."""
    db_path = await _make_db(tmp_path)
    if test_name is not None:
        async with get_connection(db_path) as db:
            await db.execute(
                "INSERT INTO driver_profiles (discord_user_id, current_state, "
                "is_test_driver, test_display_name) VALUES (?, 'ACTIVE', 1, ?)",
                (str(STRANGER), test_name),
            )
            await db.commit()
    state = _state(db_path)
    state.is_sprint = is_sprint

    interaction = await _submit(state, driver=STRANGER)

    assert f"❌ {who} was not found in the {named} results." in _replied(interaction)
    logged = "\n".join(_lines(interaction))
    assert f"<@{STRANGER}> was not found in the {named} results." in logged
    if test_name is not None:
        assert test_name not in logged


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_qualifying_driver_is_found_in_the_qualifying_results(tmp_path):
    """Race and qualifying are separate queries against separate tables, so each needs its
    own exercise — a driver present in one is not present in the other.

    Staged as a DSQ because that is the only penalty qualifying takes."""
    state = _state(await _make_db(tmp_path, qualifying=True))

    await _submit(state, session=SessionType.FEATURE_QUALIFYING, penalty="DSQ")

    assert len(state.staged) == 1


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_time_penalty_is_refused_for_qualifying(tmp_path):
    """There is no race time to add seconds to, so the validator refuses it outright —
    the modal is shared between the two passes and the difference lives there."""
    state = _state(await _make_db(tmp_path, qualifying=True))

    interaction = await _submit(state, session=SessionType.FEATURE_QUALIFYING, penalty="+5s")

    assert "Only DSQ" in _replied(interaction)
    assert state.staged == []


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_driver_in_the_race_is_not_found_in_qualifying(tmp_path):
    state = _state(await _make_db(tmp_path, qualifying=False))

    interaction = await _submit(state, session=SessionType.FEATURE_QUALIFYING)

    assert "was not found" in _replied(interaction)


# ---------------------------------------------------------------------------
# Staging
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "typed_driver", [None, pytest.param("  RRossi ", id="typed-account-name")]
)
@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_penalty_is_staged_with_its_description_and_justification(
    tmp_path, typed_driver
):
    """Both reach the verdict the league reads, so losing either at this point loses it
    for good — nothing later asks for them again. On a round of 26 drivers, too many for a
    list, Rafael Rossi's account name typed in another case and with spaces around it stages
    the penalty for him just the same."""
    state = _state(await _make_db(tmp_path))

    await _submit(state, typed_driver=typed_driver)

    staged = state.staged[0]
    assert staged.driver_user_id == DRIVER
    assert staged.description == "Contact at turn one"
    assert staged.justification == "Reviewed the footage"


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_disqualification_is_staged(tmp_path):
    state = _state(await _make_db(tmp_path))

    await _submit(state, penalty="DSQ")

    assert state.staged[0].penalty_type == "DSQ"


@pytest.mark.parametrize("appeals, test_name, named", [
    pytest.param(False, None, f"<@{DRIVER}>", id="penalty-real-driver"),
    pytest.param(False, "Test Lewis", f"<@{DRIVER}> (Test Lewis)", id="penalty-test-driver"),
    pytest.param(True, "Test Lewis", f"<@{DRIVER}> (Test Lewis)", id="correction-test-driver"),
])
@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_the_reply_names_what_was_staged(tmp_path, appeals, test_name, named):
    """The prompt is refreshed too, but the steward needs an immediate answer to the form
    they just submitted. A driver test mode created, who has no Discord account, is named by its
    test name beside the mention, a real driver by mention alone; the log line keeps the
    mention alone (#706)."""
    db_path = await _make_db(
        tmp_path, round_status="AWAITING_APPEAL_VERDICTS" if appeals else "AWAITING_REPORT_VERDICTS"
    )
    if test_name is not None:
        async with get_connection(db_path) as db:
            await db.execute(
                "INSERT INTO driver_profiles (discord_user_id, current_state, "
                "is_test_driver, test_display_name) VALUES (?, 'ACTIVE', 1, ?)",
                (str(DRIVER), test_name),
            )
            await db.commit()
    state = _state(db_path)

    interaction = await _submit(state, appeals=appeals)

    action = "Correction" if appeals else "Penalty"
    assert f"\u2705 Staged {action}: {named} | Race | **+5s**" in _replied(interaction)
    assert any(f"staged: {action} +5s for <@{DRIVER}> in Race" in line for line in _lines(interaction))


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_an_appeal_correction_is_staged_on_the_appeals_list(tmp_path):
    """Staged onto the penalty list it would be applied a pass too early, against the very
    results the appeal was lodged about. The appeals review is the stage the round has moved on
    *to*, so the check that closes the penalty review must not close it."""
    state = _state(await _make_db(tmp_path, round_status="AWAITING_APPEAL_VERDICTS"))

    interaction = await _submit(state, penalty="+3s", appeals=True)

    assert state.staged == []
    assert len(state.staged_appeals) == 1
    assert "Staged Correction" in _replied(interaction)


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_the_prompt_is_refreshed_for_the_pass_being_staged_into(tmp_path):
    """Refreshing the wrong one leaves the steward reading a list that does not include
    what they just added."""
    state = _state(await _make_db(tmp_path, round_status="AWAITING_APPEAL_VERDICTS"))
    modal = AddPenaltyModal(state, _drivers(), use_appeals_staging=True)
    modal.session_input._values = [SessionType.FEATURE_RACE.value]
    modal.driver_input._values = [str(DRIVER)]
    modal.penalty_input._value = "+3s"
    modal.description_input._value = "d"
    modal.justification_input._value = "j"

    with patch(
        "leaguebot.results.services.review.penalty_review_views._refresh_prompt", new=AsyncMock(return_value=None)
    ) as penalty_refresh, patch(
        "leaguebot.results.services.review.appeals_review_views._refresh_appeals_prompt", new=AsyncMock(return_value=None)
    ) as appeals_refresh:
        interaction = _interaction(state.db_path)
        state.bot = interaction.client
        state.queue = interaction.client.change_queue
        await modal.on_submit(interaction)
        await run_queue(interaction.client)

    appeals_refresh.assert_awaited_once()
    penalty_refresh.assert_not_awaited()


# ---------------------------------------------------------------------------
# The staged adjustment
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_second_reduction_is_measured_against_the_remaining_headroom(tmp_path):
    """Penalties are held in memory until the pass is approved, so the driver's stored
    time does not yet reflect the first one. Two reductions that each look legal alone
    would together take the time negative."""
    state = _state(
        await _make_db(tmp_path, base_time_ms=5_000, ingame_ms=0),
        staged=[_penalty(-4)],
    )

    interaction = await _submit(state, penalty="-4s")

    assert len(state.staged) == 1  # the first one only
    assert _replied(interaction).startswith("❌")


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_reduction_within_the_remaining_headroom_is_accepted(tmp_path):
    """The other side of the same bound: ten applied, four staged, six remain."""
    state = _state(
        await _make_db(tmp_path, ingame_ms=10_000),
        staged=[_penalty(-4)],
    )

    await _submit(state, penalty="-4s")

    assert len(state.staged) == 2


@pytest.mark.parametrize(
    "already_staged",
    [
        _penalty(-4, driver=STRANGER),
        _penalty(-4, session=SessionType.FEATURE_QUALIFYING),
        _penalty(None, penalty_type="DSQ"),
        _penalty(None, penalty_type="NFA"),
    ],
    ids=["another-driver", "another-session", "disqualification", "no-further-action"],
)
@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_staged_penalty_the_sum_filters_out_does_not_count(tmp_path, already_staged):
    """The sum is filtered by driver, session and penalty type.

    - By driver: counting somebody else's would refuse a legal penalty for reasons the steward
      could not see.
    - By session too: a qualifying correction has nothing to do with the race time being
      reduced.
    - By penalty type: a DSQ carries no seconds, and including it would either raise or
      silently skew the headroom.
    - No further action carries no seconds, as a DSQ does, so it neither raises nor uses up
      headroom.
    """
    state = _state(
        await _make_db(tmp_path, ingame_ms=6_000),
        staged=[already_staged],
    )

    await _submit(state, penalty="-4s")

    assert len(state.staged) == 2


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_the_appeals_pass_counts_its_own_staged_corrections(tmp_path):
    """Each pass sums the list it stages into, so a penalty staged in the earlier pass
    does not constrain a correction in the later one."""
    state = _state(
        await _make_db(
            tmp_path, ingame_ms=6_000, round_status="AWAITING_APPEAL_VERDICTS"
        ),
        appeals=[_penalty(-4)],
    )

    interaction = await _submit(state, penalty="-4s", appeals=True)

    assert len(state.staged_appeals) == 1
    assert _replied(interaction).startswith("❌")


# ---------------------------------------------------------------------------
# No further action (#138)
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_the_form_names_no_further_action_among_the_values(tmp_path):
    """The manager has to know the word to type, and the form is where they look."""
    state = _state(await _make_db(tmp_path))

    modal = AddPenaltyModal(state, _drivers())

    assert "NFA" in (modal.penalty_input.placeholder or "")


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_no_further_action_is_staged(tmp_path):
    state = _state(await _make_db(tmp_path))

    interaction = await _submit(state, penalty="nfa")

    assert [(sp.penalty_type, sp.penalty_seconds) for sp in state.staged] == [("NFA", None)]
    assert state.staged[0].description == "Contact at turn one"
    assert "**NFA**" in _replied(interaction)


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_no_further_action_is_staged_for_qualifying(tmp_path):
    state = _state(await _make_db(tmp_path, qualifying=True))

    await _submit(state, session=SessionType.FEATURE_QUALIFYING, penalty="NFA")

    assert [sp.penalty_type for sp in state.staged] == ["NFA"]


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_no_further_action_is_staged_as_a_correction(tmp_path):
    """A correction takes the same values as a penalty, so an appeal can be closed with
    no further action as well."""
    state = _state(await _make_db(tmp_path, round_status="AWAITING_APPEAL_VERDICTS"))

    interaction = await _submit(state, penalty="NFA", appeals=True)

    assert state.staged == []
    assert [sp.penalty_type for sp in state.staged_appeals] == ["NFA"]
    assert "Staged Correction" in _replied(interaction)


@pytest.mark.parametrize("appeals", [False, True])
@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_penalty_of_no_seconds_is_refused_pointing_to_no_further_action(
    tmp_path, appeals
):
    """Refused in both passes, a correction taking the same values as a penalty."""
    state = _state(await _make_db(
        tmp_path,
        round_status="AWAITING_APPEAL_VERDICTS" if appeals else "AWAITING_REPORT_VERDICTS",
    ))

    interaction = await _submit(state, penalty="0s", appeals=appeals)

    assert state.staged == [] and state.staged_appeals == []
    replied = _replied(interaction)
    assert replied.startswith("\u274c")
    assert "NFA" in replied


# ---------------------------------------------------------------------------
# Any account names the driver (issue #243)
# ---------------------------------------------------------------------------

NEW_ACCOUNT = 4002


async def _driver_moved_on(db_path: str) -> None:
    """The driver raced as DRIVER and has since made NEW_ACCOUNT their current account."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "INSERT INTO driver_profiles (discord_user_id, current_state) "
            "VALUES (?, 'ASSIGNED')",
            (str(DRIVER),),
        )
        await db.execute(
            "UPDATE driver_profiles SET discord_user_id = ? WHERE id = ?",
            (str(NEW_ACCOUNT), cursor.lastrowid),
        )
        await db.commit()


@pytest.mark.parametrize("typed", [DRIVER, NEW_ACCOUNT])
@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_either_account_finds_a_result_stood_under_the_old_one(tmp_path, typed):
    """E7: staged under the account the row holds, which is what applies it, and named by the
    account the driver uses now."""
    db_path = await _make_db(tmp_path)
    await _driver_moved_on(db_path)
    state = _state(db_path)

    interaction = await _submit(state, driver=typed)

    assert [sp.driver_user_id for sp in state.staged] == [DRIVER]
    assert f"<@{NEW_ACCOUNT}>" in _replied(interaction)
    assert f"<@{DRIVER}>" not in _replied(interaction)


async def test_the_prompt_names_the_staged_driver_by_the_current_account(tmp_path):
    from leaguebot.results.services.review.penalty_review_views import _render_prompt_content

    db_path = await _make_db(tmp_path)
    await _driver_moved_on(db_path)
    state = _state(db_path, staged=[_penalty(5)])
    state.staged_pardons = []

    content = await _render_prompt_content(state)

    assert f"<@{NEW_ACCOUNT}>" in content
    assert f"<@{DRIVER}>" not in content


# ---------------------------------------------------------------------------
# A group mention in either text is refused (#204)
# ---------------------------------------------------------------------------

ROLE_MENTION = "<@&987654321098765432>"


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_group_mention_in_the_justification_is_refused(tmp_path):
    state = _state(await _make_db(tmp_path))

    interaction = await _submit(state, justification=f"{ROLE_MENTION} reviewed the footage")

    assert state.staged == []
    assert "justification" in _replied(interaction)
    assert "Staged" not in _replied(interaction)


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_correction_carrying_a_group_mention_is_refused(tmp_path):
    """The appeals pass stages through the same form, and its verdict is published the same
    way."""
    state = _state(await _make_db(tmp_path, round_status="AWAITING_APPEAL_VERDICTS"))

    await _submit(state, penalty="+3s", appeals=True, justification="@here upheld")

    assert state.staged_appeals == []


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_driver_mention_in_the_justification_is_staged(tmp_path):
    """Naming the other car is the ordinary thing to write; only a group is refused."""
    state = _state(await _make_db(tmp_path))

    await _submit(state, justification=f"Contact with <@{STRANGER}> at turn one")

    assert len(state.staged) == 1
    assert state.staged[0].justification == f"Contact with <@{STRANGER}> at turn one"


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_an_emoji_in_the_description_is_refused(tmp_path):
    """Neither text carries an emoji, which the graphic cannot draw faithfully."""
    state = _state(await _make_db(tmp_path))

    interaction = await _submit(state, description="Contact at turn one \U0001F4A5")

    assert state.staged == []
    assert "description" in _replied(interaction)


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_server_emoji_in_the_justification_is_refused(tmp_path):
    state = _state(await _make_db(tmp_path))

    interaction = await _submit(state, justification="Reviewed <:facepalm:123456789012345678>")

    assert state.staged == []
    assert "justification" in _replied(interaction)


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_formatting_in_the_justification_is_refused(tmp_path):
    """The text verdict would format it and the graphic draw it raw."""
    state = _state(await _make_db(tmp_path))

    interaction = await _submit(state, justification="**Reviewed** the footage")

    assert state.staged == []
    assert "formatting" in _replied(interaction)



# ---------------------------------------------------------------------------
# Every refusal is recorded (#482)
#
# The core specification's "The record of what changed": a refusal replies as today and writes
# one line naming the member, what was refused and why. A form names itself by its title.
# ---------------------------------------------------------------------------

def _form_refusal(case_id, appeals, **typed):
    return pytest.param(
        appeals, typed,
        id=f"{'correction' if appeals else 'penalty'}-{case_id}",
    )


_FORM_REFUSALS = [
    _form_refusal("review-moved-on", False),
    *(
        case
        for appeals in (False, True)
        for case in (
            _form_refusal("typed-driver-matching-nobody", appeals, typed_driver="Lewis"),
            _form_refusal("driver-not-in-session", appeals, driver=STRANGER),
            _form_refusal("no-seconds", appeals, penalty="0s"),
            _form_refusal("group-mention", appeals, description="@everyone look at turn one"),
        )
    ),
]


@pytest.mark.parametrize("appeals, typed", _FORM_REFUSALS)
@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_every_refused_penalty_or_correction_form_is_recorded(tmp_path, appeals, typed):
    """Alex fills in the Add Penalty form of round 3's penalty review (Division 1), or the Add
    Correction form of its appeals review, for the race, and is refused: the review has moved
    on to appeals, the round has 26 drivers and the name Alex typed for the driver matches none
    of them, the driver chosen is not in the session's results, the penalty is of no seconds, or
    the description mentions @everyone. The reply is today's, nothing is staged, and exactly one
    line records the refusal, naming the form by its title alone, Alex and the reason. **The form can outlive its review** (#402): submitted once the round's reports were
    approved, it staged a penalty onto a list nothing would ever apply, and said it had. Both
    texts are published in the verdict, where a role or `@everyone` would notify the whole
    group it names, so a refusal of the description names it."""
    moved_on = not appeals and not typed
    round_status = (
        "AWAITING_APPEAL_VERDICTS" if appeals or moved_on else "AWAITING_REPORT_VERDICTS"
    )
    state = _state(await _make_db(tmp_path, round_status=round_status))

    interaction = await _submit(state, appeals=appeals, **typed)

    assert state.staged == [] and state.staged_appeals == []
    replied = _replied(interaction)
    assert "Staged" not in replied
    if moved_on:
        assert "already been approved" in replied
    if "description" in typed:
        assert "description" in replied
    if "typed_driver" in typed:
        assert "no driver" in replied.casefold() and "Lewis" in replied
    reason = replied.splitlines()[0].split(" ", 1)[1]
    title = "Add Correction" if appeals else "Add Penalty"
    (line,) = _lines(interaction)
    assert line.startswith(f"⛔ the “{title}” form"), line
    assert line.endswith(f" refused for Alex (<@77>) — {reason}"), line


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_correction_is_not_staged_once_the_appeals_are_approved(tmp_path):
    """**D3.** The Add Correction form can outlive its appeals review: submitted once round 3's
    appeals were approved and the round made FINAL, it staged a correction nothing would ever
    apply, and said it had. Alex submits a +3s correction for the race then. It is
    refused, nothing is staged, and exactly one line records the refusal, naming the form, Alex
    and the reason."""
    state = _state(await _make_db(tmp_path, round_status="FINAL"))

    interaction = await _submit(state, penalty="+3s", appeals=True)

    assert state.staged == [] and state.staged_appeals == []
    replied = _replied(interaction)
    assert "Staged" not in replied
    reason = replied.splitlines()[0].split(" ", 1)[1]
    (line,) = _lines(interaction)
    assert line.startswith("⛔ the “Add Correction” form"), line
    assert line.endswith(f" refused for Alex (<@77>) — {reason}"), line


# ---------------------------------------------------------------------------
# Staging is recorded (#482)
#
# The owner's decision "Every press": staging a penalty or a correction writes one line in the
# success form, naming the member, the review and what was staged.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("appeals", [False, True], ids=["penalty", "correction"])
@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_staging_writes_one_line(tmp_path, appeals):
    """Alex submits the Add Penalty form of round 3's penalty review (Division 1), or the Add
    Correction form of its appeals review, giving driver 4001 +5s in the race. It is staged as
    today, and exactly one line records it, naming Alex, the review, the driver, the session as
    the round names it ("in Race", #720) and the penalty."""
    round_status = "AWAITING_APPEAL_VERDICTS" if appeals else "AWAITING_REPORT_VERDICTS"
    state = _state(await _make_db(tmp_path, round_status=round_status))

    interaction = await _submit(state, appeals=appeals)

    assert len(state.staged_appeals if appeals else state.staged) == 1
    (line,) = _lines(interaction)
    assert not line.startswith(("⛔", "↩️", "⌛")), line
    review = "appeals review" if appeals else "penalty review"
    for fragment in (
        "Alex (<@77>)", f"{review} of round 3 (Division 1)", f"<@{DRIVER}>", "in Race", "+5s",
    ):
        assert fragment in line, (fragment, line)
