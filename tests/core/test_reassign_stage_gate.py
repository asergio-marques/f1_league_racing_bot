"""`/driver reassign` runs only while drivers are being placed (issue #224).

Re-keying a profile onto another Discord account is part of settling who sits where, so it
belongs to the two stages in which a league is placing drivers — **Placements**, and
**Ongoing, placements** with the drivers of a closed signup window still to place. Everywhere
else `/driver move` is the command for changing where a driver sits, and the reassign had no
stage check at all: it ran in Configuration, mid-race, in Pending completion, and on a server
whose only season was long since archived.

**The consequence is accepted, not a fault:** a person who changes account between seasons is
re-keyed once the next season reaches placements, which is the moment they would be placed
anyway.

The gate is checked **before** the parameters, so a manager running it in the wrong stage is
told the rule rather than told they mis-typed an account. `test_the_stage_is_read_before_the
_parameters` pins that ordering. A reassign the stage and the parameters allow is asked of the
change queue, which judges the rest; one they refuse is never asked.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.core.cogs.driver_cog import DriverCog
from leaguebot.core.models.season import SeasonStage, status_of_stage
from tests.support.undecorate import undecorate
from leaguebot.core.utils.season_gate import LIVE_STAGES, PLACEMENT_STAGES

#: Every stage the command is refused in, plus the no-season case. Derived from the live
#: stages rather than listed, so a stage added to the lifecycle is covered without an edit.
REFUSED_STAGES = sorted(LIVE_STAGES - PLACEMENT_STAGES, key=lambda s: s.value)

#: Why a test fails until #593 is built.
_MENTION_ONLY = "#593: reassign still takes the old account as a bare ID, in `old_user_id`"

#: The refusal of an `old_account` that is no mention.
_NOT_A_MENTION = (
    "⛔ `old_account` must be a mention, typed as `<@id>`, of any account of the driver's."
)


def _bot(stage: SeasonStage | None) -> MagicMock:
    season = (
        None
        if stage is None
        else SimpleNamespace(
            id=1, season_number=2, stage=stage, status=status_of_stage(stage).value
        )
    )
    bot = MagicMock()
    bot.season_service = MagicMock()
    bot.season_service.get_setup_or_active_season = AsyncMock(return_value=season)
    bot.change_queue = MagicMock()
    bot.change_queue.ask = AsyncMock(return_value=1)
    bot.output_router = MagicMock()
    bot.output_router.post_log = AsyncMock()
    return bot


def _interaction() -> MagicMock:
    interaction = MagicMock()
    interaction.guild = None
    interaction.user = MagicMock()
    interaction.user.id = 9
    interaction.user.display_name = "Manager"
    interaction.response = MagicMock()
    interaction.response.is_done = MagicMock(return_value=False)
    interaction.response.send_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock()
    return interaction


def _said(interaction) -> str:
    return "\n".join(
        str(call.args[0])
        for call in interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
        if call.args
    )


async def _run(bot, interaction, *, old_account: str | None = "<@111>"):
    cog = DriverCog.__new__(DriverCog)
    cog.bot = bot
    new_user = MagicMock(id=222, display_name="New")
    await undecorate(DriverCog.reassign)(
        cog, interaction, new_user, None, old_account
    )


def _asked(bot) -> tuple[str, str]:
    """The accounts of the one reassign asked of the queue: the old and the new."""
    bot.change_queue.ask.assert_awaited_once()
    kind, payload = bot.change_queue.ask.await_args.args[:2]
    assert kind == "core.driver_reassign"
    return str(payload["old_user_id"]), str(payload["new_user_id"])


# ---------------------------------------------------------------------------
# Permitted
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("stage", sorted(PLACEMENT_STAGES, key=lambda s: s.value))
@pytest.mark.xfail(strict=True, reason=_MENTION_ONLY)
async def test_a_reassign_runs_while_drivers_are_being_placed(stage):
    """In each placing stage the reassign of 111's driver, named by the typed mention `<@111>`,
    onto 222 is asked of the queue."""
    bot = _bot(stage)
    interaction = _interaction()

    await _run(bot, interaction)

    assert _asked(bot) == ("111", "222")


# ---------------------------------------------------------------------------
# Refused
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("stage", REFUSED_STAGES)
async def test_a_reassign_is_refused_in_every_other_live_stage(stage):
    bot = _bot(stage)
    interaction = _interaction()

    await _run(bot, interaction)

    bot.change_queue.ask.assert_not_awaited()
    said = _said(interaction)
    assert "drivers are being placed" in said, said
    assert "/driver move" in said


async def test_a_reassign_is_refused_with_no_live_season():
    """Between seasons the refusal reads the same. Telling a manager there is no season
    would have them start one, which is not what the rule is asking of them.
    """
    bot = _bot(None)
    interaction = _interaction()

    await _run(bot, interaction)

    bot.change_queue.ask.assert_not_awaited()
    said = _said(interaction)
    assert "drivers are being placed" in said, said
    assert "no season" not in said.lower()


async def test_pending_completion_is_among_the_stages_refused():
    """Named on its own because it is the stage issue #224 is about."""
    assert SeasonStage.PENDING_COMPLETION in REFUSED_STAGES


async def test_the_stage_is_read_before_the_parameters():
    """Neither `old_user` nor `old_account` given — a refusal the command makes for itself.

    In a stage where the reassign is closed, the manager hears the rule, not the parameter
    complaint: the parameter one would send them off to find an account they cannot use.
    """
    interaction = _interaction()

    await _run(_bot(SeasonStage.ONGOING), interaction, old_account=None)

    said = _said(interaction)
    assert "drivers are being placed" in said, said
    assert "snowflake" not in said


async def test_the_parameter_check_still_fires_in_a_stage_that_allows_it():
    interaction = _interaction()

    await _run(_bot(SeasonStage.PLACEMENTS), interaction, old_account=None)

    assert "old_user" in _said(interaction)


@pytest.mark.parametrize("typed", ["abc", "111", "<@&111>", "111x"])
@pytest.mark.xfail(strict=True, reason=_MENTION_ONLY)
async def test_reassign_refuses_anything_but_a_mention(typed):
    """Checked where it is typed (#362), a driver being named by mention alone (#593). The
    season is in Placements and the manager types *typed* into `old_account`: text, a bare ID, a
    role's mention, or digits with a letter after. They are refused with "`old_account` must be a
    mention, typed as `<@id>`, of any account of the driver's.", and nothing is asked of the
    queue."""
    bot = _bot(SeasonStage.PLACEMENTS)
    interaction = _interaction()

    await _run(bot, interaction, old_account=typed)

    bot.change_queue.ask.assert_not_awaited()
    assert _NOT_A_MENTION in _said(interaction)


@pytest.mark.xfail(strict=True, reason=_MENTION_ONLY)
async def test_reassign_still_takes_a_mention_with_space_around_it():
    """The season is in Placements and the manager types " <@111> " into `old_account`: the
    space is ignored, and the reassign of 111's driver onto 222 is asked of the queue."""
    bot = _bot(SeasonStage.PLACEMENTS)
    interaction = _interaction()

    await _run(bot, interaction, old_account=" <@111> ")

    assert _asked(bot) == ("111", "222")

