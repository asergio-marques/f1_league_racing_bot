"""What a season does again and again, for the scripts that race one: a step of `/test-mode advance`, a forecast, a
check-in, a results paste, a review and what each brings about, as `tests/e2e/08-full-season.md` tells of them.

**Everything is told from the step's own number.** Which rounds there are, who sits where and who has answered what
follows from what the script says happens in its season (`story.Story`) and the step under way. What a step replaces is
found where it stands on the server. So a script remembers nothing from one part to the next, and can go on from a
checkpoint.
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from itertools import zip_longest
from typing import Any

from ..fake_discord.interactions import Interaction
from ..fake_discord.messages import Message
from ..notices import Lacking, Notices, all_of, not_as_logged
from ..pictures import Drawing, drawing_of
from ..run import Run
from ..steps import Expected, Picture, Said, Seen, Step, Text, deleted, edited, entries_of, in_code, posted, removed
from ..tester import CannotDo
from .fixture import DIVISIONS, DRIVERS, NEWCOMERS, RESERVE, TEAMS, Driver, Team, badges, flags, full_name
from .league import League, last_of, picture
from .season_results import (
    NONE, OUT, Classified, Standing, championship, holder_of_the_fastest_lap, is_race, results,
)
from .story import Decided, Of, Round, Story

#: What a driver answers a check-in call with: how the call marks it, and what a reply calls it.
MARKS = {"accept": "(✅)", "tentative": "(❓)", "decline": "(❌)", None: "()"}
WORDS = {"accept": "accepted", "tentative": "tentative", "decline": "declined"}

OPENING = "Opening Classification"
PROVISIONAL, POST_RACE, FINAL = "Provisional Results", "Post-Race Penalty Results", "Final Results"

CONFIGURATION_QUESTION = "🔧 Select the points configuration for this session:"
CONFIGURATIONS = ("Half Points", "Standard")
UPDATING = "🎨 Updating results and standings — one moment."


def driver(name: str) -> Driver:
    return next(each for each in (*DRIVERS, *NEWCOMERS) if each.name == name)


def _ids(names: Iterable[str]) -> tuple[str, ...]:
    return tuple(str(driver(name).id) for name in names)


def named(name: str) -> str:
    """The driver called *name* as a reply or a post names one: by mention, and by the name the league knows."""
    return f"<@{driver(name).id}> ({name})"


def calendar_text(rounds: Sequence[Round]) -> str:
    """The calendar of a division as text, each round called off struck through."""
    lines = [f"Round {each.number}: {each.track.name} — <t:{each.start.timestamp():.0f}:F>" for each in rounds]
    return "\n".join([f"📅 **{rounds[0].division} — Race Calendar**", *(
        f"~~{line}~~ — Cancelled" if each.called_off else line for line, each in zip(lines, rounds, strict=True)
    )])


# ── What a picture shows ──────────────────────────────────────────────────

def in_utc(moment: datetime) -> tuple[str, str]:
    """The date and the time of *moment* as a picture has them until the league chooses otherwise."""
    return f"{moment:%a %d %b %Y}", f"{moment:%H:%M} UTC"


type Shows = Callable[[Drawing], list[str]]


def shows(expected: Mapping[str, Text], *more: Shows) -> Shows:
    """A check that a picture's drawing holds the words *expected*, by the ID of each, passes the checks *more*, and
    shows nothing that none of them has looked at."""
    def check(drawing: Drawing) -> list[str]:
        wrong = [
            f"shows {drawing.words.get(id_)!r} as its {id_}, not {wanted if isinstance(wanted, str) else wanted!r}"
            for id_, wanted in expected.items() if not _is(wanted, drawing.words.get(id_))
        ]
        wrong += [fault for each in more for fault in each(drawing)]
        return wrong + [f"shows what no check asks for, {each}" for each in drawing.unasked()]
    return check


def _is(wanted: Text, came: str | None) -> bool:
    if came is None:
        return False
    if isinstance(wanted, str):
        return came == wanted
    return wanted.fullmatch(came) is not None if isinstance(wanted, re.Pattern) else not wanted(came)


def has_rows(rows: Sequence[Mapping[str, str]], *, and_more: bool = False) -> Shows:
    """A check that a picture's table has *rows*, each with those words by the end of their IDs, and no other, or,
    where the spec gives only the first of them, any *more*."""
    def check(drawing: Drawing) -> list[str]:
        wrong = [] if and_more or drawing.rows == len(rows) else [f"has {drawing.rows} rows, not {len(rows)}"]
        for number, row in enumerate(rows, start=1):
            came = {column: drawing.words.get(f"row_{number}_{column}") for column in row}
            if came != dict(row):
                wrong.append(f"has in row {number} {came}, not {dict(row)}")
        return wrong
    return check



@dataclass(frozen=True)
class Sanction:
    """What reaching an attendance limit brings: what the card says that tells of it, and what the log does."""

    driver: str
    says: str
    why: str
    told: str
    logged: str


class Season(League):
    """The league of the Fixture as it races its season."""

    def __init__(self, run: Run, name: str, last: int, story: Story) -> None:
        super().__init__(run, name, last)
        self.story = story
        #: Between which times each step gave its answers to a check-in, for a later step of the same part.
        self.answered: dict[int, tuple[float, float]] = {}
        #: The calculation of each forecast of this run, by its round and phase, for the phases after it.
        self.calculated: dict[tuple[str, int, int], dict[str, Any]] = {}

    def not_as_left(self, last: int) -> list[str]:
        """What the server's channels hold otherwise than the spec leaves them with once step *last*, the last of a part,
        is over. A spec that says nothing of it checks nothing."""
        return []

    def written(self, moment: datetime, step: int) -> tuple[str, str]:
        """The date and the time of *moment* as a picture has them once *step* is over."""
        return in_utc(moment)

    # ── Who sits where, and who answered what ─────────────────────────────

    def seats(self, division: str, step: int) -> dict[str, str | None]:
        """Who sits where in *division* once *step* is over (`Story.seats`)."""
        return self.story.seats(division, step)

    def teams(self, step: int) -> Sequence[Team]:
        """The teams once *step* is over, as the bot lists them: Reserve last, where the league runs reserves."""
        return (*TEAMS, RESERVE)

    def called(self, seat: str | None, step: int) -> str:
        """The full name of the team *seat* is in, by its shorthand, once *step* is over."""
        return next((team.name for team in self.teams(step) if team.shorthand == seat), "Unseated")

    def flags_of(self, names: Iterable[str], step: int) -> Lacking:
        """The flags of the drivers *names*, whose nationality the league knows, once *step* is over."""
        return flags(driver(name) for name in names)

    def answers(self, round_: Round, step: int) -> dict[str, str]:
        """What each driver last answered the call of *round_*, once *step* is over."""
        held: dict[str, str] = {}
        for at, where, paste in self.story.answers:
            if at <= step and where == round_.of:
                held |= dict(answers_of(paste))
        return held

    def roster(self, round_: Round, step: int, *, seated_at: int | None = None) -> list[str]:
        """The lines of the call's roster once *step* is over, those called being who sat at *seated_at*, or now."""
        seats = self.seats(round_.division, step if seated_at is None else seated_at)
        answers = self.answers(round_, step)
        lines = []
        for team in self.teams(step):
            lines.append(f"**{'*(Reserve)* ' if team is RESERVE else ''}{team.name}**")
            lines += [
                f"  {named(name)} {MARKS[answers.get(name)]}" for name, seat in seats.items() if seat == team.shorthand
            ] or ["  *(no drivers)*"]
        return lines

    def in_seats(self, team: Team, division: str, step: int) -> list[str]:
        """Who is in each seat of *team* in *division* once *step* is over, with "" for a seat left free before a taken one."""
        return [name for name, seat in self.seats(division, step).items() if seat == team.shorthand]

    def lineup(self, division: str, step: int) -> Said:
        """The lineup of *division* once *step* is over, as a picture."""
        seats = self.seats(division, step)
        words = {
            "division_name": division, "division_tier": str(DIVISIONS.index(division) + 1), "season_number": "1",
        }
        for number, team in enumerate(self.teams(step), start=1):
            if team is RESERVE:
                words["reserve_name"] = team.name
                continue
            held = self.in_seats(team, division, step)
            words[f"team_{number}_name"] = team.name
            words |= {f"team_{number}_driver_{at + 1}_name": held[at] if at < len(held) else "" for at in range(2)}
        reserves = [name for name, seat in seats.items() if seat == RESERVE.shorthand]
        words |= {f"reserve_driver_{at}_name": name for at, name in enumerate(reserves, start=1)}

        def check(drawing: Drawing) -> list[str]:
            more = drawing.words.get(f"reserve_driver_{len(reserves) + 1}_name", "")
            return [f"shows {more} in Reserve besides"] if more else []

        return Said("", pictures=(replace(picture("lineup", division), shows=shows(words, check)),))

    def lineup_notices(self, division: str, step: int) -> Notices:
        return Notices({f"lineup — {division}": self.in_a_lineup(division, step)})

    def in_a_lineup(self, division: str, step: int) -> Lacking:
        """What the lineup of *division* has no artwork for once *step* is over."""
        seated = [name for name, seat in self.seats(division, step).items() if seat is not None]
        return badges(team.shorthand for team in self.teams(step)) + self.flags_of(seated, step) + Counter(
            ("driver", str(driver(name).id)) for name in seated
        )

    def images_of(self, round_: Round, step: int) -> tuple[str, str]:
        """The names of the files a calendar draws the flag and the circuit of *round_* from once *step* is over: the bot's
        own, as a run has none of a league's."""
        name = "mystery" if round_.is_mystery else "fallback"
        return name, name

    def calendar_as(self, division: str, step: int) -> Said:
        """The calendar of *division* once *step* is over, as a picture."""
        rounds = self.story.rounds_of(division, step)
        words: dict[str, Text] = {
            "division_name": division, "division_tier": str(rounds[0].tier), "season_number": "1",
        }
        for each in rounds:
            date, time_ = self.written(each.start, step)
            words |= {f"round_{each.number}_{what}": held for what, held in (
                ("number", str(each.number)), ("format", "" if each.format == "Normal" else each.format),
                ("date", date), ("race_name", each.grand_prix), ("track_name", each.track.name),
                ("country_name", each.track.country), ("time", time_),
            )}

        def check(drawing: Drawing) -> list[str]:
            wrong = []
            for each in rounds:
                want = self.images_of(each, step)
                came = tuple(drawing.images.get(f"round_{each.number}_{what}") for what in ("flag", "image"))
                if came != want:
                    wrong.append(f"has {came} for the flag and the drawing of round {each.number}, not {want}")
                if drawing.veiled(each.number) != each.called_off:
                    wrong.append(f"has round {each.number} {'not ' if each.called_off else ''}covered as called off")
            return wrong
        return Said("", pictures=(replace(picture("calendar", division), shows=shows(words, check)),))

    def calendar_notices(self, division: str, step: int) -> Notices:
        rounds = self.story.rounds_of(division, step)
        return Notices({f"calendar — Season 1 {division}": (
            self.story.flags(division, step) + Counter(("track", each.track.name) for each in rounds)
        )})

    def opening_sheet(self, division: str, step: int) -> tuple[Said, Notices]:
        """The attendance sheet of *division* before any of its rounds is raced, and the notices of it."""
        seats = {name: seat for name, seat in self.seats(division, step).items() if seat != RESERVE.shorthand}
        rounds = self.story.rounds_of(division, step)
        lines = [{
            "driver_name": name, "team_name": self.called(seat, step), "points": "0", "sanction": "",
            **{f"round_{each.number}_points": "" for each in rounds},
        } for name, seat in seats.items()]
        said = Said("", pictures=(self.picture_of(
            "attendance", rounds[0], {"classification_label": OPENING}, has_rows(lines),
            lambda drawing: _heads_of_the_rounds(drawing, rounds), division_only=True,
        ),))
        return said, Notices({f"Season 1 {division} — attendance, {OPENING}": self._in_a_table(division, step, seats)})

    def opening_standings(self, division: str, step: int) -> tuple[list[Said], Notices]:
        """The drivers' and the teams' standings of *division* before any of its rounds is raced, and their notices."""
        seats = {name: seat for name, seat in self.seats(division, step).items() if seat != RESERVE.shorthand}
        rounds = self.story.rounds_of(division, step)
        said, lacking = [], {}
        for teams in (False, True):
            what = "constructors" if teams else "drivers"
            racing = [team for team in self.teams(step) if team is not RESERVE]
            named_as = [{"team_name": team.name} for team in racing] if teams else [
                {"driver_name": name, "team_name": self.called(seat, step)} for name, seat in seats.items()
            ]
            lines = [{
                "position": str(place), "points": "0", "gap_to_leader": "", "previous_position": "", **each,
            } for place, each in enumerate(named_as, start=1)]
            said.append(Said("", pictures=(self.picture_of(
                f"standings_{what}", rounds[0], {"result_status": "", "classification_label": OPENING}, has_rows(lines),
                lambda drawing: _heads_of_the_rounds(drawing, rounds), division_only=True,
            ),)))
            lacking[f"Season 1 {division} — {OPENING} — {what} standings"] = (
                badges(team.shorthand for team in racing) + self.story.flags(division, step) if teams
                else self._in_a_table(division, step, seats)
            )
        return said, Notices(lacking)

    def _in_a_table(self, division: str, step: int, seats: Mapping[str, str | None]) -> Lacking:
        """What a table of the drivers of *seats* has no artwork for."""
        return self.flags_of(seats, step) + badges(seat for seat in seats.values() if seat) + (
            self.story.flags(division, step)
        )

    # ── What stands on the server ─────────────────────────────────────────

    def standing(self, channel: str) -> list[Message]:
        """The messages that stand in *channel*, by its name, in order, those only one member sees left out."""
        where = self.tester.find_channel(channel).id
        return [
            each for each in self.run.discord.state.messages.values() if each.channel_id == where and not each.private
        ]

    def drawn(self, channel: str, *files: str) -> list[Message]:
        """The messages standing in *channel* that carry a picture whose name holds any of *files*."""
        return [
            each for each in self.standing(channel)
            if any(file in attachment.filename for attachment in each.attachments for file in files)
        ]

    def one(self, messages: Sequence[Message], what: str) -> Message:
        """The only one of *messages*, *what* being looked for."""
        if len(messages) != 1:
            raise CannotDo(f"There are {len(messages)} of {what} where one was to stand")
        return messages[0]

    def call(self, round_: Round) -> Message:
        """The check-in call that stands in the division's channel."""
        return self.one([each for each in self.standing(round_.here("rsvp")) if each.embeds], "the check-in call")

    def review(self, round_: Round, channel: str | None = None) -> Message:
        """The review that stands in the round's channel, by the heading either of its two stages has."""
        where = channel or round_.results_channel()
        return self.one([
            each for each in self.standing(where) if re.match(r"🏁 \*\*Penalty Review|⚖️ \*\*Appeals Review", each.content)
        ], "the review")

    # ── Pictures ──────────────────────────────────────────────────────────

    def picture_of(
        self, template: str, round_: Round, words: Mapping[str, Text], *more: Shows, file: str = "",
        division_only: bool = False,
    ) -> Picture:
        """The picture drawn from *template* for *round_*, or for its division, that shows the *words* and passes *more*.
        *file* is what it is of, where its file is named after neither its template nor the usual word for it."""
        plain = picture(template, round_.division, None if division_only else round_.number)
        name = plain.filename if not file else f"season1_division{round_.tier}_round{round_.number}_{file}.png"
        return Picture(template, name, shows({
            "division_name": round_.division, "division_tier": str(round_.tier), "season_number": "1", **words,
        }, *more, *([] if division_only else [_of_the_track(round_)])))

    # ── Advancing ─────────────────────────────────────────────────────────

    async def advance(
        self, step: Step, reply: str, *beneath: str, drawn: Notices | None = None, caused: str = "",
        log: Sequence[Text] = (), **expected: Any,
    ) -> Seen:
        """Run the one next step of the season, which answers *reply* and is logged with the lines *beneath*. Where it
        posts a picture, the reply gains the notices *drawn*, and the log an entry of them, for the change *caused*."""
        await step.command("/test-mode advance")
        said: Text | Said = reply if drawn is None else Said(drawn.after(reply), goes_on=True)
        entries = [] if drawn is None else [drawn.entry(f"the bot | {caused}")]
        seen = await step.expect(
            replies=[said], log=[self.success("/test-mode advance", *beneath), *log, *entries],
            log_in_any_order=True, **expected,
        )
        if not log:
            # What a forecast was worked out from comes before the advance's own entry or after it.
            first = entries_of(seen.log)[0][1] if seen.log else ""
            step.check(" | /test-mode advance | " in first, "The first entry of the log is not the advance's own")
        if drawn is not None:
            step.wrong += not_as_logged(self.run.discord.state, seen.replies, seen.log)
        return seen

    async def forecast(self, step: Step, round_: Round, phase: int, *, invalidated: bool = False) -> None:
        """Advance to *phase* of the forecasts of *round_*, which takes the place of the one before, or of the notice
        that it was *invalidated*."""
        channel, track = round_.here("weather"), round_.track.name
        before = self.standing(channel)
        step.check(len(before) == (invalidated or phase > 1), f"#{channel} holds {len(before)} messages before phase {phase}")
        drawn_from: dict[str, Any] = {}
        sprint = "_sprint" if round_.format == "Sprint" and phase > 1 else ""

        def calculated(entry: str) -> list[str]:
            opening = f"📋 **Phase {phase} Calculation Log** | Round {round_.number} in **{round_.division}** | {track}\n"
            return self._calculation(entry, opening, round_, phase, drawn_from)

        words: dict[str, Text] = {
            "round_number": str(round_.number), "race_name": round_.grand_prix, "track_name": track,
            "phase_description": {
                1: "Initial chance of rain", 2: "Initial session forecast", 3: "Final session forecast",
            }[phase],
            **({} if phase == 1 else {f"session_{at}_name": each for at, each in enumerate(round_.sessions, start=1)}),
        }
        drawing = self.picture_of(
            f"weather_p{phase}{sprint}", round_, words, _asks_for_the_weather, file=f"weather_p{phase}{sprint}",
        )
        seen = await self.advance(
            step,
            f"⏩ **Phase {phase}** for **{round_.division}** — **{track}** is on the change queue: its forecast goes to the "
            "forecast channel and its calculation to the log channel as soon as the queue reaches it.",
            f"phase: {phase}", f"division: {round_.division}", f"track: {track}", f"round: {round_.number}",
            drawn=Notices({f"round {round_.number} in **{round_.division}**, phase {phase}": round_.flag}),
            caused=f"posting the Phase {phase} forecast of round {round_.number} in **{round_.division}**",
            log=[calculated],
            posts={channel: [Said(self.role(round_.division), pictures=(drawing,), pings=(round_.division,))]}, deleted=before,
        )
        posts = seen.posts.get(channel, [])
        step.check_deleted_after(before, posts)
        came = self.drawing(posts[0]) if posts and posts[0].attachments else None
        if came is not None and drawn_from:
            shown, wanted = _weather_in(came), _weather_of(drawn_from)
            step.check(shown == wanted, f"The picture shows {shown}, and the calculation comes to {wanted}")

    def drawing(self, message: Message) -> Drawing | None:
        """What the first picture of *message* was drawn from."""
        return drawing_of(message.attachments[0].data, self.run.folder.drawings)

    def _calculation(self, entry: str, opening: str, round_: Round, phase: int, drawn_from: dict[str, Any]) -> list[str]:
        """What is wrong with the calculation the log gives of a *phase*, which goes to *drawn_from*. The phases after
        the first keep the chance of rain it drew."""
        held = re.fullmatch(r"```json\n(\{.*\})\n```", entry.removeprefix(opening), re.DOTALL)
        if not entry.startswith(opening) or held is None:
            return [f"is not the calculation of phase {phase}, opening {opening!r}"]
        try:
            said = json.loads(held[1])
        except ValueError:
            return ["holds no JSON that can be read"]
        wrong = []
        if said.get("phase") != phase or said.get("track") != round_.track.name or not isinstance(said.get("round_id"), int):
            wrong.append(f"is of {({key: said.get(key) for key in ('phase', 'round_id', 'track')})}")
        keys = ["phase", "round_id", "track", *{
            1: ("distribution", "mu", "sigma", "alpha", "beta_param", "raw_draw", "rpc"),
            2: ("rpc", "ir", "im", "is", "session_draws"), 3: ("rpc", "session_draws"),
        }[phase]]
        if list(said) != keys:
            return [*wrong, f"holds {list(said)}, not {keys}"]
        if phase == 1 and (said["distribution"], said["mu"], said["sigma"]) != ("beta", *RAIN[round_.track.name]):
            wrong.append(f"draws from {said['mu']} and {said['sigma']}, not {RAIN[round_.track.name]}")
        if phase > 1:
            wrong += _faults_of_the_draws(said, round_.sessions, phase)
            if (earlier := self.calculated.get((*round_.of, 1), said))["rpc"] != said["rpc"]:
                wrong.append(f"has the chance of rain {said['rpc']}, and phase 1 drew {earlier['rpc']}")
        if phase == 3 and (earlier := self.calculated.get((*round_.of, 2))) is not None:
            kinds = [each["slot"] for each in earlier["session_draws"]]
            if [each["slot_type"] for each in said["session_draws"]] != kinds:
                wrong.append(f"has other weather for the sessions than phase 2 drew, {kinds}")
        self.calculated[*round_.of, phase] = said
        if not wrong:
            drawn_from.update(said)
        return wrong

    async def mystery_notice(self, step: Step, round_: Round) -> None:
        """Advance to the notice a mystery round has in place of forecasts."""
        channel = round_.here("weather")
        await self.advance(
            step,
            f"🔮 The **Mystery Round notice** for **{round_.division}** — **Round {round_.number}** is on the change queue: it "
            "goes to the division forecast channel as soon as the queue reaches it.",
            # The bot has a mystery round's artwork itself, so the picture brings no notice.
            "phase: Mystery Round notice", *round_.lines,
            posts={channel: [Said("", pictures=(self.picture_of(
                "weather_mystery", round_, {"round_number": str(round_.number)}, file="weather_mystery",
            ),), silent=True)]},
        )

    async def status(self, step: Step, *divisions: Sequence[str]) -> None:
        """Run `/season status`, which has the lines of each of the *divisions*, its heading first."""
        await step.command("/season status")
        wanted = [line for each in divisions for line in each]

        def tells(text: str) -> list[str]:
            came = [line for line in text.split("\n") if line]
            opens = came[0] == "**Season 1 — Ongoing**" and re.fullmatch(r"Started \d{1,2} [A-Z][a-z]+ \d{4}", came[1])
            wrong = [] if opens else [f"opens with {came[:2]}"]
            return wrong + [
                f"says {line!r} and not {want!r}" for line, want in zip_longest(came[2:], wanted) if line != want
            ]

        await step.expect(replies=[Said(tells, goes_on=True)])

    async def open_check_in(self, step: Step, round_: Round) -> None:
        """Advance to the check-in call of *round_*."""
        channel, track = round_.here("rsvp"), round_.track.name
        step.check(not self.standing(channel), f"#{channel} is not empty before the call")
        await self.advance(
            step,
            f"📨 The **RSVP notice** for **{round_.division}** — **Round {round_.number}** (**{track}**) is on the change "
            "queue: it goes to the RSVP channel as soon as the queue reaches it.",
            "phase: rsvp_notice", *round_.lines,
            drawn=Notices({
                f"check-in call of round {round_.number} in Season 1 **{round_.division}**":
                    round_.flag + Counter([("track", track)]),
            }),
            caused=f"posting the check-in call of round {round_.number} in **{round_.division}**",
            posts={channel: [self.call_as(round_, step.number)]},
        )

    def call_as(self, round_: Round, step: int, *, is_open: bool = True) -> Said:
        """The check-in call of *round_* as it stands once *step* is over."""
        closes = round_.start - timedelta(hours=2)
        return Said(
            # The bot ends it with a line break, which nobody sees.
            re.compile(re.escape(self.role(round_.division)) + "\n?"),
            buttons=("✅ Accept", "❓ Tentative", "❌ Decline") if is_open else (),
            pictures=(self.picture_of("rsvp", round_, {
                "round_number": str(round_.number), "race_name": round_.grand_prix, "track_name": round_.track.name,
                "round_date": f"{round_.start:%a %d %b %Y}", "round_time": f"{round_.start:%H:%M} UTC",
                "deadline_date": f"{closes:%a %d %b %Y}", "deadline_time": f"{closes:%H:%M} UTC",
                "round_format": round_.format,
                **{f"session_{at}_name": session for at, session in enumerate(round_.sessions, start=1)},
            }),),
            embed=self._embed_of(round_, self.roster(round_, step)), pings=(round_.division,),
        )

    @staticmethod
    def _embed_of(round_: Round, roster: Sequence[str]) -> Callable[[dict[str, Any]], list[str]]:
        def check(embed: dict[str, Any]) -> list[str]:
            title = f"Season 1 Round {round_.number} — {round_.track.name}"
            wrong = [] if embed["title"] == title else [f"is titled {embed['title']!r}, not {title!r}"]
            told = [(each["name"], each["value"], each["inline"]) for each in embed["fields"][:3]]
            wanted = [
                ("📅 Date", f"<t:{round_.start.timestamp():.0f}:F>", True), ("📍 Location", round_.track.name, True),
                ("🏁 Event Type", round_.format, True),
            ]
            if told != wanted:
                wrong.append(f"opens with {told}, not {wanted}")
            rosters = embed["fields"][3:]
            names = ["🧑‍🤝‍🧑 Driver Roster", *["\u200b"] * (len(rosters) - 1)]
            if [each["name"] for each in rosters] != names or any(each["inline"] for each in rosters):
                wrong.append(f"calls the fields of its roster {[each['name'] for each in rosters]}")
            if not all(each["value"].startswith("**") for each in rosters):
                wrong.append("divides a team between two fields of its roster")
            lines = [line for each in rosters for line in each["value"].split("\n")]
            wrong += [
                f"has in its roster {came!r}, not {line!r}" for came, line in zip(lines, roster, strict=False) if came != line
            ]
            if len(lines) != len(roster):
                wrong.append(f"has a roster of {len(lines)} lines, not {len(roster)}")
            return wrong
        return check

    async def answer(self, step: Step, round_: Round, paste: str) -> None:
        """Set the answers of *paste* to the call of *round_*, which is drawn again with them."""
        call, answers = self.call(round_), list(answers_of(paste))
        began = time.time()
        form = await step.command(f"/attendance test rsvp division:{round_.division}")
        await step.fill_in(form, "Bulk Set RSVP Statuses", {"Mention, status — one entry per line": paste})
        lines = [f"`<@{driver(name).id}>` → {WORDS[answer]}" for name, answer in answers]
        await step.expect(
            replies=["\n".join([
                f"✅ Applied {len(answers)} update(s) in **{round_.division}**:", *(f"  {line}" for line in lines),
                "🔄 The check-in call is redrawn on the change queue.",
            ])],
            log=[self.success(
                "/attendance test rsvp", *round_.lines, f"updates: {len(answers)}", f"changes: {', '.join(lines)}",
            )],
            changed=[(call, self.call_as(round_, step.number))],
        )
        self.answered[step.number] = began, time.time()

    async def last_notice(self, step: Step, round_: Round, silent: Sequence[str]) -> None:
        """Advance to the last notice of the check-in of *round_*, which names those still *silent*."""
        race = f"<t:{round_.start.timestamp():.0f}:R>"
        await self.advance(
            step,
            f"⏰ The **RSVP last-notice** for **{round_.division}** — **Round {round_.number}** (**{round_.track.name}**) is "
            "on the change queue: it goes to the RSVP channel as soon as the queue reaches it.",
            "phase: rsvp_last_notice", *round_.lines,
            posts={round_.here("rsvp"): [Said(
                f"⏰ **Last notice** — the race is {race}. Please confirm your attendance:\n"
                + " ".join(named(name) for name in silent) if silent else
                f"✅ All drivers have responded. The race is {race} — please review your attendance if anything has changed.",
                pings=_ids(silent),
            )]},
        )

    async def deadline(self, step: Step, round_: Round, *placed: str) -> None:
        """Advance to the deadline of the check-in of *round_*, which closes the call and says who is *placed* where."""
        call = self.call(round_)
        await self.advance(
            step,
            f"🏁 The **RSVP deadline** for **{round_.division}** — **Round {round_.number}** (**{round_.track.name}**) is on "
            "the change queue: it goes to the RSVP channel as soon as the queue reaches it.",
            "phase: rsvp_deadline", *round_.lines,
            changed=[(call, self.call_as(round_, step.number, is_open=False))],
            posts={round_.here("rsvp"): [Said("\n".join(placed), pings=tuple(re.findall(r"<@(\d+)>", "\n".join(placed))))]},
        )

    async def clean_up_forecast(self, step: Step, round_: Round) -> None:
        """Advance to the clean-up of the forecasts of *round_*, which leaves their channel empty."""
        what = "the mystery round notice" if round_.is_mystery else "the Phase 3 forecast"
        channel = round_.here("weather")
        standing = self.standing(channel)
        step.check(len(standing) == 1, f"#{channel} holds {len(standing)} messages before the clean-up")
        await self.advance(
            step,
            f"🧹 The **forecast cleanup** for **{round_.division}** — **Round {round_.number}** is on the change queue: it "
            f"deletes {what} as soon as the queue reaches it.",
            "phase: cleanup", *round_.lines, deleted=standing,
        )

    async def clean_up_check_in(self, step: Step, round_: Round) -> None:
        """Advance to the clean-up of the check-in of *round_*, which takes down its three messages."""
        channel = round_.here("rsvp")
        standing = self.standing(channel)
        step.check(len(standing) == 3, f"#{channel} holds {len(standing)} messages before the clean-up")
        await self.advance(
            step,
            f"🧹 The **check-in cleanup** for **{round_.division}** — **Round {round_.number}** is on the change queue: it takes "
            "down the check-in call, last notice and reserve announcement as soon as the queue reaches it.",
            "phase: rsvp_cleanup", *round_.lines, deleted=standing,
        )

    # ── Entering results ──────────────────────────────────────────────────

    async def open_submission(self, step: Step, round_: Round) -> None:
        """Advance to the result submission of *round_*, for which a channel is made, whose first message is for the
        league's managers."""
        channel = round_.results_channel()
        opened = await self.advance(
            step,
            f"⏩ The result submission of **{round_.division}** — **Round {round_.number}** (**{round_.track.name}**) is on the "
            "change queue: its submission channel appears as soon as the queue reaches it.",
            "phase: result submission (on the change queue)", *round_.lines,
            made=[channel],
            posts={channel: [Said(
                f"✅ Results submission open for **Round {round_.number}** ({round_.division}) - {round_.format}. Sessions: "
                f"{', '.join(round_.sessions)}. {self.role('League Manager')}\n\n"
                "Submit results one driver per line (comma-separated), or type `CANCELLED` to skip a session.",
                pings=("League Manager",),
            ), prompt(round_.sessions[0])]},
        )
        if opened.channels:
            self.check_category(step, channel)
            step.check_permissions(channel, {
                "@everyone": ((), ("view",)),
                self.run.discord.state.bot.username: (("view", "send", "manage messages"), ()),
                "League Manager": (("view", "send"), ()), "League Admin": (("view", "send"), ()),
            })

    def check_category(self, step: Step, channel: str) -> None:
        """Check that *channel* is in the category of `#bot-commands`."""
        beside, made = self.tester.find_channel("bot-commands").parent_id, self.tester.find_channel(channel).parent_id
        step.check(made is not None and made == beside, f"#{channel} is in the category {made}, not {beside}")

    async def paste(self, step: Step, round_: Round, session: str, text: str) -> tuple[Message, Message]:
        """Send *text* for *session* and wait to be asked which points it is scored by. Gives the message typed and
        the question. The ⏳ comes off once the paste is judged."""
        channel = round_.results_channel()
        typed = await step.send(channel, text)
        seen = await step.expect(
            posts={channel: [Said(CONFIGURATION_QUESTION, buttons=CONFIGURATIONS)]}, marked=[typed],
            unmarked=[typed],
        )
        return typed, last_of(seen.posts.get(channel, []))

    def accepted(self, round_: Round, session: str, text: str) -> list[Text]:
        """What the log says of the paste *text* once Standard is chosen for it."""
        return [
            f"{self.you} | Results submitted | Success\n  season: 1, division: {round_.division}\n"
            f"  round: {round_.number}, session: {session}\n  input:\n```\n{text[:500]}\n```",
            f"{self.you} | the “Standard” button of the points-configuration choice for the {session} of "
            f"{round_.called} | Success\n  configuration: Standard",
        ]

    async def enter(
        self, step: Step, round_: Round, session: str, text: str, *, again: bool = False,
    ) -> None:
        """Enter the results *text* of *session*, which is not the round's last, scored by Standard. Results entered
        *again* are held until all are in."""
        channel = round_.results_channel()
        _typed, question = await self.paste(step, round_, session, text)
        await step.press(question, "Standard")
        await step.expect(
            replies=[f"✅ The {session} of round {round_.number} is {'held' if again else 'saved'}, scored by **Standard**."],
            changed=[(question, "🔧 Config selected: **Standard**")],
            posts={channel: [
                f"✅ **{session}** results {'received' if again else 'saved'}.",
                prompt(round_.sessions[round_.sessions.index(session) + 1]),
            ]},
            log=self.accepted(round_, session, text),
        )

    async def enter_last(
        self, step: Step, round_: Round, text: str, *, warnings: Sequence[str] = (), again: bool = False,
    ) -> None:
        """Enter the results *text* of the round's last session, scored by Standard, after which the provisional results
        and standings go up and the review opens, with *warnings* of the limits reached. Results entered *again* take
        the place of those that stand, and lose their Cancel button once the review is up."""
        channel, session = round_.results_channel(), round_.sessions[-1]
        _typed, question = await self.paste(step, round_, session, text)
        before = [*self.results_up(round_), *self.standings_up(round_, step.number - 1)]
        opening = [each for each in self.standing(channel) if each.content == RESUBMITTING]
        step.check(len(opening) == again, f"#{channel} holds {len(opening)} messages that say the results are entered again")
        jobs, posts = self.published(round_, PROVISIONAL, step.number)
        await step.press(question, "Standard")
        seen = await step.expect(
            replies=[Said(all_of(jobs).after(
                f"✅ The {session} of round {round_.number} is {'held' if again else 'saved'}, scored by **Standard**.",
            ), goes_on=True)],
            changed=[(question, "🔧 Config selected: **Standard**"), *((each, RESUBMITTING) for each in opening)],
            posts={
                channel: [
                    f"✅ **{session}** results {'received' if again else 'saved'}.",
                    re.compile(re.escape(
                        "⏳ Posting the provisional results and standings; the penalty review follows (job #",
                    ) + r"\d+\)\."),
                    self.review_as(round_, step.number, warnings=warnings),
                ],
                **posts,
            },
            log=[
                *self.accepted(round_, session, text),
                *(job.entry(f"{self.you} | the penalty review of round {round_.number}") for job in jobs),
                f"{self.you} | Penalty review opened | Success\n  {round_.called}",
            ],
            deleted=before,
        )
        said = seen.posts.get(channel, [])
        results_up, standings_up = seen.posts.get(round_.here("results"), []), seen.posts.get(round_.here("standings"), [])
        step.check_order(
            posted(said[:2]), posted(results_up), posted(standings_up), posted(said[2:]), edited(opening),
        )
        self.check_replaced(step, round_, before, seen)
        step.wrong += not_as_logged(self.run.discord.state, seen.replies, seen.log)

    # ── The results and the standings as they are posted ──────────────────

    def results_up(self, round_: Round) -> list[Message]:
        """The results of *round_* that stand in the division's channel."""
        return self.drawn(round_.here("results"), f"_round{round_.number}_")

    def standings_up(self, round_: Round, step: int) -> list[Message]:
        """The two pictures of the standings after *round_* that stand in the division's channel, once *step* was over.
        Their files do not say which round they are of. They stand in the order of the rounds, which this relies on
        and what each shows is held against, so that one out of place is found out."""
        standing = self.standing(round_.here("standings"))
        latest = max((
            number for (division, number), sessions in self.story.raced.items()
            if division == round_.division and max(min(at for at, _paste in each) for each in sessions.values()) <= step
        ), default=0)
        after = latest - round_.number
        if after < 0:
            return []
        return standing[-2 * (after + 1):][:2]

    def published(self, round_: Round, label: str, step: int, *, seated_at: int | None = None) -> tuple[list[Notices], dict[str, list[Said]]]:
        """What is posted of *round_*, labelled *label*, as it stands once *step* is over, and the notices of each job
        that posts it: one for each session, and one for the standings."""
        lacking, tables = self.results_as(round_, label, step)
        more, standings = self.standings_as(round_, label, step, seated_at=seated_at)
        return [*(Notices({name: held}) for name, held in lacking.items()), Notices(more)], {round_.here("results"): tables, round_.here("standings"): standings}

    def results_as(self, round_: Round, label: str, step: int) -> tuple[dict[str, Lacking], list[Said]]:
        """The results of each session of *round_* as pictures, labelled *label*, and what each has no artwork for."""
        lacking, said = {}, []
        for session, rows in results(self.story, round_.of, step).items():
            template = "results_race" if is_race(session) else "results_qualifying"
            said.append(Said("", pictures=(self.picture_of(
                template, round_, {
                    "round_number": str(round_.number), "race_name": round_.grand_prix, "session_name": session,
                    "result_status": label,
                }, _table_of(rows, session, label), file=f"{session.lower().replace(' ', '_')}_results",
            ),)))
            lacking[f"Season 1 {round_.division} round {round_.number} — {session}"] = (
                flags(driver(row.name) for row in rows) + badges(row.team for row in rows)
            )
        return lacking, said

    def standings_as(
        self, round_: Round, label: str, step: int, *, seated_at: int | None = None, final: bool = False,
    ) -> tuple[dict[str, Lacking], list[Said]]:
        """The drivers' and the teams' standings after *round_* as pictures, labelled *label*, and what each has no
        artwork for. Each driver has the seat they held once step *seated_at* was over. The *final* ones are the
        season's."""
        division = round_.division
        seats = self.seats(division, step if seated_at is None else seated_at)
        lacking, said = {}, []
        for teams in (False, True):
            what = "constructors" if teams else "drivers"
            rows = championship(self.story, division, round_.number, step, seats=seats, teams=teams)
            before = championship(self.story, division, round_.number - 1, step, seats=seats, teams=teams)
            words = {"result_status": FINAL, "classification_label": label} if final else {
                "result_status": label, "classification_label": f"After Round {round_.number}",
            }
            said.append(Said("", pictures=(self.picture_of(
                f"standings_{what}", round_, words, _standings_of(self.story, round_, rows, before, seats, step, teams=teams),
                division_only=True,
            ),)))
            name = f"Season 1 {division} — {label}" if final else f"Season 1 {division} round {round_.number}"
            lacking[f"{name} — {what} standings"] = self.story.flags(division, step) + (
                badges(row.name for row in rows) if teams else
                flags(driver(row.name) for row in rows) + badges(seat for row in rows if (seat := seats[row.name]))
            )
        return lacking, said

    # ── The review ────────────────────────────────────────────────────────

    def review_as(
        self, round_: Round, step: int, *, staged: Sequence[Decided] = (), pardons: Sequence[tuple[str, str]] = (),
        warnings: Sequence[str] = (), amended: bool = False,
    ) -> Said:
        """The review of the reports of *round_* with what is *staged* and pardoned, and *warnings* of limits reached."""
        attended = []
        for rows in results(self.story, round_.of, step).values():
            attended += [row.name for row in rows if row.name not in attended]
        lines = [
            f"🏁 **Penalty Review — Round {round_.number} | {round_.division}**", "",
            "**Stage 2 of 3 — Reports.** The decisions the amended sessions already carry are listed below. Change what "
            "the corrected classification changes and leave the rest: approving keeps them exactly as they stand. "
            "Nothing is published until the appeals are approved." if amended else
            "Interim results and standings have been posted. Review them and apply any penalties below before approving.",
            "", f"**Preliminary Attendees ({len(attended)}):**", *(f"- {named(name)}" for name in attended), "",
            *(_staged("Penalties", staged) or ["**Staged Penalties:** *(none — click Add Penalty to stage one)*"]),
        ]
        if pardons:
            lines += ["", f"**Staged Attendance Pardons ({len(pardons)}):**", *(
                f"- {named(name)} — **{kind}** *(justification logged)*  ← Remove Pardon #{at} below"
                for at, (name, kind) in enumerate(pardons, start=1)
            )]
        lines += _warned(warnings)
        return Said(_listing("\n".join(lines), {f"- {named(name)}" for name in attended}), buttons=(
            "➕ Add Penalty", "No Penalties / Confirm", "✅ Approve" + ("" if staged else " (cannot be pressed)"),
            *(() if amended else ("🔄 Resubmit Initial Results",)), "🏳️ Attendance Pardon",
            *(f"Remove #{at}" for at in range(1, len(staged) + 1)),
            *(f"Remove Pardon #{at}" for at in range(1, len(pardons) + 1)),
        ))

    def appeals_as(self, round_: Round, *, staged: Sequence[Decided] = (), amended: bool = False) -> Said:
        """The review of the appeals of *round_*, with what is *staged*."""
        return Said("\n".join([
            f"⚖️ **Appeals Review — Round {round_.number} | {round_.division}**", "",
            "**Stage 3 of 3 — Appeals.** The appeals the amended sessions already carry are listed below. Approving "
            "commits the amendment and rebuilds the division's channels in round order." if amended else
            "Post-Race Penalty Results have been posted. Review and add any appeal corrections before approving to "
            "finalise.", "",
            *(_staged("Corrections", staged) or ["**Staged Corrections:** *(none — click Add Correction to stage one)*"]),
        ]), buttons=(
            "➕ Add Correction", "No Changes / Confirm", "✅ Approve" + ("" if staged else " (cannot be pressed)"),
            *(f"Remove #{at}" for at in range(1, len(staged) + 1)),
        ))

    async def stage(
        self, step: Step, round_: Round, decision: Decided, *, already: Sequence[Decided] = (),
        pardons: Sequence[tuple[str, str]] = (), warnings: Sequence[str] = (),
    ) -> None:
        """Stage *decision* on the review that stands, beside those staged *already*, and what it holds besides."""
        review, kind = self.review(round_), "Correction" if decision.on_appeal else "Penalty"
        form = await step.press(review, f"➕ Add {kind}")
        self.check_choices(step, form, round_)
        await step.fill_in(form, f"Add {kind}", {
            "Session": decision.session, "Driver": decision.driver, "Penalty value": decision.value,
            "Penalty description": decision.description, "Justification": decision.justification,
        })
        staged = [*already, decision]
        now = self.appeals_as(round_, staged=staged) if decision.on_appeal else self.review_as(
            round_, step.number, staged=staged, pardons=pardons, warnings=warnings,
        )
        who = f"<@{driver(decision.driver).id}>"
        stage = "appeals" if decision.on_appeal else "penalty"
        await step.expect(
            replies=[f"✅ Staged {kind}: {named(decision.driver)} | {decision.session} | **{decision.value}**"],
            changed=[(review, now)],
            log=[
                f"{self.you} | the “Add {kind}” form | Success\n  review: {stage} review of {round_.called}\n"
                f"  staged: {kind} {decision.value} for {who} in {decision.session}",
            ],
        )

    def check_choices(self, step: Step, form: Interaction, round_: Round) -> None:
        """Check that the *form* offers the sessions of *round_*, and every driver in its results once, by name."""
        offered = {
            field["label"]: [option["label"] for option in field.get("options") or []] for field in form.fields
        }
        labels = [field["label"] for field in form.fields]
        fields = ["Session", "Driver", "Penalty value", "Penalty description", "Justification"]
        step.check(labels == fields, f"The form has the fields {labels}, not {fields} in this order")
        raced = sorted({row.name for rows in results(self.story, round_.of, step.number).values() for row in rows})
        step.check(offered.get("Session") == list(round_.sessions), f"The form offers the sessions {offered.get('Session')}")
        step.check(offered.get("Driver") == raced, f"The form offers the drivers {offered.get('Driver')}, not {raced}")


    # ── Approving ─────────────────────────────────────────────────────────

    async def approve_reports(
        self, step: Step, round_: Round, *, decisions: Sequence[Decided] = (), pardons: int = 0,
        pressed: Message | None = None, sanction: Sanction | None = None,
    ) -> None:
        """Press **✅ Approve** on the review of the reports, or on the question *pressed*, which grants the *pardons*
        and announces the *decisions*, and carries out the *sanction* where a limit was reached, which the log tells
        of before the approval."""
        review, here = self.review(round_), round_.results_channel()
        division, step_ = round_.division, step.number
        cards, card_jobs = self.cards_as(round_, sanction, with_banner=not decisions) if sanction else ([], [])
        old = [*self.results_up(round_), *self.standings_up(round_, step_ - 1)]
        sheet = self.standing(round_.here("attendance"))
        jobs, posts = self.published(round_, POST_RACE, step_)
        verdicts, verdict_jobs = self.verdicts_as(round_, decisions)
        sheets, sheet_jobs = self.sheets_as(round_, step_, sanction)
        lineup = self.standing(round_.here("lineup")) if sanction else []
        if sanction:
            lineup_job = self.lineup_notices(division, step_)
            jobs = [*verdict_jobs, sheet_jobs[0], *card_jobs, lineup_job, *sheet_jobs[1:], *jobs]
        else:
            jobs = [*verdict_jobs, *sheet_jobs, *jobs]
        button = f"the “✅ Approve” button of the penalty review of {round_.called}"
        await step.press(pressed or review, "✅ Approve")
        done = f"{len(decisions)} {'penalty' if len(decisions) == 1 else 'penalties'} applied" if decisions else ""
        granted = f"{pardons} {'pardon' if pardons == 1 else 'pardons'} granted" if pardons else ""
        what = " and ".join(each for each in (done, granted) if each) or "nothing was staged"
        seen = await step.expect(
            replies=[Said(all_of(jobs).after(
                f"✅ Round {round_.number}'s reports are approved ({division}): {what}. Its appeals review is posted below.",
            ), goes_on=True)],
            posts={
                **({round_.here("verdicts"): [*verdicts, *cards]} if verdicts or cards else {}),
                round_.here("attendance"): sheets,
                **({round_.here("lineup"): [self.lineup(division, step_)]} if sanction else {}),
                here: [Said(DRAWING, gone=True), self.appeals_as(round_)], **posts,
            },
            deleted=[*([pressed] if pressed else []), review, *old, *sheet, *lineup],
            log=[
                self.approval_entry(round_, decisions, step_), *([sanction.logged] if sanction else []),
                *(job.entry(f"{self.you} | {button}") for job in jobs),
            ],
            log_in_any_order=True,
        )
        if sanction:
            step.check_logged_in_order(seen.log, sanction.logged, f"{self.you} | Penalty review approved | ")
        self.check_approval_order(step, round_, seen, [*old, *sheet, *lineup], verdicts=len(verdicts))
        if sanction:
            up = {what: seen.posts.get(round_.here(what), []) for what in ("verdicts", "attendance", "lineup")}
            step.check_order(
                posted(up["attendance"][:1]), posted(up["verdicts"][len(verdicts):]), posted(up["lineup"]),
                posted(up["attendance"][1:]), deleted(up["attendance"][:1]),
            )
        step.wrong += not_as_logged(self.run.discord.state, seen.replies, seen.log)

    def cards_as(self, round_: Round, sanction: Sanction, *, with_banner: bool) -> tuple[list[Expected], list[Notices]]:
        """The card that tells of a *sanction*, under a banner of its own where the round has none up yet."""
        who = driver(sanction.driver)
        name = f"Season 1 · {round_.division} · Round {round_.number}"
        card = Said(f"<@{who.id}>", pings=_ids([who.name]), pictures=(self.picture_of("verdicts", round_, {
            "round_number": str(round_.number), "race_name": round_.grand_prix, "session_name": "Round",
            "driver_name": who.name, "penalty": sanction.says, "description": sanction.why, "justification": sanction.told,
            "verdict_stage": "Attendance Sanction", "verdict_kind": "Attendance Sanction",
        }, _without_a_team),))
        jobs = [Notices({f"{name} · Attendance Sanction · {who.name}": flags([who])})]
        if not with_banner:
            return [card], jobs
        return [self.banner_as(round_), card], [Notices({f"{name} · Verdict banner": round_.flag}), *jobs]

    async def approve_appeals(
        self, step: Step, round_: Round, *, decisions: Sequence[Decided] = (), pressed: Message | None = None,
    ) -> None:
        """Press **✅ Approve** on the review of the appeals, or on the question *pressed*, which makes the round final
        and deletes its channel. The notice that the pictures are being drawn stands until the results and the
        standings are up."""
        review, here = self.review(round_), round_.results_channel()
        old = [*self.results_up(round_), *self.standings_up(round_, step.number - 1)]
        jobs, posts = self.published(round_, FINAL, step.number)
        verdicts, verdict_jobs = self.verdicts_as(round_, decisions)
        jobs = [*jobs, *verdict_jobs]
        button = f"the “✅ Approve” button of the appeals review of {round_.called}"
        await step.press(pressed or review, "✅ Approve")
        count = len(decisions)
        what = f"{count} {'correction' if count == 1 else 'corrections'} applied" if count else (
            "with no corrections staged"
        )
        seen = await step.expect(
            posts={
                "bot-commands": [Said(all_of(jobs).after(
                    f"✅ {round_.called[0].upper()}{round_.called[1:]} is final: its appeals were approved by {self.me}, "
                    f"{what}.",
                ), goes_on=True)],
                **({round_.here("verdicts"): verdicts} if verdicts else {}),
                here: [Said(DRAWING, gone=True)], **posts,
            },
            deleted=old, removed=[here],
            log=[
                self.approval_entry(round_, decisions, step.number, appeals=True),
                *(job.entry(f"{self.you} | {button}") for job in jobs),
            ],
            log_in_any_order=True,
        )
        up = {what: seen.posts.get(round_.here(what), []) for what in ("results", "standings", "verdicts")}
        drawing = seen.posts.get(here, [])[:1]
        step.check_order(posted(drawing), posted(up["results"]), posted(up["standings"]), posted(up["verdicts"]))
        step.check_deleted_after(drawing, [*up["results"], *up["standings"]])
        step.check_order(deleted(drawing), posted(up["verdicts"]))
        self.check_replaced(step, round_, old, seen)
        for channel in seen.removed:
            step.check_order(posted([each for messages in up.values() for each in messages]), removed(channel))
        step.wrong += not_as_logged(self.run.discord.state, seen.posts.get("bot-commands", []), seen.log)

    async def confirm(
        self, step: Step, round_: Round, *, appeals: bool = False, pardons: Sequence[tuple[str, str]] = (),
        warnings: Sequence[str] = (),
    ) -> Message:
        """Press **No Penalties / Confirm** on the review, or **No Changes / Confirm** on that of the *appeals*, with
        nothing staged but the *pardons*. Gives the question this brings, which lists them and the *warnings*."""
        button = "No Changes / Confirm" if appeals else "No Penalties / Confirm"
        what, after = ("corrections", "finalise the round with no correction applied") if appeals else (
            "penalties", "move on to the appeals with no penalty applied",
        )
        listed = [f"**Staged Attendance Pardons ({len(pardons)}):**", *(
            f"- {named(name)} — **{kind}**" for name, kind in pardons
        )]
        lines = [f"✅ **No {what} staged.**" + ("" if pardons else f" Approve to {after}.")]
        lines += ["", *listed] if pardons else []
        lines += _warned(warnings)
        lines += ["", f"Approve to {after} and these pardons granted."] if pardons else []
        here = round_.results_channel()
        await step.press(self.review(round_), button)
        seen = await step.expect(
            replies=[f"✅ The approval question is posted in {self.channel(here)}."],
            posts={here: [Said("\n".join(lines), buttons=("✏️ Make Changes", "✅ Approve"))]},
            log=[
                f"{self.you} | the “{button}” button of the {'appeals' if appeals else 'penalty'} review of "
                f"{round_.called} | Success\n  posted the approval question: no {what} staged",
            ],
        )
        return last_of(seen.posts.get(here, []))

    async def close_appeals(self, step: Step, round_: Round) -> None:
        """Confirm the appeals of *round_* with nothing staged, and approve them."""
        question = await self.confirm(step, round_, appeals=True)
        await self.approve_appeals(step, round_, pressed=question)

    async def pardon(
        self, step: Step, round_: Round, name: str, kind: str, why: str, *, already: Sequence[tuple[str, str]] = (),
        staged: Sequence[Decided] = (), warnings: Sequence[str] = (),
    ) -> None:
        """Stage a pardon of the *kind* for the driver *name* on the review that stands, beside those there *already*."""
        review = self.review(round_)
        await self.ask_pardon(step, round_, name, kind, why)
        await step.expect(
            replies=[f"✅ Pardon staged: {named(name)} — **{kind}**"],
            changed=[(review, self.review_as(
                round_, step.number, staged=staged, pardons=[*already, (name, kind)], warnings=warnings,
            ))],
            log=[
                f"{self.you} | ATTENDANCE_PARDON_STAGED | Success\n  pardon: {kind}\n"
                f"  driver: <@{driver(name).id}> | {round_.lines[1]} ({round_.division})\n  justification: {why}",
            ],
        )

    async def resubmit(self, step: Step, round_: Round) -> None:
        """Press **🔄 Resubmit Initial Results** on the review, which asks for every session again."""
        review, here = self.review(round_), round_.results_channel()
        await step.press(review, "🔄 Resubmit Initial Results")
        await step.expect(
            replies=["🔄 Resubmission started. Please re-enter the session results in the submission channel."],
            deleted=[review],
            posts={here: [
                Said(RESUBMITTING, buttons=("Cancel",)), prompt(round_.sessions[0]),
            ]},
            log=[
                f"{self.you} | the “Resubmit Initial Results” button | Started\n  round: {round_.number} "
                f"({round_.division})\n  penalties discarded: 0\n  pardons discarded: 0",
            ],
        )

    async def ask_pardon(self, step: Step, round_: Round, name: str, kind: str, why: str) -> None:
        form = await step.press(self.review(round_), "🏳️ Attendance Pardon")
        await step.fill_in(form, "Attendance Pardon", {"Driver": name, "Pardon": kind, "Justification": why})

    def check_approval_order(self, step: Step, round_: Round, seen: Seen, old: Sequence[Message], *, verdicts: int) -> None:
        """Check that what an approval of the reports posted came in the order the spec gives."""
        here = seen.posts.get(round_.results_channel(), [])
        tables = [each for what in ("results", "standings") for each in seen.posts.get(round_.here(what), [])]
        step.check_order(
            posted(seen.posts.get(round_.here("verdicts"), [])[:verdicts]), posted(seen.posts.get(round_.here("attendance"), [])),
            posted(here[:1]), posted(seen.posts.get(round_.here("results"), [])),
            posted(seen.posts.get(round_.here("standings"), [])), posted(here[1:]),
        )
        step.check_deleted_after(here[:1], tables)
        step.check_order(deleted(here[:1]), posted(here[1:]))
        self.check_replaced(step, round_, old, seen)

    def check_replaced(self, step: Step, round_: Round, old: Sequence[Message], seen: Seen) -> None:
        """Check that each of the *old* messages of the division's channels stood until the one in its place was up."""
        for what in ("results", "standings", "attendance", "lineup"):
            name = round_.here(what)
            where = self.tester.find_channel(name).id
            for before, after in zip(
                (each for each in old if each.channel_id == where), seen.posts.get(name, []), strict=False,
            ):
                step.check_deleted_after([before], [after])

    def verdicts_as(self, round_: Round, decisions: Sequence[Decided], *, banner: bool = True) -> tuple[list[Expected], list[Notices]]:
        """The banner and the verdicts of the *decisions* of one approval, as pictures, and the notices of each."""
        if not decisions:
            return [], []
        said: list[Expected] = [self.banner_as(round_)] if banner else []
        name = f"Season 1 · {round_.division} · Round {round_.number}"
        jobs = [Notices({f"{name} · Verdict banner": round_.flag})] if banner else []
        for each in decisions:
            who, rows = driver(each.driver), results(self.story, round_.of, each.step)[each.session]
            team = next(row.team for row in rows if row.name == each.driver)
            said.append(Said(f"<@{who.id}>", pings=_ids([who.name]), pictures=(self.picture_of("verdicts", round_, {
                "round_number": str(round_.number), "race_name": round_.grand_prix, "session_name": each.session,
                "driver_name": each.driver, "team_name": full_name(team), "penalty": each.says,
                "description": each.description, "justification": each.justification,
                "verdict_stage": "Appeal" if each.on_appeal else "Post-Race Penalty", "verdict_kind": "Stewards' Verdict",
            }),)))
            jobs.append(Notices({f"{name} · {each.session} · {each.driver}": flags([who]) + badges([team])}))
        return said, jobs

    def banner_as(self, round_: Round) -> Said:
        return Said("", pictures=(self.picture_of(
            "verdict_banner", round_, {"round_number": str(round_.number), "race_name": round_.grand_prix},
        ),))

    def sheets_as(
        self, round_: Round, step: int, sanction: Sanction | None = None, *, final: bool = False,
    ) -> tuple[list[Expected], list[Notices]]:
        """The attendance sheet after *round_*, or the season's *final* one, and, where a *sanction* follows it, the
        sheet that takes its place."""
        division = round_.division
        name = f"Season 1 {division} — attendance" + (
            ", Final Classification" if final else f" after round {round_.number}"
        )
        last, seats = self.sheet_as(round_, step, final=final), self.seats(division, step)
        there = _on_the_sheet(self.story, division, step, seats)
        lacking = flags(driver(each) for each in there) + self.story.flags(division, step) + badges(
            seat for each in there if (seat := seats[each])
        )
        if sanction is None:
            return [last], [Notices({name: lacking})]
        first = replace(self.sheet_as(round_, step, seated_at=step - 1), gone=True)
        before = self.seats(division, step - 1)
        had = badges(seat for each in _on_the_sheet(self.story, division, step, before) if (seat := before[each]))
        return [first, last], [
            Notices({name: lacking - badges(seat for seat in seats.values() if seat) + had}), Notices({name: lacking}),
        ]

    def sheet_as(self, round_: Round, step: int, *, seated_at: int | None = None, final: bool = False) -> Said:
        """The attendance sheet after *round_*, or the *final* one, once *step* is over, with the seats and sanctions of
        *seated_at*."""
        division, at = round_.division, step if seated_at is None else seated_at
        seats = self.seats(division, at)
        # With no limit set, a sheet has no plate for one and marks nobody's total.
        kind, limit = next(((kind, limit) for since, kind, limit in reversed(self.story.limits) if since <= at), ("", 0))
        lines, marks = [], []
        for name in _on_the_sheet(self.story, division, step, seats):
            total = self.story.attendance_of(division, name, step)
            seat = seats[name]
            lines.append({
                "driver_name": name, "team_name": full_name(seat) if seat else "Unseated", "points": str(total),
                "sanction": next((
                    says for since, who, where, says in reversed(self.story.sanctions)
                    if since <= at and (who, where) == (name, division)
                ), ""),
                **_charged_by_round(self.story, division, name, step),
            })
            marks.append("" if not limit or total < limit - 2 else (
                "attendance_limit_reached" if total >= limit else "attendance_limit_near"
            ))

        def check(drawing: Drawing) -> list[str]:
            came = [drawing.images.get(f"row_{number}_points_background") for number in range(1, len(marks) + 1)]
            wrong = [] if came == marks else [f"marks the totals {came}, not {marks}"]
            wrong += _badges_of_the_unseated(drawing, lines)
            return wrong + _heads_of_the_rounds(drawing, self.story.rounds_of(division, step))

        return Said("", pictures=(self.picture_of("attendance", round_, {
            "classification_label": "Final Classification" if final else f"After Round {round_.number}",
            **({"limit_label": kind, "limit_value": str(limit)} if limit else {}),
        }, has_rows(lines), check, division_only=True),))

    def approval_entry(self, round_: Round, decisions: Sequence[Decided], step: int, *, appeals: bool = False) -> Text:
        """What the log says of the approval of the reports, or of the *appeals*. The spec does not say in which order
        it lists those whose points it gives before and after."""
        what = "corrections" if appeals else "penalties"
        applied = [each for each in decisions if each.value != "NFA"]
        found = [each for each in decisions if each.value == "NFA"]
        lines = [f"  round: {round_.number} ({round_.division})", f"  {what} applied: {len(applied) or 'none'}"]

        def laid_out(each: Decided) -> list[str]:
            return [
                f"    {named(each.driver)} — {each.session}: {each.says}", f"      description: {each.description}",
                f"      justification: {each.justification}",
            ]
        lines += [line for each in applied for line in laid_out(each)]
        if found:
            lines += [f"  findings of no further action: {len(found)}", *(line for each in found for line in laid_out(each))]
        lines = [f"{self.you} | {'Appeals' if appeals else 'Penalty'} review approved | Success", *lines]
        if not applied:
            return "\n".join(lines)
        text = in_code("\n".join([*lines, "  drivers sanctioned, before → after:"]))
        changed = sorted(
            in_code("\n".join(self._changed(round_, name, step))) for name in {each.driver for each in applied}
        )

        def check(entry: str) -> list[str]:
            came = sorted(re.split(r"\n(?=    `<@)", entry.removeprefix(text))[1:])
            return [] if entry.startswith(text) and came == changed else [
                "is not, those after the last heading in any order:\n" + "\n".join([text, *changed]),
            ]
        return check

    def _changed(self, round_: Round, name: str, step: int) -> list[str]:
        """What an approval at *step* did to the points of the driver *name*, before and after it."""
        def told(at: int) -> tuple[int, dict[str, str]]:
            total = next(row.points for row in championship(
                self.story, round_.division, round_.number, at, seats=self.seats(round_.division, step),
            ) if row.name == name)
            places = {}
            for session, rows in results(self.story, round_.of, at).items():
                place, row = next((place, row) for place, row in enumerate(rows, start=1) if row.name == name)
                places[session] = f"P{place}, {row.points} {'point' if row.points == 1 else 'points'}"
            return total, places
        (total, places), (new_total, new_places) = told(step - 1), told(step)
        return [
            f"    {named(name)}: {total} → {new_total} points in the championship",
            *(f"      {session}: {held} → {new_places[session]}" for session, held in places.items()),
        ]


