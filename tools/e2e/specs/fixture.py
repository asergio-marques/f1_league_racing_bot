"""The Fixture of `tests/e2e/00-base.md`: every name and value the specs reuse, fixed here once for their scripts
as it is fixed there for whoever runs them by hand. The two are changed together."""
from __future__ import annotations

from dataclasses import dataclass

from ..fake_discord import permissions
from ..fake_discord.state import Overwrite, State, add_channel, add_role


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

#: The tracks of the calendar, by the number the bot knows each by.
TRACKS = {
    12: "Silverstone Circuit", 13: "Circuit de Spa-Francorchamps", 14: "Hungaroring", 15: "Circuit Zandvoort",
    16: "Autodromo Nazionale Monza",
}

#: The country whose flag each nationality is drawn with. Those of the tracks are among them, but for two.
COUNTRIES = {
    "British": "United Kingdom", "Italian": "Italy", "Spanish": "Spain", "Dutch": "Netherlands",
    "German": "Germany", "French": "France", "Brazilian": "Brazil", "Japanese": "Japan",
    "Australian": "Australia", "Finnish": "Finland", "American": "United States of America",
    "Canadian": "Canada", "Mexican": "Mexico", "Danish": "Denmark", "Monegasque": "Monaco", "Thai": "Thailand",
    "Austrian": "Austria", "Argentine": "Argentina",
    # The tracks at Spa and at the Hungaroring.
    "Belgian": "Belgium", "Hungarian": "Hungary",
}

#: Every name a picture may have to say there is no artwork for: artwork is filed by a team's shorthand, a
#: driver's ID, a track's name and a country's.
NAMES = frozenset([
    *(team.shorthand for team in (*TEAMS, RESERVE)), *(str(driver.id) for driver in DRIVERS),
    *TRACKS.values(), *COUNTRIES.values(),
])

#: What the bot is given in each of the Fixture's channels.
_GRANTED = (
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
        add_channel(state, name).overwrites = [Overwrite(own.id, permissions.ROLE, allow=_GRANTED)]
