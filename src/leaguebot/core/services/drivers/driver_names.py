"""How a driver is named and where they come from, as every picture and every ordering draws them.

Core owns the drivers, so this is the one reader of a driver's profile, accounts and test-mode
fields, and of whether the league accepts a nationality. What a signup records of a driver is
signup's, asked through core's `driver_names_read` hook for the season drawn (`read_driver_records`);
core merges it with what it holds itself: a driver's one nationality, and a fake driver's own test
name. Whether a nationality is accepted at all is the
image module's switch, asked of the drawing the caller is handed (`read_nationality_collected`).

A caller is handed the hook (`bot.driver_names_read`) and passes it in: an empty one, as a bare test
stand-in carries, names a driver by their account alone.
"""
from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING

import aiohttp
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.core.models.driver_names import SignupName
from leaguebot.core.services.rounds.round_context import division_context
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.core.utils.input_validator import DRAWN_NAME

if TYPE_CHECKING:
    from leaguebot.core.services.modules.image_drawing import ImageDrawing

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class DriverRecord:
    """What is held of one driver to name them by: the signup's name and username for the season
    asked about, and the profile's own nationality and test name. Each is None where none is held. A
    fake driver's nationality is held as a real driver's is.
    """

    profile_id: int
    discord_user_id: str
    signup_name: str | None
    signup_username: str | None
    nationality: str | None
    test_name: str | None
    is_test_driver: bool


def resolve_driver_name(
    *,
    discord_user_id: str | int | None,
    display_name: str | None = None,
    signup_display_name: str | None = None,
    signup_username: str | None = None,
    test_display_name: str | None = None,
) -> str:
    """The first of the five links that yields a non-empty value [IMG-SHW-005, IMG-SHW-006].

    An image cannot carry a Discord mention as the textual lineup does, so the chain ends
    at the user id rather than at nothing: every driver is named, always.

    **Each link is cleaned before it is judged** (#362). A Discord name is the one text a
    graphic draws that the league cannot control, so it is stripped of group mentions, emoji
    and markup rather than refused — the rules a name the league types is refused by. A link
    left empty by the cleaning, a name made only of emoji, falls through to the next.
    """
    for candidate in (
        display_name,
        signup_display_name,
        signup_username,
        test_display_name,
        None if discord_user_id is None else str(discord_user_id),
    ):
        if candidate is None:
            continue
        cleaned = DRAWN_NAME.check("name", str(candidate)).text
        if cleaned:
            return cleaned
    return ""


async def season_of_division(db_path: str, division_id: int | None) -> int | None:
    """The season *division_id* belongs to, or None."""
    if division_id is None:
        return None
    division = await division_context(db_path, division_id)
    return division.season_id if division is not None else None


async def read_driver_records(
    db_path: str,
    driver_names_read: AwaitedHook,
    user_ids: Iterable[str | int],
    *,
    season_id: int | None = None,
    any_account: bool = False,
) -> dict[str, DriverRecord]:
    """The record of each driver whose Discord account is among *user_ids*, keyed by that id as a
    string. A driver core holds no profile for is absent.

    The driver is found by the account their profile holds now, or, with *any_account*, by any
    account they have held: a verdict names the account the result was recorded under, which may be
    one they have since left. Their signup is the one signup hands back through *driver_names_read*
    for *season_id* (their latest where it holds none to it, or where *season_id* is None); their
    nationality is the profile's, whatever the season, and every reader of it for a picture asks
    here.
    """
    ids = sorted({str(user_id) for user_id in user_ids})
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    if any_account:
        sql = (
            "SELECT da.discord_user_id AS asked, dp.id, dp.discord_user_id, dp.is_test_driver, "
            "       dp.test_display_name, dp.nationality "
            "FROM driver_accounts da JOIN driver_profiles dp ON dp.id = da.driver_profile_id "
            f"WHERE da.discord_user_id IN ({marks})"
        )
    else:
        sql = (
            "SELECT dp.discord_user_id AS asked, dp.id, dp.discord_user_id, dp.is_test_driver, "
            "       dp.test_display_name, dp.nationality "
            f"FROM driver_profiles dp WHERE dp.discord_user_id IN ({marks})"
        )
    async with get_connection(db_path) as db:
        rows = await (await db.execute(sql, ids)).fetchall()

    signups: dict[int, SignupName] = {}
    for handed in await driver_names_read.call([int(row["id"]) for row in rows], season_id):
        signups.update(handed.drivers)

    records: dict[str, DriverRecord] = {}
    for row in rows:
        signup = signups.get(int(row["id"]))
        records.setdefault(
            str(row["asked"]),
            DriverRecord(
                profile_id=int(row["id"]),
                discord_user_id=str(row["discord_user_id"]),
                signup_name=signup.name if signup else None,
                signup_username=signup.username if signup else None,
                nationality=row["nationality"] or None,
                test_name=row["test_display_name"] if row["is_test_driver"] else None,
                is_test_driver=bool(row["is_test_driver"]),
            ),
        )
    return records


