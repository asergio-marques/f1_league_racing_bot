"""A driver named as text: found, and offered by name as it is typed (#600).

Discord's member field carries neither a fake driver nor an account that has left the server, so
some command forms take a driver as text, a mention.

While test mode is on every `/driver` command takes one, because
Discord's member field cannot carry a fake driver. `resolve_driver` turns that text into the
driver's profile through any account they have held, as every command already names a driver;
`driver_of_account` does the same for an account already read from a mention, and `driver_choices`
lists the server's drivers by name for the field's autocomplete, each sending a mention of the
account they use now, or the fake drivers alone where a command takes no real driver.

A driver is named as `driver_names` names them: a fake driver by its test name, a real one by the
name their signup gives, asked through core's `driver_names_read` hook so that no table of signup's
is read here. Neither reads a Discord member: an autocomplete has three seconds to answer, and a
fake driver has no member.

While test mode is off, `/driver reject`, `unassign`, `release` and `sack` take such a mention in
`account`, for a driver whose account is no longer on the server [COR-ACC-005]. `real_driver_named`
names the driver it stands for, never a fake one, who appears in no command while test mode is off
[COR-TST-014], and calls them as `reference_name` does.

The words a member command refuses an account that is not on the server with are here too
(`NOT_A_MEMBER`, `PAST_ACCOUNT_REFUSAL`).
"""
from __future__ import annotations

from dataclasses import dataclass

import discord
from discord import app_commands

from leaguebot.core.services.drivers.driver_names import (
    read_driver_names,
    read_driver_records,
    resolve_driver_name,
)
from leaguebot.core.services.drivers.driver_service import current_account_of
from leaguebot.core.utils.input_validator import parse_user_mention
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.utils.hooks import AwaitedHook

#: What is said of text naming no driver, naming what was typed.
NO_DRIVER_FOUND = "No driver found for `{text}`."

#: What a command refuses text naming no driver with, naming what was typed.
NO_DRIVER = (
    f"⛔ {NO_DRIVER_FOUND} Give a mention of any account the driver has held."
)

#: What a pasted mention of someone outside the server is refused with.
NOT_A_MEMBER = "<@{account}> is not a member of this server."

#: What a command answers for a past account of a driver whose current account has left the server.
PAST_ACCOUNT_REFUSAL = (
    "⛔ <@{account}> is a past account of a driver whose current account, <@{current}>, is not "
    "in the server."
)

#: The most choices Discord shows for one autocomplete.
_MAX_CHOICES = 25


@dataclass(frozen=True)
class DriverReference:
    """The driver a piece of text names: their profile, the account they use now, and, for a fake
    driver, the name they are given."""

    profile_id: int
    discord_user_id: str
    is_test_driver: bool
    test_name: str | None


async def resolve_driver(db_path: str, text: str | None) -> DriverReference | None:
    """The driver *text* names, a user mention of any account they have held, or None where it is
    not a mention, or names no driver."""
    account = parse_user_mention(text)
    if account is None:
        return None
    return await driver_of_account(db_path, account)


async def driver_of_account(db_path: str, account: int) -> DriverReference | None:
    """The driver holding *account*, as any account they have held, or None where none does."""
    async with get_connection(db_path) as db:
        current = await current_account_of(db, account)
        row = await (
            await db.execute(
                "SELECT id, discord_user_id, is_test_driver, test_display_name "
                "FROM driver_profiles WHERE discord_user_id = ?",
                (current,),
            )
        ).fetchone()
    if row is None:
        return None
    is_test = bool(row["is_test_driver"])
    return DriverReference(
        profile_id=int(row["id"]),
        discord_user_id=str(row["discord_user_id"]),
        is_test_driver=is_test,
        test_name=row["test_display_name"] if is_test else None,
    )


async def reference_name(
    db_path: str,
    driver_names_read: AwaitedHook,
    guild: discord.Guild | None,
    reference: DriverReference,
) -> str:
    """The name a driver is called by: a fake driver's test name, otherwise as `driver_names` names
    them, from *guild*'s member where it holds one."""
    if reference.test_name is not None:
        return reference.test_name
    account = int(reference.discord_user_id)
    names = await read_driver_names(
        db_path, driver_names_read, None if reference.is_test_driver else guild, [account]
    )
    return names[account]


async def real_driver_named(
    db_path: str,
    driver_names_read: AwaitedHook,
    guild: discord.Guild | None,
    account: int,
) -> tuple[DriverReference, str] | None:
    """The real driver holding *account*, as any account they have held, and the name they are
    called by (`reference_name`): their name on *guild*, else their signup's, else their account.
    None where no driver holds it, or a fake driver does."""
    reference = await driver_of_account(db_path, account)
    if reference is None or reference.is_test_driver:
        return None
    return reference, await reference_name(db_path, driver_names_read, guild, reference)


async def driver_choices(
    db_path: str,
    driver_names_read: AwaitedHook,
    current: str | None,
    *,
    fake_only: bool = False,
) -> list[app_commands.Choice[str]]:
    """The drivers *current* could be the start of, by name, each sending a mention of the account
    they use now: the fake drivers alone where *fake_only*.

    Matched anywhere in the name, ignoring case, and offered in name order: at most the 25 Discord
    shows.
    """
    async with get_connection(db_path) as db:
        rows = await (
            await db.execute(
                "SELECT discord_user_id FROM driver_profiles"
                + (" WHERE is_test_driver = 1" if fake_only else "")
            )
        ).fetchall()
    accounts = [str(row["discord_user_id"]) for row in rows]
    records = await read_driver_records(db_path, driver_names_read, accounts)

    typed = (current or "").strip().casefold()
    named = []
    for account in accounts:
        record = records.get(account)
        name = resolve_driver_name(
            discord_user_id=account,
            signup_display_name=record.signup_name if record else None,
            signup_username=record.signup_username if record else None,
            test_display_name=record.test_name if record else None,
        )
        if typed in name.casefold():
            named.append((name, account))
    named.sort(key=lambda pair: (pair[0].casefold(), pair[1]))
    return [
        app_commands.Choice(name=name[:100], value=f"<@{account}>")
        for name, account in named[:_MAX_CHOICES]
    ]
