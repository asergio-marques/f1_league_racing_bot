"""The script of `tests/e2e/05-image-config.md`, step by step and by the same numbers. The two are changed together.

It restores the saved base and changes the image module's configuration: where the templates and the artwork are looked
for, which outputs are pictures, the colours they are drawn in and the drivers' portraits. Most changes are judged by a
preview, whose colours are read from the picture itself.

**The spec's commands for the bot host are run as the spec has them,** each block in a shell of its own, on the run's own
copy of the bot.
"""
from __future__ import annotations

import re
import subprocess
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace

from ..fake_discord.messages import Upload
from ..notices import OWN
from ..pictures import Drawing
from ..run import Run
from ..run_folder import ROOT
from ..steps import Looks, Said, Step
from .changing import Changing
from .fixture import DIVISIONS, TEAMS
from .playing import begin, play
from .previewing import Previewing, previewed
from .season import calendar_text, driver
from .story import CALENDAR, Round, Story

NAME = "05-image-config"
LAST = 31

ONE, TWO = DIVISIONS
SPEC = ROOT / "tests" / "e2e" / f"{NAME}.md"
#: The steps that have commands for the bot host.
ON_HOST = (3, 4, 12, 16, 31)

#: How long the lapse of a question is waited for, which comes two minutes after it was asked.
WAITED = 150.0

RED, GREEN, MAGENTA = "#E8113C", "#00C853", "#FF00FF"
BACKGROUND, NAVY, PURPLE, DARK_GREEN = "#0B0D10", "#0D2B4F", "#3B0D4F", "#1B5E20"
#: Points of a picture: on the rule beneath its heading, and on its background beside a calendar's cards.
ON_THE_RULE, ON_THE_BACKGROUND = (20, 94), (4, 230)

LEAGUE = "resources/league"
TEMPLATES, NOWHERE = f"{LEAGUE}/e2e/templates", f"{LEAGUE}/e2e/nowhere"

#: What a graphic is called, by the name of its template's command and in the order the bot lists them.
KINDS = {
    "calendar": "Calendar", "lineup": "Lineup", "results-qualifying": "Results — qualifying", "results-race": "Results — race",
    "standings-drivers": "Standings — drivers", "standings-constructors": "Standings — constructors",
    "attendance": "Attendance sheet", "rsvp": "Check-in call", "weather-p1": "Weather — phase 1",
    "weather-p2": "Weather — phase 2 (non-sprint)", "weather-p3": "Weather — phase 3 (non-sprint)",
    "weather-p2-sprint": "Weather — phase 2 (sprint)", "weather-p3-sprint": "Weather — phase 3 (sprint)",
    "weather-mystery": "Weather — mystery notice", "verdicts": "Verdicts", "verdict-banner": "Verdict banner",
}
#: The preview step 9 has drawn once it has named the league's template of each kind, in that order.
PREVIEWED: tuple[tuple[str, tuple[str, int | None]], ...] = (
    ("lineup", ("lineup", None)), ("results-qualifying", ("results", 1)), ("results-race", ("results", 1)),
    ("standings-drivers", ("standings", 1)), ("standings-constructors", ("standings", 1)),
    ("attendance", ("attendance", 1)), ("rsvp", ("rsvp", 1)), ("weather-p1", ("weather-p1", 1)),
    ("weather-p2", ("weather-p2", 1)), ("weather-p3", ("weather-p3", 1)), ("weather-p2-sprint", ("weather-p2", 2)),
    ("weather-p3-sprint", ("weather-p3", 2)), ("weather-mystery", ("weather-mystery", 3)), ("verdicts", ("verdict", 1)),
    ("verdict-banner", ("verdict-banner", 1)),
)


@dataclass(frozen=True)
class Folder:
    """A folder of artwork: the command that sets it, what the bot calls it, its name, and the class of what it holds."""

    command: str
    label: str
    name: str
    kind: str


#: In the order the bot lists them.
FOLDERS = (
    Folder("track-image-directory", "Circuit images", "tracks", "track"),
    Folder("team-image-directory", "Team badges", "teams", "team"),
    Folder("flag-directory", "Nationality flags", "flags", "flag"),
    Folder("driver-image-directory", "Driver portraits", "drivers", "driver"),
    Folder("marker-directory", "Markers and result marks", "markers", "marker"),
    Folder("weather-icon-directory", "Weather icons", "weather", "weather"),
    Folder("tyre-directory", "Tyre compounds", "tyres", "tyre"),
    Folder("division-logo-directory", "Division logos", "division-logos", "division_logo"),
)
#: Those step 11 sets to the spec's own folders. Step 13 sets the others.
FIRST_THREE = ("team", "flag", "driver")

