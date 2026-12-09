"""What `/results rounds amend` refuses, and how it asks which session to amend.

Issue #208. The command is four hundred lines and a live collection loop; this file covers
everything in front of that — the seven gates, and the session-selection step — because those
are what stand between a mistyped command and a destroyed classification.

**Amending is destructive, and that is why the gates matter.** Unlike a resubmission, amending
does not supersede: `amend_session_results` updates the header in place and deletes the round's
driver rows before re-inserting them, so the classification the league actually raced is gone
and no command puts it back. Every refusal here is a season's result not lost.

**Only a FINAL round may be amended.** A round still in review or appeals has a process running
that will change its results anyway, and amending underneath it would have the steward's work
land on rows that no longer exist. The refusal says *which* status is required rather than that
the round "cannot be amended", because a manager meeting it needs to know whether to wait or to
act.

**The session is asked for when it is not given.** A round has up to four sessions and only one
is being amended; guessing would amend the wrong race. The choice offers only the sessions the
round actually has, in racing order, and a manager who cancels gets nothing amended and no
channel created — the channel is the expensive, visible part, so nothing is created until the
choice is made.

**A superseded session is not offered.** It is not what the round is any more, and amending it
would write a correction onto results that were already replaced.

**The module has to be on.** Amending results with the results module off would write rows
nothing reads and post nothing, and a league with the module off can still see the command.

**Since #439's slice 6b the command asks the change queue for `results.amend.open`**, whose check
judges the gates when it is asked and again when it runs. So every test here drives the command
on a league double with a real queue, its real change types and the real season service: a
refusal is what the manager is told and one line in the log channel, and a command that is not
held back goes on to ask the queue (or, before the slice, to create the channel itself).
"""
from __future__ import annotations

import contextlib
import json
import os
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.core.models.season import SeasonStage

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.core.services.seasons.season_service import SeasonService
from leaguebot.results.cogs.results_cog import ResultsCog
from leaguebot.results.models.points_config import SessionType
from tests.support.change_queue import (
    attach_queue,
    change_rows,
    league_double,
    member,
    member_interaction,
    panel_closings,
    seed_server,
    settle_background,
)
from tests.support.undecorate import undecorate
from tests.support.switches import answer_switch

NOW = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)
OPEN = "results.amend.open"
SEASON_ID = 1
DIVISION_ID = 11
ROUND_ID = 21
#: What the session picker reads once Manager presses its Cancel, or leaves it five minutes.
CANCELLED = "ℹ️ Amendment cancelled."
LAPSED = (
    "⌛ The choice of sessions lapsed, so nothing was amended. Run `/results rounds amend` again "
    "to amend a round."
)


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


async def _make_db(
    tmp_path,
    *,
    name: str = "amend_gates",
    sessions=(("FEATURE_RACE", "ACTIVE"),),
    round_format: str = "NORMAL",
) -> str:
    """The server, season 7 and Pro's round 3 of *round_format*, holding *sessions* as
    (session type, status) pairs, each scored by Standard."""
    db_path = os.path.join(str(tmp_path), f"{name}.db")
    await run_migrations(db_path)
    await seed_server(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status) "
            "VALUES (?, 7, '2026-01-01', 'ACTIVE')",
            (SEASON_ID,),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (?, ?, 'Pro', 1, 555)",
            (DIVISION_ID, SEASON_ID),
        )
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, "
            "status) VALUES (?, ?, 3, '2026-02-01T18:00:00+00:00', ?, 'FINAL')",
            (ROUND_ID, DIVISION_ID, round_format),
        )
        for session_type, status in sessions:
            await db.execute(
                "INSERT INTO session_results (round_id, division_id, session_type, status, "
                "config_name) VALUES (?, ?, ?, ?, 'Standard')",
                (ROUND_ID, DIVISION_ID, session_type, status),
            )
        await db.commit()
    return db_path


def _round(status: str = "FINAL", number: int = 3):
    return SimpleNamespace(
        id=ROUND_ID, division_id=DIVISION_ID, round_number=number, status=status
    )


async def _make_cog(
    db_path: str,
    *,
    results_enabled: bool = True,
    season=SimpleNamespace(
        id=SEASON_ID, season_number=7, stage=SeasonStage.ONGOING
    ),
    divisions=None,
    rounds=None,
) -> ResultsCog:
    """The cog over a league double with a real change queue and its real change types, and the
    real season service, as the builder hands them (#439 slice 6b: `/results rounds amend` asks
    `results.amend.open`, whose check judges the gates). The league is set in the database to
    what the arguments say: with *season* None, season 7 has completed; each of *rounds* takes
    the status it names. *divisions* names the divisions the season holds, each already in the
    database."""
    bot = league_double(db_path)
    bot.module_service = MagicMock()
    answer_switch(bot.module_service, "results", results_enabled)
    bot.season_service = SeasonService(db_path)
    async with get_connection(db_path) as db:
        if season is None:
            await db.execute("UPDATE seasons SET status = 'COMPLETED' WHERE id = ?", (SEASON_ID,))
        for round_ in rounds or ():
            await db.execute(
                "UPDATE rounds SET status = ?, round_number = ? WHERE id = ?",
                (round_.status, round_.round_number, round_.id),
            )
        await db.commit()
    attach_queue(bot, db_path, now=NOW)

    cog = ResultsCog.__new__(ResultsCog)
    cog.bot = bot
    return cog


def _interaction(cog):
    """The manager Manager's interaction (member 77) on the cog's bot, its replies recorded."""
    interaction = member_interaction(cog.bot, user=member(77, "Manager", "Manager#0001"))
    interaction.guild = MagicMock()
    interaction.guild.create_text_channel = AsyncMock(
        side_effect=AssertionError("a channel was created before the session was chosen")
    )
    return interaction


def _replied(interaction) -> str:
    """Everything the manager was told: the response, its edits and the follow-ups, in order."""
    calls = (
        interaction.response.send_message.await_args_list
        + interaction.edit_original_response.await_args_list
        + interaction.followup.send.await_args_list
    )
    told = [str(call.args[0]) if call.args else call.kwargs.get("content") for call in calls]
    return "\n".join(str(part) for part in told if part)


def _sent_view(interaction):
    for call in interaction.followup.send.await_args_list:
        if "view" in call.kwargs:
            return call.kwargs["view"]
    return None


def _offered(interaction) -> list[str]:
    """The sessions the chooser offers, by label, in the order it lists them."""
    view = _sent_view(interaction)
    select = next(item for item in view.children if isinstance(item, discord.ui.Select))
    return [option.label for option in select.options]


