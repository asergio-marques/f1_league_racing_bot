"""Staging an attendance pardon during penalty review.

Issue #208. `AddPardonModal.on_submit` is sixty statements and nine refusals, and was
uncovered. A pardon is how a steward forgives an attendance fault a driver had a reason for —
and the refusals are the whole substance of it, because a pardon granted for a fault that did
not happen is a pardon that hides a real one.

**A pardon must match the fault the driver actually has.** There are three faults and each has
one shape:

- `NO_RSVP` pardons a driver who never answered, so it is refused for anyone who did.
- `ABSENT` pardons a driver who did not turn up having not accepted, so it needs a status of
  NO_RSVP, TENTATIVE or DECLINED — an accepted driver who did not turn up is a *no-show*, which
  is the more serious fault and must not be pardoned as the milder one.
- `NO_SHOW` pardons a driver who accepted and then did not turn up, so it requires ACCEPTED.

Each refusal names the status it found, because the fix differs: a steward who pardoned the
wrong fault needs to know which one to grant instead.

**Attendance is read from the results, not from the attendance row.** The `attended` flag is not
written until the review is finalised, so reading it here would treat every driver as absent
during the very step that decides whether they were. Appearing in *any* active session of the
round counts — a driver who qualified and then retired was there.

**A driver who is in the results cannot be pardoned for missing.** Both ABSENT and NO_SHOW are
refused for someone who raced, because the fault is not one they have.

**A finalised round takes no more pardons.** Once post-race penalties are settled the attendance
points are computed and published; a pardon after that would change a published total with no
record of when.

**A pardon is staged, not applied.** It joins the review's list and is written only when the
review is confirmed, which is what lets a steward see the whole set before committing. Staging
the same pardon twice is refused rather than duplicated.

**The justification is logged where the calculation is, and nowhere else.** A pardon is a
steward's decision about one driver, and the reasoning belongs with the audit rather than in a
channel a division reads.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review.penalty_review_views import (
    AddPardonModal,
    PenaltyReviewView,
)
from leaguebot.results.services.review.review_state import PenaltyReviewState, StagedPardon
from tests.support.change_queue import (
    acknowledgement,
    attach_queue,
    league_double,
    member_interaction,
    run_queue,
    updated_reply,
)
from tests.support.review_league import attendance_after_review_of
from tests.support.teams import seed_team_instances

SERVER_ID = 11008
SEASON_ID = 1
DIVISION_ID = 11
ROUND_ID = 21
PROFILE_ID = 31
DRIVER_USER_ID = 900000001
ATTENDANCE_ID = 41
STEWARD_ID = 77

#: What a manager reads for each pardon type, and for each answer to the check-in (#708).
LABELS = {"NO_RSVP": "No-RSVP", "ABSENT": "Absence", "NO_SHOW": "No-show"}


#: Why a test fails until #593 is built: every driver a form offers carries the accounts
#: they have held, which `DriverChoice` does not yet take.
_ACCOUNTS = "#593: a driver offered carries no accounts"


def _answered(rsvp_status: str) -> str:
    """How a refusal says what the driver answered the check-in."""
    if rsvp_status == "NO_RSVP":
        return "never answered the check-in"
    return f"answered the check-in *{rsvp_status.lower()}*"


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


async def _make_db(
    tmp_path,
    *,
    name: str = "add_pardon",
    rsvp_status: str = "NO_RSVP",
    round_status: str = "AWAITING_REPORT_VERDICTS",
    attendance_row: bool = True,
    in_results: str | None = None,
) -> str:
    """*in_results* is None, "race" or "qualifying" — where the driver appears, if at all."""
    db_path = os.path.join(str(tmp_path), f"{name}.db")
    await run_migrations(db_path)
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
            "VALUES (?, ?, 'Pro', 1, 555)",
            (DIVISION_ID, SEASON_ID),
        )
        await seed_team_instances(db, DIVISION_ID, 3001)
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, "
            "status) VALUES (?, ?, 3, '2026-02-01T18:00:00+00:00', 'NORMAL', ?)",
            (ROUND_ID, DIVISION_ID, round_status),
        )
        # The submission channel every first pass is reviewed in. The review is current only
        # while it is open and its prompt is the one recorded here (#402).
        await db.execute(
            "INSERT INTO round_submission_channels (round_id, channel_id, created_at, "
            "in_penalty_review, results_posted) "
            "VALUES (?, 700, '2026-02-01T00:00:00+00:00', 1, 1)",
            (ROUND_ID,),
        )
        await db.execute(
            "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
            "VALUES (?, ?, 'ASSIGNED')",
            (PROFILE_ID, str(DRIVER_USER_ID)),
        )
        if attendance_row:
            await db.execute(
                "INSERT INTO driver_round_attendance (id, round_id, division_id, "
                "driver_profile_id, rsvp_status) VALUES (?, ?, ?, ?, ?)",
                (ATTENDANCE_ID, ROUND_ID, DIVISION_ID, PROFILE_ID, rsvp_status),
            )
        if in_results is not None:
            cursor = await db.execute(
                "INSERT INTO session_results (round_id, division_id, session_type, status) "
                "VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE')",
                (ROUND_ID, DIVISION_ID),
            )
            table = (
                "race_session_results"
                if in_results == "race"
                else "qualifying_session_results"
            )
            await db.execute(
                f"INSERT INTO {table} (session_result_id, driver_user_id, team_instance_id, "
                f"finishing_position, driver_profile_id) VALUES (?, ?, 3001, 1, ?)",
                (cursor.lastrowid, DRIVER_USER_ID, PROFILE_ID),
            )
        await db.commit()
    return db_path


NOW = datetime(2026, 6, 1, 20, 0, tzinfo=timezone.utc)


def _state(db_path: str, *, staged_pardons=None, attendance=None) -> PenaltyReviewState:
    """Round 3's review, held by a bot carrying a real change queue on *db_path* and the
    league's log channel: a pardon staged is a change of its own (#439, slice 6b, C54), applied
    when `_submit` runs the queue. The driver's attendance row is read through *attendance*,
    handed in on the review's state as its queue is, and attendance's own share of the review
    where the test hands none (#284)."""
    bot = league_double(db_path)
    attach_queue(bot, db_path, now=NOW)
    return PenaltyReviewState(
        round_id=ROUND_ID,
        division_id=DIVISION_ID,
        submission_channel_id=700,
        session_types_present=[SessionType.FEATURE_RACE],
        db_path=db_path,
        bot=bot,
        queue=bot.change_queue, server_config=bot.config_service.get_server_config, router=bot.output_router,
        attendance=attendance or attendance_after_review_of(db_path),
        staged_pardons=list(staged_pardons or []),
        round_number=3,
        division_name="Pro",
    )


def _interaction(client):
    """A submission by the steward Alex in the review's submission channel (700), answering as
    Discord's does — not done until it replies or defers — and reaching the queue and the log
    channel through *client*, the review's own bot."""
    user = MagicMock()
    user.id = STEWARD_ID
    user.display_name = "Alex"
    user.mention = f"<@{STEWARD_ID}>"
    user.bot = False
    interaction = member_interaction(client, user=user)
    interaction.guild_id = SERVER_ID
    interaction.channel_id = 700
    return interaction


def _drivers(*user_ids: int, count: int = 0):
    """The drivers the pardon form lists, as the press reads them: Rafael Rossi, the driver every
    test pardons, and any other driver named by *user_ids*; or, where *count* is given, that
    many, Rafael Rossi among them, so many that the form types the driver's name instead."""
    from leaguebot.results.services.review.review_driver_choices import DriverChoice

    rossi = DriverChoice(
        user_id=DRIVER_USER_ID, label="Rafael Rossi", account_name="rrossi",
        accounts=frozenset({DRIVER_USER_ID}),
    )
    if count:
        return [rossi, *(
            DriverChoice(
                user_id=5000 + n, label=f"Driver {n}", account_name=f"driver{n}",
                accounts=frozenset({5000 + n}),
            )
            for n in range(1, count)
        )]
    return [
        rossi,
        *(
            DriverChoice(
                user_id=user_id, label=str(user_id), account_name=None,
                accounts=frozenset({user_id}),
            )
            for user_id in user_ids if user_id != DRIVER_USER_ID
        ),
    ]


async def _submit(
    state,
    *,
    driver_id: int = DRIVER_USER_ID,
    typed_driver: str | None = None,
    pardon_type: str = "NO_RSVP",
    justification: str = "Power cut on the night",
):
    """The steward Alex submits the pardon form, having chosen the driver *driver_id* and the
    pardon *pardon_type* from its lists, and typed *justification*. Where *typed_driver* is
    given the round has 26 drivers, more than a list holds, and the driver's name is typed
    instead."""
    interaction = _interaction(state.bot)
    if typed_driver is None:
        modal = AddPardonModal(state, _drivers(driver_id))
        modal.driver_id_input._values = [str(driver_id)]  # type: ignore[attr-defined]
    else:
        modal = AddPardonModal(state, _drivers(count=26))
        modal.driver_id_input._value = typed_driver  # type: ignore[attr-defined]
    modal.pardon_type_input._values = [pardon_type]  # type: ignore[attr-defined]
    modal.justification_input._value = justification  # type: ignore[attr-defined]
    with patch("leaguebot.results.services.review.penalty_review_views._refresh_prompt", new=AsyncMock()) as refresh:
        await modal.on_submit(interaction)
        await run_queue(state.bot)
    return interaction, refresh


def _replied(interaction) -> str:
    """Everything the steward was answered: the acknowledgement, its updates and follow-ups."""
    return "\n".join(
        part for part in (acknowledgement(interaction), updated_reply(interaction)) if part
    )


def _logged(state) -> list[str]:
    """The lines written to the log channel, as the router writes them: the mentions it wraps in
    backticks unwrapped and the rule closing each entry dropped."""
    lines = []
    for sent in state.bot.log_channel.sent:
        kept = [part for part in str(sent).splitlines() if part.strip("―")]
        lines.append("\n".join(kept).replace("`<@", "<@").replace(">`", ">"))
    return [line for line in lines if line]


def _existing(pardon_type: str = "NO_RSVP") -> StagedPardon:
    return StagedPardon(
        driver_user_id=DRIVER_USER_ID,
        driver_profile_id=PROFILE_ID,
        attendance_id=ATTENDANCE_ID,
        pardon_type=pardon_type,
        justification="already staged",
        grantor_id=STEWARD_ID,
    )


# ---------------------------------------------------------------------------
# The form, as the press opens it
# ---------------------------------------------------------------------------

#: Another driver called to round 3's check-in, whom the server shows as "Ana Alves".
OTHER_PROFILE_ID = 32
OTHER_USER_ID = 900000002


def _guild():
    """The league's server, whose member cache holds Rafael Rossi and Ana Alves; a member it does
    not hold is answered None, and a fetch from Discord is recorded."""
    members = {
        DRIVER_USER_ID: SimpleNamespace(id=DRIVER_USER_ID, display_name="Rafael Rossi",
                                        name="rrossi"),
        OTHER_USER_ID: SimpleNamespace(id=OTHER_USER_ID, display_name="Ana Alves", name="aalves"),
    }
    guild = MagicMock(spec=discord.Guild)
    guild.get_member = MagicMock(side_effect=members.get)
    guild.fetch_member = AsyncMock()
    return guild


async def _press_pardon(state):
    """The league manager Alex presses 🏳️ Attendance Pardon on round 3's review, in the league's
    server: gives the press."""
    interaction = _interaction(state.bot)
    interaction.guild = _guild()
    interaction.response.send_modal = AsyncMock()
    with patch(
        "leaguebot.results.services.review.penalty_wizard._is_league_manager",
        new=AsyncMock(return_value=True),
    ):
        view = PenaltyReviewView(state)
        await type(view).pardon_btn(view, interaction, MagicMock())
    return interaction


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_the_pardon_type_is_chosen_from_three_readable_labels(tmp_path):
    """The pardon form of round 3's review is built. Its pardon field is a required one-choice
    list of the three pardons, reading No-RSVP, Absence and No-show, each carrying its code as
    the value the form hands back: no code is typed, and no code is shown (#708)."""
    state = _state(os.path.join(str(tmp_path), "unused.db"))

    modal = AddPardonModal(state, _drivers())

    field = modal.pardon_type_input
    assert isinstance(field, discord.ui.Select)
    assert field.required and field.min_values == 1 and field.max_values == 1
    assert [(o.label, o.value) for o in field.options] == [
        ("No-RSVP", "NO_RSVP"), ("Absence", "ABSENT"), ("No-show", "NO_SHOW"),
    ]


async def test_the_pardon_form_lists_the_drivers_called_to_the_check_in(tmp_path):
    """Round 3's check-in holds a record for Rafael Rossi and for Ana Alves in Pro; a third driver
    holds a profile but was never called to it. Alex presses 🏳️ Attendance Pardon: the press is
    answered with the pardon form itself, of three fields, its driver field a list reading Ana
    Alves, Rafael Rossi, in name order, each valued by their user id, and the third driver not
    offered."""
    db_path = await _make_db(tmp_path, name="pardon_press")
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
            "VALUES (?, ?, 'ASSIGNED'), (33, '900000003', 'ASSIGNED')",
            (OTHER_PROFILE_ID, str(OTHER_USER_ID)),
        )
        await db.execute(
            "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
            "rsvp_status) VALUES (?, ?, ?, 'ACCEPTED')",
            (ROUND_ID, DIVISION_ID, OTHER_PROFILE_ID),
        )
        await db.commit()
    state = _state(db_path)

    interaction = await _press_pardon(state)

    (form,) = [call.args[0] for call in interaction.response.send_modal.await_args_list]
    assert isinstance(form, AddPardonModal)
    assert len(form.children) == 3
    assert [(o.label, o.value) for o in form.driver_id_input.options] == [
        ("Ana Alves", str(OTHER_USER_ID)), ("Rafael Rossi", str(DRIVER_USER_ID)),
    ]
    interaction.response.send_message.assert_not_awaited()
    interaction.guild.fetch_member.assert_not_awaited()


