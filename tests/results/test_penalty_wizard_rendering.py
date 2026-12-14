"""The penalty review wizard — its permission gate, its arithmetic, and the prompt it draws.

Issue #208. `penalty_wizard.py` was the worst-covered file in the results module at 28.7%. It
is entirely button-driven, which is why so little of it was reachable from a test and why the
one defect it did have went unnoticed for so long.

**The permission gate is the part with history.** `_is_league_manager` used to ask for the
interaction role and nothing else, so a league *admin* who did not also hold that role was
refused all thirteen buttons of the penalty and appeals reviews — the same defect the commands
had (issue #116), on the half of the bot where nobody would notice, because nothing here is a
command anybody could run and see refused. `test_a_league_admin_may_drive_the_review` is the
regression test for exactly that, and it is the reason this file leads with the gate rather
than the rendering.

**The prompt is the only thing a league manager sees.** They approve a round from it, so every
staged penalty and pardon must appear on it — a staged penalty missing from the prompt would be
applied on approval without anybody having read it. The empty cases matter as much: "none" is
printed explicitly, because a blank section reads as a rendering failure rather than as nothing
staged.

Test drivers share one Discord account, so the display name is carried into every mention;
without it a test-mode review shows the same name against every penalty.
"""
from __future__ import annotations

import os
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
# The results pipeline's session types, not the weather module's — `penalty_service`
# and `result_submission_service` both import this one, and these are the values
# `session_results.session_type` actually holds.
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review.penalty_service import StagedPenalty
from leaguebot.results.services.review.penalty_wizard import _is_league_manager, _require_lm
from leaguebot.results.services.review.penalty_review_views import _render_prompt_content
from leaguebot.results.services.review.appeals_review_views import _render_appeals_prompt_content
from leaguebot.results.services.review.review_state import (
    PenaltyReviewState, StagedPardon, _named_drivers, _pen_label,
)
from leaguebot.results.services.review.review_prompts import send_appeals_prompt, send_review_prompt
from leaguebot.utils.messages import DISCORD_MESSAGE_LIMIT
from tests.support.change_queue import in_a_job
from tests.support.review_league import WarningAttendance, attendance_after_review_of
from tests.support.teams import seed_team_instances

SERVER_ID = 9508
ROUND_ID = 5
DIVISION_ID = 11
DRIVER_A = 4001
DRIVER_B = 4002


#: Attendance's warning of the sanctions approving applies, as the hook would draw it.
WARNING = [
    "**Attendance limits reached on approval (1):**",
    f"• <@{DRIVER_A}> (Test Lewis) — 7 points, limit 6: approving moves them to Reserve.",
]


# ---------------------------------------------------------------------------
# _pen_label
# ---------------------------------------------------------------------------


def _penalty(
    seconds: int | None, penalty_type: str = "TIME", *, driver: int = DRIVER_A
) -> StagedPenalty:
    return StagedPenalty(
        driver_user_id=driver,
        session_type=SessionType.FEATURE_RACE,
        penalty_type=penalty_type,  # type: ignore[arg-type]
        penalty_seconds=seconds,
    )


@pytest.mark.parametrize(
    "driver, seconds, label",
    [(DRIVER_A, 5, "+5s"), (1, 10, "+10s")],
    ids=["five-seconds", "ten-seconds-another-driver"],
)
def test_a_time_penalty_is_labelled_with_its_sign(driver, seconds, label):
    assert _pen_label(_penalty(seconds, driver=driver)) == label


@pytest.mark.parametrize("driver", [DRIVER_A, 1], ids=["a-driver", "another-driver"])
def test_a_disqualification_is_labelled_as_such(driver):
    """A DSQ has no seconds, so it cannot be rendered as a time."""
    assert _pen_label(_penalty(None, "DSQ", driver=driver)) == "DSQ"


@pytest.mark.parametrize("driver", [DRIVER_A, 1], ids=["a-driver", "another-driver"])
def test_a_negative_penalty_keeps_its_own_sign(driver):
    """A correction giving time back is legitimate on appeal, and "+-5s" would read as a
    typo rather than as a credit."""
    assert _pen_label(_penalty(-5, driver=driver)) == "-5s"