#: The names a normal round gives its sessions, which the session option's suggestions carry as
#: their values (owner, Gate 3, 2026-12-09, #720).
NORMAL_ROUND_NAMES = {SessionType.FEATURE_QUALIFYING: "Qualifying", SessionType.FEATURE_RACE: "Race"}

#: Why a test driving the command with a session named is marked to fail until the change.
NAMED = "#720: the session option still takes the stored session, not the round's own name"


def _choice(session_type: SessionType | str | None) -> str | None:
    """What the command receives for its `session` option: a session of round 3, a normal round,
    under the round's own name, as its autocomplete gives the suggestion picked, or whatever else
    was typed there (#720)."""
    if isinstance(session_type, SessionType):
        return NORMAL_ROUND_NAMES[session_type]
    return session_type


async def _amend(cog, interaction, *, division="Pro", round_number=3, session=None):
    return await undecorate(ResultsCog.rounds_amend)(
        cog, interaction, division, round_number, _choice(session)
    )


# ---------------------------------------------------------------------------
# The gates
# ---------------------------------------------------------------------------


async def test_the_results_module_must_be_on(tmp_path):
    """Amending with the module off would write rows nothing reads and post nothing, and
    the command is reached from `/round`, which a league with the module off still sees."""
    db_path = await _make_db(tmp_path, name="amend_module_off")
    cog = await _make_cog(db_path, results_enabled=False)
    interaction = _interaction(cog)

    await _amend(cog, interaction, session=SessionType.FEATURE_RACE)

    # Word for word: the results cog's own gate says "… not enabled on this server.", and
    # the command keeps its own words wherever it is declared (#462: only the names change).
    assert _replied(interaction) == "❌ The Results & Standings module is not enabled."
    assert [row for row in await change_rows(db_path) if row["kind"] == OPEN] == []


async def test_the_no_season_refusal_names_results_rounds_amend(tmp_path):
    """The season gate quotes back the name the command hands it, so a refusal naming a
    command that no longer exists sends a league admin looking for it. The repository's
    check of command names cannot see this one: the name is interpolated."""
    db_path = await _make_db(tmp_path, name="amend_noseason_name")
    cog = await _make_cog(db_path, season=None)
    interaction = _interaction(cog)

    await _amend(cog, interaction, session=SessionType.FEATURE_RACE)

    assert _replied(interaction).startswith(
        "❌ `/results rounds amend` acts on the season this server is building or racing, "
        "and there is none."
    )
    # The refusal names the archive rule (issue #224): a server whose only season is
    # completed or cancelled reaches this same branch, because the command now asks for
    # the *live* season and an archived one is never returned.
    assert "archive" in _replied(interaction)


async def test_an_unknown_division_is_refused_by_name(tmp_path):
    db_path = await _make_db(tmp_path, name="amend_nodiv")
    cog = await _make_cog(db_path)
    interaction = _interaction(cog)

    await _amend(cog, interaction, division="Rookie", session=SessionType.FEATURE_RACE)

    assert "Rookie" in _replied(interaction)
    assert "not found" in _replied(interaction)


async def test_the_division_is_matched_regardless_of_case(tmp_path):
    """Every other division lookup in the bot is case-insensitive, and this one destroys
    results — a manager should not meet a different rule here of all places."""
    db_path = await _make_db(tmp_path, name="amend_case")
    cog = await _make_cog(db_path, rounds=[_round(status="AWAITING_RESULTS")])
    interaction = _interaction(cog)

    await _amend(cog, interaction, division="pRo", session=SessionType.FEATURE_RACE)

    assert "not found" not in _replied(interaction)


async def test_an_unknown_round_is_refused_by_number(tmp_path):
    db_path = await _make_db(tmp_path, name="amend_noround")
    cog = await _make_cog(db_path)
    interaction = _interaction(cog)

    await _amend(cog, interaction, round_number=9, session=SessionType.FEATURE_RACE)

    assert "Round 9 not found" in _replied(interaction)


@pytest.mark.parametrize(
    "status",
    ["NOT_RUN", "AWAITING_RESULTS", "AWAITING_REPORT_VERDICTS", "AWAITING_APPEAL_VERDICTS"],
)
@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_round_that_has_not_reached_final_is_refused(tmp_path, status):
    """A round still in review or appeals has a process running that will change its
    results anyway, and amending underneath it would have the steward's work land on rows
    that no longer exist."""
    db_path = await _make_db(tmp_path, name=f"amend_{status}")
    cog = await _make_cog(db_path, rounds=[_round(status=status)])
    interaction = _interaction(cog)

    await _amend(cog, interaction, session=SessionType.FEATURE_RACE)

    assert "cannot be amended yet" in _replied(interaction)


@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_the_refusal_names_the_status_that_is_required(tmp_path):
    """A manager meeting it needs to know whether to wait or to act."""
    db_path = await _make_db(tmp_path, name="amend_says_final")
    cog = await _make_cog(db_path, rounds=[_round(status="AWAITING_RESULTS")])
    interaction = _interaction(cog)

    await _amend(cog, interaction, session=SessionType.FEATURE_RACE)

    replied = _replied(interaction)
    assert "FINAL" in replied
    assert "penalty review and appeals" in replied


@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_round_with_no_results_is_refused(tmp_path):
    """Nothing to amend. A FINAL round with no active session results is one whose
    submission was superseded away, and the command would otherwise open a channel and
    collect a paste with nowhere to put it."""
    db_path = await _make_db(tmp_path, name="amend_noresults", sessions=())
    cog = await _make_cog(db_path)
    interaction = _interaction(cog)

    await _amend(cog, interaction, session=SessionType.FEATURE_RACE)

    assert "No results found for this round" in _replied(interaction)


@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_superseded_session_does_not_count_as_results(tmp_path):
    """It is not what the round is any more."""
    db_path = await _make_db(
        tmp_path, name="amend_superseded", sessions=(("FEATURE_RACE", "SUPERSEDED"),)
    )
    cog = await _make_cog(db_path)
    interaction = _interaction(cog)

    await _amend(cog, interaction, session=SessionType.FEATURE_RACE)

    assert "No results found for this round" in _replied(interaction)


@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_session_the_round_does_not_have_is_refused(tmp_path):
    """Round 3 of Pro, a normal round, holds results for its Race alone. Manager names its
    "Qualifying" in the session option, a name the round gives a session but one with no results
    to amend. The refusal names the session in words, "No Qualifying session found", never the
    stored code (#720)."""
    db_path = await _make_db(tmp_path, name="amend_wrongsession")
    cog = await _make_cog(db_path)
    interaction = _interaction(cog)

    await _amend(cog, interaction, session=SessionType.FEATURE_QUALIFYING)

    assert "No Qualifying session found" in _replied(interaction)