async def test_a_round_nobody_was_called_to_opens_no_pardon_form(tmp_path):
    """Round 3's check-in holds no record for anybody in Pro: nobody was called to it, so there is
    nothing to pardon. Alex presses 🏳️ Attendance Pardon: no form opens, the press is refused,
    saying nobody was called to round 3's check-in, and exactly one line records the refusal,
    naming the button, Alex and the reason."""
    state = _state(await _make_db(tmp_path, name="pardon_press_nobody", attendance_row=False))

    interaction = await _press_pardon(state)

    interaction.response.send_modal.assert_not_awaited()
    replied = _replied(interaction)
    assert replied == (
        "❌ Nobody was called to round 3's check-in, so there is no pardon to give."
    )
    (line,) = _logged(state)
    assert line.startswith("⛔ the “🏳️ Attendance Pardon” button"), line
    assert line.endswith(
        f" refused for Alex (<@{STEWARD_ID}>) — {replied.removeprefix('❌ ')}"
    ), line
    assert state.staged_pardons == []


# ---------------------------------------------------------------------------
# A pardon that matches the fault
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "pardon_type,rsvp_status,typed_driver",
    [
        ("NO_RSVP", "NO_RSVP", None),
        ("ABSENT", "NO_RSVP", None),
        ("ABSENT", "TENTATIVE", None),
        ("ABSENT", "DECLINED", None),
        ("NO_SHOW", "ACCEPTED", None),
        pytest.param("NO_RSVP", "NO_RSVP", "  RRossi ", id="typed-account-name"),
    ],
)
@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_matching_pardon_is_staged(tmp_path, pardon_type, rsvp_status, typed_driver):
    """Each of the three faults, against every status it applies to. The reply names the pardon
    by its label, never its code (#708). On a round of 26 drivers, too many for a list, Rafael
    Rossi's account name typed in another case and with spaces around it stages his pardon
    just the same."""
    db_path = await _make_db(
        tmp_path, name=f"ok_{pardon_type}_{rsvp_status}", rsvp_status=rsvp_status
    )
    state = _state(db_path)

    interaction, _ = await _submit(state, pardon_type=pardon_type, typed_driver=typed_driver)

    assert [p.pardon_type for p in state.staged_pardons] == [pardon_type]
    replied = _replied(interaction)
    assert f"\u2705 Pardon staged: <@{DRIVER_USER_ID}> \u2014 **{LABELS[pardon_type]}**" in replied
    assert pardon_type not in replied


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_the_reply_names_a_test_driver_beside_the_mention(tmp_path):
    """A driver test mode created has no Discord account, so a mention alone shows as an unknown
    user: the reply names one by its test name beside the mention, and the log line by the
    mention alone (#706)."""
    db_path = await _make_db(tmp_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE driver_profiles SET is_test_driver = 1, test_display_name = 'Test Lewis' "
            "WHERE id = ?",
            (PROFILE_ID,),
        )
        await db.commit()
    state = _state(db_path)

    interaction, _ = await _submit(state)

    assert (
        f"\u2705 Pardon staged: <@{DRIVER_USER_ID}> (Test Lewis) \u2014 **No-RSVP**"
        in _replied(interaction)
    )
    logged = "\n".join(_logged(state))
    assert f"driver: <@{DRIVER_USER_ID}> | round: 3" in logged
    assert "Test Lewis" not in logged


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_the_staged_pardon_carries_who_granted_it_and_why(tmp_path):
    """A pardon is a steward's decision, and the record of who made it is what makes it
    reviewable afterwards."""
    db_path = await _make_db(tmp_path, name="pardon_fields")
    state = _state(db_path)

    await _submit(state, justification="Power cut on the night")

    pardon = state.staged_pardons[0]
    assert pardon.grantor_id == STEWARD_ID
    assert pardon.justification == "Power cut on the night"
    assert pardon.driver_profile_id == PROFILE_ID
    assert pardon.attendance_id == ATTENDANCE_ID


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_staging_does_not_write_to_the_attendance_row(tmp_path):
    """It joins the review's list and is written when the review is confirmed, which is
    what lets a steward see the whole set before committing."""
    db_path = await _make_db(tmp_path, name="pardon_notwritten")
    state = _state(db_path)

    await _submit(state)

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT rsvp_status FROM driver_round_attendance WHERE id = ?",
            (ATTENDANCE_ID,),
        )
        assert (await cursor.fetchone())["rsvp_status"] == "NO_RSVP"


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_the_review_prompt_is_refreshed(tmp_path):
    """The prompt is the steward's view of what they have staged; a pardon absent from it
    would be committed unseen."""
    db_path = await _make_db(tmp_path, name="pardon_refresh")

    _, refresh = await _submit(_state(db_path))

    refresh.assert_awaited_once()


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_the_pardon_line_names_the_steward(tmp_path):
    """The steward Alex stages a NO_RSVP pardon for round 3 (Pro). The one line it writes names
    Alex by display name and mention, as every record does (#482), and keeps its token, the
    pardon, by its label "No-RSVP" and never its code, the driver, the division and the
    justification. A pardon is a steward's decision
    about one driver, and the reasoning belongs with the audit rather than in a channel the
    division reads."""
    db_path = await _make_db(tmp_path, name="pardon_names_steward")
    state = _state(db_path)

    await _submit(state, justification="Power cut on the night")

    lines = _logged(state)
    assert len(lines) == 1, lines
    assert lines[0].startswith(f"Alex (<@{STEWARD_ID}>) | ATTENDANCE_PARDON_STAGED"), lines[0]
    assert "pardon: No-RSVP" in lines[0]
    assert "NO_RSVP" not in lines[0]
    assert f"<@{DRIVER_USER_ID}>" in lines[0]
    assert "Pro" in lines[0]
    assert "justification: Power cut on the night" in lines[0]


