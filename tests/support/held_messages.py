"""The hook the purge asks each part through for the messages it holds a record of.

A purge must leave every post the bot still relies on, in any season, and each part's message
columns are its own (architecture.md, "Each table is read and written by its owner alone"), so
the purge asks every part (core first, then weather, results, attendance and signup) through a
hook of its own (`held_messages_read`), each handing back the ids of the messages it holds.

The hook is made here by the builder's own `_sign_up_to_held_messages_read`, so that the parts
signed up to it are the bot's and not a copy. Each part answers whatever its module's switch, and
the database's path is bound as it signs up, so the bot it is made on needs only `db_path`.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any


def sign_up_held_messages_read(bot: Any) -> None:
    """Give *bot* the hook the purge asks each part through for the messages it holds, made by
    the builder's own sign-up, which reads *bot*'s `db_path` alone."""
    from leaguebot.__main__ import _sign_up_to_held_messages_read

    _sign_up_to_held_messages_read(bot)


def held_messages_given(db_path: str) -> dict[str, Any]:
    """The keyword the purge's preview and change are handed the hook by: the builder's hook on
    *db_path*."""
    bot = SimpleNamespace(db_path=db_path)
    sign_up_held_messages_read(bot)
    return {"held_messages_read": bot.held_messages_read}


async def held_on(db_path: str) -> frozenset[int]:
    """Every message id any part holds on *db_path*, as the builder's hook gathers them."""
    hook = held_messages_given(db_path)["held_messages_read"]
    return frozenset().union(*await hook.call())
