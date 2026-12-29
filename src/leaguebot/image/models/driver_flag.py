"""What stands where a picture draws a driver's flag.

Every picture that draws drivers (the lineup, the results, the standings, the attendance sheet and
the verdict) carries one `DriverFlag` for each, worked out by
`leaguebot.image.services.aspects.driver_flags`, and none of them holds a nationality or asks whether
one is accepted.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DriverFlag:
    """A driver's flag, in one of three states:

    - *country* names the country whose flag is drawn [IMG-ART-031];
    - *missing* says that the driver holds no nationality while nationalities are accepted: no flag
      is drawn, and it is reported [IMG-ART-035] (`FLAG_MISSING`);
    - neither, where nationalities are not accepted or nobody holds the seat: no flag is drawn, and
      nothing is reported [IMG-ART-036, IMG-SET-060] (`NO_FLAG`).
    """

    country: str | None = None
    missing: bool = False


#: No flag, and nothing to say of it.
NO_FLAG = DriverFlag()

#: No flag, and reported.
FLAG_MISSING = DriverFlag(missing=True)