# ---------------------------------------------------------------------------
# A pardon that does not
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("rsvp_status", ["ACCEPTED", "TENTATIVE", "DECLINED"])
@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_no_rsvp_is_refused_for_a_driver_who_did_rsvp(tmp_path, rsvp_status):
    """There is no fault to pardon — they answered. The refusal names the pardon by its label and
    the answer by its word, and no code (#708)."""
    db_path = await _make_db(
        tmp_path, name=f"refuse_norsvp_{rsvp_status}", rsvp_status=rsvp_status
    )
    state = _state(db_path)

    interaction, _ = await _submit(state, pardon_type="NO_RSVP")

    replied = _replied(interaction)
    assert (
        f"❌ No-RSVP pardon rejected: <@{DRIVER_USER_ID}> {_answered(rsvp_status)} — "
        "a No-RSVP pardon is for a driver who never answered."
    ) in replied
    assert "NO_RSVP" not in replied and rsvp_status not in replied
    assert state.staged_pardons == []


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_absent_is_refused_for_a_driver_who_accepted(tmp_path):
    """An accepted driver who did not turn up is a *no-show*, which is the more serious
    fault — pardoning it as the milder one would forgive the wrong thing. The refusal names the
    pardon by its label and the answers by their words, and no code (#708)."""
    db_path = await _make_db(tmp_path, name="refuse_absent", rsvp_status="ACCEPTED")
    state = _state(db_path)

    interaction, _ = await _submit(state, pardon_type="ABSENT")

    replied = _replied(interaction)
    assert (
        f"❌ Absence pardon rejected: <@{DRIVER_USER_ID}> answered the check-in *accepted* — "
        "an Absence pardon needs no answer, tentative or declined."
    ) in replied
    assert not any(code in replied for code in ("ABSENT", "ACCEPTED", "NO_RSVP", "TENTATIVE"))
    assert state.staged_pardons == []