#: What opens a round's results being entered again.
RESUBMITTING = (
    "⚠️ **Results resubmission started.** The results already submitted stand until every session has been entered again. "
    "Press **Cancel** to stop and keep them."
)
#: What stands in a submission channel while the pictures are being drawn.
DRAWING = "🎨 Updating results and standings — one moment."


def _of_the_track(round_: Round) -> Shows:
    """A check of the flag and the drawing of the track, where a picture of *round_* has them."""
    want = "mystery" if round_.is_mystery else "fallback"
    return lambda drawing: [
        f"has {came!r} as its {id_}, not {want!r}" for id_ in ("track_flag", "track_image")
        if (came := drawing.images.get(id_, want)) != want
    ]


def _heads_of_the_rounds(drawing: Drawing, rounds: Sequence[Round]) -> list[str]:
    """What is wrong with the columns a table has for *rounds*, each with its number and its flag, a mystery round with
    the bot's own, and one that was called off veiled."""
    came = [
        (drawing.words.get(f"round_{at}_number"), drawing.images.get(f"round_{at}_flag"), drawing.veiled(at))
        for at in range(1, len(rounds) + 2)
    ]
    wanted = [
        *((str(each.number), "mystery" if each.is_mystery else "fallback", each.called_off) for each in rounds),
        (None, None, False),
    ]
    return [] if came == wanted else [f"heads its rounds {came}, not {wanted}"]