@pytest.mark.parametrize(
    ("round_format", "typed"),
    [
        pytest.param("NORMAL", "BOGUS", id="nothing-normal"),
        pytest.param(
            "NORMAL", "FEATURE_RACE", id="stored-code-normal",
            marks=pytest.mark.xfail(
                strict=True, reason="#720: a typed stored code is still taken as the session",
            ),
        ),
        pytest.param(
            "SPRINT", "FEATURE_RACE", id="stored-code-sprint",
            marks=pytest.mark.xfail(
                strict=True, reason="#720: a typed stored code is still taken as the session",
            ),
        ),
        pytest.param("NORMAL", "Sprint Race", id="sprint-name-normal"),
        pytest.param("SPRINT", "Race", id="normal-name-sprint"),
    ],
)
async def test_a_session_option_that_names_no_session_is_refused(tmp_path, round_format, typed):
    """The session option is an autocomplete, so a manager may type past its suggestions and send
    something that is not one of the round's own session names (#720). Manager sends, for round 3
    of Pro, "BOGUS"; a session's stored code, "FEATURE_RACE", on a normal round and on a sprint
    round alike (owner, Gate 3, 2026-12-09); "Sprint Race" on a normal round; or "Race" on a sprint
    round, whose race is the "Feature Race". Each time he is refused plainly, the refusal is
    recorded in the log channel, the queue is asked nothing and no channel is created."""
    db_path = await _make_db(
        tmp_path, name=f"amend_unnamed_{round_format}", round_format=round_format,
    )
    cog = await _make_cog(db_path)
    interaction = _gate_interaction(cog)

    await _amend(cog, interaction, session=typed)

    replied = _replied(interaction)
    assert replied.startswith("❌") and typed in replied
    assert "Traceback" not in replied and "ValueError" not in replied
    [line] = _logged(interaction)
    assert line.startswith("⛔") and "/results rounds amend" in line
    assert [row for row in await change_rows(db_path) if row["kind"] == OPEN] == []
    interaction.guild.create_text_channel.assert_not_called()


def _amend_command(cog):
    """`/results rounds amend` as the cog carries it, bound to the cog."""
    [results] = cog.__cog_app_commands__
    return results.get_command("rounds").get_command("amend")


@pytest.mark.parametrize(
    ("round_format", "sessions", "suggested"),
    [
        pytest.param(
            "NORMAL",
            ("FEATURE_QUALIFYING", "FEATURE_RACE"),
            [("Qualifying", "Qualifying"), ("Race", "Race")],
            id="normal",
            marks=pytest.mark.xfail(strict=True, reason=NAMED),
        ),
        pytest.param(
            "SPRINT",
            ("FEATURE_RACE", "SPRINT_QUALIFYING", "FEATURE_QUALIFYING", "SPRINT_RACE"),
            [
                ("Sprint Qualifying", "Sprint Qualifying"),
                ("Sprint Race", "Sprint Race"),
                ("Feature Qualifying", "Feature Qualifying"),
                ("Feature Race", "Feature Race"),
            ],
            id="sprint",
            marks=pytest.mark.xfail(strict=True, reason=NAMED),
        ),
    ],
)
async def test_the_session_option_suggests_the_round_s_sessions_by_the_round_s_names(
    tmp_path, round_format, sessions, suggested,
):
    """Manager has filled in division "Pro" and round 3 of `/results rounds amend`, and opens the
    session option. It is an autocomplete, no longer a fixed list of four: it suggests round 3's
    sessions in racing order, each under the round's own name and carrying that name as its value,
    "Qualifying" and "Race" on a normal round and the four sprint names on a sprint round (#720;
    the value, owner, Gate 3, 2026-12-09)."""
    db_path = await _make_db(
        tmp_path,
        name=f"amend_suggest_{round_format}",
        sessions=tuple((session, "ACTIVE") for session in sessions),
        round_format=round_format,
    )
    cog = await _make_cog(db_path)
    command = _amend_command(cog)
    parameter = command.get_parameter("session")
    assert parameter.type is discord.AppCommandOptionType.string
    assert parameter.choices == []
    assert parameter.autocomplete

    asked = _interaction(cog)
    asked.response.is_done = MagicMock(return_value=False)
    asked.response.autocomplete = AsyncMock()
    filled = SimpleNamespace(division_name="Pro", round_number=3, session="")
    asked.namespace = filled
    await command._invoke_autocomplete(asked, "session", filled)

    [offered] = asked.response.autocomplete.await_args.args
    assert [(choice.name, choice.value) for choice in offered] == suggested


@pytest.mark.xfail(strict=True, reason=NAMED)
@pytest.mark.parametrize(
    ("round_format", "named", "stored"),
    [
        pytest.param("NORMAL", "Race", "FEATURE_RACE", id="normal-race"),
        pytest.param("NORMAL", "Qualifying", "FEATURE_QUALIFYING", id="normal-qualifying"),
        pytest.param("SPRINT", "Feature Race", "FEATURE_RACE", id="sprint-feature-race"),
        pytest.param("SPRINT", "Sprint Qualifying", "SPRINT_QUALIFYING", id="sprint-qualifying"),
    ],
)
async def test_a_session_named_as_the_round_names_it_is_amended_as_its_stored_session(
    tmp_path, round_format, named, stored,
):
    """Round 3 of Pro holds results for every session its format has. Manager runs
    `/results rounds amend` with the session option set to one of the round's own names, as its
    suggestion carries it or as he typed it: "Race" or "Qualifying" on a normal round, "Feature
    Race" or "Sprint Qualifying" on a sprint round. The amendment is asked of the queue for the
    stored session that name stands for on that round: a normal round's "Race" is its Feature Race
    (owner, Gate 3, 2026-12-09, #720)."""
    sessions = (
        ("FEATURE_QUALIFYING", "FEATURE_RACE")
        if round_format == "NORMAL"
        else ("SPRINT_QUALIFYING", "SPRINT_RACE", "FEATURE_QUALIFYING", "FEATURE_RACE")
    )
    db_path = await _make_db(
        tmp_path,
        name=f"amend_named_{round_format}_{stored}",
        sessions=tuple((session, "ACTIVE") for session in sessions),
        round_format=round_format,
    )
    cog = await _make_cog(db_path)
    interaction = _gate_interaction(cog)

    with contextlib.suppress(_AmendmentWentOn):
        await _amend(cog, interaction, session=named)

    [asked] = [row for row in await change_rows(db_path) if row["kind"] == OPEN]
    assert json.loads(asked["payload"])["session_types"] == [stored]


# ---------------------------------------------------------------------------
# Choosing the session
# ---------------------------------------------------------------------------


