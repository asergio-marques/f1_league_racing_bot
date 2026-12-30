"""The script of `tests/e2e/02-points-and-syncs.md`, step by step and by the same numbers. The two are changed together.

It restores the saved base, works the points configurations, races one round, and changes the points it was scored by. The
season is still running at its end.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from ..fake_discord.messages import Message
from ..notices import Notices, not_as_logged
from ..run import Run
from ..steps import Said, Step, in_code, posted
from .changing import CONFIRMED, Changing
from .fixture import GRANTED, TEAMS, drivers_of
from .full_season_tables import PASTES
from .league import last_of
from .playing import begin, play
from .season import FINAL, still_short
from .season_results import drivers_told, faults_of_the_tables, teams_told
from .story import CALENDAR, STANDARD, Points, Story

NAME = "02-points-and-syncs"
LAST = 35

ONE, TWO = "Division 1", "Division 2"
(D1R1, D1R2, D1R3), (D2R1, D2R2, D2R3) = CALENDAR.values()

#: Nobody answers the call: whoever holds a seat is charged for that, and Adam Archer, who does not race, for his absence.
CHARGED = {each.name: 2 if each.name == "Adam Archer" else 1 for each in drivers_of(ONE)}

STORY = Story(
    rounds=(
        (0, ONE, CALENDAR[ONE]), (0, TWO, CALENDAR[TWO]),
        (34, ONE, (D1R1, D1R2.but(called_off=True), D1R3)),
    ),
    pastes=PASTES, raced={(ONE, 1): {"Qualifying": ((18, 17),), "Race": ((18, 18),)}},
    points=((0, STANDARD), (30, Points((5, 3, 1), STANDARD.sprint, (35, *STANDARD.race[1:]), 5, 10))),
    charged=((19, ONE, CHARGED),),
)

#: The totals the spec writes out.
STANDINGS = {
    (19, ONE, 1, False): drivers_told("""Kevin Keller 34, Hiro Hayashi 30, Rafael Rossi 25, Emil Engel 21,
        Bruno Bianchi 18, Samuel Shaw 15, Olivier Orsini 13, Ian Irwin 11, Mateo Morales 9, Carlos Cortes 7, Ugo Ulivi 5,
        Willem Wouters 4, Liam Lavoie 3, Gabriel Gomes 2, Quinn Quayle 1"""),
    (30, ONE, 1, False): drivers_told("""Kevin Keller 43, Hiro Hayashi 32, Rafael Rossi 25, Emil Engel 21,
        Bruno Bianchi 18, Samuel Shaw 15, Olivier Orsini 13, Ian Irwin 11, Mateo Morales 9, Carlos Cortes 7, Ugo Ulivi 5,
        Willem Wouters 4, Liam Lavoie 3, Gabriel Gomes 2, Quinn Quayle 1"""),
    (30, ONE, 1, True): teams_told("""Foxtrot Motorsport 46, Delta Racing 34, India Motorsport 26, Alpha Racing 22,
        Charlie GP 21, Juliett GP 15, Hotel Racing 13, Echo Racing 11, Golf GP 9, Bravo Motorsport 7, Kilo Racing 5"""),
}

#: What a feature race scores by Standard, as a view of it says.
FEATURE_RACE = tuple(f"P{place}: {points} pts" for place, points in enumerate(STANDARD.race, start=1))

LADDER = "Test Ladder"
XML = """\
<config>
  <session>
    <type>Sprint Race</type>
    <position id="1">8</position>
    <position id="2">6</position>
    <position id="3">4</position>
    <fastest-lap limit="8">1</fastest-lap>
  </session>
  <session>
    <type>Feature Qualifying</type>
    <position id="1">2</position>
    <position id="2">1</position>
  </session>