def _badges_of_the_unseated(drawing: Drawing, lines: Sequence[Mapping[str, str]]) -> list[str]:
    """Who of the *lines* of a table is unseated and has another badge than the one that stands for none. No notice
    tells of it."""
    return [
        f"has {came!r} for the badge of {line['driver_name']}, who is unseated" for at, line in enumerate(lines, start=1)
        if line["team_name"] == "Unseated" and (came := drawing.images.get(f"row_{at}_team_image")) != "fallback"
    ]


def _without_a_team(drawing: Drawing) -> list[str]:
    """What is wrong with a verdict that is to name no team."""
    team = drawing.words.get("team_name", ""), drawing.images.get("team_image", "")
    return [] if team == ("", "") else [f"has the team {team}"]


def _charged_by_round(story: Story, division: str, name: str, step: int) -> dict[str, str]:
    """The cells of the driver *name* on the attendance sheet, one to a round: empty where they were charged nothing."""
    rounds = [(at, charged.get(name, 0)) for at, where, charged in story.charged if where == division]
    return {
        f"round_{number}_points": str(points) if points and at <= step else ""
        for number, (at, points) in enumerate(rounds, start=1)
    }


def _on_the_sheet(story: Story, division: str, step: int, seats: Mapping[str, str | None]) -> list[str]:
    """Who has a row on the attendance sheet, in its order: whoever has a team's seat, or had one, and each reserve
    who was placed into one. By their total, and then by team and by name."""
    placed = {name for at, where, names in story.placed if at <= step and where == division for name in names}
    was_seated = {each.name for each in DRIVERS if each.division == division and each.team != RESERVE.shorthand}
    rows = [name for name, seat in seats.items() if seat != RESERVE.shorthand or name in placed | was_seated]

    def key(name: str) -> tuple[int, int, str, str]:
        seat = seats[name]
        rank = 2 if seat is None else 1 if seat == RESERVE.shorthand else 0
        return -story.attendance_of(division, name, step), rank, full_name(seat) if seat else "", name
    return sorted(rows, key=key)


