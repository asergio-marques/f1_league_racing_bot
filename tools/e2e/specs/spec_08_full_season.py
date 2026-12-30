"""The script of `tests/e2e/08-full-season.md`, step by step and by the same numbers. The two are changed together.

It restores the saved base and races Season #1 to its end. After each part of it a checkpoint is saved
(`base.save_checkpoint`), from which a run can go on while the script of a later part is being worked on.
"""
from __future__ import annotations

import re
import sqlite3
import time
from collections.abc import Mapping, Sequence
from contextlib import closing
from itertools import zip_longest

from ..base import save_checkpoint
from ..check_start import check_up
from ..fake_discord.messages import Message
from ..run import Run
from ..notices import Notices, all_of, in_sections, not_as_logged
from ..steps import Expected, Said, Step, Text, deleted, entries_of, in_code, posted, removed
from ..tester import buttons_of
from .full_season_tables import ANNOUNCED, DECIDED, FINAL_ATTENDANCE, LEFT, PASTES, STANDINGS, Decided
from .restoring import restore
from .season import FINAL, WORDS, Round, Sanction, Season, answers_of, attendance_of, driver, named, prompt
from .season_results import faults_of_the_tables

NAME = "08-full-season"
LAST = 89

D1R1, D1R2, D1R3 = (Round("Division 1", number) for number in (1, 2, 3))
D2R1, D2R2, D2R3 = (Round("Division 2", number) for number in (1, 2, 3))