</config>"""

OUT_OF_ORDER = "A lower position cannot be worth as much as the one above it."
CHANGES = (
    "Standard, Feature Qualifying, P1: 3 → 5", "Standard, Feature Qualifying, P2: 2 → 3",
    "Standard, Feature Race, P1: 30 → 35", "Standard, Feature Race, fastest lap: 2 → 5",
    "Standard, Feature Race, fastest lap position limit: 15 → 10",
)


def view(name: str, sessions: Mapping[str, Sequence[str]]) -> str:
    """The configuration *name*, with the lines of each of its *sessions*."""
    return "\n\n".join([f"**{name}**", *(
        "\n".join([f"*{session}*", *(f"  {line}" for line in lines)]) for session, lines in sessions.items()
    )])


class PointsAndSyncs(Changing):
    """The spec's parts."""

    # ── Part A — Restoring the base ───────────────────────────────────────

    async def part_a(self) -> None:
        async with self.spec.step(1) as step:
            await begin(self, step)

    # ── Part B — The points configurations ────────────────────────────────

    async def part_b(self) -> None:
        bulk = f"/results config bulk-session name:{LADDER} session:Feature Race"
        async with self.spec.step(2) as step:
            await self.views(step, "scope:Season name:Standard session:Feature Race", view("Standard", {
                "Feature Race": [*FEATURE_RACE, "FL bonus: 2 pts (top 15 eligible)"],
            }))

        async with self.spec.step(3) as step:
            await self.setting(
                step, f"/results config add name:{LADDER}", f"✅ Config **{LADDER}** created. All positions default to 0 points.",
                f"config: {LADDER}", logged="/results config add",
            )
        async with self.spec.step(4) as step:
            await self.set_position(step, LADDER, 1, 25, "not set")
        async with self.spec.step(5) as step:
            await self.set_position(
                step, LADDER, 2, 30, "not set",
                f"⚠️ **{LADDER}**'s Feature Race table is now out of order:", "- position 1 (25 pts) < position 2 (30 pts)",
                f"{OUT_OF_ORDER} The change has been saved, but a season cannot be approved on this table.",
            )

        async with self.spec.step(6) as step:
            await self.bulk(step, bulk, "Bulk Set Session Points", "1, 26\nfirst, 10\n3, -2")
            faults = "- Invalid position 'first' on line: 'first, 10'\n- Points must be >= 0, got -2 on line: '3, -2'"
            await step.expect(
                replies=["❌ Nothing was applied: 2 line(s) of the paste could not be read. Correct them and paste the whole "
                         f"table again.\n{faults}"],
                log=[f"⛔ `/results config bulk-session` refused for {self.you} — 2 line(s) of the paste could not be read:\n"
                     f"{faults}"],
            )
            await self.bulk(step, bulk, "Bulk Set Session Points", "2, 18\n3, 15\n4, 12\n4, 10")
            await step.expect(
                replies=[f"✅ Applied to config **{LADDER}** (Feature Race):\n  P2 → 18 pts\n  P3 → 15 pts\n  P4 → 10 pts\n"
                         "⚠️ Notes:\n- Duplicate position 4: previous value 12 overridden by 10"],
                log=[f"{self.you} | /results config bulk-session | 3 change(s)\n"
                     f"  config: {LADDER}, session: Feature Race\n  P2 → 18 pts (was 30 pts)\n  P3 → 15 pts (was not set)\n"
                     "  P4 → 10 pts (was not set)"],
            )

        async with self.spec.step(7) as step:
            await self.bulk(step, bulk, "Bulk Set Session Points", "1, 25\n2, 18")
            await step.expect(
                replies=[f"ℹ️ Nothing changed: every position pasted already stands in config **{LADDER}**."],
                log=[f"{self.you} | /results config bulk-session | Nothing changed\n"
                     f"  config: {LADDER}, session: Feature Race\n  P1 → 25 pts\n  P2 → 18 pts"],
            )

        async with self.spec.step(8) as step:
            await step.command("/results config session name:Nope session:Feature Race position:1 points:25")
            await step.expect(
                replies=["❌ Config **Nope** not found."],
                log=[f"⛔ `/results config session` refused for {self.you} — Config **Nope** not found."],
            )

        async with self.spec.step(9) as step:
            await self.setting(
                step, f"/results config fl name:{LADDER} session:Feature Race points:3",
                f"✅ Set fastest-lap bonus for **Feature Race** → 3 pts in config **{LADDER}**.", f"config: {LADDER}",
                "session: Feature Race, fastest-lap bonus: 3 point(s) (was 0 point(s))", logged="/results config fl",
            )
        async with self.spec.step(10) as step:
            await self.setting(
                step, f"/results config fl-plimit name:{LADDER} session:Feature Race limit:10",
                f"✅ Set fastest-lap position limit for **Feature Race** → top 10 eligible in config **{LADDER}**.",
                f"config: {LADDER}", "session: Feature Race, fastest-lap position limit: top 10 (was no limit)",
                logged="/results config fl-plimit",
            )

        async with self.spec.step(11) as step:
            form = await step.command(f"/results config xml-import name:{LADDER}")
            await step.fill_in(form, "XML Points Config Import", {"XML payload": XML})
            await step.expect(
                replies=[f"✅ Config **{LADDER}** updated:\n  **Sprint Race**: 3 position(s) updated\n"
                         "  **Feature Qualifying**: 2 position(s) updated\n  **Sprint Race** FL: 1 pts, limit P8"],
                log=[self.success(
                    "/results config xml-import", f"config: {LADDER}",
                    "Sprint Race: P1 8 (was not set), P2 6 (was not set), P3 4 (was not set)",
                    "Feature Qualifying: P1 2 (was not set), P2 1 (was not set)",
                    "Sprint Race fastest lap: 1 pts, limit P8 (was 0 pts)",
                )],
            )

        async with self.spec.step(12) as step:
            await self.views(step, f"scope:Server name:{LADDER}", view(LADDER, {
                "Feature Qualifying": ["P1: 2 pts", "P2: 1 pts"],
                "Feature Race": ["P1: 25 pts", "P2: 18 pts", "P3: 15 pts", "P4: 10 pts", "FL bonus: 3 pts (top 10 eligible)"],
                "Sprint Race": ["P1: 8 pts", "P2: 6 pts", "P3: 4 pts", "FL bonus: 1 pts (top 8 eligible)"],
            }))

        async with self.spec.step(13) as step:
            await self.set_position(step, "Standard", 1, 40, "30")

        async with self.spec.step(14) as step:
            for scope, first in (("Season", 30), ("Server", 40)):
                await self.views(step, f"scope:{scope} name:Standard session:Feature Race", view("Standard", {
                    "Feature Race": [f"P1: {first} pts", *FEATURE_RACE[1:], "FL bonus: 2 pts (top 15 eligible)"],
                }))

        async with self.spec.step(15) as step:
            await self.setting(
                step, f"/results config remove name:{LADDER}", f"✅ Config **{LADDER}** removed.", f"config: {LADDER}",
                logged="/results config remove",
            )

        async with self.spec.step(16) as step:
            await step.command("/results config list scope:Server")
            holds = "  Sprint Qualifying, Sprint Race, Feature Qualifying, Feature Race"
            await step.expect(replies=[
                f"**Points configurations — this server**\n\n**Half Points**\n{holds}\n**Standard**\n{holds}\n\n"
                "2 configurations.",
            ])

    async def views(self, step: Step, of: str, says: str) -> None:
        await step.command(f"/results config view {of}")
        await step.expect(replies=[says])

    async def set_position(self, step: Step, name: str, place: int, points: int, was: str, *warned: str) -> None:
        """Set what a *place* in the feature race scores in the server's configuration *name*, which *was* something else, and
        which the reply *warned* of."""
        await self.setting(
            step, f"/results config session name:{name} session:Feature Race position:{place} points:{points}",
            "\n".join([f"✅ Set **Feature Race** position {place} → {points} pts in config **{name}**.", *warned]),
            f"config: {name}", f"session: Feature Race, position: {place}, points: {points} (was {was})",
            logged="/results config session",
        )

    async def bulk(self, step: Step, line: str, title: str, paste: str) -> None:
        await step.fill_in(await step.command(line), title, {"position, points — one per line": paste})

    # ── Part C — One round raced ──────────────────────────────────────────

    async def part_c(self) -> None:
        async with self.spec.step(17) as step:
            for round_ in (D1R1, D2R1):
                await self.forecast(step, round_, 1)
                await self.open_check_in(step, round_)
            for round_ in (D1R1, D2R1):
                await self.forecast(step, round_, 2)
            for round_ in (D1R1, D2R1):
                await self.last_notice(step, round_, [each.name for each in drivers_of(round_.division)])
            await self.forecast(step, D1R1, 3)
            await self.deadline(step, D1R1, still_short(team.name for team in TEAMS))
            await self.open_submission(step, D1R1)

        async with self.spec.step(18) as step:
            await self.enter(step, D1R1, "Qualifying", PASTES[17])
            await self.enter_last(step, D1R1, PASTES[18])
        async with self.spec.step(19) as step:
            await self.approve_reports(step, D1R1, pressed=await self.confirm(step, D1R1))
            await self.close_appeals(step, D1R1)

    # ── Part D — Amending the season's points ─────────────────────────────

    async def part_d(self) -> None:
        async with self.spec.step(20) as step:
            await self.toggle(step)
        async with self.spec.step(21) as step:
            await self.stage_position(step, "Standard", 1, 35, 30)
        async with self.spec.step(22) as step:
            await self.setting(
                step, "/results amend fl name:Standard session:Feature Race points:5",
                "✅ Updated in modification store: **Standard** Feature Race FL bonus → 5 pts.", "config: Standard",
                "session: Feature Race, fastest-lap bonus: 5 point(s) (was 2 point(s))", logged="/results amend fl",
            )
        async with self.spec.step(23) as step:
            await self.setting(
                step, "/results amend fl-plimit name:Standard session:Feature Race limit:10",
                "✅ Updated in modification store: **Standard** Feature Race FL position limit → top 10.", "config: Standard",
                "session: Feature Race, fastest-lap position limit: top 10 (was top 15)", logged="/results amend fl-plimit",
            )

        async with self.spec.step(24) as step:
            await self.bulk(
                step, "/results amend bulk-session name:Standard session:Feature Qualifying", "Bulk Amend Session Points",
                "1, 5\n2, 3\n3, 1",
            )
            await step.expect(
                replies=["✅ Amended in modification store for config **Standard** (Feature Qualifying):\n"
                         "  P1 → 5 pts\n  P2 → 3 pts\n  P3 → 1 pts"],
                log=[f"{self.you} | /results amend bulk-session | 3 change(s)\n"
                     "  config: Standard, session: Feature Qualifying\n  P1 → 5 pts (was 3 pts)\n  P2 → 3 pts (was 2 pts)\n"
                     "  P3 → 1 pts"],
            )

        async with self.spec.step(25) as step:
            await self.stage_position(
                step, "Standard", 2, 40, 27, "⚠️ **Standard**'s Feature Race table is now out of order:",
                "- position 1 (35 pts) < position 2 (40 pts)",
                f"{OUT_OF_ORDER} The change has been staged, but this amendment cannot be approved on this table.",
            )
            why = (
                "Cannot disable amendment mode — uncommitted changes exist. Use `/results amend revert` to discard or "
                "`/results amend review` to apply."
            )
            await step.command("/results amend toggle")
            await step.expect(
                replies=[f"❌ {why}"], log=[f"⛔ `/results amend toggle` refused for {self.you} — {why}"],
            )

        fault = "Config 'Standard', Feature Race: position 1 (35 pts) < position 2 (40 pts)"
        async with self.spec.step(26) as step:
            panel = await self.review_amendment(
                step, [*CHANGES[:3], "Standard, Feature Race, P2: 27 → 40", *CHANGES[3:]],
                "⚠️ **These changes cannot be approved — the points would be out of order:**", f"- {fault}",
                f"{OUT_OF_ORDER} Repair the staged table, or `/results amend revert` to start again from the season's own.", "",
            )
        async with self.spec.step(27) as step:
            await step.press(panel, APPROVE)
            why = "Amendment not approved — the points would be out of order:"
            await step.expect(
                changed=[(panel, CONFIRMED)],
                replies=[f"❌ {why}\n- {fault}\nNothing has been changed. The staged changes are still there to repair."],
                log=[f"⛔ `/results amend review` refused for {self.you} — {why}\n{fault}"],
            )

        async with self.spec.step(28) as step:
            await self.stage_position(step, "Standard", 2, 27, 40)
        async with self.spec.step(29) as step:
            panel = await self.review_amendment(step, CHANGES)
        async with self.spec.step(30) as step:
            await self.approve_amendment(step, panel)

        async with self.spec.step(31) as step:
            await self.views(step, "scope:Season name:Standard session:Feature Race", view("Standard", {
                "Feature Race": ["P1: 35 pts", *FEATURE_RACE[1:], "FL bonus: 5 pts (top 10 eligible)"],
            }))

        async with self.spec.step(32) as step:
            await self.toggle(step)
            await self.stage_position(step, "Half Points", 1, 16, 15)
        async with self.spec.step(33) as step:
            await self.setting(
                step, "/results amend revert", "✅ Modification store reverted to current season points.",
                logged="/results amend revert",
            )

    async def toggle(self, step: Step) -> None:
        await self.setting(
            step, "/results amend toggle", "✅ Amendment mode enabled. Modification store initialised.",
            "amendment mode: enabled (was disabled)", logged="/results amend toggle",
        )

    async def stage_position(self, step: Step, name: str, place: int, points: int, was: int, *warned: str) -> None:
        """Stage what a *place* in the feature race is to score in the season's configuration *name*."""
        await self.setting(
            step, f"/results amend session name:{name} session:Feature Race position:{place} points:{points}",
            "\n".join([f"✅ Updated in modification store: **{name}** Feature Race P{place} → {points} pts.", *warned]),
            f"config: {name}", f"session: Feature Race, position: {place}, points: {points} (was {was})",
            logged="/results amend session",
        )

    async def review_amendment(self, step: Step, changes: Sequence[str], *faults: str) -> Message:
        """Ask to review what is staged, which lists the *changes* and any *faults*. Gives the panel."""
        await step.command("/results amend review")
        seen = await step.expect(
            replies=[Said("\n".join([
                f"**{len(changes)} changes staged:**", *changes, "", *faults,
                "Approve these changes? **Keep it** leaves them staged, with amendment mode still on.",
            ]), buttons=(APPROVE, "Keep it"))],
            log=[f"{self.you} | /results amend review | Review posted"],
        )
        return last_of(seen.replies)

    async def approve_amendment(self, step: Step, panel: Message) -> None:
        """Approve what the *panel* lists, which scores the round raced again and posts all that follows from it."""
        sheets, sheet_jobs = self.sheets_as(D1R1, step.number)
        jobs, posts = self.published(D1R1, FINAL, step.number)
        jobs = [*sheet_jobs, *jobs]
        old = [
            *self.standing("d1-attendance"), *self.results_up(D1R1), *self.standings_up(D1R1, step.number - 1),
        ]
        seen = await self.confirm_it(
            step, panel, APPROVE, "✅ Amendment approved. All standings recomputed and reposted.",
            log=[self.success(
                "/results amend review", "season: 1", f"points changed: {'; '.join(CHANGES)}",
                "rounds rescored and reposted: 1 across 1 division(s)",
            )],
            jobs=jobs, caused="`/results amend review`", posts={"d1-attendance": sheets, **posts}, deleted=old,
        )
        self.check_replaced(step, D1R1, old, seen)
        step.check_order(*(posted(seen.posts.get(f"d1-{what}", [])) for what in ("attendance", "results", "standings")))

    # ── Part E — A round called off, and a standings channel moved ────────

    async def part_e(self) -> None:
        async with self.spec.step(34) as step:
            await self.cancel_round(step, D1R2)

        async with self.spec.step(35) as step:
            await step.by_hand("make #d1-standings-new", self.tester.make_channel("d1-standings-new", allow=GRANTED))
            was, to = self.channel("d1-standings"), self.channel("d1-standings-new")
            old = self.standings_up(D1R1, step.number)
            lacking, tables = self.standings_as(D1R1, FINAL, step.number)
            drawn = Notices(lacking)
            carried = f"Carrying the standings of **{ONE}** from {was} to {to}"
            await step.command(f"/results channel standings name:{ONE} channel:#d1-standings-new")
            seen = await step.expect(
                replies=[Said(drawn.after(
                    f"✅ Standings channel for **{ONE}** updated to {to}. The standings already up are being moved across.",
                ), goes_on=True)],
                posts={"d1-standings-new": [*tables]}, deleted=old,
                log=[
                    self.success("/results channel standings", f"division: {ONE}", f"channel: #d1-standings-new (was {was})"),
                    drawn.entry(f"{self.you} | {carried}"),
                    drawn.after(in_code(self.success(carried, f"division: {ONE}", f"from: {was}", f"to: {to}"))),
                ],
            )
            step.check_deleted_after(old, seen.posts.get("d1-standings-new", []))
            step.wrong += not_as_logged(self.run.discord.state, seen.replies, seen.log)
            await step.by_hand("delete #d1-standings-new", self.tester.delete_channel("d1-standings-new"))
            await step.expect()


APPROVE = "📝 Approve the changes"

#: The spec's parts, in order, by the step each ends with.
PARTS = (
    (1, PointsAndSyncs.part_a), (16, PointsAndSyncs.part_b), (19, PointsAndSyncs.part_c), (33, PointsAndSyncs.part_d),
    (LAST, PointsAndSyncs.part_e),
)


async def script(run: Run) -> None:
    run.wrong += faults_of_the_tables(STORY, STANDINGS)
    await play(PointsAndSyncs(run, NAME, LAST, STORY), PARTS)