def still_short(teams: Iterable[str]) -> str:
    """What a deadline says where no reserve accepted, and the *teams* are still without somebody."""
    return (
        "⚠️ **Reserve Distribution** — No reserve accepted, so none was placed. "
        f"Still short: {', '.join(f'**{team}**' for team in teams)}."
    )


# ── The words of a review ─────────────────────────────────────────────────

def _listing(text: str, names: Collection[str]) -> Callable[[str], list[str]]:
    """A check of a text like *text*, but for the order of the lines of *names*, which the spec does not give."""
    def in_order(lines: list[str]) -> list[str]:
        # They stand together, so only that block is sorted.
        first = next((at for at, line in enumerate(lines) if line in names), 0)
        block = lines[first:first + len(names)]
        return [*lines[:first], *sorted(block), *lines[first + len(names):]]

    def check(came: str) -> list[str]:
        return [] if in_order(came.split("\n")) == in_order(text.split("\n")) else [f"is not, in any order of names:\n{text}"]
    return check


def _staged(what: str, staged: Sequence[Decided]) -> list[str]:
    return [f"**Staged {what} ({len(staged)}):**", *(
        f"{at}. {named(each.driver)} | {each.session} | **{each.value}**  ← Remove #{at} below"
        for at, each in enumerate(staged, start=1)
    )] if staged else []


