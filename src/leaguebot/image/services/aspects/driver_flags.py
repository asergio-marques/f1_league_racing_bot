"""The flag each driver is drawn with: the one place that brings together the nationality a driver
holds, the image module's nationality switch, and the country a nationality belongs to.

A picture is given the flags of its drivers (`read_driver_flags`, or `ImageDrawing.driver_flags` for
the modules that are handed the drawing) and puts each where its template draws one
(`place_driver_flag`). No picture reads a nationality or the switch for itself, so no two can judge
them differently.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable

from leaguebot.core.services.drivers.driver_names import read_driver_nationalities
from leaguebot.core.utils.nationality_data import country_for_nationality
from leaguebot.image.models.driver_flag import FLAG_MISSING, NO_FLAG, DriverFlag
from leaguebot.image.services.config.image_config_service import read_nationality_accepted


def flag_of(nationality: str | None, *, accepted: bool) -> DriverFlag:
    """The flag of a driver holding *nationality*, *accepted* saying whether the league accepts one.

    The switch is judged first: a driver who gave a nationality before the league turned it off
    still holds one, and going by the nationality alone would draw their flag among a picture of
    drivers without [IMG-ART-036].
    """
    if not accepted:
        return NO_FLAG
    country = country_for_nationality(nationality)
    return FLAG_MISSING if country is None else DriverFlag(country=country)


async def read_driver_flags(
    db_path: str, user_ids: Iterable[int], *, any_account: bool = False
) -> dict[int, DriverFlag]:
    """The flag of each driver of *user_ids*, every one of them answered: a driver with no profile
    holds no nationality.

    A driver is found by the account they hold now or, with *any_account*, by any they have held.
    With nationalities not accepted, no driver is read.
    """
    asked = list(user_ids)
    if not await read_nationality_accepted(db_path):
        return dict.fromkeys(asked, NO_FLAG)
    held = await read_driver_nationalities(db_path, asked, any_account=any_account)
    return {user_id: flag_of(held.get(user_id), accepted=True) for user_id in asked}


async def read_flags_of(db_path: str, nationalities: Iterable[str]) -> list[DriverFlag]:
    """The flag of each of *nationalities*, in their order, for the drivers a preview invents
    [IMG-PRE-014]."""
    accepted = await read_nationality_accepted(db_path)
    return [flag_of(nationality, accepted=accepted) for nationality in nationalities]


def place_driver_flag(
    field_id: str,
    flag: DriverFlag,
    declared: Collection[str],
    *,
    image_data: dict[str, tuple[str, str]],
    reported: list[str],
    quietly: list[str],
) -> None:
    """Put *flag* where the template draws *field_id*, or nothing where it *declared* no such field.

    A country goes into *image_data*, for its file to be found. A missing flag goes into *reported*,
    the fields emptied with a notice, and into no list beside it: the removals run first, and would
    take the field away before its notice could be raised. A flag with nothing to say goes into
    *quietly*, the list by which that picture takes a field away and reports nothing.
    """
    if field_id not in declared:
        return
    if flag.country is not None:
        image_data[field_id] = ("flag", flag.country)
    elif flag.missing:
        reported.append(field_id)
    else:
        quietly.append(field_id)