def test_no_further_action_is_labelled_as_typed():
    """It carries no seconds, as a DSQ does, and is labelled by the word the manager typed
    rather than read as a time (#138)."""
    assert _pen_label(_penalty(None, "NFA")) == "NFA"


# ---------------------------------------------------------------------------
# The permission gate
# ---------------------------------------------------------------------------


def _interaction(*, member: bool = True):
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.user = MagicMock(spec=discord.Member) if member else MagicMock()
    interaction.response = MagicMock()
    interaction.response.is_done = MagicMock(return_value=False)
    interaction.response.send_message = AsyncMock()
    interaction.client.output_router.post_log = AsyncMock()
    return interaction


def _state(bot, db_path: str = ":memory:") -> PenaltyReviewState:
    return PenaltyReviewState(
        round_id=ROUND_ID,
        division_id=DIVISION_ID,
        submission_channel_id=1,
        session_types_present=[SessionType.FEATURE_RACE],
        db_path=db_path,
        bot=bot,
        queue=bot.change_queue, server_config=bot.config_service.get_server_config, router=bot.output_router, attendance=attendance_after_review_of(db_path),
    )


def _bot(config):
    bot = MagicMock()
    bot.config_service = MagicMock()
    bot.config_service.get_league_server_id = AsyncMock(return_value=SERVER_ID)
    bot.config_service.get_server_config = AsyncMock(return_value=config)
    return bot


async def test_a_league_admin_may_drive_the_review(monkeypatch):
    """Issue #116, on the button-driven half. The gate asks `is_league_manager`, and the
    higher tier carries the lower — so an admin passes without also holding the
    interaction role. Asking for that role alone refused all thirteen buttons."""
    import leaguebot.results.services.review.penalty_wizard as pw

    monkeypatch.setattr(pw, "is_league_manager", lambda config, member: True)
    interaction = _interaction()

    assert await _is_league_manager(interaction, _bot(MagicMock()).config_service.get_server_config) is True


async def test_an_ordinary_member_may_not(monkeypatch):
    import leaguebot.results.services.review.penalty_wizard as pw

    monkeypatch.setattr(pw, "is_league_manager", lambda config, member: False)
    interaction = _interaction()

    assert await _is_league_manager(interaction, _bot(MagicMock()).config_service.get_server_config) is False


async def test_an_interaction_from_outside_a_server_is_refused():
    """Not a `Member`, so there are no roles to check at all."""
    interaction = _interaction(member=False)

    assert await _is_league_manager(interaction, _bot(MagicMock()).config_service.get_server_config) is False


async def test_an_unconfigured_server_refuses_rather_than_assuming():
    """No configuration means no roles are known, and assuming permission would let
    anybody approve a round on a half-set-up server."""
    interaction = _interaction()

    assert await _is_league_manager(interaction, _bot(None).config_service.get_server_config) is False


async def test_a_refused_actor_is_told_why(monkeypatch):
    import leaguebot.results.services.review.penalty_wizard as pw

    monkeypatch.setattr(pw, "is_league_manager", lambda config, member: False)
    interaction = _interaction()

    assert await _require_lm(
        interaction, _state(_bot(MagicMock())), what="the button"
    ) is False
    assert "Only league managers" in interaction.response.send_message.await_args.args[0]


async def test_a_permitted_actor_is_not_interrupted(monkeypatch):
    import leaguebot.results.services.review.penalty_wizard as pw

    monkeypatch.setattr(pw, "is_league_manager", lambda config, member: True)
    interaction = _interaction()

    assert await _require_lm(
        interaction, _state(_bot(MagicMock())), what="the button"
    ) is True
    interaction.response.send_message.assert_not_awaited()


# ---------------------------------------------------------------------------
# The prompt
# ---------------------------------------------------------------------------