@pytest.mark.parametrize("rsvp_status", ["NO_RSVP", "TENTATIVE", "DECLINED"])
@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_no_show_is_refused_for_a_driver_who_did_not_accept(tmp_path, rsvp_status):
    """A no-show is a broken promise; someone who never promised cannot have broken one. The
    refusal names the pardon by its label and the answer by its word, and no code (#708)."""
    db_path = await _make_db(
        tmp_path, name=f"refuse_noshow_{rsvp_status}", rsvp_status=rsvp_status
    )
    state = _state(db_path)

    interaction, _ = await _submit(state, pardon_type="NO_SHOW")

    replied = _replied(interaction)
    assert (
        f"❌ No-show pardon rejected: <@{DRIVER_USER_ID}> {_answered(rsvp_status)} — "
        "a No-show pardon is for a driver who accepted."
    ) in replied
    assert "NO_SHOW" not in replied and rsvp_status not in replied and "ACCEPTED" not in replied
    assert state.staged_pardons == []


@pytest.mark.parametrize(
    "pardon_type,rsvp_status,in_results",
    [
        ("ABSENT", "DECLINED", "race"),
        ("NO_SHOW", "ACCEPTED", "race"),
        ("NO_SHOW", "ACCEPTED", "qualifying"),
    ],
    ids=["absent-raced", "no-show-raced", "qualifying-only"],
)
@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_driver_in_the_results_cannot_be_pardoned_for_missing(
    tmp_path, pardon_type, rsvp_status, in_results
):
    """The fault is not one they have — they were there. A driver who qualified and then
    retired was present; reading only the race results would pardon them for an absence that
    did not happen. The refusal names the pardon by its label (#708)."""
    db_path = await _make_db(
        tmp_path,
        name=f"refuse_present_{pardon_type}_{in_results}",
        rsvp_status=rsvp_status,
        in_results=in_results,
    )
    state = _state(db_path)

    interaction, _ = await _submit(state, pardon_type=pardon_type)

    assert (
        f"❌ {LABELS[pardon_type]} pardon rejected: <@{DRIVER_USER_ID}> is present in session "
        "results."
    ) in _replied(interaction)
    assert state.staged_pardons == []


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_superseded_result_does_not_count_as_being_there(tmp_path):
    """A resubmission supersedes rather than deletes, and a driver who appeared only in a
    submission that was corrected away was not in the round as it stands."""
    db_path = await _make_db(
        tmp_path, name="superseded_result", rsvp_status="ACCEPTED", in_results="race"
    )
    async with get_connection(db_path) as db:
        await db.execute("UPDATE session_results SET status = 'SUPERSEDED'")
        await db.commit()
    state = _state(db_path)

    await _submit(state, pardon_type="NO_SHOW")

    assert len(state.staged_pardons) == 1


