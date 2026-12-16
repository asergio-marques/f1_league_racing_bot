"""The hook `/season status` reads each module's part through, as the builder makes it, for a
test of how the builder signs the modules up to it.

Core reads the season's rounds and lays out its divisions and rounds, and asks each module for its
own progress of each round through the hook core declares for it (architecture.md, "How modules
and core fit together"): `round_progress_read`. The hook made here is the builder's own, made by
its `_sign_up_to_round_progress_read`, so that the modules' parts are the bot's and not a copy.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any


def round_progress_read() -> Any:
    """The `round_progress_read` hook, as the builder makes it and signs each module up."""
    from leaguebot.__main__ import _sign_up_to_round_progress_read

    bot = SimpleNamespace()
    _sign_up_to_round_progress_read(bot)
    return bot.round_progress_read