async def _make_db(tmp_path, *, attendees=(), test_names=None) -> str:
    """A round with `ACTIVE` race results for each of *attendees*."""
    db_path = os.path.join(str(tmp_path), "penalty_prompt.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, interaction_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, 900, 100, 101)",
            (SERVER_ID,),
        )
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status) "
            "VALUES (1, 1, '2026-01-01', 'ACTIVE')"
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (?, 1, 'Division 1', 1, 555)",
            (DIVISION_ID,),
        )
        await seed_team_instances(db, DIVISION_ID, 0)
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at) VALUES (?, ?, 3, 'NORMAL', 'Silverstone Circuit', '2026-06-01T00:00:00+00:00')",
            (ROUND_ID, DIVISION_ID),
        )
        if attendees:
            await db.execute(
                "INSERT INTO session_results "
                "(id, round_id, division_id, session_type, status) "
                "VALUES (1, ?, ?, 'FEATURE_RACE', 'ACTIVE')",
                (ROUND_ID, DIVISION_ID),
            )
            for index, uid in enumerate(attendees, start=1):
                await db.execute(
                    "INSERT INTO race_session_results "
                    "(id, session_result_id, driver_user_id, team_instance_id, "
                    " finishing_position, outcome) VALUES (?, 1, ?, 0, ?, 'FINISHED')",
                    (index, uid, index),
                )
        for uid, name in (test_names or {}).items():
            await db.execute(
                "INSERT INTO driver_profiles (discord_user_id, current_state, "
                "is_test_driver, test_display_name) VALUES (?, 'ACTIVE', 1, ?)",
                (str(uid), name),
            )
        await db.commit()
    return db_path


def _state_for(db_path: str, *, staged=(), pardons=()) -> PenaltyReviewState:
    state = _state(MagicMock(), db_path)
    state.round_number = 3
    state.division_name = "Division 1"
    state.staged = list(staged)
    state.staged_pardons = list(pardons)
    return state


async def test_the_prompt_names_the_round_and_division(tmp_path):
    db_path = await _make_db(tmp_path)

    content = await _render_prompt_content(_state_for(db_path))

    assert "Round 3" in content
    assert "Division 1" in content


async def test_every_driver_with_a_result_is_listed_as_an_attendee(tmp_path):
    """The attendee list is what the manager checks the round against before approving."""
    db_path = await _make_db(tmp_path, attendees=(DRIVER_A, DRIVER_B))

    content = await _render_prompt_content(_state_for(db_path))

    assert f"<@{DRIVER_A}>" in content
    assert f"<@{DRIVER_B}>" in content
    assert "Preliminary Attendees (2)" in content


async def test_a_round_with_no_results_says_so_rather_than_showing_a_blank(tmp_path):
    """A blank section reads as a rendering failure; a manager needs to know the results
    are genuinely absent, because approving then would record a round nobody raced."""
    db_path = await _make_db(tmp_path)

    content = await _render_prompt_content(_state_for(db_path))

    assert "no session results found" in content


async def test_a_test_driver_s_display_name_is_carried_into_the_mention(tmp_path):
    """Test drivers share one Discord account, so without the name every penalty in a
    test-mode review reads as being against the same person."""
    db_path = await _make_db(
        tmp_path, attendees=(DRIVER_A,), test_names={DRIVER_A: "Test Lewis"}
    )

    content = await _render_prompt_content(_state_for(db_path))

    assert "Test Lewis" in content



async def test_a_review_names_a_test_driver_by_mention_and_test_name_and_a_real_one_by_mention(
    tmp_path,
):
    """A driver test mode created has no Discord account, so a mention alone shows as an unknown
    user: the review names one by its test name beside the mention, and a real driver, whose
    profile carries no test name, by mention alone (#706). Each account given is named once,
    keyed as given."""
    db_path = await _make_db(tmp_path, test_names={DRIVER_A: "Test Lewis"})

    named = await _named_drivers(_state_for(db_path), [DRIVER_A, DRIVER_B, DRIVER_A])

    assert named == {DRIVER_A: f"<@{DRIVER_A}> (Test Lewis)", DRIVER_B: f"<@{DRIVER_B}>"}


def _pardon_of(driver: int) -> StagedPardon:
    return StagedPardon(
        driver_user_id=driver, driver_profile_id=1, attendance_id=driver,
        pardon_type="ABSENT", justification="Power cut", grantor_id=77,
    )