async def _choose(
    cog, interaction, *, answer: list[SessionType] | None, cancel: bool = False
):
    """Run the command with no session given, answering the chooser with *answer*."""
    original = discord.ui.View.wait

    async def _answer(self):
        if getattr(self, "selected", "missing") == "missing":
            return await original(self)
        if cancel:
            self.cancelled = True
        else:
            self.selected = [st.value for st in (answer or [])]
        return None

    discord.ui.View.wait = _answer  # type: ignore[assignment]
    try:
        await _amend(cog, interaction, session=None)
    finally:
        discord.ui.View.wait = original  # type: ignore[assignment]


async def test_a_manager_who_does_not_name_a_session_is_asked(tmp_path):
    """A round has up to four sessions and any of them may be amended; guessing would amend
    the wrong race."""
    db_path = await _make_db(tmp_path, name="amend_ask")
    cog = await _make_cog(db_path)
    interaction = _interaction(cog)

    await _choose(cog, interaction, answer=None, cancel=True)

    assert "Select the sessions to amend" in _replied(interaction)


@pytest.mark.parametrize(
    ("round_format", "offered"),
    [
        pytest.param(
            "NORMAL", ["Qualifying", "Race"], id="normal",
        ),
        pytest.param("SPRINT", ["Feature Qualifying", "Feature Race"], id="sprint"),
    ],
)
async def test_only_the_sessions_the_round_has_are_offered(tmp_path, round_format, offered):
    """Offering all four would let a manager pick one the round never ran and meet the
    refusal a step later, after the question rather than before it.

    Each is offered as the round names it (#720): a normal round's are its "Qualifying" and
    "Race", a sprint round's its "Feature Qualifying" and "Feature Race"."""
    db_path = await _make_db(
        tmp_path,
        name="amend_offer",
        sessions=(("FEATURE_RACE", "ACTIVE"), ("FEATURE_QUALIFYING", "ACTIVE")),
        round_format=round_format,
    )
    cog = await _make_cog(db_path)
    interaction = _interaction(cog)

    await _choose(cog, interaction, answer=None, cancel=True)

    assert _offered(interaction) == offered


async def test_a_superseded_session_is_not_offered(tmp_path):
    """Amending it would write a correction onto results that were already replaced. Round 3 is
    a normal round, so its one session left is offered as its "Race" (#720)."""
    db_path = await _make_db(
        tmp_path,
        name="amend_offer_superseded",
        sessions=(("FEATURE_RACE", "ACTIVE"), ("FEATURE_QUALIFYING", "SUPERSEDED")),
    )
    cog = await _make_cog(db_path)
    interaction = _interaction(cog)

    await _choose(cog, interaction, answer=None, cancel=True)

    assert _offered(interaction) == ["Race"]


async def test_the_sessions_are_offered_in_racing_order(tmp_path):
    """Sprint before feature, qualifying before its race — a manager picking from a list in
    another order is working against their memory of the evening. Round 3 is a sprint round,
    the only kind that runs all four."""
    db_path = await _make_db(
        tmp_path,
        name="amend_offer_order",
        round_format="SPRINT",
        sessions=(
            ("FEATURE_RACE", "ACTIVE"),
            ("SPRINT_QUALIFYING", "ACTIVE"),
            ("FEATURE_QUALIFYING", "ACTIVE"),
            ("SPRINT_RACE", "ACTIVE"),
        ),
    )
    cog = await _make_cog(db_path)
    interaction = _interaction(cog)

    await _choose(cog, interaction, answer=None, cancel=True)

    assert _offered(interaction) == [
        "Sprint Qualifying",
        "Sprint Race",
        "Feature Qualifying",
        "Feature Race",
    ]


async def _at_the_picker(cog, interaction, *, act: str, ticked=()):
    """Run the command with no session given, and at the session picker, once it is posted:
    press its Cancel (*act* "cancel"), tick *ticked* in that order and press Continue
    ("continue"), or leave it five minutes ("lapse"). The press is Manager's (member 77); the
    picker is posted as a follow-up its panel is bound to. Gives the press, None for a lapse."""
    from leaguebot.results.cogs.rounds_commands import _AmendSessionsView

    message = interaction.followup.send.return_value
    pressed: dict = {}

    def _act(view):
        async def _answered() -> bool:
            if act == "lapse":
                await view.on_timeout()  # the five minutes pass
                return True
            press = member_interaction(cog.bot, user=member(77, "Manager", "Manager#0001"))
            label = "Continue" if act == "continue" else "Cancel"
            if act == "continue":
                view.selected = [each.value for each in ticked]
            [button] = [
                item for item in view.children if label in str(getattr(item, "label", ""))
            ]
            await button.callback(press)
            pressed["press"] = press
            return False

        return _answered

    async def _send(*_args, **kwargs):
        view = kwargs.get("view")
        if isinstance(view, _AmendSessionsView):
            view.wait = _act(view)
        return message

    # The picker's message stays the follow-up's return value, where a test reads its edits.
    interaction.followup.send = AsyncMock(side_effect=_send, return_value=message)
    await _amend(cog, interaction, session=None)
    await settle_background()
    return pressed.get("press")


async def test_cancelling_the_choice_amends_nothing(tmp_path):
    """And creates no channel: the channel is the expensive, visible part, so nothing is
    made until the choice is made. Manager presses Cancel on the session picker: the picker itself
    reads "ℹ️ Amendment cancelled.", its buttons gone, and no separate message is sent (#750)."""
    db_path = await _make_db(tmp_path, name="amend_cancel")
    cog = await _make_cog(db_path)
    interaction = _interaction(cog)

    press = await _at_the_picker(cog, interaction, act="cancel")

    assert panel_closings(press.response.edit_message) == [CANCELLED]
    assert "Amendment cancelled" not in _replied(interaction)
    interaction.guild.create_text_channel.assert_not_awaited()


async def test_a_choice_that_times_out_amends_nothing(tmp_path):
    """A manager who lets the session picker lapse chooses nothing, and an empty choice must not
    be read as a session: no channel is created."""
    db_path = await _make_db(tmp_path, name="amend_timeout")
    cog = await _make_cog(db_path)
    interaction = _interaction(cog)

    await _at_the_picker(cog, interaction, act="lapse")

    interaction.guild.create_text_channel.assert_not_awaited()


