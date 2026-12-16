"""review_driver_choices.py — The drivers a review form offers (#720).

➕ Add Penalty and ➕ Add Correction choose their driver from every driver in the round's results,
from any session (`results_drivers`); 🏳️ Attendance Pardon from the drivers the round's check-in
holds a record for (`check_in_drivers`). `driver_field` makes the form's field of either list, and
`match_typed_driver` reads what a manager typed where the list was too long.

**A driver is named as the review names them:** a real driver by their server display name, a
test driver by their test name, one driver under two accounts once, under the account they use
now. **The order is the name shown, ignoring case, two drivers of one name ordered by user id**, so
that the order never rests on what a query or a dict happens to yield.

**A list reads the server's member cache and never fetches a member.** A list is read as the button
is pressed, and the form has to be sent within that press's three seconds, which a round of
fetches could outlast. A real driver the cache lacks is shown by their user id, with no account
name to be typed (a mention of them still names them). `test_a_driver_the_member_cache_lacks_is_shown_by_user_id_and_never_fetched`
pins it.

**A list holds at most 25 drivers, Discord's limit for the options of a list.** A longer one is a
typed field instead, taking a driver's Discord account name, a test driver's test name or a mention
of any account the driver has held, never a bare user id, so that a form keeps the same number of
fields either way (a penalty form holds five, Discord's limit). Every choice carries the accounts
its driver has held (`DriverChoice.accounts`), read through core's account map, so that
`match_typed_driver` stays a pure function of the list and a typed mention.

The results list selects only results' own session result tables and reaches accounts and test
names through core's services; the check-in list is attendance's, read through the review's
`AttendanceAfterReview`, its drivers' accounts through core's account map.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import discord

from leaguebot.core.services.drivers.driver_service import (
    current_account_map_for_division,
    driver_test_names_on,
)
from leaguebot.core.utils.input_validator import parse_user_mention
from leaguebot.framework.db.database import get_connection
from leaguebot.results.services.review.review_state import PenaltyReviewState

#: The most options Discord lets a list hold; a longer list becomes a typed field.
MAX_LIST_OPTIONS = 25

#: What the typed field is labelled, and what it says it takes (#720).
TYPED_DRIVER_LABEL = "Driver's account name"
#: Discord refuses a label whose description runs past 100 characters, and the form with it.
TYPED_DRIVER_DESCRIPTION = "Account name, test name or mention: too many drivers for a list"
CHOSEN_DRIVER_LABEL = "Driver"
CHOSEN_DRIVER_DESCRIPTION = "The driver it is for"


@dataclass(frozen=True)
class DriverChoice:
    """One driver a form offers: *user_id*, their current account, which the choice is valued by;
    *label*, the name shown (a test name, a server display name, or the user id as text where the
    member cache lacks them); and *account_name*, what a typed name is matched against (their
    Discord account name, or a test driver's test name; None where the cache lacks the member); and
    *accounts*, every account the driver has held, *user_id* among them, which a typed mention is
    matched against."""

    user_id: int
    label: str
    account_name: str | None
    accounts: frozenset[int]


def _accounts_by_current(current_of: dict[int, int]) -> dict[int, set[int]]:
    """core's map of every past account to its driver's current one, turned about: each current
    account to the past accounts it replaced."""
    past: dict[int, set[int]] = {}
    for account, current in current_of.items():
        past.setdefault(current, set()).add(account)
    return past


def _named(
    user_id: int, test_name: str | None, guild: discord.Guild, accounts: frozenset[int],
) -> DriverChoice:
    """*user_id* as a form names them: a test driver by their test name, a real driver by their
    display name in the server's member cache, and by their id where it lacks them; *accounts*
    the accounts they have held, *user_id* included."""
    if test_name:
        return DriverChoice(
            user_id=user_id, label=test_name, account_name=test_name, accounts=accounts,
        )
    member = guild.get_member(user_id)
    if member is None:
        return DriverChoice(
            user_id=user_id, label=str(user_id), account_name=None, accounts=accounts,
        )
    return DriverChoice(
        user_id=user_id, label=member.display_name, account_name=member.name, accounts=accounts,
    )


def _in_name_order(choices: list[DriverChoice]) -> list[DriverChoice]:
    return sorted(choices, key=lambda choice: (choice.label.casefold(), choice.user_id))


async def results_drivers(state: PenaltyReviewState, guild: discord.Guild) -> list[DriverChoice]:
    """The distinct drivers in the round's active session results, from any session, each under
    the account they use now, in name order."""
    async with get_connection(state.db_path) as db:
        current_of = await current_account_map_for_division(db, state.division_id)
        cursor = await db.execute(
            """
            SELECT rsr.driver_user_id
            FROM race_session_results rsr
            JOIN session_results sr ON sr.id = rsr.session_result_id
            WHERE sr.round_id = ? AND sr.status = 'ACTIVE'
            UNION
            SELECT qsr.driver_user_id
            FROM qualifying_session_results qsr
            JOIN session_results sr ON sr.id = qsr.session_result_id
            WHERE sr.round_id = ? AND sr.status = 'ACTIVE'
            """,
            (state.round_id, state.round_id),
        )
        user_ids = sorted({
            current_of.get(int(row["driver_user_id"]), int(row["driver_user_id"]))
            for row in await cursor.fetchall()
        })
        test_names = await driver_test_names_on(db, user_ids)
    past = _accounts_by_current(current_of)
    return _in_name_order([
        _named(uid, test_names.get(uid), guild, frozenset({uid, *past.get(uid, ())}))
        for uid in user_ids
    ])


async def check_in_drivers(state: PenaltyReviewState, guild: discord.Guild) -> list[DriverChoice]:
    """The drivers the round's check-in holds a record for in the division, under their current
    account, in name order; none where nobody was called."""
    rows = await state.attendance.called_to_check_in(state.round_id, state.division_id)
    async with get_connection(state.db_path) as db:
        past = _accounts_by_current(await current_account_map_for_division(db, state.division_id))
    choices = []
    for row in rows:
        account = int(row["discord_user_id"])
        accounts = frozenset({account, *past.get(account, ())})
        choices.append(_named(account, row["test_display_name"], guild, accounts))
    return _in_name_order(choices)


def driver_field(
    choices: list[DriverChoice],
) -> discord.ui.Select[Any] | discord.ui.TextInput:
    """The form's driver field: a required one-choice list of *choices*, labelled by name and valued
    by user id, in the order handed; or, where they are more than a list can hold, a typed field
    that `match_typed_driver` reads."""
    if len(choices) > MAX_LIST_OPTIONS:
        return discord.ui.TextInput(
            placeholder="Account name, test name or mention", required=True, max_length=100,
        )
    return discord.ui.Select(
        placeholder=CHOSEN_DRIVER_DESCRIPTION,
        required=True,
        min_values=1,
        max_values=1,
        options=[
            discord.SelectOption(label=choice.label[:100], value=str(choice.user_id))
            for choice in choices
        ],
    )


def driver_label(field: discord.ui.Select[Any] | discord.ui.TextInput) -> discord.ui.Label:
    """*field*, as `driver_field` made it, in the label a form shows it under."""
    if isinstance(field, discord.ui.TextInput):
        return discord.ui.Label(
            text=TYPED_DRIVER_LABEL, description=TYPED_DRIVER_DESCRIPTION, component=field
        )
    return discord.ui.Label(
        text=CHOSEN_DRIVER_LABEL, description=CHOSEN_DRIVER_DESCRIPTION, component=field
    )


def match_typed_driver(choices: list[DriverChoice], typed: str) -> int | str:
    """The user id of the one driver of *choices* that *typed* names, ignoring case and the spaces
    around it: by Discord account name, test name (which is the account name of a test driver) or
    a mention of any account the driver has held. A bare user id names nobody. Where it names
    nobody, or more than one, the refusal text to give the manager."""
    wanted = typed.strip().casefold()
    mentioned = parse_user_mention(typed)
    found = {
        choice.user_id
        for choice in choices
        if wanted
        and (
            (mentioned is not None and mentioned in choice.accounts)
            or (choice.account_name is not None and wanted == choice.account_name.casefold())
        )
    }
    shown = typed.strip()
    if not found:
        return f"❌ No driver of this round goes by “{shown}”."
    if len(found) > 1:
        return (
            f"❌ More than one driver of this round goes by “{shown}”; give a mention instead."
        )
    return found.pop()