async def read_nationality_collected(db_path: str, drawing: ImageDrawing) -> bool:
    """Whether the league accepts a driver's nationality at all.

    The answer is the image module's nationality switch, asked of *drawing* on one connection of
    the reader's own: whatever the image module's own switch says, whatever the signup module's
    state, and test mode or not. Where it is off, a graphic with no flags is exactly what was
    configured and raises nothing [IMG-ART-036, IMG-SET-060]. Where it is on, a driver who
    holds no nationality is an ordinary emptied optional field and reports as one.

    Where the switch cannot be read, flags are drawn: a broken read is not a reason to fail a
    render.
    """
    try:
        async with get_connection(db_path) as db:
            return await drawing.nationality_accepted_on(db)
    except sqlite3.Error:
        log.warning(
            "the nationality switch could not be read, so flags are drawn", exc_info=True
        )
        return True


async def read_driver_names(
    db_path: str,
    driver_names_read: AwaitedHook,
    guild: discord.Guild | None,
    user_ids: list[int],
    *,
    division_id: int | None = None,
) -> dict[int, str]:
    """The name each driver is drawn under [IMG-SHW-006].

    The display name of their Discord account on the server at the moment of generation,
    falling through the names the league recorded for them (in their signup to the season of
    *division_id*, where one is named) and ending at the user id. A graphic carries no mention,
    so this is what stands in its place. Where Discord does not answer, the recorded names stand in
    too: a dropped connection or a timeout, which discord.py hands on as aiohttp raises it, no less
    than an error of its own.
    """
    records = await read_driver_records(
        db_path,
        driver_names_read,
        user_ids,
        season_id=await season_of_division(db_path, division_id),
    )
    names: dict[int, str] = {}
    for user_id in user_ids:
        member = guild.get_member(user_id) if guild is not None else None
        if member is None and guild is not None:
            try:
                member = await guild.fetch_member(user_id)
            except (discord.HTTPException, aiohttp.ClientError, OSError):  # a timeout is an OSError
                member = None
        record = records.get(str(user_id))
        names[user_id] = resolve_driver_name(
            discord_user_id=user_id,
            display_name=member.display_name if member is not None else None,
            signup_display_name=record.signup_name if record else None,
            signup_username=record.signup_username if record else None,
            test_display_name=record.test_name if record else None,
        )
    return names


async def read_driver_nationalities(
    db_path: str, user_ids: list[int], *, any_account: bool = False
) -> dict[int, str | None]:
    """Each driver's nationality, or None where they hold none.

    The one the driver's profile holds, a fake driver's as a real driver's, found by the account
    their profile holds now, or, with *any_account*, by any they have held (`read_driver_records`).
    A driver core holds no profile for is absent. It reads no signup: a driver holds one
    nationality, whichever season is drawn.
    """
    records = await read_driver_records(
        db_path, AwaitedHook(), user_ids, any_account=any_account
    )
    return {int(user_id): record.nationality for user_id, record in records.items()}