def _warned(warnings: Sequence[str]) -> list[str]:
    return ["", f"**Attendance limits reached on approval ({len(warnings)}):**", *(f"- {each}" for each in warnings)] if (
        warnings
    ) else []


# ── The lines of a season's status ─────────────────────────────────────────

def due(what: str, round_: Round, hours: int) -> str:
    """That *what* is due that many *hours* from the start of *round_*."""
    return f"⏳ {what} due <t:{round_.start.timestamp() + hours * 3600:.0f}:F>"


def heading_of(division: str, following: Round | None, *, cancelled: bool = False) -> str:
    """The heading of a *division* whose next round is *following*, if it has one left."""
    return f"**{division}**{' ~~[CANCELLED]~~' if cancelled else ''} — ➡️ Next round: " + (
        f"Round {following.number} · {following.track.name} · <t:{following.start.timestamp():.0f}:F>" if following
        else "None remaining"
    )


def told_of(round_: Round, *lines: str) -> list[str]:
    """What the status says of *round_*: when it is, or that it was called off, and the *lines* of its work."""
    when = "🚫 called off" if round_.called_off else f"<t:{round_.start.timestamp():.0f}:F>"
    return [f"**Round {round_.number}** · {round_.track.name} · {when}", *lines]


def untouched(round_: Round, *, weather: bool = True) -> list[str]:
    """What the status says of a round none of whose work has begun, its forecasts only where *weather* is on."""
    clean_up = due("Clean-up", round_, 24)
    forecasts = due("Mystery notice", round_, -120) if round_.is_mystery else " · ".join((
        due("Phase 1", round_, -120), due("Phase 2", round_, -48), due("Phase 3", round_, -2),
    ))
    check_in = " · ".join((due("Call", round_, -120), due("Last notice", round_, -24), due("Deadline", round_, -2)))
    return told_of(
        round_, *([f"  🌦️ Forecasts — {forecasts} · {clean_up}"] if weather else []),
        f"  📋 Check-in — 💤 not called yet: {check_in} · {clean_up}",
        f"  🏁 Results — 🔒 not open yet: {due('Submission', round_, 0)}",
    )


