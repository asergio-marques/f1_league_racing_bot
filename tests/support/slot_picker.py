"""A driver's pick on the availability question (#863).

Every driver answers that question on one menu of the league's time slots, `PickAvailabilityView`.
These give the pick as Discord does, on the leagues of `tests/support/season_league.py` where Kevin
(`SIGNING_UP`) is part-way through signing up.
"""
from __future__ import annotations

from typing import Any

import discord

from tests.support.change_queue import member_interaction
from tests.support.season_league import SIGNING_UP, SIGNUP_CHANNEL_BASE, SeasonLeague

#: The menu as the log channel names it, by its placeholder.
SLOT_MENU = "Pick your time slots"


async def pick_slots(view: discord.ui.View, press: Any, *slot_ids: str) -> None:
    """*press* closes *view*'s menu with the slots *slot_ids* ticked, in that order."""
    [menu] = [item for item in view.children if isinstance(item, discord.ui.Select)]
    menu._values = list(slot_ids)
    press.data = {"custom_id": menu.custom_id, "component_type": 3, "values": list(slot_ids)}
    await menu.callback(press)


async def kevin_picks_slots(league: SeasonLeague, *slot_ids: str, view: Any = None,
                           message: Any = None) -> Any:
    """Kevin picks the slots *slot_ids* in his signup channel, on *view* where given, else on a
    menu built for him of the slots frozen into his wizard, and on *message* where given, as the
    question the menu sits on. Gives his press."""
    from leaguebot.signup.services.signup_views import PickAvailabilityView

    press = member_interaction(league.bot, user=league._member(SIGNING_UP),
                               created_at=league.clock.now)
    press.guild = league.guild
    press.channel_id = SIGNUP_CHANNEL_BASE + SIGNING_UP
    press.channel = league.channel(press.channel_id)
    if message is not None:
        press.message = message
    if view is None:
        wizard = await league.bot.signup_module_service.get_wizard(str(SIGNING_UP))
        view = PickAvailabilityView(
            str(SIGNING_UP), league.bot.change_queue, slots=wizard.config_snapshot.slots
        )
    await pick_slots(view, press, *slot_ids)
    return press