ADAM = driver("Adam Archer")
#: The artwork the spec makes, by the class and the name a notice would have it by.
MADE: Mapping[str, frozenset[tuple[str, str]]] = {
    "team": frozenset({("team", "ALP")}), "flag": frozenset({("flag", "United Kingdom")}),
    "driver": frozenset({("driver", str(ADAM.id))}), "track": frozenset({("track", "Silverstone Circuit")}),
    "marker": frozenset(("marker", f"position_change_{way}") for way in ("gained", "lost", "none")),
    "weather": frozenset(("weather", each) for each in OWN["weather"]),
    "tyre": frozenset(("tyre", each) for each in OWN["tyre"]), "division_logo": frozenset(),
}
#: Where a lineup of Division 1 draws them: Alpha Racing's badge, Adam Archer's portrait, and the flags of the two British
#: drivers.
IN_THE_LINEUP = {
    "team": {"team_1_image"}, "driver": {"team_1_driver_1_image"},
    "flag": {"team_1_driver_1_flag", "team_10_driver_1_flag"},
}

PORTRAITS = "/images use-pfp"
FASTEST_LAP = "/images config fastest-lap-colour"
IMPORT = "/images config colour-xml-import"


def drawn_with(images: Collection[str], colour: str = GREEN) -> Looks:
    """A check that the *images* are drawn in *colour*, and no other image is."""
    def check(drawing: Drawing) -> list[str]:
        came = drawing.images_in(colour)
        for each in came:
            drawing.images.get(each)
        return [] if came == set(images) else [f"has in {colour} {sorted(came)}, not {sorted(images)}"]
    return check


def every(ends: str, *, blank: str = "") -> Looks:
    """A check that a picture has images whose ID *ends* like that, and has them all in green, but for those drawn from the
    bot's file called *blank*, which stands where there is nothing to show."""
    def check(drawing: Drawing) -> list[str]:
        there = {id_ for id_ in drawing.middles if id_.endswith(ends) and (not blank or drawing.images[id_] != blank)}
        if not there:
            return [f"has no image {ends}"]
        others = there - drawing.images_in(GREEN)
        return [f"has in another colour than green: {sorted(others)}"] if others else []
    return check


def point(at: tuple[int, int], colour: str, what: str) -> Looks:
    def check(drawing: Drawing) -> list[str]:
        came = drawing.colour_at(*at)
        return [] if came == colour else [f"has its {what} in {came}, not {colour}"]
    return check


def fastest_in(colour: str) -> Looks:
    """A check that one row of a race, and one only, has its fastest lap in *colour*, that of the driver who set it."""
    def check(drawing: Drawing) -> list[str]:
        laps = {
            row: drawing.colours.get(f"row_{row}_fastest_lap") for row in range(1, drawing.rows + 1)
        }
        having = [row for row, came in laps.items() if came == colour]
        if len(having) != 1:
            return [f"has {len(having)} fastest laps in {colour}: {laps}"]
        named = {id_: drawing.words[id_] for id_ in (f"row_{having[0]}_driver_name", "fastest_lap_driver_name")}
        return [] if len(set(named.values())) == 1 else [f"has the wrong lap in {colour}: {named}"]
    return check


def both(*checks: Looks | None) -> Looks:
    return lambda drawing: [fault for each in checks if each is not None for fault in each(drawing)]