class FullSeason(Season):
    """The spec's parts."""

    # ── Part A — Restoring the base ───────────────────────────────────────

    async def part_a(self) -> None:
        async with self.spec.step(1) as step:
            step.wrong += check_up(await self.run.bot.start(), self.run.bot, self.run.discord)
            await step.expect()
            await restore(self.spec, step, self.you)

        async with self.spec.step(2) as step:
            for name, points, called, before in (
                ("no-rsvp-penalty", 2, "No-RSVP penalty", "1 point(s)"),
                ("absent-penalty", 3, "Absent penalty", "1 point(s)"),
                ("no-show-penalty", 4, "No-show penalty", "1 point(s)"),
                ("autoreserve", 5, "Auto-reserve threshold", "disabled"),
            ):
                await self.setting(
                    step, f"/attendance config {name} points:{points}", f"✅ {called} set to **{points}** point(s).",
                    f"{called[0].lower()}{called[1:]}: {points} point(s) (was {before})",
                    logged=f"/attendance config {name}",
                )
            await step.command("/attendance config rsvp-deadline hours:3")
            why = "Attendance configuration cannot be changed once a season's placements are confirmed."
            await step.expect(
                replies=[f"❌ {why}"], log=[f"⛔ `/attendance config rsvp-deadline` refused for {self.you} — {why}"],
            )

        async with self.spec.step(3) as step:
            keller = driver("Kevin Keller")
            before = self.standing("d2-lineup")
            await step.command(f"/driver assign user:<@{keller.id}> division:Division 2 team:BRV", typed_out=("user", "team"))
            drawn = self.lineup_notices("Division 2", step.number)
            seen = await step.expect(
                replies=[Said(drawn.after(
                    "✅ Assigned **`Kevin Keller`** to **Bravo Motorsport** in **Division 2**, confirmed at once.",
                ), goes_on=True)],
                posts={"d2-lineup": [self.lineup("Division 2", step.number)]}, deleted=before,
                log=[
                    drawn.entry(f"{self.you} | `/driver assign`"),
                    self.success(
                        "/driver assign", f"user: `Kevin Keller` (<@{keller.id}>)", "team: Bravo Motorsport",
                        "division: Division 2", "confirmed at once",
                    ),
                ],
            )
            step.check_deleted_after(before, seen.posts.get("d2-lineup", []))

    # ── Part B — Round 1, to Division 1's results ─────────────────────────

    async def part_b(self) -> None:
        async with self.spec.step(4) as step:
            await self.forecast(step, D1R1, 1)
        async with self.spec.step(5) as step:
            await self.open_check_in(step, D1R1)
        async with self.spec.step(6) as step:
            await self.answer(step, D1R1, PASTES[6])
        async with self.spec.step(7) as step:
            await self.forecast(step, D2R1, 1)
            await self.open_check_in(step, D2R1)
        async with self.spec.step(8) as step:
            await self.answer(step, D2R1, PASTES[8])
        async with self.spec.step(9) as step:
            await self.forecast(step, D1R1, 2)
            await self.forecast(step, D2R1, 2)
        async with self.spec.step(10) as step:
            await self.last_notice(step, D1R1, ["Victor Vance"])
        async with self.spec.step(11) as step:
            await self.answer(step, D1R1, PASTES[11])
            await self.last_notice(step, D2R1, [])
        async with self.spec.step(12) as step:
            await self.check_answers(step)
        async with self.spec.step(13) as step:
            await self.forecast(step, D1R1, 3)
        async with self.spec.step(14) as step:
            await self.deadline(step, D1R1, *placed(
                ("Willem Wouters", "Alpha Racing"), ("Xavier Xu", None),
            ))
        async with self.spec.step(15) as step:
            await self.open_submission(step, D1R1)
        async with self.spec.step(16) as step:
            await self.check_status(step)
        async with self.spec.step(17) as step:
            await self.enter(step, D1R1, "Qualifying", PASTES[17], marked_until_scored=True)
        async with self.spec.step(18) as step:
            await self.enter_last(step, D1R1, PASTES[18])
        async with self.spec.step(19) as step:
            await self.stage(step, D1R1, *decided_at(20))
        async with self.spec.step(20) as step:
            await self.approve_reports(step, D1R1, decisions=decided_at(20))
        async with self.spec.step(21) as step:
            await self.stage(step, D1R1, *decided_at(21))
            await self.approve_appeals(step, D1R1, decisions=decided_at(21), notice_outlasts_verdicts=True)

    # ── Part C — Round 1, Division 2's results ────────────────────────────

    async def part_c(self) -> None:
        async with self.spec.step(22) as step:
            await self.forecast(step, D2R1, 3)
            await self.deadline(step, D2R1, *placed(
                ("Rory Reid", "Bravo Motorsport"), ("Stefan Sommer", "Charlie GP"),
            ))
        async with self.spec.step(23) as step:
            await self.clean_up_forecast(step, D1R1)
            await self.clean_up_check_in(step, D1R1)
        async with self.spec.step(24) as step:
            await self.open_submission(step, D2R1)
        async with self.spec.step(25) as step:
            # The spec has the division in quotation marks here, and nowhere else.
            first, second = self.accepted(D2R1, "Qualifying", PASTES[25])
            await self.enter(step, D2R1, "Qualifying", PASTES[25], logged=[
                first.replace("division: Division 2", "division: 'Division 2'"), second,
            ])
        async with self.spec.step(26) as step:
            await self.enter_last(step, D2R1, PASTES[26])
        penalties = decided_at(29)
        async with self.spec.step(27) as step:
            await self.stage(step, D2R1, penalties[0])
        async with self.spec.step(28) as step:
            for at in range(1, len(penalties)):
                await self.stage(step, D2R1, penalties[at], already=penalties[:at])
        async with self.spec.step(29) as step:
            await self.approve_reports(step, D2R1, decisions=penalties)
        async with self.spec.step(30) as step:
            await self.close_appeals(step, D2R1)
        async with self.spec.step(31) as step:
            await self.clean_up_forecast(step, D2R1)
            await self.clean_up_check_in(step, D2R1)

    # ── What the parts share ──────────────────────────────────────────────

    def not_as_left(self, last: int) -> list[str]:
        """What the server's channels hold otherwise than the spec leaves them with once step *last*, the last of a part,
        is over."""
        holds: dict[str, list[str]] = {}
        for channel in self.run.discord.state.server.channels.values():
            if channel.name == self.spec.log_channel:
                continue
            holds[channel.name] = [
                message.attachments[0].filename if message.attachments else message.content.partition("\n")[0]
                for message in self.standing(channel.name)
            ]
        # An answer too long for one message goes on in others, which open with no such mark.
        opens = re.compile(r"[✅❌⚠⛔ℹ⏳🎨]")
        holds["bot-commands"] = [each.partition(":")[0] for each in holds["bot-commands"] if opens.match(each)]
        wanted = {
            "signup": ["🔒 Signups are now closed."], "bot-commands": [told for at, told in ANNOUNCED if at <= last],
        }
        for tier, (division, left) in enumerate(zip(("Division 1", "Division 2"), LEFT[last], strict=True), start=1):
            of, here = f"season1_division{tier}_", f"d{tier}-"
            tables = [f"{of}standings_drivers.png", f"{of}standings_constructors.png"]
            wanted |= {
                f"{here}lineup": [f"{of}lineup.png"], f"{here}calendar": [f"{of}calendar.png"],
                f"{here}standings": tables * (left.opening + left.rounds + left.final),
                f"{here}attendance": [f"{of}attendance.png"] * (1 + left.final),
                f"{here}results": [
                    f"{of}round{number}_{session.lower().replace(' ', '_')}_results.png"
                    for number in range(1, left.rounds + 1) for session in Round(division, number).sessions
                ],
                f"{here}weather": [f"{of}{left.forecast}.png"] if left.forecast else [],
                f"{here}verdicts": [
                    f"{of}round{each[0]}_{'verdict_banner' if each[1] == 'b' else 'verdict'}.png"
                    for each in left.verdicts.split()
                ],
            }
            check_in = holds.get(f"{here}rsvp", [])
            wanted[f"{here}rsvp"] = check_in if len(check_in) == left.check_in else [f"{left.check_in} messages"]
        return [
            f"after step {last}, #{channel} holds {holds.get(channel, 'nothing, being gone')}, not {wanted.get(channel, [])}"
            for channel in sorted({*holds, *wanted}) if holds.get(channel) != wanted.get(channel, [])
        ]

    def named_in_code(self, round_: Round, session: str, text: str, code: str) -> list[Text]:
        """What the log says of a paste as steps 38 and 39 have it, with the session under its name in the code."""
        first, second = self.accepted(round_, session, text)
        return [first.replace(f"session: {session}", f"session: {code}"), second]

    def sanctioned(self, what: str, name: str, how: str) -> Text:
        """What the log says of a sanction on the driver *name*."""
        with closing(sqlite3.connect(f"file:{self.run.folder.bot / 'bot.db'}?mode=ro", uri=True)) as db:
            ((profile,),) = db.execute(
                "SELECT driver_profile_id FROM driver_accounts WHERE discord_user_id = ?", (str(driver(name).id),),
            ).fetchall()
        return f"{what} | {named(name)} | driver_profile_id={profile} | {how}"

    async def check_answers(self, step: Step) -> None:
        """Run `/attendance answers` for Division 1's first round, whose drivers answered at steps 6 and 11."""
        await step.command("/attendance answers division:Division 1 round:1")
        given: dict[str, list[str]] = {}
        for paste in (PASTES[6], PASTES[11]):
            for name, answer in answers_of(paste):
                given.setdefault(name, []).append(WORDS[answer])
        words = [
            f"**Check-in answers, Division 1, {D1R1.titled}**",
            *("\n".join([f"{named(name)} — standing: {told[-1]}", *(f"  <time> {word}" for word in told)])
              for name, told in given.items()),
        ]

        def tells(text: str) -> list[str]:
            times = [int(each) for each in re.findall(r"<t:(\d+):f>", text)]
            came, want = re.sub(r"<t:\d+:f>", "<time>", text).replace("\n\n", "\n"), "\n".join(words)
            wrong = [] if came == want else [f"does not read as the spec has it:\n{want}"]
            now = time.time()
            # The answers of one paste are given in one go, and those of the second after those of the first.
            if not all(now - 3600 < each <= now + 1 for each in times):
                wrong.append("gives an answer a time at which none was given")
            return wrong

        await step.expect(replies=[Said(tells, goes_on=True)])

    async def check_status(self, step: Step) -> None:
        """Run `/season status` as it is once Division 1's first results may be entered."""
        await step.command("/season status")

        def due(what: str, round_: Round, hours: int) -> str:
            return f"⏳ {what} due <t:{round_.start.timestamp() + hours * 3600:.0f}:F>"

        def done(*what: str) -> str:
            return " · ".join(f"✅ {each} done" for each in what)

        def lines(round_: Round) -> list[str]:
            if round_ is D1R1:
                forecasts, check_in = done("Phase 1", "Phase 2", "Phase 3"), done("Call", "Last notice", "Deadline")
                held = "🔐 closed: ", "✍️ results to enter: ⏳ Qualifying pending · ⏳ Race pending"
            elif round_ is D2R1:
                forecasts = f"{done('Phase 1', 'Phase 2')} · {due('Phase 3', round_, -2)}"
                check_in = f"{done('Call', 'Last notice')} · {due('Deadline', round_, -2)}"
                held = "📬 open: ", f"🔒 not open yet: {due('Submission', round_, 0)}"
            else:
                forecasts = due("Mystery notice", round_, -120) if round_.format == "Mystery" else " · ".join((
                    due("Phase 1", round_, -120), due("Phase 2", round_, -48), due("Phase 3", round_, -2),
                ))
                check_in = " · ".join((
                    due("Call", round_, -120), due("Last notice", round_, -24), due("Deadline", round_, -2),
                ))
                held = "💤 not called yet: ", f"🔒 not open yet: {due('Submission', round_, 0)}"
            clean_up = due("Clean-up", round_, 24)
            return [
                f"**Round {round_.number}** · {round_.track.name} · <t:{round_.start.timestamp():.0f}:F>",
                f"  🌦️ Forecasts — {forecasts} · {clean_up}", f"  📋 Check-in — {held[0]}{check_in} · {clean_up}",
                f"  🏁 Results — {held[1]}",
            ]

        wanted = []
        for following, rounds in ((D1R2, (D1R1, D1R2, D1R3)), (D2R1, (D2R1, D2R2, D2R3))):
            wanted.append(
                f"**{following.division}** — ➡️ Next round: Round {following.number} · {following.track.name} · "
                f"<t:{following.start.timestamp():.0f}:F>",
            )
            wanted += [line for round_ in rounds for line in lines(round_)]

        def tells(text: str) -> list[str]:
            came = [line for line in text.split("\n") if line]
            opens = came[0] == "**Season 1 — Ongoing**" and re.fullmatch(r"Started \d{1,2} [A-Z][a-z]+ \d{4}", came[1])
            wrong = [] if opens else [f"opens with {came[:2]}"]
            return wrong + [
                f"says {line!r} and not {want!r}" for line, want in zip_longest(came[2:], wanted) if line != want
            ]

        await step.expect(replies=[Said(tells, goes_on=True)])