# ── The tables in the pictures ────────────────────────────────────────────

#: The colour the holder of the fastest lap has it in, and everybody else theirs.
FASTEST, PLAIN = "#A020F0", "#E4E9EF"


def _table_of(rows: Sequence[Classified], session: str, label: str) -> Shows:
    """A check of the results of *session* as a picture labelled *label* shows them."""
    decided = {**({"postrace_penalty": "penalty"} if label != PROVISIONAL else {}), **(
        {"appeal_penalty": "appeal"} if label == FINAL else {}
    )}
    lines = []
    for place, row in enumerate(rows, start=1):
        cells = {
            "position": str(place), "driver_name": row.name, "team_name": full_name(row.team), "points": str(row.points),
            # A column of what is still to be decided is there, and empty.
            "postrace_penalty": "", "appeal_penalty": "",
            **{column: getattr(row, held) for column, held in decided.items()},
        }
        if is_race(session):
            taken = f"+{float(row.more):g}s" if row.more else NONE
            cells |= {"time": row.time, "fastest_lap": row.other, "ingame_penalty": taken}
        else:
            cells |= {"best_lap": row.time, "gap": row.other}
        lines.append(cells)

    def check(drawing: Drawing) -> list[str]:
        wrong = has_rows(lines)(drawing)
        if not is_race(session):
            tyres = [drawing.images.get(f"row_{at}_tyre") for at in range(1, len(rows) + 1)]
            if tyres != [row.more.lower() for row in rows]:
                wrong.append(f"shows the tyres {tyres}")
            return wrong
        holder = holder_of_the_fastest_lap(rows)
        block = (drawing.words.get("fastest_lap_driver_name"), drawing.words.get("fastest_lap_time"))
        if holder is None or block != (holder.name, holder.other):
            wrong.append(f"gives the fastest lap to {block}, not {holder}")
        for at, row in enumerate(rows, start=1):
            colour = drawing.colours.get(f"row_{at}_fastest_lap")
            if colour != (FASTEST if row == holder else PLAIN):
                wrong.append(f"has the best lap of {row.name} in {colour}")
        return wrong
    return check