async def test_continuing_closes_the_picker_naming_the_sessions_in_racing_order(tmp_path):
    """Round 3 of Pro, a normal round, has a Qualifying and a Race. Manager runs
    `/results rounds amend` naming no session, ticks the Race, then the Qualifying, and presses
    Continue: the picker itself reads "📋 Amending Qualifying, Race. The outcome follows.",
    naming the sessions as the round does (#720) and the Qualifying first, its buttons gone
    (#750); and the amendment is asked of the queue for both sessions, in racing order."""
    db_path = await _make_db(
        tmp_path,
        name="amend_continue",
        sessions=(("FEATURE_RACE", "ACTIVE"), ("FEATURE_QUALIFYING", "ACTIVE")),
    )
    cog = await _make_cog(db_path)
    interaction = _interaction(cog)

    press = await _at_the_picker(
        cog, interaction, act="continue",
        ticked=(SessionType.FEATURE_RACE, SessionType.FEATURE_QUALIFYING),
    )

    [closed] = panel_closings(press.response.edit_message)
    assert closed == "📋 Amending Qualifying, Race. The outcome follows.", closed
    [asked] = [row for row in await change_rows(db_path) if row["kind"] == OPEN]
    assert json.loads(asked["payload"])["session_types"] == ["FEATURE_QUALIFYING", "FEATURE_RACE"]


async def test_several_sessions_can_be_chosen_at_once(tmp_path):
    """**One amendment for as many of the round's sessions as need correcting** (#345, decided
    2026-09-21). A round's reports and appeals are reviewed together, so the chooser takes any
    number, up to every session the round ran."""
    db_path = await _make_db(
        tmp_path,
        name="amend_offer_many",
        sessions=(("FEATURE_RACE", "ACTIVE"), ("FEATURE_QUALIFYING", "ACTIVE")),
    )
    cog = await _make_cog(db_path)
    interaction = _interaction(cog)

    await _choose(cog, interaction, answer=None, cancel=True)

    view = _sent_view(interaction)
    select = next(item for item in view.children if isinstance(item, discord.ui.Select))
    assert (select.min_values, select.max_values) == (1, 2)


# ---------------------------------------------------------------------------
# A division with a job on the queue (owner, 2026-10-05, #439 slice 2)
# ---------------------------------------------------------------------------

LATER_ROUND_ID = 22
OTHER_DIVISION_ID = 12
OTHER_ROUND_ID = 31


class _AmendmentWentOn(Exception):
    """Raised where the command creates the amendment's channel: it was not held back."""


async def _seed_queued_change(
    db_path: str,
    *,
    kind: str = "results.review.open",
    payload: dict | None = None,
    state: str = "QUEUED",
    stopped: bool = False,
) -> int:
    """A change of *kind* with *payload* (round 4's review opening by default), in *state*, with
    its one job; the job has failed and stops the queue where *stopped*. An earlier change of
    three jobs, long done, is seeded first, so that the job's number and its change's id differ,
    as they do in a league that has used the queue. Gives the job's number."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT OR IGNORE INTO rounds (id, division_id, round_number, scheduled_at, format, "
            "status) VALUES (?, ?, 4, '2026-02-08T18:00:00+00:00', 'NORMAL', 'AWAITING_RESULTS')",
            (LATER_ROUND_ID, DIVISION_ID),
        )
        await db.execute(
            "INSERT OR IGNORE INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (?, ?, 'Am', 2, 556)",
            (OTHER_DIVISION_ID, SEASON_ID),
        )
        await db.execute(
            "INSERT OR IGNORE INTO rounds (id, division_id, round_number, scheduled_at, format, "
            "status) VALUES (?, ?, 3, '2026-02-01T18:00:00+00:00', 'NORMAL', 'AWAITING_RESULTS')",
            (OTHER_ROUND_ID, OTHER_DIVISION_ID),
        )
        cursor = await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, what) "
            "VALUES ('hub.refresh', 'hub.refresh', '{}', 'BOT', 'DONE', 'refreshing the hub')"
        )
        for position in range(3):
            await db.execute(
                "INSERT INTO queued_change_steps (change_id, position, name, done_at) "
                "VALUES (?, ?, 'refresh', '2026-10-05T11:00:00+00:00')",
                (cursor.lastrowid, position),
            )
        payload = {"round_id": LATER_ROUND_ID} if payload is None else payload
        cursor = await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, what) "
            "VALUES (?, ?, ?, 'MEMBER', ?, 'a change of the test')",
            (kind, f"{kind}:{json.dumps(payload, sort_keys=True)}", json.dumps(payload), state),
        )
        change_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO queued_change_steps (change_id, position, name, payload, done_at, "
            "tries, failing_since, last_failure) VALUES (?, 0, 'open', '{}', ?, ?, ?, ?)",
            (
                change_id,
                "2026-10-05T12:00:00+00:00" if state == "DONE" else None,
                1 if stopped else 0,
                "2026-10-05T12:00:00+00:00" if stopped else None,
                "OperationalError" if stopped else None,
            ),
        )
        job = cursor.lastrowid
        await db.commit()
    assert job is not None and job != change_id
    return job


def _logged(interaction) -> list[str]:
    """The lines recorded in the league's log channel."""
    return [str(line) for line in interaction.client.log_channel.sent]


def _gate_interaction(cog):
    """The manager's interaction, whose command, if it goes on to create the amendment's channel
    itself, stops there with `_AmendmentWentOn`."""
    interaction = _interaction(cog)
    interaction.guild.create_text_channel = AsyncMock(side_effect=_AmendmentWentOn())
    return interaction


async def _went_on(cog, interaction, **amend) -> bool:
    """Run the command: whether it went on past every gate, to create the amendment's channel
    (before #439 slice 6b) or to ask the queue for `results.amend.open` (since)."""
    with contextlib.suppress(_AmendmentWentOn):
        await _amend(cog, interaction, session=SessionType.FEATURE_RACE, **amend)
    asked = [row for row in await change_rows(cog.bot.db_path) if row["kind"] == OPEN]
    return interaction.guild.create_text_channel.await_count > 0 or bool(asked)


@pytest.mark.parametrize(
    ("state", "stopped"),
    [("QUEUED", False), ("RUNNING", False), ("RUNNING", True), ("QUEUED", True)],
    ids=["queued", "running", "running-stopped", "queued-stopped"],
)
@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_round_is_not_amended_while_its_division_has_a_job_on_the_queue(
    tmp_path, state, stopped,
):
    """Owner, 2026-10-05: "It shouldn't be possible to amend a round of a division which has
    jobs in the queue", any job naming a round of the division, queued, running or stopped on a
    failure. Round 4's review opening is on the queue; amending round 3 of the same division is
    refused, naming the job it waits on (its own number, not its change's) and how to clear it,
    and recorded in the log as a refusal. Nothing is amended: no channel is created."""
    db_path = await _make_db(tmp_path, name=f"amend_queued_{state}_{stopped}")
    job = await _seed_queued_change(db_path, state=state, stopped=stopped)
    cog = await _make_cog(db_path)
    interaction = _gate_interaction(cog)

    await _amend(cog, interaction, session=SessionType.FEATURE_RACE)

    replied = _replied(interaction)
    assert f"job #{job}" in replied, "the refusal does not name the job it waits on"
    assert "Retry" in replied and "Discard" in replied
    [line] = _logged(interaction)
    assert line.startswith("⛔") and f"job #{job}" in line
    interaction.guild.create_text_channel.assert_not_called()
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM round_amend_channels")
        assert (await cursor.fetchone())[0] == 0


