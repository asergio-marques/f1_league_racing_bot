"""What an `/images test` preview answers, for the scripts of the specs that ask for one: `tests/e2e/00-base.md`, Part D,
says what each kind draws of the Fixture's league."""
from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace

from ..notices import OWN, Lacking, Notices, not_as_logged, own_told
from ..pictures import Drawing
from ..steps import Looks, Said, Seen, Step
from .fixture import (
    ROUNDS, badges, drivers_of, flags, in_calendar, in_driver_table, in_lineup, in_results, in_team_table,
)
from .league import League, picture

#: The rounds of the Fixture that are no Normal ones, by division and number.
SPRINTS = {("Division 1", 2), ("Division 2", 2)}

VERDICTS = ("5 seconds added", "10 seconds added", "3 seconds removed", "Disqualified", "No further action")


@dataclass(frozen=True)
class Previewed:
    """What a preview answers under its *title*: each picture by its label, with its template and what it has no artwork
    for."""

    title: str
    pictures: Mapping[str, tuple[str, Lacking]]


def previewed(kind: str, division: str, round_: int | None) -> Previewed:
    """What `/images test` answers for *kind* of *division*, and of the *round_* of that number where the kind takes one."""
    sprint = (division, round_) in SPRINTS
    track = ROUNDS[division][(round_ or 1) - 1]
    flag: Lacking = Counter([("flag", track.country)])

    def alone(title: str, template: str, lacking: Lacking) -> Previewed:
        return Previewed(title, {title: (template, lacking)})

    if kind == "calendar":
        return alone("Calendar", "calendar", in_calendar(division))
    if kind == "lineup":
        return alone("Lineup", "lineup", in_lineup(division))
    if kind == "results":
        return Previewed("Results", {
            f"Results — {stage}{session}": (f"results_{session.lower()}", in_results(division))
            for stage in (("Sprint ", "Feature ") if sprint else ("Feature ",)) for session in ("Qualifying", "Race")
        })
    if kind == "standings":
        # Among the drivers, a reserve stands in.
        return Previewed("Standings", {
            "Standings — drivers": ("standings_drivers", in_driver_table(division, stand_in=True)),
            "Standings — constructors": ("standings_constructors", in_team_table(division)),
        })
    if kind == "attendance":
        return alone("Attendance sheet", "attendance", in_driver_table(division, stand_in=True))
    if kind == "rsvp":
        return alone("Check-in call", "rsvp", flag + Counter([("track", track.name)]))
    if kind == "verdict":
        # The verdicts are on the first driver of the division.
        judged = drivers_of(division)[0]
        return Previewed("Verdict", {
            f"Verdict {number} — {sanction}": ("verdicts", flags([judged]) + badges([judged.team]))
            for number, sanction in enumerate(VERDICTS, start=1)
        })
    if kind == "verdict-banner":
        return alone("Verdict banner", "verdict_banner", flag)
    if kind == "weather-mystery":
        # It draws no artwork a league could supply.
        return alone("Mystery notice", "weather_mystery", Counter())
    phase = int(kind.removeprefix("weather-p"))
    return alone(f"Weather — phase {phase}", f"weather_p{phase}{'_sprint' if sprint and phase > 1 else ''}", flag)


#: The texts a preview sets far too small on purpose, by the label of the picture.
SHRUNK = {f"Verdict 3 — {VERDICTS[2]}": "justification", f"Verdict 4 — {VERDICTS[3]}": "description"}


class Previewing(League):
    """A league whose pictures are previewed."""

    async def draw(
        self, step: Step, kind: str, division: str, round_: int | None = None, *,
        supplied: Collection[tuple[str, str]] = (), beneath: Sequence[str] = (), looks: Mapping[str, Looks] | None = None,
    ) -> Seen:
        """Preview *kind* and hold the answer against what the Fixture's league has drawn: each picture *looks* right, by its
        label, and the notices leave out the artwork *supplied*, each by its class and name,
        and count what the pictures have of the bot's own. The lines *beneath* stand under
        the pictures' names."""
        held = previewed(kind, division, round_)
        at = "" if round_ is None else f", round {round_}"
        await step.command(f"/images test {kind} division:{division}" + ("" if round_ is None else f" round:{round_}"),
                           picks=("division",))
        lacking = {label: Counter({
            each: times for each, times in lacks.items() if each not in supplied
        }) for label, (_template, lacks) in held.pictures.items()}
        notices = Notices(
            {f"{label} — {division}{at}": each for label, each in lacking.items() if each},
            besides={f"{label} — {division}{at}": (
                "Text set smaller",
                f"- `{field}` — set to 4px to hold its value, below the 8.5px floor of the 17px it declares.",
            ) for label, field in SHRUNK.items() if label in held.pictures},
            supplied=frozenset(supplied),
        )
        reply = "\n".join([
            f"**Preview — {held.title}** for `{division}`{at} — season 1", *(f"✅ {label}" for label in held.pictures),
            *beneath,
        ])
        own, of_the_bot = Counter[str](), {
            name.lower().replace(" ", "_") for kind, names in OWN.items() for name in names if (kind, name) not in supplied
        }

        def counting(check: Looks | None) -> Looks:
            """*check*, which also counts what the picture has of the bot's own artwork."""
            def looks_right(drawing: Drawing) -> list[str]:
                own.update(file for file in drawing.images.values() if file in of_the_bot)
                return [] if check is None else check(drawing)
            return looks_right

        drawn = tuple(
            replace(picture(template, division, round_), looks=counting((looks or {}).get(label)))
            for label, (template, _lacks) in held.pictures.items()
        )
        any_ = bool(notices.pictures)
        seen = await step.expect(
            replies=[Said(notices.after(reply) if any_ else reply, goes_on=True, pictures=drawn)],
            log=[notices.entry(f"{self.you} | `/images test {kind}`")] if any_ else [],
        )
        step.wrong += not_as_logged(self.run.discord.state, seen.replies, seen.log)
        told = own_told("\n".join(each.content for each in seen.replies))
        step.check(told == own, f"The notices count {dict(told)} of the bot's own artwork, where the pictures have {dict(own)}")
        return seen