class ImageConfig(Changing, Previewing):
    """The spec's parts."""

    # ── What the configuration is by then ─────────────────────────────────

    def folder(self, held: Folder, step: int) -> str:
        """Where *held* is looked for once *step* is over."""
        if step == 14:
            return NOWHERE
        ours = step in (11, 12) and held.kind in FIRST_THREE or step == 13
        return f"{LEAGUE}/e2e/{held.name}" if ours else f"{LEAGUE}/{held.name}"

    def supplied(self, step: int) -> frozenset[tuple[str, str]]:
        """The artwork a picture finds in the league's folders once *step* is over."""
        if step >= 16:
            return MADE["team"]
        return frozenset(each for held in FOLDERS if "/e2e/" in self.folder(held, step) and step != 14 for each in MADE[held.kind])

    def images_of(self, round_: Round, step: int) -> tuple[str, str]:
        if step == 13 and round_.of == (ONE, 1):
            return "united_kingdom", "silverstone_circuit"
        return super().images_of(round_, step)

    def shows_the_calendar(self, division: str, step: int, *, logo: bool = False) -> Looks:
        """A check of a calendar's words, its background, and the images it finds in the league's folders: the first round's
        and, where there is one, the division's *logo*."""
        silverstone = {"round_1_image", "round_1_flag"} if step == 13 and division == ONE else set()
        background = BACKGROUND
        if 20 < step < 27:
            background = PURPLE if division == TWO else DARK_GREEN if step == 24 else NAVY
        return both(
            drawn_with(silverstone | ({"division_logo"} if logo else set())), point(ON_THE_BACKGROUND, background, "background"),
            self.calendar_as(division, step).pictures[0].shows,
        )

    # ── What the steps do again and again ─────────────────────────────────

    async def preview(
        self, step: Step, kind: str, round_: int | None = None, *, division: str = ONE, green: Collection[str] = KINDS,
        beneath: Sequence[str] = (), **looks: Looks,
    ) -> None:
        """Preview *kind*. The rule beneath the heading of each picture is in the green of the league's templates where it is
        drawn from one of those *green*, and in the red of the bot's own otherwise. A picture *looks* right besides, by the
        last word of its label."""
        def check_of(label: str, template: str) -> Looks:
            rule = GREEN if template.replace("_", "-") in green else RED
            more = looks.get(re.split(r"\W+", label.lower())[-1])
            return both(point(ON_THE_RULE, rule, "rule"), more)

        held = previewed(kind, division, round_)
        await self.draw(
            step, kind, division, round_, supplied=self.supplied(step.number), beneath=beneath,
            looks={label: check_of(label, template) for label, (template, _lacks) in held.pictures.items()},
        )

    async def refused(self, step: Step, line: str, reply: str) -> None:
        """Run the command *line*, which is refused with *reply*, whose first line the log names too."""
        await step.command(line)
        what = re.sub(r" [a-z_]+:.*", "", line)
        await step.expect(
            replies=[Said(_lines(reply), goes_on=True)], log=[f"⛔ `{what}` refused for {self.you} — {reply.partition(chr(10))[0].removeprefix('❌ ')}"],
        )

    async def name_template(self, step: Step, kind: str) -> None:
        file = f"{kind.replace('-', '_')}_template.svg"
        await self.setting(
            step, f"/images template {kind} filename:e2e_{file}",
            f"✅ **{KINDS[kind]}** template set to `e2e_{file}`.\n✅ Valid.",
            f"{KINDS[kind]} template: e2e_{file} (was {file})", logged=f"/images template {kind}",
        )

    async def set_folder(self, step: Step, held: Folder, says: str = "✅ Resolves.") -> None:
        """Set *held* to what it is from this step on, which the reply *says* something of."""
        was, now = (self.folder(held, at) for at in (step.number - 1, step.number))
        await self.setting(
            step, f"/images config {held.command} directory:{now}",
            f"✅ **{held.label}** set to `{now}`.\n{says}\nSearched: `{self.checkout}/{now}`",
            f"{held.label}: {now} (was {was})", logged=f"/images config {held.command}",
        )

    @property
    def checkout(self) -> str:
        return str(self.run.folder.bot.resolve())

    def on_host(self, number: int) -> None:
        """Run the commands that step *number* of the spec has for the bot host, in a new shell in the bot's folder."""
        text = SPEC.read_text(encoding="utf-8")
        here = re.split(r"^\d+\. ", text.partition(f"\n{number}. ")[2], maxsplit=1, flags=re.MULTILINE)[0]
        blocks = [each for each in re.findall(r"^ *```\n(.*?)^ *```$", here, re.DOTALL | re.MULTILINE) if each.lstrip()[0] == "("]
        if len(blocks) != 1:
            raise ValueError(f"Step {number} of {SPEC.name} has {len(blocks)} blocks of commands for the host, not one")
        home = self.run.folder.path / "home"
        home.mkdir(exist_ok=True)
        done = subprocess.run(
            ["bash"], input=blocks[0], cwd=self.run.folder.bot, env={"PATH": "/usr/bin:/bin", "HOME": str(home)},
            capture_output=True, text=True, check=False,
        )
        if done.returncode or done.stderr:
            raise ValueError(f"The commands of step {number} for the host ended with {done.returncode}: {done.stderr}")

    async def by_the_host(self, step: Step) -> None:
        async def run() -> None:
            self.on_host(step.number)
        await step.by_hand("run the step's commands on the bot host", run())

    def files(self, folder: str = "") -> list[str]:
        """The files the spec has put beneath the *folder* of its own."""
        at = self.run.folder.bot / LEAGUE / "e2e" / folder
        return sorted(str(each.relative_to(at)) for each in at.rglob("*") if each.is_file())

    # ── Part A — The base, a picture to compare against, and the files ────

    async def part_a(self) -> None:
        async with self.spec.step(1) as step:
            await begin(self, step)
        async with self.spec.step(2) as step:
            await self.preview(step, "calendar", green=(), calendar=self.shows_the_calendar(ONE, step.number))

        async with self.spec.step(3) as step:
            await self.by_the_host(step)
            shipped = [f"{kind.replace('-', '_')}_template.svg" for kind in KINDS]
            wanted = sorted([*shipped, *(f"e2e_{each}" for each in shipped), "e2e_broken.svg", "e2e_blank.svg"])
            step.check(self.files("templates") == wanted, f"The template folder holds {self.files('templates')}")
            made = self.run.folder.bot / TEMPLATES
            for kind in KINDS:
                name = f"{kind.replace('-', '_')}_template.svg"
                own, ours = ((made / each).read_text(encoding="utf-8") for each in (name, f"e2e_{name}"))
                step.check(
                    own == (self.spec.templates / name).read_text(encoding="utf-8") and ours.count(GREEN) == 1,
                    f"{name} is no plain copy, or e2e_{name} has not one green rule",
                )
            step.check(
                sum("division_logo" in line for line in (made / "e2e_calendar_template.svg").read_text().splitlines()) == 1,
                "e2e_calendar_template.svg has not one box for the logo",
            )
        async with self.spec.step(4) as step:
            await self.by_the_host(step)
            artwork = [each for each in self.files() if not each.startswith("templates/")]
            step.check(len(artwork) == 21, f"The artwork folders hold {len(artwork)} files: {artwork}")

    # ── Part B — The templates ────────────────────────────────────────────

    async def part_b(self) -> None:
        async with self.spec.step(5) as step:
            nowhere = f"{LEAGUE}/no-such-folder"
            await self.refused(step, f"/images config template-directory directory:{nowhere}", "\n".join([
                f"❌ **Template directory** was **not** changed — `{nowhere}` does not hold every template the bot needs for the "
                "outputs you have switched on.", "The previously configured folder is still in force.", "",
                *(f"  ↳ **{label}**: the folder your drawings live in can't be found. Point the bot at the right folder with "
                  "`/images config template-directory`." for label in KINDS.values()),
                "", f"Searched: `{self.checkout}/{nowhere}`",
            ]))
        async with self.spec.step(6) as step:
            await self.setting(
                step, f"/images config template-directory directory:{TEMPLATES}",
                f"✅ **Template directory** set to `{TEMPLATES}`.\n"
                "✅ Every drawing the outputs you have switched on need is present and valid.\n"
                f"Searched: `{self.checkout}/{TEMPLATES}`",
                f"Template directory: {TEMPLATES} (was resources/defaults/templates)",
                logged="/images config template-directory",
            )
            await self.preview(step, "calendar", green=(), calendar=self.shows_the_calendar(ONE, step.number))

        async with self.spec.step(7) as step:
            await self.name_template(step, "calendar")
            await self.preview(step, "calendar", calendar=self.shows_the_calendar(ONE, step.number))
        async with self.spec.step(8) as step:
            await self.refused(
                step, "/images template calendar filename:e2e_broken.svg",
                "❌ **Calendar** template was **not** changed — not a valid SVG file — an opening tag and its closing tag do not "
                "match at line 1\nThe previously configured filename is still in force.",
            )

        async with self.spec.step(9) as step:
            await self.refused(
                step, "/images template results-race filename:results_qualifying_template.svg",
                "❌ **Results — race** template was **not** changed — it declares `row_10_best_lap`, `row_10_gap`, `row_10_tyre`, "
                "`row_11_best_lap`, `row_11_gap`, `row_11_tyre`, `row_12_best_lap`, `row_12_gap`, and 58 more, which belong to "
                "the **Results — qualifying** template. This looks like the wrong file for this slot.\n"
                "The previously configured filename is still in force.",
            )
            green = ["calendar"]
            for named, (kind, round_) in PREVIEWED:
                await self.name_template(step, named)
                green.append(named)
                await self.preview(step, kind, round_, green=green)
        async with self.spec.step(10) as step:
            await step.command("/images config view")
            await step.expect(replies=[Said(_lines(self.view(step.number)), goes_on=True)])

    def view(self, step: int) -> str:
        """The whole configuration as the bot tells it, up to step 14."""
        def told(held: Folder) -> str:
            path = self.folder(held, step)
            if path != NOWHERE:
                return f"  ✅ {held.label}: `{path}`"
            return (f"  ⚠️ {held.label}: `{path}` — this folder can't be found. Point the bot at the right folder with "
                    f"`/images config {held.command}`.")

        return "\n".join([
            "**Image module configuration**", "", "Rasteriser: ✅ Inkscape found", "", "**Templates**",
            f"  Directory: `{TEMPLATES}`",
            *(f"  ✅ {label}: `e2e_{kind.replace('-', '_')}_template.svg`" for kind, label in KINDS.items()), "",
            "  _Checked to layer 3 (Resolution, Catalogue conformance, Bounds declaration). Not yet checked: 4 Trial render._",
            "", "**Asset directories**", *(told(each) for each in FOLDERS), "", "**Presentation**", "  Time zone: `UTC`",
            "  Clock: 24-hour (14:30)", "  Date format: Sun 14 Jun 2026", "  Fastest-lap colour: `#A020F0`",
            "  ❌ Driver portraits from Discord: disabled", "  Nationality switch: `on`", "", "**Per-tier colours**",
            "  Enabled: `off`", "  No tier has a colour set.", "", "**Output aspects**", *(f"  ✅ {each}" for each in (
                "Calendar", "Lineup", "Session results", "Standings", "Attendance sheet", "Check-in call", "Weather forecasts",
                "Verdicts", "Verdict banner",
            )),
        ])

    # ── Part C — The asset folders ────────────────────────────────────────

    async def part_c(self) -> None:
        ours = set().union(*IN_THE_LINEUP.values())
        badges = {f"team_{number}_image" for number in range(2, len(TEAMS) + 1)} | {"reserve_image"}
        async with self.spec.step(11) as step:
            for held in FOLDERS:
                if held.kind in FIRST_THREE:
                    await self.set_folder(step, held)
            await self.preview(step, "lineup", lineup=self.shows_the_lineup(step.number, ours))
        async with self.spec.step(12) as step:
            await self.by_the_host(step)
            await self.preview(
                step, "lineup", lineup=both(drawn_with(badges, MAGENTA), self.shows_the_lineup(step.number, ours)),
            )
        async with self.spec.step(13) as step:
            for held in FOLDERS:
                if held.kind not in FIRST_THREE:
                    await self.set_folder(step, held)
            await self.preview(step, "calendar", calendar=self.shows_the_calendar(ONE, step.number, logo=True))
            await self.preview(step, "calendar", division=TWO, calendar=self.shows_the_calendar(TWO, step.number))
            markers = every("_position_change_marker")
            await self.preview(step, "standings", 2, drivers=markers, constructors=markers)
            await self.preview(step, "weather-p2", 1, **{"2": every("_icon")})
            await self.preview(step, "results", 1, qualifying=every("_tyre", blank="fallback"))

        async with self.spec.step(14) as step:
            for held in FOLDERS:
                await self.set_folder(step, held, "⚠️ Nothing is there yet — files placed there later will be picked up.")
            await self.preview(step, "lineup", lineup=self.shows_the_lineup(step.number, ()), beneath=[
                "", "⚠️ **Asset directories** — these did not resolve as configured:",
                *(f"  ↳ `{kind}`: `{NOWHERE}` — the configured directory does not exist" for kind in sorted(
                    held.kind for held in FOLDERS
                )),
            ])
            await step.command("/images config view")
            await step.expect(replies=[Said(_lines(self.view(step.number)), goes_on=True)])

        async with self.spec.step(15) as step:
            for held in FOLDERS:
                await self.set_folder(step, held)
            await self.preview(step, "lineup", lineup=both(
                drawn_with((), MAGENTA), self.shows_the_lineup(step.number, ()),
            ))
            await self.preview(step, "calendar", calendar=self.shows_the_calendar(ONE, step.number))
        async with self.spec.step(16) as step:
            await self.by_the_host(step)
            await self.preview(step, "lineup", lineup=self.shows_the_lineup(step.number, IN_THE_LINEUP["team"]))

    def shows_the_lineup(self, step: int, ours: Collection[str]) -> Looks:
        """A check of the words of Division 1's lineup, and that the images *ours* alone are the spec's own."""
        return both(drawn_with(ours), self.lineup(ONE, step).pictures[0].shows)

    # ── Part D — An output off and on, and the fastest-lap colour ─────────

    async def part_d(self) -> None:
        channels = {division: f"d{tier}-calendar" for tier, division in enumerate(DIVISIONS, start=1)}
        async with self.spec.step(17) as step:
            again = "The calendars already up are being posted again."
            before = [each for channel in channels.values() for each in self.standing(channel)]
            await step.command("/images config toggle aspect:Calendar")
            seen = await step.expect(
                replies=[f"❌ **Calendar** image output **disabled**. Posting stays as text.\n{again}"], deleted=before,
                posts={channel: [calendar_text(CALENDAR[division])] for division, channel in channels.items()},
                log=[self.success("/images config toggle", "Calendar image output: disabled (was enabled)")],
            )
            texts = [each for came in seen.posts.values() for each in came]
            step.check_deleted_after(before[:1], seen.posts.get(channels[ONE], []))
            step.check_deleted_after(before[1:], seen.posts.get(channels[TWO], []))

            await step.command("/images config toggle aspect:Calendar")
            drawn = await self.pictures_told(
                step, f"✅ **Calendar** image output **enabled**.\n{again}",
                [self.calendar_notices(division, step.number) for division in DIVISIONS],
                f"{self.you} | Drawing the standing pictures again", deleted=texts, posts={
                    channel: [self.posted_calendar(division, step.number)] for division, channel in channels.items()
                },
                log=[self.success("/images config toggle", "Calendar image output: enabled (was disabled)")],
            )
            for channel in channels.values():
                step.check_deleted_after(seen.posts.get(channel, []), drawn.posts.get(channel, []))

        async with self.spec.step(18) as step:
            await self.refused(
                step, f"{FASTEST_LAP} colour:purple",
                "❌ `purple` is not a valid colour. Give a `#` followed by exactly six hexadecimal digits, for example "
                "`#A020F0`.\nThe stored colour is unchanged.",
            )
            await self.set_fastest(step, "#00ff00", "#A020F0", "Contrast against the background behind the fastest lap "
                                   "(`#14171C`): **13.09:1**")
            await self.preview(step, "results", 1, race=fastest_in("#00FF00"))
        async with self.spec.step(19) as step:
            await self.set_fastest(
                step, "#202020", "#00FF00", "Contrast against the background behind the fastest lap (`#14171C`): **1.10:1**\n"
                "⚠️ That is below 4.5:1, the threshold at which text of this size stays legible. The colour is stored all the "
                "same — it is your league's to choose.",
            )

    def posted_calendar(self, division: str, step: int) -> Said:
        """The calendar of *division* as it is posted, on the league's own template."""
        said = self.calendar_as(division, step)
        return replace(said, pictures=(replace(
            said.pictures[0], shows=both(point(ON_THE_RULE, GREEN, "rule"), self.shows_the_calendar(division, step)),
        ),))

    async def set_fastest(self, step: Step, colour: str, was: str, contrast: str) -> None:
        now = colour.upper()
        await self.setting(
            step, f"{FASTEST_LAP} colour:{colour}", f"✅ Fastest-lap colour set to `{now}`.\n{contrast}",
            f"Fastest-lap colour: {now} (was {was})", logged=FASTEST_LAP,
        )

    # ── Part E — Per-tier colours ─────────────────────────────────────────

    async def calendars(self, step: Step, *divisions: str) -> None:
        for division in divisions:
            await self.preview(
                step, "calendar", division=division, calendar=self.shows_the_calendar(division, step.number),
            )

    async def part_e(self) -> None:
        toggle = "/images config per-tier-colour-toggle"
        async with self.spec.step(20) as step:
            await self.setting(
                step, f"{toggle} enable:True", "\n".join([
                    "✅ Per-tier colours are now **on**.", "", "⚠️ These are wanted before your graphics will draw:",
                    *(f"- the calendar template — `accent` is not set for **{division}**" for division in DIVISIONS),
                ]), "Per-tier colours: on (was off)", logged=toggle,
            )
        async with self.spec.step(21) as step:
            await self.setting(
                step, f"/images config per-tier-set-colour division:{ONE} slot:accent colour:{NAVY}",
                f"✅ **{ONE}** — `accent` set to `{NAVY}`.", f"Tier colour: {ONE} / accent = {NAVY} (was not set)",
                logged="/images config per-tier-set-colour",
            )
        async with self.spec.step(22) as step:
            bulk = "/images config per-tier-bulk-colour"
            await step.fill_in(await step.command(f"{bulk} division:{TWO}"), "Set one tier's colours", {
                "One `slot colour` per line": f"# Division 2's palette\naccent {PURPLE}",
            })
            await step.expect(
                replies=[f"✅ **{TWO}** — 1 colour(s) set.\n- `accent` = `{PURPLE}`"],
                log=[self.success(bulk, f"Tier colours: {TWO}", f"accent = {PURPLE} (was not set)")],
            )
        async with self.spec.step(23) as step:
            await self.calendars(step, ONE, TWO)

        async with self.spec.step(24) as step:
            twice = f"`{TWO}`: `accent` is given twice, as #4E342E and #000000."
            nameless = "`---` is not a division name the bot can store colours under."
            await step.fill_in(await step.command(IMPORT), "Import tier colours", {"XML payload": "\n".join([
                "<palettes>",
                f'  <division name="{ONE}"><colour slot="accent">{DARK_GREEN}</colour></division>',
                f'  <division name="{TWO}"><colour slot="accent">#4E342E</colour><colour slot="accent">#000000</colour></division>',
                '  <division name="---"><colour slot="accent">#000000</colour></division>', "</palettes>",
            ])})
            await step.expect(
                replies=[f"✅ Imported 1 colour(s) across 1 tier(s).\n- **{ONE}** — 1 colour(s)\n"
                         f"⚠️ 2 block(s) were not imported:\n- {twice}\n- {nameless}"],
                log=[self.success(
                    IMPORT, f"{ONE}:", f"  accent = {DARK_GREEN} (was {NAVY})", "passed over:", f"  {twice}", f"  {nameless}",
                )],
            )
            await self.calendars(step, ONE, TWO)
        async with self.spec.step(25) as step:
            palette = "\n".join([
                "<palettes>", *(f'  <division name="{division}"><colour slot="accent">{colour}</colour></division>'
                                for division, colour in ((ONE, NAVY), (TWO, PURPLE))), "</palettes>", "",
            ])
            file = Upload("e2e-palette.xml", "application/xml", palette.encode())
            await step.command(f"{IMPORT} file:{file.filename}", files=[file])
            await step.expect(
                replies=["✅ Imported 2 colour(s) across 2 tier(s) (1 changed, 1 already held).\n"
                         f"- **{ONE}** — 1 colour(s)\n- **{TWO}** — 1 colour(s)"],
                log=[self.success(
                    IMPORT, f"{ONE}:", f"  accent = {NAVY} (was {DARK_GREEN})", f"{TWO}:", f"  accent = {PURPLE}",
                )],
            )

        async with self.spec.step(26) as step:
            await self.set_fastest(
                step, "#00E676", "#202020", "Contrast against the background behind the fastest lap (`#14171C`) is the same for "
                "every division: **10.76:1**",
            )
            await self.preview(step, "results", 1, race=fastest_in("#00E676"))
        async with self.spec.step(27) as step:
            await self.setting(
                step, f"{toggle} enable:False",
                "✅ Per-tier colours are now **off**.\nYour templates draw the colours they were authored in, and nothing is "
                "validated while this is off.", "Per-tier colours: off (was on)", logged=toggle,
            )
            await self.calendars(step, ONE)

    # ── Parts F and G — The drivers' portraits, and the host's folders ────

    async def ask_for_daily(self, step: Step, at: str) -> list[object]:
        """Ask for the daily update *at* that time, which brings a question. Gives the question."""
        form = await step.command(f"{PORTRAITS} daily-toggle")
        held = [field.get("value") for field in form.fields]
        step.check(held == ["03:00"], f"The form opens with {held}, not with 03:00")
        await step.fill_in(form, "Daily portrait updates", {"Time of day in UTC": at})
        seen = await step.expect(replies=[Said(
            "Daily driver-portrait updates will run at **03:00 UTC**.\n"
            "The bot runs on UTC, so this is not your local time unless you are on it.\n"
            "Press **⏰ Enable daily updates** to turn them on.", buttons=("⏰ Enable daily updates", "Keep it"),
        )])
        return list(seen.replies)

    async def part_f(self) -> None:
        async with self.spec.step(28) as step:
            await self.setting(
                step, f"{PORTRAITS} toggle", "✅ **Discord profile pictures** enabled.",
                "Discord profile pictures: enabled (was disabled)", logged=f"{PORTRAITS} toggle",
            )
        async with self.spec.step(29) as step:
            daily = f"{PORTRAITS} daily-toggle"
            [question] = await self.ask_for_daily(step, "03:00")
            again = f"Run `{daily}` again if it is still needed."
            await step.expect(
                within=WAITED, changed=[(question, f"⏱️ This confirmation lapsed. Nothing was done from it. {again}")],
                log=[f"⌛ `{daily}` lapsed unconfirmed (started by {self.you})\n  Nothing was done from this confirmation. {again}"],
            )
            [question] = await self.ask_for_daily(step, "3am")
            await self.confirm_it(
                step, question, "⏰ Enable daily updates",
                "✅ **Daily driver-portrait updates** enabled, running at **03:00 UTC** each day.",
                log=[self.success(daily, "Time of day: 03:00 UTC (was off)")],
            )
        async with self.spec.step(30) as step:
            await self.setting(
                step, f"{PORTRAITS} prerender-toggle", "❌ **Pre-render portrait updates** disabled.",
                "Pre-render portrait updates: disabled (was enabled)", logged=f"{PORTRAITS} prerender-toggle",
            )
            await step.command("/images config view")
            await step.expect(replies=[Said(_holds(
                "  ✅ Driver portraits from Discord: enabled — updated daily at 03:00 UTC\n  Nationality switch: `on`",
            ), goes_on=True)])

        async with self.spec.step(31) as step:
            await self.by_the_host(step)
            league = self.run.folder.bot / LEAGUE
            step.check(not (league / "e2e").exists(), "The spec's own folder is still there")
            left = sorted(each.name for each in (league / "teams").iterdir())
            step.check(left == [".gitkeep"], f"The league's team folder holds {left}, and held nothing before step 16")