@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_change_with_only_its_close_left_holds_the_amendment_without_a_job_number(tmp_path):
    """Round 4's review opening has done its every job and only its close is left: it still holds
    the division, and the refusal leaves out the job number rather than naming job #0, as the
    points approval's own refusals do."""
    db_path = await _make_db(tmp_path, name="amend_close_only")
    job = await _seed_queued_change(db_path, state="RUNNING")
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE queued_change_steps SET done_at = '2026-10-05T12:00:00+00:00' WHERE id = ?",
            (job,),
        )
        await db.commit()
    cog = await _make_cog(db_path)
    interaction = _gate_interaction(cog)

    await _amend(cog, interaction, session=SessionType.FEATURE_RACE)

    replied = _replied(interaction)
    assert replied.startswith("⏸️ A round of Pro has a job on the change queue, so it cannot be")
    assert "job #" not in replied
    [line] = _logged(interaction)
    assert line.startswith("⛔") and "job #" not in line
    interaction.guild.create_text_channel.assert_not_called()


@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_job_naming_the_division_alone_still_blocks_the_amendment(tmp_path):
    """A change whose payload names the division and no round of it is the division's job too."""
    db_path = await _make_db(tmp_path, name="amend_queued_division")
    job = await _seed_queued_change(
        db_path, kind="results.reports.approve", payload={"division_id": DIVISION_ID},
    )
    cog = await _make_cog(db_path)
    interaction = _gate_interaction(cog)

    await _amend(cog, interaction, session=SessionType.FEATURE_RACE)

    assert f"job #{job}" in _replied(interaction)
    interaction.guild.create_text_channel.assert_not_called()


@pytest.mark.parametrize(
    "seed",
    [
        {"payload": {"round_id": OTHER_ROUND_ID}},
        {"payload": {"round_id": OTHER_ROUND_ID, "division_id": OTHER_DIVISION_ID},
         "kind": "results.reports.approve"},
        {"state": "DONE"},
        {"kind": "module.off:results", "payload": {"cascade_attendance": False}},
    ],
    ids=["another-division", "another-division-by-id", "finished", "bot-wide"],
)
@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_job_that_is_not_the_division_s_in_hand_does_not_hold_the_amendment(
    tmp_path, seed,
):
    """Only a job naming this division, and still in hand, holds the amendment back: one for
    another division, one done, or a bot-wide one (turning results off) does not. The command
    goes on to create the amendment's channel, and nothing is refused."""
    db_path = await _make_db(tmp_path, name=f"amend_not_held_{len(str(seed))}")
    await _seed_queued_change(db_path, **seed)
    cog = await _make_cog(db_path)
    interaction = _gate_interaction(cog)

    assert await _went_on(cog, interaction)

    assert "cannot be amended" not in _replied(interaction)
    assert _logged(interaction) == []


# ---------------------------------------------------------------------------
# A points approval of the season on the queue (owner, 2026-10-06, "Refuse it", #439 slice 3)
#
# Approving a change to the season's points reposts every round of every division, so while one
# is in hand no round of the season is amended: the approval's reposts would publish the
# amendment's corrections before they were approved. The refusal is r1-1's, word for word.
# ---------------------------------------------------------------------------

POINTS_KIND = "results.points_amendment.approve"
POINTS_PAYLOAD = {"season_id": SEASON_ID, "season_number": 7}

_PRO = SimpleNamespace(id=DIVISION_ID, name="Pro", tier=1)
_AM = SimpleNamespace(id=OTHER_DIVISION_ID, name="Am", tier=2)


async def _division_cog(db_path: str, division: str):
    """The cog, its season holding Pro and Am, with round 3 of *division* FINAL."""
    division_id = DIVISION_ID if division == "Pro" else OTHER_DIVISION_ID
    round_id = ROUND_ID if division == "Pro" else OTHER_ROUND_ID
    return await _make_cog(
        db_path,
        divisions=[_PRO, _AM],
        rounds=[SimpleNamespace(id=round_id, division_id=division_id, round_number=3,
                                status="FINAL")],
    )


@pytest.mark.parametrize("division", ["Pro", "Am"])
@pytest.mark.parametrize(
    ("state", "stopped"),
    [("QUEUED", False), ("RUNNING", False), ("RUNNING", True)],
    ids=["waiting", "running", "stopped"],
)
@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_round_is_not_amended_while_a_points_approval_of_its_season_is_in_hand(
    tmp_path, state, stopped, division,
):
    """Season 7's points approval is on the queue, waiting, being carried out, or stopped at a
    failed job; its payload names the season alone, no division and no round. Amending round 3
    of Pro, or of Am, is refused in r1-1's words, naming the approval's job and how to clear it,
    with one refusal line in the log; no amendment is opened and no channel created."""
    db_path = await _make_db(tmp_path, name=f"amend_points_{state}_{stopped}_{division}")
    job = await _seed_queued_change(
        db_path, kind=POINTS_KIND, payload=POINTS_PAYLOAD, state=state, stopped=stopped,
    )
    cog = await _division_cog(db_path, division)
    interaction = _gate_interaction(cog)

    with contextlib.suppress(_AmendmentWentOn):
        await _amend(cog, interaction, division=division, session=SessionType.FEATURE_RACE)

    assert _replied(interaction) == (
        f"\u23f8\ufe0f A round of {division} has a job on the change queue (job #{job}), so it "
        "cannot be amended until that is done. Let it finish, or press **Retry** or **Discard** "
        "on its notice if it has stopped, then amend again."
    )
    [line] = _logged(interaction)
    assert line.startswith("\u26d4") and f"job #{job}" in line
    interaction.guild.create_text_channel.assert_not_called()
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM round_amend_channels")
        assert (await cursor.fetchone())[0] == 0


@pytest.mark.parametrize("state", ["DONE", "DISCARDED"], ids=["finished", "discarded"])
@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_finished_or_discarded_points_approval_does_not_hold_the_amendment(
    tmp_path, state,
):
    """Season 7's points approval has finished, or a league admin discarded it: it is no longer
    in hand, so amending round 3 of Pro goes on to create the amendment's channel, nothing
    refused and nothing logged."""
    db_path = await _make_db(tmp_path, name=f"amend_points_over_{state}")
    await _seed_queued_change(db_path, kind=POINTS_KIND, payload=POINTS_PAYLOAD, state=state)
    cog = await _division_cog(db_path, "Pro")
    interaction = _gate_interaction(cog)

    assert await _went_on(cog, interaction)

    assert "cannot be amended" not in _replied(interaction)
    assert _logged(interaction) == []