@pytest.mark.parametrize("staged_as, render, fake_line, real_line", [
    pytest.param(
        "staged", _render_prompt_content,
        f"  1. <@{DRIVER_A}> (Test Lewis) | Race | **+5s**",
        f"  2. <@{DRIVER_B}> | Race | **+5s**",
        id="penalty-prompt-penalty",
    ),
    pytest.param(
        "staged_pardons", _render_prompt_content,
        f"  • <@{DRIVER_A}> (Test Lewis) — **Absence**",
        f"  • <@{DRIVER_B}> — **Absence**",
        id="penalty-prompt-pardon",
    ),
    pytest.param(
        "staged_appeals", _render_appeals_prompt_content,
        f"  1. <@{DRIVER_A}> (Test Lewis) | Race | **+5s**",
        f"  2. <@{DRIVER_B}> | Race | **+5s**",
        id="appeals-prompt-correction",
    ),
])
async def test_a_test_driver_is_named_beside_the_mention_on_every_staged_list(
    tmp_path, staged_as, render, fake_line, real_line
):
    """A driver test mode created has no Discord account, so a mention alone shows as an unknown
    user, and a list of them as a column of unknown users. Every staged list of both reviews —
    the penalties, the pardons and the corrections — names one by its test name beside the
    mention, and a real driver by mention alone (#706)."""
    db_path = await _make_db(tmp_path, test_names={DRIVER_A: "Test Lewis"})
    state = _state_for(db_path)
    if staged_as == "staged_pardons":
        state.staged_pardons = [_pardon_of(DRIVER_A), _pardon_of(DRIVER_B)]
    else:
        setattr(state, staged_as, [
            StagedPenalty(DRIVER_A, SessionType.FEATURE_RACE, "TIME", 5),
            StagedPenalty(DRIVER_B, SessionType.FEATURE_RACE, "TIME", 5),
        ])

    lines = (await render(state)).split("\n")

    assert any(line.startswith(fake_line) for line in lines)
    assert any(line.startswith(real_line) for line in lines)

async def test_no_staged_penalties_says_so(tmp_path):
    db_path = await _make_db(tmp_path)

    content = await _render_prompt_content(_state_for(db_path))

    assert "Staged Penalties:" in content
    assert "click Add Penalty" in content


async def test_every_staged_penalty_appears_on_the_prompt(tmp_path):
    """The manager approves the round from this message, so a staged penalty missing from
    it would be applied on approval without anybody having read it."""
    db_path = await _make_db(tmp_path, attendees=(DRIVER_A,))
    staged = [
        StagedPenalty(DRIVER_A, SessionType.FEATURE_RACE, "TIME", 5),
        StagedPenalty(DRIVER_B, SessionType.FEATURE_RACE, "DSQ", None),
    ]

    content = await _render_prompt_content(_state_for(db_path, staged=staged))

    assert "Staged Penalties (2)" in content
    assert "+5s" in content
    assert "DSQ" in content


async def test_a_staged_no_further_action_appears_on_the_prompt(tmp_path):
    """It is a decision the approval publishes, so the manager reads it before approving
    as they read a sanction (#138)."""
    db_path = await _make_db(tmp_path, attendees=(DRIVER_A,))
    staged = [StagedPenalty(DRIVER_A, SessionType.FEATURE_RACE, "NFA", None)]

    content = await _render_prompt_content(_state_for(db_path, staged=staged))

    assert "Staged Penalties (1)" in content
    assert "**NFA**" in content


async def test_each_staged_penalty_is_numbered_for_removal(tmp_path):
    """The removal buttons are numbered, so the prompt has to agree with them or a manager
    removes the wrong penalty."""
    db_path = await _make_db(tmp_path, attendees=(DRIVER_A,))
    staged = [
        StagedPenalty(DRIVER_A, SessionType.FEATURE_RACE, "TIME", 5),
        StagedPenalty(DRIVER_B, SessionType.FEATURE_RACE, "TIME", 10),
    ]

    content = await _render_prompt_content(_state_for(db_path, staged=staged))

    assert "Remove #1" in content
    assert "Remove #2" in content


@pytest.mark.parametrize("is_sprint, session, named", [
    pytest.param(True, SessionType.FEATURE_QUALIFYING, "| Feature Qualifying |", id="sprint-qualifying"),
    pytest.param(False, SessionType.FEATURE_QUALIFYING, "| Qualifying |", id="normal-qualifying"),
    pytest.param(False, SessionType.FEATURE_RACE, "| Race |", id="normal-race"),
])
async def test_the_session_a_penalty_belongs_to_is_named(tmp_path, is_sprint, session, named):
    """A penalty applies to one session, and a qualifying penalty read as a race penalty
    would move the wrong grid. The session is named as the round names it (#720): "Feature
    Qualifying" on a sprint round, "Qualifying" and "Race" on a normal one."""
    db_path = await _make_db(tmp_path, attendees=(DRIVER_A,))
    staged = [StagedPenalty(DRIVER_A, session, "TIME", 5)]
    state = _state_for(db_path, staged=staged)
    state.is_sprint = is_sprint

    content = await _render_prompt_content(state)

    assert named in content