# ---------------------------------------------------------------------------
# What cannot be pardoned at all
# ---------------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="#593: a driver offered carries no accounts, and the refusal names the driver "
    "by user ID",
)
async def test_a_driver_with_no_profile_here_is_refused(tmp_path):
    """The steward chooses a driver (900000009) the server holds no profile for: the form can
    stand open across a change to the roster, so the driver chosen is looked up again on submit,
    and one who resolves to nobody is refused, naming the driver by mention (#593)."""
    db_path = await _make_db(tmp_path, name="refuse_noprofile")
    state = _state(db_path)

    interaction, _ = await _submit(state, driver_id=900000009)

    assert "No driver profile found for <@900000009>" in _replied(interaction)
    assert state.staged_pardons == []


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_driver_with_no_attendance_row_is_refused(tmp_path):
    """There is nothing to pardon against, and the reply says what to do first — the row is
    created when results are submitted."""
    db_path = await _make_db(tmp_path, name="refuse_norow", attendance_row=False)
    state = _state(db_path)

    interaction, _ = await _submit(state)

    replied = _replied(interaction)
    assert "No attendance row found" in replied
    assert "results have been submitted" in replied


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_the_form_reads_the_driver_s_attendance_row_through_attendance(tmp_path):
    """Round 3 holds no attendance row for the driver in the database, but attendance's share
    of the review, handed in on the review's state, answers row 99 with no RSVP. The steward
    stages a NO_RSVP pardon: attendance is asked once, for round 3, Pro and the driver's
    profile, and the pardon is staged against row 99."""
    db_path = await _make_db(tmp_path, name="pardon_through_hook", attendance_row=False)
    attendance = MagicMock()
    attendance.attendance_row_of = AsyncMock(return_value={"id": 99, "rsvp_status": "NO_RSVP"})
    state = _state(db_path, attendance=attendance)

    interaction, _ = await _submit(state)

    attendance.attendance_row_of.assert_awaited_once_with(ROUND_ID, DIVISION_ID, PROFILE_ID)
    assert [(p.pardon_type, p.attendance_id) for p in state.staged_pardons] == [("NO_RSVP", 99)]
    assert "Pardon staged" in _replied(interaction)


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_finalised_round_takes_no_more_pardons(tmp_path):
    """Once post-race penalties are settled the attendance points are computed and
    published; a pardon after that would change a published total with no record of when."""
    db_path = await _make_db(
        tmp_path, name="refuse_finalised", round_status="AWAITING_APPEAL_VERDICTS"
    )
    state = _state(db_path)

    interaction, _ = await _submit(state)

    assert "already been approved" in _replied(interaction)
    assert state.staged_pardons == []


