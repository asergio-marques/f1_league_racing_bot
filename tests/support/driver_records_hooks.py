"""The hooks core asks a module's records of a driver through, as the builder makes them, for a test
that reassigns a driver, writes a season's history or creates a fake driver on a real database.

`/driver reassign` refuses a merge that would stand one person twice in one division, and asks
results which divisions a driver's accounts raced in (`divisions_raced_read`); a season's end and
its cancellation write each driver's history from their last standing, and ask results for it
(`season_standing_read`). Each is asked on the connection of the save that asks, through the hook
core declares (architecture.md, "How modules and core fit together"). A test hands the hooks made
here as the builder makes them, results signed up by its wiring's own
`sign_up_to_divisions_raced_read` and `sign_up_to_season_standing_read`, so that results' parts are
the bot's and not a copy.

A fake driver is never created under an ID that holds a signup, and one who has signed up is kept
until test mode ends: core asks signup which accounts have signed up (`signed_up_read`), and a test
hands the hook made here, signup signed up by its wiring's own `sign_up_to_signed_up_read`.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any


def divisions_raced_read() -> Any:
    """The `divisions_raced_read` hook, as the builder makes it and signs results up, to hand a
    reassign."""
    from leaguebot.framework.utils.hooks import AwaitedHook
    from leaguebot.results.wiring import sign_up_to_divisions_raced_read

    bot = SimpleNamespace(divisions_raced_read=AwaitedHook())
    sign_up_to_divisions_raced_read(bot)
    return bot.divisions_raced_read


def season_standing_read() -> Any:
    """The `season_standing_read` hook, as the builder makes it and signs results up, to hand the
    history's writer."""
    from leaguebot.framework.utils.hooks import AwaitedHook
    from leaguebot.results.wiring import sign_up_to_season_standing_read

    bot = SimpleNamespace(season_standing_read=AwaitedHook())
    sign_up_to_season_standing_read(bot)
    return bot.season_standing_read


def signed_up_read() -> Any:
    """The `signed_up_read` hook, as the builder makes it and signs signup up, to hand the roster's
    writer."""
    from leaguebot.framework.utils.hooks import AwaitedHook
    from leaguebot.signup.wiring import sign_up_to_signed_up_read

    bot = SimpleNamespace(signed_up_read=AwaitedHook())
    sign_up_to_signed_up_read(bot)
    return bot.signed_up_read
