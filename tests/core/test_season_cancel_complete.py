"""`/season cancel` and `/season complete` — the refusals made at the press.

Issue #208, then #439. Both commands are carried out on the change queue: the cancellation as
`season.cancel` (test_season_cancel_change.py) and the completion as `season.complete`
(test_season_complete_change.py), where every refusal found once the season is read is made,
and pinned. What stays at the command, before anything is asked of the queue, is the season
lookup: it is held here, refusing in today's words with nothing asked of the queue. Past it,
`/season cancel` offers a private panel (#830) and asks its change only on the act's button,
"🗑️ Cancel the season"; "Keep it" and a lapse ask nothing.

Both commands are irreversible, and both are a league admin's.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.core.cogs.season_cog import SeasonCog
from leaguebot.core.models.season import SeasonStage
from tests.support.undecorate import undecorate

SERVER_ID = 10808
SEASON_ID = 3
ACTOR_ID = 77


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


def _ongoing():
    return SimpleNamespace(id=SEASON_ID, season_number=3, stage=SeasonStage.ONGOING)


def _make_cog(*, season=...) -> SeasonCog:
    """A cog whose bot finds *season* as the confirmed season, and as the season set up or
    active, and whose change queue records whether anything was asked of it."""
    if season is ...:
        season = _ongoing()
    bot = MagicMock()
    bot.db_path = "/tmp/does-not-matter.db"

    bot.season_service = MagicMock()
    bot.season_service.get_confirmed_season = AsyncMock(return_value=season)
    bot.season_service.get_setup_or_active_season = AsyncMock(return_value=season)
    bot.change_queue.ask = AsyncMock(return_value=1)
    # Nothing refuses the request before its panel is offered; what the queue refuses is the
    # change type's own and is tested through the real queue.
    bot.change_queue.refused_now = AsyncMock(return_value=False)
    bot.output_router = MagicMock()
    bot.output_router.post_log = AsyncMock(return_value=None)

    cog = SeasonCog.__new__(SeasonCog)
    cog.bot = bot
    return cog


def _interaction(*, channel=...):
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.user = MagicMock()
    interaction.user.id = ACTOR_ID
    interaction.user.display_name = "Admin"
    interaction.user.__str__ = lambda self: "Admin#0001"  # type: ignore[assignment]

    resolved = MagicMock() if channel is ... else channel
    if resolved is not None:
        resolved.send = AsyncMock(return_value=None)
    guild = MagicMock()
    guild.get_channel = MagicMock(return_value=resolved)
    interaction.guild = guild
    interaction._channel = resolved

    interaction.response = MagicMock()
    interaction.response.send_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock()
    return interaction


def _replied(interaction) -> str:
    return "\n".join(
        str(call.args[0])
        for call in interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
        if call.args
    )


async def _cancel(cog, interaction):
    await undecorate(SeasonCog.season_cancel)(cog, interaction)


async def _complete(cog, interaction):
    await undecorate(SeasonCog.season_complete)(cog, interaction)


# ---------------------------------------------------------------------------
# Every refusal at the press is recorded (#482)
# ---------------------------------------------------------------------------


def _run_by_the_admin(cog, interaction, command: str):
    """The admin's interaction for *command*, connected to the cog's log channel so that a
    refusal line the command writes can be read. It reads as Discord's does: not answered until
    the command replies or defers, and answered from then on."""
    interaction.client = cog.bot
    interaction.command.qualified_name = command
    answered = {"done": False}

    async def _answer(*_args, **_kwargs):
        answered["done"] = True

    interaction.response.is_done = MagicMock(side_effect=lambda: answered["done"])
    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    return interaction


def _logged(cog) -> list[str]:
    """The lines the command wrote to the log channel, in order."""
    return [str(call.args[0]) for call in cog.bot.output_router.post_log.await_args_list]


# (command, what the cog is built with, the reply the admin gets today)
_SEASON_REFUSALS = [
    pytest.param(
        "season cancel", {"season": None},
        "❌ There is no season to cancel.",
        id="cancel-with-no-season-being-raced",
    ),
    pytest.param(
        "season complete", {"season": None},
        "❌ No season is being raced, so there is none to complete.",
        id="complete-with-no-season-being-raced",
    ),
]


@pytest.mark.parametrize("command, built, reply", _SEASON_REFUSALS)
async def test_every_season_cancel_and_complete_refusal_is_recorded(command, built, reply):
    """The core specification's record of what changed: a refusal is one line naming the member,
    what was refused and why. The admin runs either command with no season being raced: they get
    today's reply word for word and nothing else, no panel, nothing is asked of the change queue,
    and the log channel gets exactly one line, "⛔ `/season …` refused for `Admin` (<@77>) — " and
    the reason. The refusals found once the season is read are the change's, and are held by its
    own tests."""
    cog = _make_cog(**built)
    interaction = _run_by_the_admin(cog, _interaction(), command)

    if command == "season cancel":
        await _cancel(cog, interaction)
    else:
        await _complete(cog, interaction)

    assert _replied(interaction) == reply
    cog.bot.change_queue.ask.assert_not_awaited()
    [line] = _logged(cog)
    head = f"⛔ `/{command}` refused for `Admin` (<@{ACTOR_ID}>) — "
    assert line == head + reply[2:]


# ---------------------------------------------------------------------------
# /season cancel asks on the act's button alone (#830)
# ---------------------------------------------------------------------------


def _offered(interaction) -> tuple[str, object]:
    """The text and the view of the one private panel the command offered."""
    interaction.response.send_message.assert_awaited_once()
    call = interaction.response.send_message.await_args
    assert call.kwargs.get("ephemeral") is True
    content = call.args[0] if call.args else call.kwargs["content"]
    return str(content), call.kwargs["view"]


def _pressed_by_the_admin(cog):
    """The admin's press of a button on the panel, not yet answered: answered by editing the
    panel, as a panel closes in place."""
    press = _run_by_the_admin(cog, _interaction(), "season cancel")
    press.response.edit_message = AsyncMock(side_effect=press.response.defer.side_effect)
    return press


async def _settle() -> None:
    """Let the work the panel started in the background (its open and end notes) run out."""
    import asyncio

    from leaguebot.framework.utils import background

    for _ in range(5):
        await asyncio.sleep(0)
        if background._running:
            await asyncio.gather(*list(background._running))


def _changes_asked(cog) -> list:
    """The changes asked of the queue, the panel's own open and end notes left out."""
    calls = cog.bot.change_queue.ask.await_args_list
    return [call for call in calls if not str(call.args[0]).startswith("confirmation.")]