@pytest.mark.parametrize(
    ("round_status", "amendment", "reports_approved", "closed"),
    [
        ("AWAITING_REPORT_VERDICTS", False, False, False),
        ("AWAITING_APPEAL_VERDICTS", False, False, True),
        ("FINAL", True, False, False),
        ("FINAL", True, True, True),
    ],
)
async def test_pardons_close_when_the_reports_are_approved(
    tmp_path, round_status, amendment, reports_approved, closed
):
    """The one check behind staging a pardon and removing one (#356, #402). A first pass grants
    its pardons as its reports are approved, and its round moves on to appeals. An amendment's
    round is FINAL throughout, so its status closes nothing; its pardons close with its reports
    all the same (decided 2026-09-23), though it writes them only as its appeals are approved.

    An amendment's report stage is approved once its row's `reports_approved_at` is set (#439):
    the database says so, not the review's memory, so the answer survives a restart."""
    from leaguebot.results.services.review.review_state import _review_moved_on

    db_path = await _make_db(tmp_path, name="pardons_closed", round_status=round_status)
    state = _state(db_path)
    state.is_amendment = amendment
    if amendment:
        approved = ", reports_approved_at" if reports_approved else ""
        async with get_connection(db_path) as db:
            await db.execute(
                "INSERT INTO round_amend_channels (round_id, channel_id, session_types, "
                f"created_at, pre_amendment_state, expires_at{approved}) VALUES (?, 8200, "
                "'[\"FEATURE_RACE\"]', '2026-02-02T00:00:00+00:00', '{}', "
                "'2099-01-01T00:00:00+00:00'"
                + (", '2026-02-02T00:10:00+00:00'" if reports_approved else "") + ")",
                (state.round_id,),
            )
            await db.commit()

    assert (await _review_moved_on(state) is not None) is closed