async def test_staged_pardons_are_shown_with_their_kind(tmp_path):
    """A pardon waives an attendance penalty, so it changes the standings as surely as a
    time penalty does and must be visible before approval. A No-show pardon is listed by its
    label, "No-show", never by its code (#708)."""
    db_path = await _make_db(tmp_path, attendees=(DRIVER_A,))
    pardons = [
        StagedPardon(
            driver_user_id=DRIVER_A,
            driver_profile_id=1,
            attendance_id=1,
            pardon_type="NO_SHOW",
            justification="Power cut",
            grantor_id=77,
        )
    ]

    content = await _render_prompt_content(_state_for(db_path, pardons=pardons))

    assert "Staged Attendance Pardons (1)" in content
    assert "— **No-show** *(justification logged)*" in content
    assert "NO_SHOW" not in content


async def test_a_pardon_s_justification_is_not_shown_on_the_prompt(tmp_path):
    """It is logged to the calculation channel rather than posted where the division can
    read it — a driver's reason for missing a race is theirs."""
    db_path = await _make_db(tmp_path, attendees=(DRIVER_A,))
    pardons = [
        StagedPardon(
            driver_user_id=DRIVER_A,
            driver_profile_id=1,
            attendance_id=1,
            pardon_type="NO_SHOW",
            justification="Hospital appointment",
            grantor_id=77,
        )
    ]

    content = await _render_prompt_content(_state_for(db_path, pardons=pardons))

    assert "Hospital appointment" not in content
    assert "justification logged" in content


async def test_no_pardons_adds_no_pardon_section(tmp_path):
    """Unlike penalties, which always show a "none" line — pardons are the exception, and
    an empty section every round would be noise."""
    db_path = await _make_db(tmp_path)

    content = await _render_prompt_content(_state_for(db_path))

    assert "Attendance Pardons" not in content
    assert "Attendance limits reached" not in content


LATER_ROUND_ID = 6