async def _offered_by_a_season(tmp_path, stage: SeasonStage):
    """Season 3, in *stage*, on a database built from the migrations; the admin runs /season
    cancel. Gives the cog, the command's interaction, and the panel's text and view."""
    from leaguebot.framework.db.database import run_migrations

    cog = _make_cog(season=SimpleNamespace(id=SEASON_ID, season_number=3, stage=stage))
    cog.bot.db_path = str(tmp_path / "league.db")
    await run_migrations(cog.bot.db_path)
    interaction = _run_by_the_admin(cog, _interaction(), "season cancel")
    interaction.edit_original_response = AsyncMock()
    await _cancel(cog, interaction)
    await _settle()
    text, view = _offered(interaction)
    return cog, interaction, text, view


@pytest.mark.parametrize("stage, kind, payload", [
    pytest.param(SeasonStage.ONGOING, "season.cancel", {"season_id": SEASON_ID, "season_number": 3},
                 id="a season being raced"),
    pytest.param(SeasonStage.SIGNUPS, "season.abort", {"season_id": SEASON_ID, "command": "cancel"},
                 id="a season in its signup window"),
])
async def test_a_season_cancel_offers_a_panel_and_asks_on_the_act_s_button(
    tmp_path, stage, kind, payload,
):
    """Season 3 is being raced, or is in its signup window, never raced. The admin (Admin, id 77)
    runs /season cancel. Nothing is asked of the change queue yet: the command answers with a
    private panel whose text ends "**This cannot be undone.**", offering "🗑️ Cancel the season"
    beside "Keep it", which lapses after two minutes; the text names season 3, and the panel is
    the bot's shared confirm-or-keep panel (`AskOnConfirmView`). The admin presses "🗑️ Cancel the
    season": the panel closes reading "✅ Confirmed. The outcome follows." and the queue is asked, once, through the press, as the admin's `/season cancel`, for the
    season's cancellation where it is being raced, and for its end as one never raced, by
    `/season cancel`, where it is in its signup window — as the command asked at once until
    now."""
    from leaguebot.framework.services.posting.one_shot_view import AskOnConfirmView

    cog, interaction, text, view = await _offered_by_a_season(tmp_path, stage)

    assert text.endswith("**This cannot be undone.**"), text
    assert "season 3" in text.lower(), text
    assert isinstance(view, AskOnConfirmView)
    assert view.confirm.label == "🗑️ Cancel the season"
    assert view.cancel.label == "Keep it"
    assert view.timeout == 120
    assert _changes_asked(cog) == []

    press = _pressed_by_the_admin(cog)
    await view.confirm.callback(press)
    await _settle()

    closed = press.response.edit_message.await_args
    assert closed.kwargs["content"] == "✅ Confirmed. The outcome follows.", closed
    assert closed.kwargs["view"] is None

    [asked] = _changes_asked(cog)
    assert asked.args[0] == kind
    assert asked.args[1] == payload
    assert asked.kwargs["interaction"] is press
    assert asked.kwargs["what"] == "`/season cancel`"
    interaction.response.defer.assert_not_awaited()