def placed(*reserves: tuple[str, str | None], short: Sequence[str] = ()) -> list[str]:
    """The lines that say which of the *reserves* went to which team, or stands by, and which teams are still *short*."""
    return [
        "📋 **Reserve Distribution Results**",
        *(f"  {named(name)} → **{team}**" if team else f"  {named(name)} — **Standby** (no vacancy available)"
          for name, team in reserves),
        *([f"⚠️ Still short: {', '.join(f'**{team}**' for team in short)}."] if short else []),
    ]


def limit(name: str, points: int, most: int, then: str) -> str:
    """The warning that the driver *name* reaches a limit of attendance points, and what comes of it."""
    return f"{named(name)} — {points} points, limit {most}{then}"


def labels(message: Message) -> list[str]:
    return [button["label"] for button in buttons_of(message)]


def decided_at(step: int) -> list[Decided]:
    return [each for each in DECIDED if each.step == step]


#: The spec's parts, in order, by the step each ends with, after which a checkpoint is saved.
PARTS = (
    (3, FullSeason.part_a), (21, FullSeason.part_b), (31, FullSeason.part_c), 
    
)


async def script(run: Run) -> None:
    """Run the spec in *run*, from step 1, or from the checkpoint the run started from, to the last that can be done."""
    season = FullSeason(run, NAME, LAST)
    after = run.after or 0
    async with season.spec.going():
        run.wrong += faults_of_the_tables({
            (division, step): season.seats(division, step) for step, division, *_what in STANDINGS
        })
        if after:
            season.spec.done.append(after)
            run.wrong += check_up(await run.bot.start(), run.bot, run.discord)
        for last, part in PARTS:
            if last > after:
                await part(season)
                await season.spec.settled()
                run.wrong += [f"{NAME}: {each}" for each in season.not_as_left(last)]
                if last < LAST:
                    save_checkpoint(run, last)