#: The four columns a standings grid has for each round, and the session of each in a round that is no sprint.
_GRID = {
    "sprint_qualifying": "Sprint Qualifying", "sprint_race": "Sprint Race",
    "feature_qualifying": "Feature Qualifying", "feature_race": "Feature Race",
}


def _cells(story: Story, of: Of, name: str, step: int, *, sprint: bool) -> dict[str, tuple[str, str, str]]:
    """What the grid shows of the driver *name* in a round, by column: their place or what stands for it, the mark
    behind it, and the mark of a fastest lap that scored."""
    held = results(story, of, step)
    cells = {}
    for column, session in _GRID.items():
        rows = held.get(session if sprint else session.removeprefix("Feature "), [])
        place = next((at for at, row in enumerate(rows, start=1) if row.name == name), None)
        if place is None:
            cells[column] = "", "", ""
            continue
        row = rows[place - 1]
        kind = "qualifying" if "qualifying" in column else "race"
        mark = f"p{place}" if place <= 3 else "points" if row.points else ""
        cells[column] = (
            row.time if row.time in OUT else str(place), f"{kind}_{mark}" if mark and row.finished else "",
            "race_fastest_lap" if row.bonus else "",
        )
    return cells


def _shown_cells(drawing: Drawing, stem: str) -> dict[str, tuple[str, str, str]]:
    return {
        column: (
            drawing.words.get(f"{stem}_{column}_result", ""),
            drawing.images.get(f"{stem}_{column}_{'mark' if 'qualifying' in column else 'background'}", ""),
            drawing.images.get(f"{stem}_{column}_fastest_lap", ""),
        ) for column in _GRID
    }