@pytest.mark.parametrize("ending", ["kept", "lapsed"])
@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_a_season_cancel_left_unconfirmed_asks_nothing(tmp_path, ending):
    """Season 3 is being raced. The admin (Admin, id 77) runs /season cancel and is offered its
    panel, then either presses "Keep it" or leaves it to lapse. Kept, the panel closes reading
    "↩️ Kept. Nothing was done from this confirmation." and the log channel records "↩️ `/season
    cancel` cancelled by `Admin` (<@77>)"; lapsed, it closes saying nothing was done from it and to
    run `/season cancel` again if it is still needed, and the log records "⌛ `/season cancel`
    lapsed unconfirmed (started by `Admin` (<@77>))". Beneath either line the log says the same,
    and claims nothing of how the season stands (#979). Either way nothing is asked of the change queue."""
    cog, interaction, _text, view = await _offered_by_a_season(tmp_path, SeasonStage.ONGOING)

    if ending == "kept":
        press = _pressed_by_the_admin(cog)
        await view.cancel.callback(press)
        closed = press.response.edit_message.await_args
        expected = "↩️ Kept. Nothing was done from this confirmation."
        line = f"↩️ `/season cancel` cancelled by `Admin` (<@{ACTOR_ID}>)"
    else:
        await view.on_timeout()
        closed = interaction.edit_original_response.await_args
        expected = (
            "⏱️ This confirmation lapsed. Nothing was done from it. "
            "Run `/season cancel` again if it is still needed."
        )
        line = f"⌛ `/season cancel` lapsed unconfirmed (started by `Admin` (<@{ACTOR_ID}>))"
    await _settle()

    assert closed.kwargs["content"] == expected, closed
    assert closed.kwargs["view"] is None
    assert _changes_asked(cog) == []
    assert _logged(cog) == [
        f"{line}\n  Nothing was done from this confirmation. "
        "Run `/season cancel` again if it is still needed."
    ]


def test_the_complete_command_s_description_is_in_british_english():
    """`/season complete` as a league admin finds it in Discord's command list: its description
    is written in British English ("finalised"), and fits Discord's 100-character limit."""
    description = SeasonCog.season_complete.description

    assert "finalised" in description
    assert "finalized" not in description
    assert len(description) <= 100


@pytest.mark.parametrize(
    ("command", "description"),
    [
        pytest.param(
            "season_abort",
            "Abandon a season in configuration or waiting, leaving nothing of it.",
            id="abort",
        ),
        pytest.param(
            "season_cancel",
            "Cancel the season from signups on (league admin only, irreversible).",
            id="cancel",
        ),
    ],
)
def test_abort_and_cancel_describe_when_each_ends_a_season(command, description):
    """A league admin reading Discord's command list is told which command ends the season when:
    `/season abort` in configuration or waiting, `/season cancel` from signups on, raced or not.
    Each fits Discord's 100-character limit."""
    assert getattr(SeasonCog, command).description == description
    assert len(description) <= 100


async def test_a_season_cancel_run_again_replaces_the_older_panel(tmp_path):
    """Season 3 is being raced. The admin runs /season cancel, then Sam does, neither
    answering: the admin's panel closes in place saying a newer confirmation has replaced it, and
    Sam's stays live (#922)."""
    from tests.support.change_queue import another_manager, assert_only_the_newer_stands

    cog, first, _text, older = await _offered_by_a_season(tmp_path, SeasonStage.ONGOING)
    second = _run_by_the_admin(cog, _interaction(), "season cancel")
    second.user = another_manager()
    second.edit_original_response = AsyncMock()

    await _cancel(cog, second)
    await _settle()

    assert_only_the_newer_stands(older, _offered(second)[1], first.edit_original_response)