# ---------------------------------------------------------------------------
# Staging the same thing twice
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_the_same_pardon_twice_is_refused(tmp_path):
    """Two identical pardons would be applied twice at confirmation, and a steward
    re-opening the modal after a misread prompt is how it happens. The refusal names the pardon
    by its label (#708)."""
    db_path = await _make_db(tmp_path, name="refuse_duplicate")
    state = _state(db_path, staged_pardons=[_existing("NO_RSVP")])

    interaction, _ = await _submit(state, pardon_type="NO_RSVP")

    assert f"❌ A No-RSVP pardon for <@{DRIVER_USER_ID}> is already staged." in _replied(
        interaction
    )
    assert len(state.staged_pardons) == 1


@pytest.mark.parametrize("pardon_type, rsvp_status, in_results, row, staged, reply", [
    pytest.param(
        "NO_RSVP", "ACCEPTED", None, True, False,
        "❌ No-RSVP pardon rejected: {who} answered the check-in *accepted* — "
        "a No-RSVP pardon is for a driver who never answered.",
        id="no-rsvp-answered",
    ),
    pytest.param(
        "ABSENT", "ACCEPTED", None, True, False,
        "❌ Absence pardon rejected: {who} answered the check-in *accepted* — "
        "an Absence pardon needs no answer, tentative or declined.",
        id="absence-accepted",
    ),
    pytest.param(
        "ABSENT", "DECLINED", "race", True, False,
        "❌ Absence pardon rejected: {who} is present in session results.",
        id="absence-present",
    ),
    pytest.param(
        "NO_SHOW", "TENTATIVE", None, True, False,
        "❌ No-show pardon rejected: {who} answered the check-in *tentative* — "
        "a No-show pardon is for a driver who accepted.",
        id="no-show-not-accepted",
    ),
    pytest.param(
        "NO_SHOW", "ACCEPTED", "race", True, False,
        "❌ No-show pardon rejected: {who} is present in session results.",
        id="no-show-present",
    ),
    pytest.param(
        "NO_RSVP", "NO_RSVP", None, False, False,
        "❌ No attendance row found for {who} in this round. "
        "Ensure results have been submitted first.",
        id="no-attendance-row",
    ),
    pytest.param(
        "NO_RSVP", "NO_RSVP", None, True, True,
        "❌ A No-RSVP pardon for {who} is already staged.",
        id="already-staged",
    ),
])
@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_refusal_names_a_test_driver_beside_the_mention(
    tmp_path, pardon_type, rsvp_status, in_results, row, staged, reply
):
    """A driver test mode created has no Discord account, so a mention alone shows as an unknown
    user: every refusal of the form that names the driver names one by its test name beside the
    mention, and the log line by the mention alone (#706)."""
    db_path = await _make_db(
        tmp_path, name=f"refuse_test_driver_{pardon_type}_{rsvp_status}",
        rsvp_status=rsvp_status, in_results=in_results, attendance_row=row,
    )
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE driver_profiles SET is_test_driver = 1, test_display_name = 'Test Lewis' "
            "WHERE id = ?",
            (PROFILE_ID,),
        )
        await db.commit()
    state = _state(db_path, staged_pardons=[_existing("NO_RSVP")] if staged else [])

    interaction, _ = await _submit(state, pardon_type=pardon_type)

    assert reply.format(who=f"<@{DRIVER_USER_ID}> (Test Lewis)") in _replied(interaction)
    logged = "\n".join(_logged(state))
    assert reply.format(who=f"<@{DRIVER_USER_ID}>").removeprefix("❌ ") in logged
    assert "Test Lewis" not in logged


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_different_pardon_for_the_same_driver_is_allowed(tmp_path):
    """One round can carry more than one fault — a driver may have neither answered nor
    turned up, and the two are pardoned separately."""
    db_path = await _make_db(tmp_path, name="two_pardons")
    state = _state(db_path, staged_pardons=[_existing("NO_RSVP")])

    await _submit(state, pardon_type="ABSENT")

    assert sorted(p.pardon_type for p in state.staged_pardons) == ["ABSENT", "NO_RSVP"]


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_the_same_pardon_for_another_driver_is_allowed(tmp_path):
    """The duplicate check is per attendance row, not per pardon type — a whole division
    failing to RSVP is one evening's work for a steward, not a mistake."""
    db_path = await _make_db(tmp_path, name="other_driver")
    other = _existing("NO_RSVP")
    other.attendance_id = 99
    other.driver_user_id = 900000002
    state = _state(db_path, staged_pardons=[other])

    await _submit(state, pardon_type="NO_RSVP")

    assert len(state.staged_pardons) == 2