def _standings_of(
    story: Story, round_: Round, rows: Sequence[Standing], before: Sequence[Standing], seats: Mapping[str, str | None],
    step: int, *, teams: bool,
) -> Shows:
    """A check of the standings after *round_*: every row, and the grid of the rounds, which stops at this one."""
    earlier = {row.name: at for at, row in enumerate(before, start=1)}
    lines = []
    for place, row in enumerate(rows, start=1):
        cells = {
            "position": str(place), "points": str(row.points),
            "gap_to_leader": f"{row.points - rows[0].points}" if row.points < rows[0].points else "",
            "previous_position": str(earlier[row.name]) if round_.number > 1 and row.name in earlier else "",
        }
        if teams:
            cells["team_name"] = full_name(row.name)
        else:
            seat = seats[row.name]
            cells |= {"driver_name": row.name, "team_name": full_name(seat) if seat else "Unseated"}
        lines.append(cells)

    def check(drawing: Drawing) -> list[str]:
        rounds = story.rounds_of(round_.division, step)
        wrong = has_rows(lines)(drawing) + _badges_of_the_unseated(drawing, lines) + _heads_of_the_rounds(drawing, rounds)
        for at, row in enumerate(rows, start=1):
            was = earlier.get(row.name) if round_.number > 1 else None
            moved = 0 if was is None else was - at
            want = (None, None) if was is None else (
                str(abs(moved)), f"position_change_{'gained' if moved > 0 else 'lost' if moved else 'none'}",
            )
            stem = f"row_{at}_position_change"
            if (came := (drawing.words.get(stem), drawing.images.get(f"{stem}_marker"))) != want:
                wrong.append(f"has {row.name} move {came}, not {want}")
        for at, row in enumerate(rows, start=1):
            for each in rounds:
                number, of, stem = each.number, each.of, f"row_{at}_round_{each.number}"
                sprint, run = each.format == "Sprint", number <= round_.number
                if not teams:
                    want = _cells(story, of, row.name, step, sprint=sprint) if run else dict.fromkeys(_GRID, ("", "", ""))
                    came = _shown_cells(drawing, stem)
                    if came != want:
                        wrong.append(f"shows {row.name} in round {number} with {came}, not {want}")
                    continue
                raced = {each.name for held in results(story, of, step).values() for each in held if each.team == row.name}
                # A car has no name, so what the two did is held against what the picture shows of either.
                shown = [_shown_cells(drawing, f"{stem}_driver_{car}") for car in range(1, 5)]
                cars = [cells for cells in shown if any(any(each) for each in cells.values())]
                drove = [_cells(story, of, name, step, sprint=sprint) for name in raced] if run else []
                if sorted(map(str, cars)) != sorted(map(str, drove)):
                    wrong.append(f"shows of {row.name} in round {number} {cars}, not {drove}")
        return wrong
    return check


#: The mean and the spread the chance of rain is drawn from, at each track.
RAIN = {
    "Silverstone Circuit": (0.3, 0.05), "Autodromo Nazionale Monza": (0.15, 0.03), "Hungaroring": (0.25, 0.05),
    "Circuit de Spa-Francorchamps": (0.3, 0.08), "Circuit Zandvoort": (0.25, 0.05),
    "Suzuka International Racing Course": (0.25, 0.07),
}


#: The weather a slot can have, by the kind of weather its session drew.
SLOTS = {
    "sunny": {"Clear", "Light Cloud", "Overcast"}, "mixed": {"Clear", "Light Cloud", "Overcast", "Wet", "Very Wet"},
    "rain": {"Wet", "Very Wet"},
}


def _faults_of_the_draws(said: Mapping[str, Any], sessions: Sequence[str], phase: int) -> list[str]:
    """What is wrong with the draws of the calculation *said* of a *phase*: one to each of the *sessions*, in order,
    and in the third the weather of every slot, of the kinds its session can have."""
    draws, most = said["session_draws"], {"Sprint Race": 1, "Race": 3, "Feature Race": 3}
    names = [each["session_type"].split("_", 1)[1].replace("_", " ").title() for each in draws]
    if names != list(sessions):
        return [f"draws for {names}, not {list(sessions)}"]
    wrong = []
    for session, each in zip(sessions, draws, strict=True):
        kind = each["slot" if phase == 2 else "slot_type"]
        if kind not in SLOTS:
            wrong.append(f"draws {kind!r} for {session}")
        elif phase == 3:
            slots = each["slots"]
            if not 1 <= len(slots) <= most.get(session, 2) or each["n_slots"] != len(slots) or set(slots) - SLOTS[kind]:
                wrong.append(f"draws for {session}, which is {kind}, the slots {slots}")
    return wrong


def _weather_in(drawing: Drawing) -> dict[str, str]:
    """The weather a forecast shows, by ID. `Season.forecast` holds it against the calculation in the log."""
    return {
        id_: held[id_] for held in (drawing.words, drawing.images) for id_ in held
        if held[id_] and re.fullmatch(r"rain_probability|session_\d+_(slot|summary)\w*", id_)
    }


def _asks_for_the_weather(drawing: Drawing) -> list[str]:
    return [] if _weather_in(drawing) else ["shows no weather"]


def _weather_of(said: Mapping[str, Any]) -> dict[str, str]:
    """What a forecast shows of the calculation *said*, by ID: the chance of rain, and from the second phase on the
    weather of each session, with its icon, slot by slot in the third."""
    shown: dict[str, str] = {"rain_probability": f"{round(said['rpc'] * 100)}%"}
    for at, each in enumerate(said.get("session_draws", ()), start=1):
        kind, stem = each.get("slot_type") or each["slot"], f"session_{at}"
        shown |= {f"{stem}_slot_type": kind.title(), f"{stem}_slot_type_icon": kind}
        if "slots" in each:
            slots = each["slots"]
            shown[f"{stem}_summary"] = slots[0] if len(set(slots)) == 1 else " → ".join(slots)
            for number, weather in enumerate(slots, start=1):
                shown[f"{stem}_slot_{number}_label"] = weather
                shown[f"{stem}_slot_{number}_icon"] = weather.lower().replace(" ", "_")
    return shown


def prompt(session: str) -> str:
    """The question for the results of *session*."""
    lines = [
        "Format: `Position, @Driver, Team, TotalTime, FastestLap, TimePenalties`", "Team: its shorthand.",
        "Where drivers share the fastest lap, add `FL: @Driver` as the first or last line, saying whose it is.",
    ] if is_race(session) else [
        "Format: `Position, @Driver, Team, Tyre, BestLap, Gap`", "Team: its shorthand.",
        "Tyre: Soft, Medium, Hard, Intermediate, Wet (or blank for none recorded).",
    ]
    return "\n".join([f"📋 Submit **{session}** results (one driver per line), or type `CANCELLED`.", *lines])


def answers_of(paste: str) -> Iterable[tuple[str, str]]:
    for line in paste.split("\n"):
        mention, answer = line.split(", ")
        yield next(each.name for each in DRIVERS if f"<@{each.id}>" == mention), answer
