"""The script of `tests/e2e/08-full-season.md`, step by step and by the same numbers. The two are changed together.

It restores the saved base and races Season #1 to its end. After each part of it a checkpoint is saved
(`base.save_checkpoint`), from which a run can go on while the script of a later part is being worked on.
"""
from __future__ import annotations

import re
import sqlite3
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
            await self.open_submission(step, D1R1, reaches=True)
        async with self.spec.step(16) as step:
            await self.check_status(step)
        async with self.spec.step(17) as step:
            await self.enter(step, D1R1, "Qualifying", PASTES[17], marked_until_scored=True)
        async with self.spec.step(18) as step:
            await self.enter_last(step, D1R1, PASTES[18])
            rows = [[button["label"] for button in row["components"]] for row in self.review(D1R1).components]
            step.check(rows[-1:] == [["🏳️ Attendance Pardon"]], f"The buttons of the review stand in the rows {rows}")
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

    # ── Part D — Round 2, the sprint rounds ───────────────────────────────

    async def part_d1(self) -> None:
        async with self.spec.step(32) as step:
            for round_ in (D1R2, D2R2):
                await self.forecast(step, round_, 1)
                await self.open_check_in(step, round_)
        async with self.spec.step(33) as step:
            await self.answer(step, D1R2, PASTES[33])
        async with self.spec.step(34) as step:
            await self.answer(step, D2R2, PASTES[34])
        async with self.spec.step(35) as step:
            await self.forecast(step, D1R2, 2)
            await self.forecast(step, D2R2, 2)
            await self.last_notice(step, D1R2, ["Pim Prasert", "Victor Vance"])
            await self.last_notice(step, D2R2, ["Kai Kimura"])
        async with self.spec.step(36) as step:
            await self.answer(step, D1R2, "<@9000000000000000024>, accept")
            await self.answer(step, D2R2, "<@9000000000000000045>, accept")
        async with self.spec.step(37) as step:
            await self.forecast(step, D1R2, 3)
            await self.deadline(step, D1R2, *placed(("Willem Wouters", "Kilo Racing"), ("Xavier Xu", "Hotel Racing")))

        async with self.spec.step(38) as step:
            await self.open_submission(step, D1R2)
            await self.enter(step, D1R2, "Sprint Qualifying", PASTES[38], logged=self.named_in_code(
                D1R2, "Sprint Qualifying", PASTES[38], "SPRINT_QUALIFYING",
            ))
        async with self.spec.step(39) as step:
            await self.enter(step, D1R2, "Sprint Race", PASTES[39], logged=self.named_in_code(
                D1R2, "Sprint Race", PASTES[39], "SPRINT_RACE",
            ))
        warned = [limit("Pim Prasert", 5, 5, ": approving moves them to Reserve.")]
        async with self.spec.step(40) as step:
            await self.enter(step, D1R2, "Feature Qualifying", PASTES[38])
            await self.enter_last(step, D1R2, PASTES[39], warnings=warned)
        async with self.spec.step(41) as step:
            await self.confirm(step, D1R2, warnings=warned)
        penalties = decided_at(44)
        async with self.spec.step(42) as step:
            question = self.one(
                [each for each in self.standing(D1R2.results_channel()) if "✏️ Make Changes" in labels(each)], "the question",
            )
            await step.press(question, "✏️ Make Changes")
            await step.expect(
                replies=["↩️ Returned to penalty staging. The staged list is intact."], deleted=[question],
                # It is edited to say what it said before.
                changed=[(self.review(D1R2), self.review_as(D1R2, step.number, warnings=warned))],
                log=[
                    f"{self.you} | the “✏️ Make Changes” button of the penalty review of {D1R2.called} | Success\n"
                    "  withdrew the approval question; the staged list is intact",
                ],
            )
            await self.stage(step, D1R2, penalties[0], warnings=warned)
        async with self.spec.step(43) as step:
            await self.ask_pardon(step, D1R2, "Ian Irwin", "No-show", "Family emergency")
            why = "answered the check-in *tentative* — a No-show pardon is for a driver who accepted."
            await step.expect(
                replies=[f"❌ No-show pardon rejected: {named('Ian Irwin')} {why}"],
                log=[f"⛔ the “Attendance Pardon” form refused for {self.you} — No-show pardon rejected: "
                     f"<@{driver('Ian Irwin').id}> {why}"],
            )
            await self.pardon(
                step, D1R2, "Willem Wouters", "No-show", "Placed for Victor Vance, who raced after all",
                staged=penalties, warnings=warned,
            )
        async with self.spec.step(44) as step:
            await self.approve_reports(step, D1R2, decisions=penalties, pardons=1, sanction_logged_last=True, sanction=Sanction(
                "Pim Prasert", "Moved to Reserve", "Moved to Reserve due to accumulation of attendance points.",
                "Pim Prasert has reached the 5 attendance point limit in order to be removed from their full-time seat. "
                "Therefore, they have been demoted to a reserve driver effective immediately, and their current full-time "
                "seat will be offered to another driver.",
                self.sanctioned("ATTENDANCE_AUTORESERVE", "Pim Prasert", "total=5 >= threshold=5 → moved to Reserve"),
            ))
        async with self.spec.step(45) as step:
            await self.stage(step, D1R2, *decided_at(46))
        async with self.spec.step(46) as step:
            await self.approve_appeals(step, D1R2, decisions=decided_at(46))

    async def part_d2(self) -> None:
        async with self.spec.step(47) as step:
            await self.forecast(step, D2R2, 3)
            await self.deadline(step, D2R2, *placed(
                ("Rory Reid", "India Motorsport"), ("Stefan Sommer", "Hotel Racing"),
                short=("Bravo Motorsport", "Charlie GP"),
            ))
        async with self.spec.step(48) as step:
            await self.clean_up_forecast(step, D1R2)
            await self.clean_up_check_in(step, D1R2)
        async with self.spec.step(49) as step:
            await step.command("/attendance config autosack points:3")
            why = (
                "Cannot set auto-sack while auto-reserve is active. Disable auto-reserve first "
                "(`/attendance config autoreserve 0`)."
            )
            await step.expect(
                replies=[f"❌ {why}"], log=[f"⛔ `/attendance config autosack` refused for {self.you} — {why}"],
            )
        async with self.spec.step(50) as step:
            await self.setting(
                step, "/attendance config autoreserve points:0", "✅ Auto-reserve **disabled**.",
                "auto-reserve threshold: disabled (was 5 point(s))", logged="/attendance config autoreserve",
            )
            await self.set_the_sack(step, 3, "disabled")

        async with self.spec.step(51) as step:
            await self.open_submission(step, D2R2)
            await self.enter(step, D2R2, "Sprint Qualifying", PASTES[51])
        async with self.spec.step(52) as step:
            await self.enter(step, D2R2, "Sprint Race", PASTES[52])
        then = ": approving sacks them from every seat in every division."
        both = [limit("Kai Kimura", 5, 3, then), limit("Marco Moretti", 3, 3, then)]
        kimura = [limit("Kai Kimura", 3, 3, then)]
        async with self.spec.step(53) as step:
            await self.enter(step, D2R2, "Feature Qualifying", PASTES[51])
            await self.enter_last(step, D2R2, PASTES[53], warnings=both)
        async with self.spec.step(54) as step:
            await self.resubmit(step, D2R2)
            for session, paste in zip(D2R2.sessions[:3], (51, 52, 51), strict=True):
                await self.enter(step, D2R2, session, PASTES[paste], again=True)
            await self.enter_last(step, D2R2, PASTES[52], warnings=both, again=True)
        pardons = [("Kai Kimura", "No-RSVP"), ("Marco Moretti", "Absence")]
        async with self.spec.step(55) as step:
            await self.pardon(
                step, D2R2, *pardons[0], "His message to the league was missed", warnings=[kimura[0], both[1]],
            )
            await self.pardon(
                step, D2R2, *pardons[1], "Declined for a hospital appointment", already=pardons[:1], warnings=kimura,
            )
        async with self.spec.step(56) as step:
            question = await self.confirm(step, D2R2, pardons=pardons, warnings=kimura)
            await self.approve_reports(step, D2R2, pardons=2, pressed=question, sanction=Sanction(
                "Kai Kimura", "Sacked", "Sacked due to accumulation of attendance points.",
                "Kai Kimura has reached the 3 attendance point limit in order to be removed from their full-time seat. "
                "Therefore, they have been removed from all driving seats effective immediately, and their current "
                "full-time seat will be offered to another driver.",
                self.sanctioned("ATTENDANCE_AUTOSACK", "Kai Kimura", "total=3 >= threshold=3"),
            ))
        async with self.spec.step(57) as step:
            await self.close_appeals(step, D2R2)
        async with self.spec.step(58) as step:
            await self.clean_up_forecast(step, D2R2)
            await self.clean_up_check_in(step, D2R2)

        async with self.spec.step(59) as step:
            await self.sync(
                step, "/results rounds sync", "division:Division 1",
                "✅ Results for all rounds in **Division 1** synced to the results channel.", (D1R1, D1R2), "results",
            )
        async with self.spec.step(60) as step:
            await self.sync(
                step, "/results standings sync", "division:division 1",
                "✅ Standings for **Division 1** synced to the standings channel.", (D1R1, D1R2), "standings",
            )
        async with self.spec.step(61) as step:
            await self.keep(step, "Only the latest", "only the latest", "only the latest", "every round", {
                "Division 1": (D1R2,), "Division 2": (D2R2,),
            })
            await self.keep(step, "Every round", "every round's", "every round", "only the latest", {
                "Division 1": (D1R1, D1R2), "Division 2": (D2R1, D2R2),
            })

    async def set_the_sack(self, step: Step, points: int, before: str) -> None:
        """Set the limit at which a driver is sacked, which was *before*."""
        await self.setting(
            step, f"/attendance config autosack points:{points}",
            f"✅ Auto-sack threshold set to **{points}** point(s).\n"
            "A driver who reaches it is removed from **every seat in every division**, whichever division's points "
            "carried them over. To drop a driver to reserve only in the division where they missed rounds, use "
            "`/attendance config autoreserve` instead.",
            f"auto-sack threshold: {points} point(s) (was {before})", logged="/attendance config autosack",
        )

    async def sync(
        self, step: Step, command: str, given: str, reply: str, rounds: Sequence[Round], what: str,
    ) -> None:
        """Run a sync of a division's *what*, results or standings, which posts those of all its *rounds* again."""
        channel = rounds[0].here(what)
        before, jobs, said = self.standing(channel), [], []
        if what == "standings":
            # The opening classification stands where it was.
            before = before[2:]
        for round_ in rounds:
            lacking, tables = (self.results_as if what == "results" else self.standings_as)(round_, FINAL, step.number)
            jobs += [Notices({name: held}) for name, held in lacking.items()] if what == "results" else [Notices(lacking)]
            said += tables
        await step.command(f"{command} {given}")
        seen = await step.expect(
            replies=[Said(all_of(jobs).after(reply), goes_on=True)], posts={channel: said}, deleted=before,
            log=[
                self.success(command, f"division: {rounds[0].division}"),
                *(job.entry(f"{self.you} | `{command}`") for job in jobs),
            ],
            log_in_any_order=True,
        )
        self.check_replaced(step, rounds[0], before, seen)
        step.wrong += not_as_logged(self.run.discord.state, seen.replies, seen.log)

    async def keep(
        self, step: Step, choice: str, told: str, kept: str, was: str, rounds: Mapping[str, Sequence[Round]],
    ) -> None:
        """Choose which standings the channels keep, which puts every division's right: only those of its *rounds* are
        there afterwards, posted anew."""
        command = "/results standings keep"
        before = {division: self.standing(each[0].here("standings")) for division, each in rounds.items()}
        groups, posts, entries, rights = [], {}, [], []
        for division, each in rounds.items():
            right, jobs = f"{self.you} | putting {division}'s standings channel right", []
            for round_ in each:
                lacking, tables = self.standings_as(round_, FINAL, step.number)
                jobs.append(Notices(lacking))
                posts.setdefault(round_.here("standings"), []).extend(tables)
                entries.append(jobs[-1].entry(right))
            groups.append(all_of(jobs))
            rights.append(f"{right} | Success")
            entries.append(in_sections(in_code(f"{rights[-1]}\n  division: {division}\n  kept: {kept}"), groups[-1:]))
        await step.command(f"{command} rounds:{choice}")
        seen = await step.expect(
            replies=[Said(in_sections(
                f"✅ The standings channels now keep **{told}** standings. Each division's standings channel is being "
                "changed to match.", groups,
            ), goes_on=True)],
            posts=posts, deleted=[each for standing in before.values() for each in standing],
            log=[self.success(command, f"standings kept: {kept} (was {was})"), *entries], log_in_any_order=True,
        )
        step.check_logged_in_order(seen.log, f"{self.you} | {command} | Success", *rights)
        up = [seen.posts.get(each[0].here("standings"), []) for each in rounds.values()]
        step.check_order(*(posted(each) for each in up))
        for standing, new in zip(before.values(), up, strict=True):
            step.check_deleted_after(standing, new[-2:])
        state = self.run.discord.state
        step.wrong += not_as_logged(state, seen.replies, seen.log)
        for _first, entry in entries_of(seen.log):
            if entry.startswith(tuple(in_code(each) for each in rights)):
                step.wrong += not_as_logged(state, [entry], seen.log)

    # ── Part E — Round 3, the mystery round and the last ──────────────────

    async def part_e1(self) -> None:
        async with self.spec.step(62) as step:
            channel = D1R3.here("weather")
            step.check(not self.standing(channel), f"#{channel} is not empty before the notice")
            await self.advance(
                step,
                "🔮 The **Mystery Round notice** for **Division 1** — **Round 3** is on the change queue: it goes to the "
                "division forecast channel as soon as the queue reaches it.",
                # The bot has a mystery round's artwork itself, so the picture brings no notice.
                "phase: Mystery Round notice", *D1R3.lines,
                posts={channel: [Said("", pictures=(self.picture_of(
                    "weather_mystery", D1R3, {"round_number": "3"}, file="weather_mystery",
                ),))]},
            )
            await self.open_check_in(step, D1R3)
        async with self.spec.step(63) as step:
            await self.answer(step, D1R3, PASTES[63])
        async with self.spec.step(64) as step:
            await self.forecast(step, D2R3, 1)
            await self.open_check_in(step, D2R3)
            await self.forecast(step, D2R3, 2)
        async with self.spec.step(65) as step:
            await self.answer(step, D2R3, PASTES[65])
        async with self.spec.step(66) as step:
            await self.last_notice(step, D1R3, [])
            await self.last_notice(step, D2R3, [])
            await self.answer(step, D2R3, "<@9000000000000000045>, accept")
        async with self.spec.step(67) as step:
            await self.deadline(
                step, D1R3,
                "⚠️ **Reserve Distribution** — No reserve accepted, so none was placed. Still short: **Hotel Racing**.",
            )

        async with self.spec.step(68) as step:
            await self.open_submission(step, D1R3)
            await self.enter(step, D1R3, "Qualifying", PASTES[68])
        none = "; no sanction applies, this being the division's last round."
        warned = [
            limit(name, points, 3, none)
            for name, points in (("Adam Archer", 3), ("Dirk Dekker", 4), ("Ian Irwin", 3), ("Pim Prasert", 5))
        ]
        async with self.spec.step(69) as step:
            await self.enter_last(step, D1R3, PASTES[69], warnings=warned)
        async with self.spec.step(70) as step:
            question = await self.confirm(step, D1R3, warnings=warned)
            await self.approve_reports(step, D1R3, pressed=question)
        async with self.spec.step(71) as step:
            await self.close_appeals(step, D1R3)

    async def part_e2(self) -> None:
        async with self.spec.step(72) as step:
            await self.set_the_sack(step, 5, "3 point(s)")
            await self.recalculate(step)
        async with self.spec.step(73) as step:
            await self.forecast(step, D2R3, 3)
            await self.deadline(step, D2R3, *placed(
                ("Rory Reid", "Bravo Motorsport"), ("Stefan Sommer", "Hotel Racing"),
                short=("Bravo Motorsport", "Charlie GP"),
            ))
        async with self.spec.step(74) as step:
            await self.clean_up_forecast(step, D1R3)
            await self.clean_up_check_in(step, D1R3)
        async with self.spec.step(75) as step:
            await self.open_submission(step, D2R3)
            await self.enter(step, D2R3, "Qualifying", PASTES[75])
        async with self.spec.step(76) as step:
            await step.command("/season complete")
            why = (
                "Cannot complete season — the following rounds are not yet finalised:\n"
                "- Division 2 — Round 3 (Circuit Zandvoort)"
            )
            await step.expect(
                replies=[f"❌ {why}"], log=[f"⛔ `/season complete` refused for {self.you} — {why}"],
            )
        async with self.spec.step(77) as step:
            channel = D2R3.results_channel()
            typed = await step.send(channel, PASTES[77])
            await step.expect(
                posts={channel: [
                    "❌ Validation failed:\n"
                    f"- Row 20: driver <@{driver('Rory Reid').id}> has a lap gap (+x Laps) but appears after a DNF entry. "
                    "Finishing order must be: lead-lap finishers first, then lapped drivers (+x Laps), then DNS/DNF/DSQ.\n"
                    "Please correct and resubmit.",
                    prompt("Race"),
                ]},
                marked=[typed], unmarked=[typed],
                log=[
                    f"{self.you} | Results submitted | Refused\n  season: 1, division: Division 2\n"
                    f"  round: 3, session: Race\n  input:\n```\n{PASTES[77][:500]}\n```",
                ],
            )
        async with self.spec.step(78) as step:
            await self.enter_last(step, D2R3, PASTES[78])
        async with self.spec.step(79) as step:
            question = await self.confirm(step, D2R3)
            await self.approve_reports(step, D2R3, pressed=question)
        async with self.spec.step(80) as step:
            await self.close_appeals(step, D2R3)
        async with self.spec.step(81) as step:
            self.check_final_tables(step)
            await step.expect()
        async with self.spec.step(82) as step:
            await self.clean_up_forecast(step, D2R3)
            await self.clean_up_check_in(step, D2R3)

    async def recalculate(self, step: Step) -> None:
        """Run `/attendance sync` from Division 1's first round on, which sacks Pim Prasert."""
        round_, name = D1R3, "Pim Prasert"
        sanction = Sanction(
            name, "Sacked", "Sacked due to accumulation of attendance points.",
            "Pim Prasert has reached the 5 attendance point limit in order to be removed from all driving seats. "
            "Therefore, they have been removed from all driving seats effective immediately.",
            self.sanctioned("ATTENDANCE_AUTOSACK", name, "total=5 >= threshold=5"),
        )
        old = [*self.standing(round_.here("lineup")), *self.standing(round_.here("attendance"))]
        cards, card_jobs = self.cards_as(round_, sanction, with_banner=True)
        (sheet,), sheet_jobs = self.sheets_as(round_, step.number)
        jobs = [*card_jobs, self.lineup_notices("Division 1", step.number), *sheet_jobs]
        command = "/attendance sync"
        await step.command(f"{command} division:Division 1 round:1")
        seen = await step.expect(
            replies=[Said(all_of(jobs).after(
                "✅ Attendance of **Division 1** recalculated from round 1 on.\nSanctions applied:\n"
                f"- {named(name)} — autosack\nTheir announcements follow on the change queue.",
            ), goes_on=True)],
            posts={
                round_.here("verdicts"): cards, round_.here("lineup"): [self.lineup("Division 1", step.number)],
                round_.here("attendance"): [sheet],
            },
            deleted=old,
            log=[
                sanction.logged,
                self.success(command, "division: Division 1", "from round: 1", "sanctions applied: 1"),
                *(job.entry(f"{self.you} | `{command}`") for job in jobs),
            ],
            log_in_any_order=True,
        )
        step.check_logged_in_order(seen.log, sanction.logged, f"{self.you} | {command} | Success")
        step.check_order(*(posted(seen.posts.get(round_.here(what), [])) for what in ("verdicts", "lineup", "attendance")))
        self.check_replaced(step, round_, old, seen)
        step.wrong += not_as_logged(self.run.discord.state, seen.replies, seen.log)

    def check_final_tables(self, step: Step) -> None:
        """Hold the standings and the attendance sheets that stand, which no step has changed since, against the final
        tables the spec gives: `faults_of_the_tables` has held those against what each picture was checked for."""
        # Each with the step its standings were posted at, whose seats they show.
        for round_, at in ((D1R3, 71), (D2R3, 80)):
            totals = {name: attendance_of(round_.division, name, 80) for name in self.seats(round_.division, 80)}
            step.check(
                {name: total for name, total in totals.items() if total} == FINAL_ATTENDANCE[round_.division],
                f"The spec's attendance of {round_.division} is not what its own steps come to: {totals}",
            )
            pictures = [
                *zip(self.standing(round_.here("standings"))[-2:], self.standings_as(round_, FINAL, at)[1], strict=True),
                *zip(self.standing(round_.here("attendance")), [self.sheet_as(round_, 80)], strict=True),
            ]
            for message, said in pictures:
                drawing, picture = self.drawing(message), said.pictures[0]
                name = message.attachments[0].filename
                step.check(name == picture.filename, f"#{round_.here('standings')} holds {name}")
                if drawing is None:
                    # A checkpoint keeps no files, so a run that starts from one has none of the pictures before it.
                    if self.run.after is None or message.attachments[0].data:
                        step.wrong.append(f"{name} has no drawing to be read from")
                elif picture.shows is not None:
                    step.wrong += [f"{name} {fault}" for fault in picture.shows(drawing)]

    # ── Part F — An amendment ─────────────────────────────────────────────

    async def part_f(self) -> None:
        here, corrected = "amend-s1-division-1-r1", PASTES[84]
        async with self.spec.step(83) as step:
            asked = await step.command(
                "/results rounds amend division_name:Division 1 round_number:1 session:Race", picks=("session",),
            )
            offered = asked.offered.get("session")
            step.check(offered == ["Qualifying", "Race"], f"The sessions offered are {offered}")

            def tells(text: str) -> list[str]:
                want = f"✅ Amendment channel created: {self.channel(here)}"
                return [] if text == want else [f"is not {want!r}"]

            await step.expect(
                replies=[tells], made=[here],
                posts={here: [
                    Said(
                        "📋 **Amend Results — Round 1 (Division 1)**\nSessions: Race.\n"
                        "**Stage 1 of 3.** Paste each session's corrected results when asked, in the same format as a "
                        "first submission — the two sanction columns amendments used to take have been withdrawn. The "
                        "reports and appeals of these sessions are reviewed together in the two stages that follow.\n"
                        "Click **❌ Cancel Amendment** to abort and delete this channel.",
                        buttons=("❌ Cancel Amendment",),
                    ),
                    prompt("Race"),
                ]},
            )
            self.check_category(step, here)
            step.check_permissions(here, {
                "@everyone": ((), ("view",)),
                self.run.discord.state.bot.username: (("view", "send", "manage messages"), ()),
                "League Manager": (("view", "send"), ()), "League Admin": (("view", "send"), ()),
            })
        async with self.spec.step(84) as step:
            typed = await step.send(here, corrected)
            # The bot takes its ⏳ off once the message is gone, and minds no answer that it is.
            step.allow_refusal(
                f"DELETE /api/v10/channels/{typed.channel_id}/messages/{typed.id}/reactions/⏳/@me: 404, "
                "{'message': 'Unknown Message', 'code': 10008}",
            )
            await step.expect(
                marked=[typed], deleted=[typed],
                posts={here: [self.review_as(D1R1, step.number, staged=decided_at(20), amended=True)]},
                log=[
                    f"{self.you} | Amended results entered | Recorded\n  season: 1, division: Division 1\n"
                    "  round: 1, sessions: Race (Standard)\n"
                    "  Corrected classification recorded. Nothing is published until the report and appeal stages are "
                    "approved.",
                ],
            )
        async with self.spec.step(85) as step:
            review = self.review(D1R1, here)
            await step.press(review, "✅ Approve")
            await step.expect(
                replies=[
                    "✅ Round 1's amendment reports are approved (Division 1): 1 report kept. Its appeals stage is posted "
                    "below.",
                ],
                deleted=[review], posts={here: [self.appeals_as(D1R1, staged=decided_at(21), amended=True)]},
                log=["\n".join([
                    f"{self.you} | Amendment's reports approved | Recorded", "  round: 1 (Division 1), sessions: Race",
                    "  penalties applied: 1", f"    {named('Rafael Rossi')} — Race: 5 seconds added",
                    "      description: Gained an advantage leaving the track at Copse",
                    "      justification: Track limits, lap 12",
                    "  Nothing is published until the appeal stage is approved.",
                ])],
            )
        async with self.spec.step(86) as step:
            await self.rebuild(step, here)

    async def rebuild(self, step: Step, here: str) -> None:
        """Approve the appeals of the amendment in the channel *here*, upon which the whole of Division 1 is posted
        again, and the channel goes."""
        rounds = (D1R1, D1R2, D1R3)
        old = {what: self.standing(f"d1-{what}") for what in ("verdicts", "attendance", "results", "standings")}
        # Round 2's first banner and the card of the sanction under it, and Round 3's banner and card.
        kept = [old["verdicts"][at] for at in (4, 6, 9, 10)] if len(old["verdicts"]) == 11 else []
        step.check(bool(kept), f"#d1-verdicts holds {len(old['verdicts'])} messages before the rebuild, not 11")
        old["verdicts"] = [each for each in old["verdicts"] if each not in kept]
        jobs: list[Notices] = []
        posts: dict[str, list[Expected]] = {f"d1-{what}": [] for what in old}
        for round_, steps in ((D1R1, (20, 21)), (D1R2, (44, 46))):
            cards, notices = self.verdicts_as(round_, [each for at in steps for each in decided_at(at)])
            posts["d1-verdicts"] += cards
            jobs += notices
        sheets, notices = self.sheets_as(D1R3, step.number)
        posts["d1-attendance"] += sheets
        jobs += notices
        for round_ in rounds:
            lacking, tables = self.results_as(round_, FINAL, step.number)
            posts["d1-results"] += tables
            jobs += [Notices({name: held}) for name, held in lacking.items()]
        for round_ in rounds:
            lacking, tables = self.standings_as(round_, FINAL, step.number)
            posts["d1-standings"] += tables
            jobs.append(Notices(lacking))
        notice = "🎨 Rebuilding the division's results, standings and verdicts — one moment."
        await step.press(self.review(D1R1, here), "✅ Approve")
        seen = await step.expect(
            posts={
                **posts, here: [Said(notice, gone=True)],
                "bot-commands": [Said(all_of(jobs).after(
                    f"✅ Round 1 (Division 1) is amended: its appeals stage was approved by {self.me}, and the division's "
                    "channels are rebuilt in round order.",
                ), goes_on=True)],
            },
            deleted=[each for messages in old.values() for each in messages], removed=[here],
            log=[
                *(job.entry(f"{self.you} | the “✅ Approve” button of the appeals review of round 1 (Division 1)") for job in jobs),
                "\n".join([
                    f"{self.you} | Round amended | Success", "  season: 1, division: Division 1",
                    "  round: 1, sessions: Race", "  corrections applied: 1",
                    f"    {named('Rafael Rossi')} — Race: 2 seconds removed",
                    "      description: Appeal upheld in part: only the last lap counted",
                    "      justification: Onboard footage of laps 10 to 12", "  results changed, before → after:", "    Race",
                    f"      {named('Kevin Keller')}: P1, 1:25:12.345, 32 points, fastest lap 1:29.100 → "
                    "P2, 1:25:14.445, 27 points, fastest lap 1:29.450",
                    f"      {named('Hiro Hayashi')}: P2, 1:25:14.445, 27 points, fastest lap 1:29.450 → "
                    "P1, 1:25:12.345, 32 points, fastest lap 1:29.100",
                ]),
            ],
        )
        up = {what: seen.posts.get(f"d1-{what}", []) for what in old}
        everything = [each for messages in up.values() for each in messages]
        drawing = seen.posts.get(here, [])[:1]
        step.check_order(posted(drawing), *(posted(messages) for messages in up.values()))
        step.check_deleted_after(drawing, everything)
        step.check_deleted_after(old["verdicts"], everything)
        for what in ("attendance", "results", "standings"):
            for before, after in zip(old[what], up[what], strict=False):
                step.check_deleted_after([before], [after])
        for channel in seen.removed:
            step.check_order(posted(everything), removed(channel))
        step.wrong += not_as_logged(self.run.discord.state, seen.posts.get("bot-commands", []), seen.log)

    # ── Part G — Completing the season ────────────────────────────────────

    async def part_g(self) -> None:
        async with self.spec.step(87) as step:
            why = "All phases for all rounds and divisions have been executed. There is nothing left to advance."
            await step.command("/test-mode advance")
            await step.expect(
                replies=[f"ℹ️ {why}\nUse `/season complete` when all rounds are finalized to end the season."],
                log=[f"⛔ `/test-mode advance` refused for {self.you} — {why}"],
            )
        async with self.spec.step(88) as step:
            await self.complete(step)
        async with self.spec.step(89) as step:
            self.check_history(step)
            await step.command("/season status")
            await step.expect(replies=["ℹ️ No season is being raced on this server."])

    async def complete(self, step: Step) -> None:
        """Run `/season complete`, which posts what is final of each division and drops the saved backup."""
        command, label = "/season complete", "Final Classification"
        jobs: list[Notices] = []
        posts: dict[str, list[Expected]] = {}
        for round_ in (D1R3, D2R3):
            lacking, tables = self.standings_as(round_, label, step.number, final=True)
            sheets, notices = self.sheets_as(round_, step.number, final=True)
            jobs += [Notices(lacking), *notices]
            posts |= {round_.here("standings"): tables, round_.here("attendance"): sheets}
        reload = (
            "\n\n🔄 Reload Discord (Ctrl+R on desktop) before using the `/driver` and `/signup` commands, which have just "
            "changed. Reloading clears every reply only you can see, this one included."
        )

        def tells(text: str) -> list[str]:
            wrong = [] if text.endswith(reload) else [f"does not end with {reload!r}"]
            return wrong + all_of(jobs).after("✅ Season marked as complete.")(text.removesuffix(reload))

        await step.command(command)
        seen = await step.expect(
            replies=[Said(tells, goes_on=True)], posts=posts,
            log=[
                *(job.entry(f"{self.you} | `{command}`") for job in jobs), self.success(command, "season: Season #1"),
            ],
        )
        step.check_order(*(posted(seen.posts.get(channel, [])) for channel in posts))
        step.passed_over.append("Reloading Discord: the fake one always offers the commands as last synced")
        replies = "\n".join(each.content for each in seen.replies)
        step.wrong += not_as_logged(self.run.discord.state, [replies.removesuffix(reload)], seen.log)
        for name, there in (
            ("bot.bkup.db", False), ("scheduler.bkup.db", False), ("backup.lock", False), ("bot.db", True),
            ("scheduler.db", True),
        ):
            step.check((self.run.folder.bot / name).exists() == there, f"{name} is {'gone' if there else 'still there'}")

    def check_history(self, step: Step) -> None:
        """Ask the bot's database what step 89 asks it."""
        with closing(sqlite3.connect(f"file:{self.run.folder.bot / 'bot.db'}?mode=ro", uri=True)) as db:
            for query, wanted in (
                ("SELECT COUNT(*) FROM driver_profiles WHERE is_test_driver = 1;", (45,)),
                (
                    "SELECT COUNT(*), COUNT(driver_profile_id) FROM driver_history_entries WHERE season_number = 1;",
                    (46, 46),
                ),
                ("SELECT test_mode_active FROM server_configs;", (0,)),
                ("SELECT COUNT(*) FROM driver_profiles WHERE former_driver = 1;", (45,)),
                ("SELECT COUNT(*) FROM team_seats WHERE driver_profile_id IS NOT NULL;", (44,)),
                ("SELECT COUNT(*) FROM driver_season_assignments;", (44,)),
            ):
                came = db.execute(query).fetchall()
                step.check(came == [wanted], f"{query} gives {came}, not {[wanted]}")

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

    def sanctioned(self, what: str, name: str, how: str) -> str:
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
        given_at: dict[str, list[tuple[float, float]]] = {}
        for at in (6, 11):
            for name, answer in answers_of(PASTES[at]):
                given.setdefault(name, []).append(WORDS[answer])
                given_at.setdefault(name, []).append(self.answered[at])
        between = [each for held in given_at.values() for each in held]
        words = [
            f"**Check-in answers, Division 1, {D1R1.titled}**",
            *("\n".join([f"{named(name)} — standing: {told[-1]}", *(f"  <time> {word}" for word in told)])
              for name, told in given.items()),
        ]

        def tells(text: str) -> list[str]:
            times = [int(each) for each in re.findall(r"<t:(\d+):f>", text)]
            came, want = re.sub(r"<t:\d+:f>", "<time>", text).replace("\n\n", "\n"), "\n".join(words)
            wrong = [] if came == want else [f"does not read as the spec has it:\n{want}"]
            if len(times) != len(between) or not all(
                int(began) <= each <= ended for each, (began, ended) in zip(times, between, strict=False)
            ):
                wrong.append(f"gives the answers the times {times}, and they were given within {between}")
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
    (3, FullSeason.part_a), (21, FullSeason.part_b), (31, FullSeason.part_c), (46, FullSeason.part_d1),
    (61, FullSeason.part_d2), (71, FullSeason.part_e1), (82, FullSeason.part_e2),
    (86, FullSeason.part_f), (LAST, FullSeason.part_g),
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
    if season.spec.reached_its_end and run.bot.running:
        await run.bot.stop()
        season.spec.nothing_more()