# ---------------------------------------------------------------------------
# A group mention in the justification (#204)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("typed", ["<@&987654321098765432> agreed", "@everyone agreed"])
@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_group_mention_in_the_justification_is_refused(tmp_path, typed):
    """Refused as a penalty's texts are. The log channel it goes to notifies nobody, so this
    is one rule for every text a steward types rather than a ping prevented. Nothing is staged
    and the one line written is the refusal's (#482)."""
    db_path = await _make_db(tmp_path, name="group_mention")
    state = _state(db_path)

    interaction, refresh = await _submit(state, justification=typed)

    assert state.staged_pardons == []
    assert "justification" in _replied(interaction)
    (line,) = _logged(state)
    assert line.startswith("⛔ the “Attendance Pardon” form"), line
    refresh.assert_not_awaited()


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_driver_mention_in_the_justification_is_staged(tmp_path):
    db_path = await _make_db(tmp_path, name="driver_mention")
    state = _state(db_path)

    await _submit(state, justification="Agreed with <@900000002> beforehand")

    assert len(state.staged_pardons) == 1


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_an_emoji_in_the_justification_is_refused(tmp_path):
    """One rule for every text a steward types, though this one is only ever logged. Nothing is
    staged and the one line written is the refusal's (#482)."""
    db_path = await _make_db(tmp_path, name="emoji")
    state = _state(db_path)

    interaction, _ = await _submit(state, justification="Power cut \u26A1")

    assert state.staged_pardons == []
    assert "emoji" in _replied(interaction)
    (line,) = _logged(state)
    assert line.startswith("⛔ the “Attendance Pardon” form"), line


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_a_channel_mention_in_the_justification_is_refused(tmp_path):
    db_path = await _make_db(tmp_path, name="channel_mention")
    state = _state(db_path)

    interaction, _ = await _submit(state, justification="Reported in <#123456789012345678>")

    assert state.staged_pardons == []
    assert "channel mention" in _replied(interaction)


# ---------------------------------------------------------------------------
# Every refusal is recorded (#482)
#
# The core specification's "The record of what changed": a refusal replies as today and writes
# one line naming the member, what was refused and why. A form names itself by its title.
# ---------------------------------------------------------------------------


def _pardon_refusal(case_id, *, db=None, staged=False, **typed):
    return pytest.param(
        db or {}, staged, typed,
        id=case_id,
    )


_PARDON_REFUSALS = [
    _pardon_refusal("review-moved-on", db={"round_status": "AWAITING_APPEAL_VERDICTS"}),
    _pardon_refusal("group-mention", justification="@everyone agreed"),
    _pardon_refusal("no-profile-here", driver_id=900000009),
    _pardon_refusal("typed-driver-matching-nobody", typed_driver="Lewis"),
    _pardon_refusal("no-attendance-row", db={"attendance_row": False}),
    _pardon_refusal("no-rsvp-but-answered", db={"rsvp_status": "ACCEPTED"}),
    _pardon_refusal("absent-but-accepted", db={"rsvp_status": "ACCEPTED"}, pardon_type="ABSENT"),
    _pardon_refusal("absent-but-raced", db={"in_results": "race"}, pardon_type="ABSENT"),
    _pardon_refusal("no-show-not-accepted", pardon_type="NO_SHOW"),
    _pardon_refusal(
        "no-show-but-raced",
        db={"rsvp_status": "ACCEPTED", "in_results": "race"},
        pardon_type="NO_SHOW",
    ),
    _pardon_refusal("already-staged", staged=True),
]


@pytest.mark.parametrize("db, staged, typed", _PARDON_REFUSALS)
@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_every_refused_pardon_form_is_recorded(tmp_path, db, staged, typed):
    """The steward Alex fills in the Attendance Pardon form of round 3's penalty review (Pro)
    and is refused: the reports are already approved, the justification mentions @everyone, the driver has no profile here or no
    attendance row, the name typed on a round of 26 drivers matches no driver, the pardon does not match the driver's RSVP or the driver is in the
    results, or the same pardon is already staged. The reply is today's, nothing more is
    staged, the prompt is not redrawn, and exactly one line records the refusal, naming the
    form, Alex and the reason."""
    state = _state(
        await _make_db(tmp_path, **db), staged_pardons=[_existing()] if staged else None
    )

    interaction, refresh = await _submit(state, **typed)

    assert len(state.staged_pardons) == (1 if staged else 0)
    refresh.assert_not_awaited()
    replied = _replied(interaction)
    assert replied.startswith("❌ ")
    if "typed_driver" in typed:
        assert "no driver" in replied.casefold() and "Lewis" in replied
    reason = replied.splitlines()[0].removeprefix("❌ ")
    (line,) = _logged(state)
    assert line.startswith("⛔ the “Attendance Pardon” form"), line
    assert line.endswith(f" refused for Alex (<@{STEWARD_ID}>) — {reason}"), line