def _lines(wanted: str) -> Callable[[str], list[str]]:
    """A check that a text has the lines of *wanted*. One that comes in several messages may be divided at an empty line,
    which then goes, so those are not looked at."""
    def check(text: str) -> list[str]:
        came, lines = ([line for line in each.split("\n") if line] for each in (text, wanted))
        wrong = [f"has the line {here!r} where {want!r} was to stand" for here, want in zip(came, lines, strict=False) if here != want]
        return wrong or ([] if len(came) == len(lines) else [f"has {len(came)} lines, not {len(lines)}"])
    return check


def _holds(part: str) -> Callable[[str], list[str]]:
    return lambda text: [] if part in text else [f"has nothing of {part!r}"]


#: The spec's parts, in order, by the step each ends with.
PARTS = (
    (4, ImageConfig.part_a), (10, ImageConfig.part_b), (16, ImageConfig.part_c), (19, ImageConfig.part_d),
    (27, ImageConfig.part_e), (LAST, ImageConfig.part_f),
)


async def script(run: Run) -> None:
    played = ImageConfig(run, NAME, LAST, Story())
    for number in ON_HOST:
        # A checkpoint keeps the bot's data alone, and not what the steps before it put on the host.
        if number <= (run.after or 0):
            played.on_host(number)
    await play(played, PARTS)
