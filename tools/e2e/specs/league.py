"""What the scripts of the specs share: the names of a run's server as the bot writes them, the log's entries, and
the pictures it posts, each by the name of its file."""
from __future__ import annotations

from collections.abc import Sequence

from ..fake_discord.messages import Message
from ..run import Run
from ..steps import Picture, Spec, Step
from ..tester import CannotDo, Tester
from .fixture import DIVISIONS, DRIVERS, RESERVE, TEAMS

#: What the file of a picture is named after, where it is not its template.
SUBJECTS = {
    "results_qualifying": "qualifying_results", "results_race": "race_results", "rsvp": "checkin",
    "verdicts": "verdict",
}


def picture(template: str, division: str, round_: int | None = None) -> Picture:
    """The picture drawn from *template* for *division*, whose file says what it shows, and of whom."""
    of = f"season1_division{DIVISIONS.index(division) + 1}" + ("" if round_ is None else f"_round{round_}")
    return Picture(template, f"{of}_{SUBJECTS.get(template, template)}.png")


def last_of(messages: Sequence[Message]) -> Message:
    if not messages:
        raise CannotDo("The message with the button never came")
    return messages[-1]


class League:
    """The Fixture's league on the server of *run*, for the spec *name*, whose last step is *last*."""

    def __init__(self, run: Run, name: str, last: int) -> None:
        self.run = run
        run.nobody = frozenset(str(driver.id) for driver in DRIVERS)
        self.tester = Tester(run.discord, "#bot-commands")
        self.spec = Spec(name, run, self.tester, "bot-log", last)
        me = run.discord.state.tester
        self.me = f"<@{me.id}>"
        self.you = f"`{me.display_name}` ({self.me})"

    def role(self, name: str) -> str:
        return f"<@&{self.tester.find_role(name).id}>"

    def channel(self, name: str) -> str:
        return f"<#{self.tester.find_channel(name).id}>"

    def team_lines(self) -> list[str]:
        """The teams as a list of them reads: alphabetically by full name, and Reserve last."""
        return [f"  {team.name} — `{team.shorthand}` → {self.role(team.name)}" for team in (*TEAMS, RESERVE)]

    def success(self, command: str, *beneath: str) -> str:
        """The log entry of *command*, done, with the lines *beneath*."""
        return "\n".join([f"{self.you} | {command} | Success", *(f"  {each}" for each in beneath)])

    async def setting(
        self, step: Step, line: str, reply: str, *beneath: str, logged: str, channels: Sequence[str] = (),
    ) -> None:
        """Run the command *line*, which answers *reply* and is *logged* as done, with the lines *beneath*. It sets
        the permissions of *channels*."""
        await step.command(line)
        await step.expect(replies=[reply], log=[self.success(logged, *beneath)], channels=channels)