async def _a_later_round_final(db_path: str) -> None:
    """Round 4 of the division, after the round under review, is already final, as it is where
    an earlier round is reviewed out of order or amended once later rounds are approved."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at, status) VALUES (?, ?, 4, 'NORMAL', 'Monza', "
            "'2026-06-08T00:00:00+00:00', 'FINAL')",
            (LATER_ROUND_ID, DIVISION_ID),
        )
        await db.commit()


@pytest.mark.parametrize("later_round_final", [False, True], ids=["latest", "out_of_order"])
async def test_the_prompt_warns_of_each_sanction_approving_applies(tmp_path, later_round_final):
    """**Approve** on the prompt commits the round at once (#722), so the prompt itself names, after
    the staged pardons, each driver approving moves to Reserve or sacks. Attendance draws the
    lines; the prompt asks for them with the round under review as the subject and the division's
    latest approved round as the latest, a later round already final where one is, counting the
    pardons staged on it, and places them whole."""
    db_path = await _make_db(tmp_path, attendees=(DRIVER_A,))
    if later_round_final:
        await _a_later_round_final(db_path)
    pardon = StagedPardon(
        driver_user_id=DRIVER_A, driver_profile_id=1, attendance_id=1,
        pardon_type="NO_SHOW", justification="Power cut", grantor_id=77,
    )
    state = _state_for(db_path, pardons=[pardon])
    state.attendance = WarningAttendance(db_path, WARNING)

    content = await _render_prompt_content(state)

    assert "\n".join(WARNING) in content
    assert content.index(WARNING[0]) > content.index("Staged Attendance Pardons")
    assert state.attendance.asked == [{
        "division_id": DIVISION_ID, "subject_round_id": ROUND_ID,
        "latest_round_id": LATER_ROUND_ID if later_round_final else ROUND_ID,
        "mode": "review", "pardons": [pardon],
    }]


async def test_an_amendment_s_report_stage_carries_no_sanction_warning(tmp_path):
    """An amendment's report stage sanctions nobody: its sanctions are applied with its last
    stage, whose prompt warns of them (#722)."""
    db_path = await _make_db(tmp_path, attendees=(DRIVER_A,))
    state = _state_for(db_path)
    state.is_amendment = True
    state.attendance = WarningAttendance(db_path, WARNING)

    content = await _render_prompt_content(state)

    assert WARNING[0] not in content


class _Channel:
    """The submission channel, keeping each message posted to it: its text and its buttons."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, object]] = []

    async def send(self, content=None, *, view=None, **_kwargs):
        self.sent.append((content, view))
        message = MagicMock()
        message.id = 990000 + len(self.sent)
        return message


async def test_a_prompt_too_long_for_one_message_is_split_posting_every_line(tmp_path):
    """Sixty attendees, forty staged penalties and forty drivers warned of make a prompt several
    messages long. It is posted in as many parts as it needs (#722), each within Discord's limit,
    and nothing is cut: every line of it is posted whole, in order. The buttons sit on the last
    part, and every part's id is kept, so that the prompt is taken down and replaced whole."""
    attendees = tuple(range(5001, 5061))
    names = {uid: f"Test Driver {uid} of the Long Display Names" for uid in attendees}
    db_path = await _make_db(tmp_path, attendees=attendees, test_names=names)
    staged = [StagedPenalty(uid, SessionType.FEATURE_RACE, "TIME", 5) for uid in attendees[:40]]
    warning = [
        "**Attendance limits reached on approval (40):**",
        *(
            f"• <@{uid}> ({names[uid]}) — 7 points, limit 6: approving moves them to Reserve."
            for uid in attendees[:40]
        ),
    ]
    state = _state_for(db_path, staged=staged)
    state.attendance = WarningAttendance(db_path, warning)
    bot = MagicMock()
    channel = _Channel()

    with in_a_job():
        await send_review_prompt(bot, channel, state)

    texts = [text for text, _ in channel.sent]
    assert len(texts) > 1
    assert all(len(text) <= DISCORD_MESSAGE_LIMIT for text in texts)
    posted = [line.strip() for text in texts for line in text.split("\n") if line.strip()]
    content = await _render_prompt_content(state)
    assert posted == [line.strip() for line in content.split("\n") if line.strip()]
    assert all(line in posted for line in warning)
    assert [view is not None for _, view in channel.sent] == [False] * (len(texts) - 1) + [True]
    ids = [990000 + n for n in range(1, len(texts) + 1)]
    assert state.prompt_message_ids == ids
    assert state.prompt_message_id == ids[-1]
    assert bot.add_view.call_args.kwargs["message_id"] == ids[-1]


# ---------------------------------------------------------------------------
# An amendment's stages say where the manager is, and that nothing is posted yet (#345)
# ---------------------------------------------------------------------------


async def test_an_amendments_report_stage_is_headed_as_its_second_stage(tmp_path):
    """Drawn by the prompt itself, so a refresh after each Remove keeps it — a heading the caller
    prefixed was lost the first time the list changed."""
    db_path = await _make_db(tmp_path)
    state = _state_for(db_path)
    state.is_amendment = True

    content = await _render_prompt_content(state)

    assert "Stage 2 of 3" in content
    assert "have been posted" not in content


@pytest.mark.parametrize("amendment", [False, True])
async def test_a_pardon_is_numbered_for_removal(tmp_path, amendment):
    """Every review offers a Remove Pardon button per staged pardon (#356), and the prompt says
    which is which."""
    db_path = await _make_db(tmp_path, attendees=(DRIVER_A,))
    pardon = StagedPardon(
        driver_user_id=DRIVER_A, driver_profile_id=1, attendance_id=1,
        pardon_type="ABSENT", justification="Ill", grantor_id=77,
    )
    state = _state_for(db_path, pardons=[pardon])
    state.is_amendment = amendment

    assert "Remove Pardon #1" in await _render_prompt_content(state)


async def test_an_amendments_appeal_stage_does_not_claim_anything_was_posted(tmp_path):
    """The first pass's line — "Post-Race Penalty Results have been posted" — is false during an
    amendment, which publishes nothing until this stage is approved."""
    from leaguebot.results.services.review.appeals_review_views import _render_appeals_prompt_content

    db_path = await _make_db(tmp_path)
    state = _state_for(db_path)
    state.is_amendment = True

    content = await _render_appeals_prompt_content(state)

    assert "Stage 3 of 3" in content
    assert "have been posted" not in content


async def _amended(db_path: str) -> None:
    """The round is final, as a round being amended is."""
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET status = 'FINAL' WHERE id = ?", (ROUND_ID,))
        await db.commit()


@pytest.mark.parametrize("later_round_final", [False, True], ids=["latest", "earlier_round"])
async def test_an_amendment_s_appeals_prompt_warns_of_each_sanction_its_approval_applies(
    tmp_path, later_round_final,
):
    """Approving an amendment's last stage applies its sanctions (#722), so its prompt names each
    driver approving moves to Reserve or sacks. Attendance projects the corrected round with
    exactly the pardons the amendment carries, the round amended being the subject and the
    division's latest approved round the latest, a later round already final where one is."""
    db_path = await _make_db(tmp_path, attendees=(DRIVER_A,))
    await _amended(db_path)
    if later_round_final:
        await _a_later_round_final(db_path)
    pardon = StagedPardon(
        driver_user_id=DRIVER_A, driver_profile_id=1, attendance_id=1,
        pardon_type="NO_SHOW", justification="Power cut", grantor_id=77,
    )
    state = _state_for(db_path, pardons=[pardon])
    state.is_amendment = True
    state.attendance = WarningAttendance(db_path, WARNING)

    content = await _render_appeals_prompt_content(state)

    assert "\n".join(WARNING) in content
    assert state.attendance.asked == [{
        "division_id": DIVISION_ID, "subject_round_id": ROUND_ID,
        "latest_round_id": LATER_ROUND_ID if later_round_final else ROUND_ID,
        "mode": "amendment", "pardons": [pardon],
    }]


async def test_a_first_pass_appeals_prompt_carries_no_sanction_warning(tmp_path):
    """A first pass applies its sanctions on approving the reports, so its appeals prompt has
    none to warn of (#722)."""
    db_path = await _make_db(tmp_path, attendees=(DRIVER_A,))
    state = _state_for(db_path)
    state.attendance = WarningAttendance(db_path, WARNING)

    content = await _render_appeals_prompt_content(state)

    assert WARNING[0] not in content


async def test_an_appeals_prompt_too_long_for_one_message_is_split_posting_every_line(tmp_path):
    """Sixty staged corrections and forty drivers warned of make an amendment's appeals prompt
    several messages long. It is posted in as many parts as it needs (#722), each within
    Discord's limit, every line whole and in order, its buttons on the last part, and every
    part's id kept."""
    db_path = await _make_db(tmp_path)
    await _amended(db_path)
    drivers = tuple(range(5001, 5061))
    state = _state_for(db_path)
    state.is_amendment = True
    state.staged_appeals = [
        StagedPenalty(uid, SessionType.FEATURE_RACE, "TIME", -5) for uid in drivers
    ]
    warning = [
        "**Attendance limits reached on approval (40):**",
        *(
            f"• <@{uid}> (Test Driver {uid} of the Long Display Names) — 7 points, limit 6: "
            "approving moves them to Reserve."
            for uid in drivers[:40]
        ),
    ]
    state.attendance = WarningAttendance(db_path, warning)
    bot = MagicMock()
    channel = _Channel()

    with in_a_job():
        await send_appeals_prompt(bot, channel, state)

    texts = [text for text, _ in channel.sent]
    assert len(texts) > 1
    assert all(len(text) <= DISCORD_MESSAGE_LIMIT for text in texts)
    posted = [line.strip() for text in texts for line in text.split("\n") if line.strip()]
    content = await _render_appeals_prompt_content(state)
    assert posted == [line.strip() for line in content.split("\n") if line.strip()]
    assert all(line in posted for line in warning)
    assert [view is not None for _, view in channel.sent] == [False] * (len(texts) - 1) + [True]
    ids = [990000 + n for n in range(1, len(texts) + 1)]
    assert state.appeals_prompt_message_ids == ids
    assert state.appeals_prompt_message_id == ids[-1]
    assert bot.add_view.call_args.kwargs["message_id"] == ids[-1]
