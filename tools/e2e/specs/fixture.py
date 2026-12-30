"""The Fixture of `tests/e2e/00-base.md`: every name and value the specs reuse, fixed here once for their scripts
as it is fixed there for whoever runs them by hand. The two are changed together."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from ..fake_discord import permissions
from ..fake_discord.state import CATEGORY, Overwrite, State, add_channel, add_role
from ..notices import Lacking


@dataclass(frozen=True)
class Team:
    shorthand: str
    name: str


@dataclass(frozen=True)
class Driver:
    id: int
    name: str
    team: str
    division: str
    nationality: str


TEAMS = (
    Team("ALP", "Alpha Racing"), Team("BRV", "Bravo Motorsport"), Team("CHL", "Charlie GP"),
    Team("DLT", "Delta Racing"), Team("ECH", "Echo Racing"), Team("FOX", "Foxtrot Motorsport"),
    Team("GLF", "Golf GP"), Team("HTL", "Hotel Racing"), Team("IND", "India Motorsport"),
    Team("JLT", "Juliett GP"), Team("KLO", "Kilo Racing"),
)
RESERVE = Team("Reserve", "Reserve")

DIVISIONS = ("Division 1", "Division 2")
#: What each division has a channel for, `d1-` or `d2-` before it.
CHANNELS = ("calendar", "lineup", "weather", "results", "standings", "verdicts", "rsvp", "attendance")

_DRIVERS = """
Adam Archer|ALP|1|British
Bruno Bianchi|ALP|1|Italian
Carlos Cortes|BRV|1|Spanish
Dirk Dekker|BRV|1|Dutch
Emil Engel|CHL|1|German
Felix Fournier|CHL|1|French
Gabriel Gomes|DLT|1|Brazilian
Hiro Hayashi|DLT|1|Japanese
Ian Irwin|ECH|1|Australian
Jari Jokinen|ECH|1|Finnish
Kevin Keller|FOX|1|American
Liam Lavoie|FOX|1|Canadian
Mateo Morales|GLF|1|Mexican
Niels Nygaard|GLF|1|Danish
Olivier Orsini|HTL|1|Monegasque
Pim Prasert|HTL|1|Thai
Quinn Quayle|IND|1|Austrian
Rafael Rossi|IND|1|Argentine
Samuel Shaw|JLT|1|British
Tomas Torres|JLT|1|Italian
Ugo Ulivi|KLO|1|Spanish
Victor Vance|KLO|1|Dutch
Willem Wouters|Reserve|1|German
Xavier Xu|Reserve|1|French
Yuki Yamada|ALP|2|Brazilian
Zane Zeller|ALP|2|Japanese
Aaron Abbott|CHL|2|Australian
Bastien Blanc|DLT|2|Finnish
Conor Cole|DLT|2|American
Diego Duarte|ECH|2|Canadian
Elias Eriksen|ECH|2|Mexican
Finn Fischer|FOX|2|Danish
Gianni Galli|FOX|2|Monegasque
Hugo Hartley|GLF|2|Thai
Isaac Ingram|GLF|2|Austrian
Jonas Janssen|HTL|2|Argentine
Kai Kimura|HTL|2|British
Lucas Lambert|IND|2|Italian
Marco Moretti|IND|2|Spanish
Noah Novak|JLT|2|Dutch
Owen Oakley|JLT|2|German
Pablo Pena|KLO|2|French
Quentin Quint|KLO|2|Brazilian
Rory Reid|Reserve|2|Japanese
Stefan Sommer|Reserve|2|Australian
"""
DRIVERS = tuple(
    Driver(9000000000000000001 + at, name, team, f"Division {division}", nationality)
    for at, (name, team, division, nationality) in enumerate(line.split("|") for line in _DRIVERS.split("\n")[1:-1])
)
#: Those `06-signup-and-drivers` signs up, who come with no seat.
NEWCOMERS = tuple(
    Driver(DRIVERS[-1].id + at, name, "", "", nationality) for at, (name, nationality) in enumerate((
        ("Wade Walsh", "British"), ("Xavi Ximenez", "Spanish"), ("Yuri Yashin", "Japanese"), ("Zeno Zappa", "Italian"),
        ("Vito Vargas", "Brazilian"),
    ), start=1)
)


@dataclass(frozen=True)
class Track:
    name: str
    country: str


#: The tracks of the calendar, and one a round is moved to, by the number the bot knows each by.
TRACKS = {
    3: Track("Suzuka International Racing Course", "Japan"),
    12: Track("Silverstone Circuit", "United Kingdom"), 13: Track("Circuit de Spa-Francorchamps", "Belgium"),
    14: Track("Hungaroring", "Hungary"), 15: Track("Circuit Zandvoort", "Netherlands"),
    16: Track("Autodromo Nazionale Monza", "Italy"),
}
MYSTERY = Track("Mystery", "Mystery")

#: The category `#bot-commands` is in.
LEAGUE_CATEGORY = "League"

#: The tracks of each division's rounds, in order.
ROUNDS = {
    "Division 1": (TRACKS[12], TRACKS[14], MYSTERY), "Division 2": (TRACKS[16], TRACKS[13], TRACKS[15]),
}

#: The country whose flag each nationality is drawn with.
COUNTRIES = {
    "British": "United Kingdom", "Italian": "Italy", "Spanish": "Spain", "Dutch": "Netherlands",
    "German": "Germany", "French": "France", "Brazilian": "Brazil", "Japanese": "Japan",
    "Australian": "Australia", "Finnish": "Finland", "American": "United States of America",
    "Canadian": "Canada", "Mexican": "Mexico", "Danish": "Denmark", "Monegasque": "Monaco", "Thai": "Thailand",
    "Austrian": "Austria", "Argentine": "Argentina",
}

#: What the bot is given in each of the Fixture's channels, and in one like them.
GRANTED = (
    permissions.VIEW_CHANNEL | permissions.SEND_MESSAGES | permissions.EMBED_LINKS | permissions.ATTACH_FILES
    | permissions.READ_MESSAGE_HISTORY | permissions.MANAGE_MESSAGES
)


def full_name(shorthand: str) -> str:
    return next(team.name for team in (*TEAMS, RESERVE) if team.shorthand == shorthand)


def prepare_server(state: State) -> None:
    """Do by hand what step 1 of `00-base` has done by hand: make the roles and the channels, give the tester the
    league admin role, and give the bot what it needs. Its role rises above every one made here, and has its
    permissions on the server itself from the start (`state.new_state`)."""
    for name in ("League Admin", "League Manager", "Driver", *DIVISIONS, *(team.name for team in (*TEAMS, RESERVE))):
        role = add_role(state, name)
        if name == "League Admin":
            state.server.members[state.tester.id].roles.append(role.id)
    add_role(state, "Members", mentionable=True)
    own = next(role for role in state.server.roles.values() if role.managed)
    for name in ("bot-commands", "bot-log", "signup", *(f"d{tier}-{each}" for tier in (1, 2) for each in CHANNELS)):
        channel = add_channel(state, name)
        channel.overwrites = [Overwrite(own.id, permissions.ROLE, allow=GRANTED)]
        if name == "bot-commands":
            channel.parent_id = add_channel(state, LEAGUE_CATEGORY, type_=CATEGORY).id


# ── What each picture has no artwork for ──────────────────────────────────
#
# A run has no league artwork, so a picture reports each flag, badge, portrait and track it draws: a flag by its
# country, a badge by the team's shorthand, a portrait by the driver's ID.

def drivers_of(division: str, *, reserves: bool = False) -> list[Driver]:
    """The drivers of *division* in the order of the Fixture, its reserves only where asked for."""
    return [each for each in DRIVERS if each.division == division and (reserves or each.team != RESERVE.shorthand)]


def flags(drivers: Iterable[Driver]) -> Lacking:
    return Counter(("flag", COUNTRIES[driver.nationality]) for driver in drivers)


def badges(teams: Iterable[str]) -> Lacking:
    return Counter(("team", team) for team in teams)


def round_flags(division: str) -> Lacking:
    return Counter(("flag", track.country) for track in ROUNDS[division])


def in_calendar(division: str) -> Lacking:
    return round_flags(division) + Counter(("track", track.name) for track in ROUNDS[division])


def in_lineup(division: str) -> Lacking:
    seated = drivers_of(division, reserves=True)
    return (
        badges(team.shorthand for team in (*TEAMS, RESERVE)) + flags(seated)
        + Counter(("driver", str(driver.id)) for driver in seated)
    )


def in_driver_table(division: str, *, stand_in: bool = False) -> Lacking:
    """A table of the racing drivers with the season's rounds, as the opening standings and attendance sheet are.
    One drawn once the season is under way has the first reserve for a *stand_in* besides, and draws the last of
    the racing drivers holding no seat, whose badge raises no notice."""
    racing = drivers_of(division)
    first = next(each for each in drivers_of(division, reserves=True) if each.team == RESERVE.shorthand)
    drawn = [*racing, first] if stand_in else racing
    with_a_seat = [each for each in drawn if not (stand_in and each is racing[-1])]
    return flags(drawn) + badges(each.team for each in with_a_seat) + round_flags(division)


def in_team_table(division: str) -> Lacking:
    return badges(team.shorthand for team in TEAMS) + round_flags(division)


def in_results(division: str) -> Lacking:
    racing = drivers_of(division)
    return flags(racing) + badges(each.team for each in racing)