@pytest.mark.parametrize(
    "points_first",
    [
        pytest.param(False, id="review-job-first"),
        pytest.param(True, id="points-approval-first"),
    ],
)
@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_review_job_and_a_points_approval_name_the_one_nearer_its_turn(
    tmp_path, points_first,
):
    """Both round 4 of Pro's review opening and season 7's points approval are waiting on the
    queue, asked in either order. Amending round 3 of Pro is refused naming the job of whichever
    was asked first, the one nearer its turn, and not the other."""
    db_path = await _make_db(tmp_path, name=f"amend_points_and_review_{points_first}")
    seeds = [
        {"kind": POINTS_KIND, "payload": POINTS_PAYLOAD},
        {},
    ]
    if not points_first:
        seeds.reverse()
    first = await _seed_queued_change(db_path, **seeds[0])
    second = await _seed_queued_change(db_path, **seeds[1])
    cog = await _division_cog(db_path, "Pro")
    interaction = _gate_interaction(cog)

    with contextlib.suppress(_AmendmentWentOn):
        await _amend(cog, interaction, session=SessionType.FEATURE_RACE)

    replied = _replied(interaction)
    assert f"job #{first})" in replied
    assert f"job #{second})" not in replied


# ---------------------------------------------------------------------------
# A cancellation in the division on the queue (r1-1, "Any job for that division", #439 slice 4b)
#
# A round's or a division's cancellation is a job for that division, so while one is in hand no
# round of the division is amended. The refusal is r1-1's, word for word.
# ---------------------------------------------------------------------------

ROUND_CANCEL_KIND = "season.round.cancel"
ROUND_CANCEL_PAYLOAD = {
    "round_id": LATER_ROUND_ID, "round_number": 4, "track_name": None,
    "division_id": DIVISION_ID, "division_name": "Pro", "season_number": 1,
}
DIVISION_CANCEL_KIND = "season.division.cancel"
DIVISION_CANCEL_PAYLOAD = {"division_id": DIVISION_ID, "division_name": "Pro", "season_number": 1}

_CANCELLATIONS = [
    pytest.param(ROUND_CANCEL_KIND, ROUND_CANCEL_PAYLOAD, id="round-cancel"),
    pytest.param(DIVISION_CANCEL_KIND, DIVISION_CANCEL_PAYLOAD, id="division-cancel"),
]


@pytest.mark.parametrize(("kind", "payload"), _CANCELLATIONS)
@pytest.mark.parametrize(
    ("state", "stopped"),
    [("QUEUED", False), ("RUNNING", True)],
    ids=["waiting", "stopped"],
)
@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_round_is_not_amended_while_a_cancellation_in_its_division_is_in_hand(
    tmp_path, kind, payload, state, stopped,
):
    """A cancellation of Pro's round 4, or of Pro itself, is on the queue, waiting or stopped at
    a failed job. Amending Pro's round 3 is refused in r1-1's words, naming the cancellation's
    job and how to clear it, with one refusal line in the log; no amendment is opened and no
    channel created."""
    db_path = await _make_db(tmp_path, name=f"amend_cancel_{kind}_{state}_{stopped}")
    job = await _seed_queued_change(
        db_path, kind=kind, payload=payload, state=state, stopped=stopped,
    )
    cog = await _make_cog(db_path)
    interaction = _gate_interaction(cog)

    with contextlib.suppress(_AmendmentWentOn):
        await _amend(cog, interaction, session=SessionType.FEATURE_RACE)

    assert _replied(interaction) == (
        f"⏸️ A round of Pro has a job on the change queue (job #{job}), so it "
        "cannot be amended until that is done. Let it finish, or press **Retry** or **Discard** "
        "on its notice if it has stopped, then amend again."
    )
    [line] = _logged(interaction)
    assert line.startswith("⛔") and f"job #{job}" in line
    interaction.guild.create_text_channel.assert_not_called()
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM round_amend_channels")
        assert (await cursor.fetchone())[0] == 0


@pytest.mark.parametrize(("kind", "payload"), _CANCELLATIONS)
@pytest.mark.parametrize("state", ["DONE", "DISCARDED"], ids=["finished", "discarded"])
@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_finished_or_discarded_cancellation_does_not_hold_the_amendment(
    tmp_path, kind, payload, state,
):
    """A cancellation of Pro's round 4, or of Pro itself, has finished, or a league admin
    discarded it: it is no longer in hand, so amending Pro's round 3 goes on to create the
    amendment's channel, nothing refused and nothing logged."""
    db_path = await _make_db(tmp_path, name=f"amend_cancel_over_{kind}_{state}")
    await _seed_queued_change(db_path, kind=kind, payload=payload, state=state)
    cog = await _make_cog(db_path)
    interaction = _gate_interaction(cog)

    assert await _went_on(cog, interaction)

    assert "cannot be amended" not in _replied(interaction)
    assert _logged(interaction) == []


# ---------------------------------------------------------------------------
# r1-1 for a `/round amend` (#439 slice 4b, amendment A, 2.6)
#
# A round's amendment with `/round amend` is a job for its division, so while one is in hand no
# round of the division has its results amended. The refusal is r1-1's, word for word.
# ---------------------------------------------------------------------------

ROUND_AMEND_KIND = "season.round.amend"
ROUND_AMEND_PAYLOAD = {
    "round_id": LATER_ROUND_ID, "round_number": 4, "division_id": DIVISION_ID,
    "division_name": "Pro", "changes": [["track_name", "Monza"]],
}


@pytest.mark.parametrize(
    ("state", "stopped"),
    [("QUEUED", False), ("RUNNING", True)],
    ids=["waiting", "stopped"],
)
@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_round_is_not_amended_while_a_round_amend_of_its_division_is_in_hand(
    tmp_path, state, stopped,
):
    """A `/round amend` of Pro's round 4 is on the queue, waiting or stopped at a failed job.
    Amending the results of Pro's round 3 is refused in r1-1's words, naming the amendment's job
    and how to clear it, with one refusal line in the log; no amendment is opened and no channel
    created."""
    db_path = await _make_db(tmp_path, name=f"amend_round_amend_{state}_{stopped}")
    job = await _seed_queued_change(
        db_path, kind=ROUND_AMEND_KIND, payload=ROUND_AMEND_PAYLOAD, state=state, stopped=stopped,
    )
    cog = await _make_cog(db_path)
    interaction = _gate_interaction(cog)

    with contextlib.suppress(_AmendmentWentOn):
        await _amend(cog, interaction, session=SessionType.FEATURE_RACE)

    assert _replied(interaction) == (
        f"⏸️ A round of Pro has a job on the change queue (job #{job}), so it "
        "cannot be amended until that is done. Let it finish, or press **Retry** or **Discard** "
        "on its notice if it has stopped, then amend again."
    )
    [line] = _logged(interaction)
    assert line.startswith("⛔") and f"job #{job}" in line
    interaction.guild.create_text_channel.assert_not_called()
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM round_amend_channels")
        assert (await cursor.fetchone())[0] == 0


@pytest.mark.parametrize("state", ["DONE", "DISCARDED"], ids=["finished", "discarded"])
@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_finished_or_discarded_round_amend_does_not_hold_the_amendment(tmp_path, state):
    """A `/round amend` of Pro's round 4 has finished, or a league admin discarded it: it is no
    longer in hand, so amending the results of Pro's round 3 goes on to create the amendment's
    channel, nothing refused and nothing logged."""
    db_path = await _make_db(tmp_path, name=f"amend_round_amend_over_{state}")
    await _seed_queued_change(db_path, kind=ROUND_AMEND_KIND, payload=ROUND_AMEND_PAYLOAD,
                              state=state)
    cog = await _make_cog(db_path)
    interaction = _gate_interaction(cog)

    assert await _went_on(cog, interaction)

    assert "cannot be amended" not in _replied(interaction)
    assert _logged(interaction) == []


# ---------------------------------------------------------------------------
# A season's end on the queue (#439 slice 5: Q6 for the completion, B for the cancellation and
# the abort)
#
# While a season's completion, cancellation or abort is waiting, being carried out or stopped,
# no round of any of its divisions has its results amended. The change's payload names the season
# alone, so it holds every division of it, as the points approval does. The refusal is r1-1's,
# word for word.
# ---------------------------------------------------------------------------

SEASON_COMPLETE_PAYLOAD = {"season_id": SEASON_ID, "season_number": 7}

_SEASON_ENDS = [
    pytest.param("season.cancel", {"season_id": SEASON_ID, "season_number": 7}, id="cancel"),
    pytest.param("season.abort", {"season_id": SEASON_ID}, id="abort"),
]

_IN_HAND = pytest.mark.parametrize(
    ("state", "stopped"),
    [("QUEUED", False), ("RUNNING", True)],
    ids=["waiting", "stopped"],
)


async def _refused_naming(tmp_path, name, *, kind, payload, state, stopped, division):
    """Seed a change of *kind* in *state*, amend round 3 of *division*, and assert r1-1's refusal
    naming its job, one refusal line, and nothing opened."""
    db_path = await _make_db(tmp_path, name=name)
    job = await _seed_queued_change(
        db_path, kind=kind, payload=payload, state=state, stopped=stopped,
    )
    cog = await _division_cog(db_path, division)
    interaction = _gate_interaction(cog)

    with contextlib.suppress(_AmendmentWentOn):
        await _amend(cog, interaction, division=division, session=SessionType.FEATURE_RACE)

    assert _replied(interaction) == (
        f"⏸️ A round of {division} has a job on the change queue (job #{job}), so it "
        "cannot be amended until that is done. Let it finish, or press **Retry** or **Discard** "
        "on its notice if it has stopped, then amend again."
    )
    [line] = _logged(interaction)
    assert line.startswith("⛔") and f"job #{job}" in line
    interaction.guild.create_text_channel.assert_not_called()
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM round_amend_channels")
        assert (await cursor.fetchone())[0] == 0


async def _goes_on(tmp_path, name, *, kind, payload, state):
    """Seed a change of *kind* in *state*, and assert amending Pro's round 3 goes on to create
    the amendment's channel, nothing refused and nothing logged."""
    db_path = await _make_db(tmp_path, name=name)
    await _seed_queued_change(db_path, kind=kind, payload=payload, state=state)
    cog = await _division_cog(db_path, "Pro")
    interaction = _gate_interaction(cog)

    assert await _went_on(cog, interaction)

    assert "cannot be amended" not in _replied(interaction)
    assert _logged(interaction) == []


@pytest.mark.parametrize("division", ["Pro", "Am"])
@_IN_HAND
@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_round_is_not_amended_while_its_season_s_completion_is_in_hand(
    tmp_path, state, stopped, division,
):
    """Season 7's completion is on the queue, waiting or stopped at a failed job; its payload
    names the season alone. Amending round 3 of Pro, or of Am, is refused in r1-1's words, naming
    the completion's job and how to clear it, with one refusal line in the log; no amendment is
    opened and no channel created."""
    await _refused_naming(
        tmp_path, f"amend_complete_{state}_{stopped}_{division}", kind="season.complete",
        payload=SEASON_COMPLETE_PAYLOAD, state=state, stopped=stopped, division=division,
    )


@pytest.mark.parametrize("state", ["DONE", "DISCARDED"], ids=["finished", "discarded"])
@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_finished_or_discarded_completion_does_not_hold_the_amendment(tmp_path, state):
    """Season 7's completion has finished, or a league admin discarded it: it is no longer in
    hand, so amending Pro's round 3 goes on to create the amendment's channel, nothing refused
    and nothing logged."""
    await _goes_on(
        tmp_path, f"amend_complete_over_{state}", kind="season.complete",
        payload=SEASON_COMPLETE_PAYLOAD, state=state,
    )


@pytest.mark.parametrize(("kind", "payload"), _SEASON_ENDS)
@pytest.mark.parametrize("division", ["Pro", "Am"])
@_IN_HAND
@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_round_is_not_amended_while_its_season_s_cancellation_or_abort_is_in_hand(
    tmp_path, kind, payload, state, stopped, division,
):
    """Season 7's cancellation, or the abort of the season, is on the queue, waiting or stopped
    at a failed job. Amending round 3 of Pro, or of Am, is refused in r1-1's words, naming that
    change's job, with one refusal line in the log; no amendment is opened."""
    await _refused_naming(
        tmp_path, f"amend_{kind}_{state}_{stopped}_{division}", kind=kind, payload=payload,
        state=state, stopped=stopped, division=division,
    )


@pytest.mark.parametrize(("kind", "payload"), _SEASON_ENDS)
@pytest.mark.parametrize("state", ["DONE", "DISCARDED"], ids=["finished", "discarded"])
@pytest.mark.xfail(strict=True, reason=NAMED)
async def test_a_finished_or_discarded_season_cancellation_or_abort_does_not_hold_the_amendment(
    tmp_path, kind, payload, state,
):
    """Season 7's cancellation, or the season's abort, has finished, or a league admin discarded
    it: amending Pro's round 3 goes on to create the amendment's channel, nothing refused and
    nothing logged."""
    await _goes_on(
        tmp_path, f"amend_{kind}_over_{state}", kind=kind, payload=payload, state=state,
    )
