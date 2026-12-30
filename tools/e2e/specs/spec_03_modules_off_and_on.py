"""The script of `tests/e2e/03-modules-off-and-on.md`, step by step and by the same numbers. The two are changed together.

It restores the saved base, switches the modules off while its season runs and on again once that is cancelled. A second
season is being set up at its end.
"""
from __future__ import annotations

from collections.abc import Sequence

from ..run import Run
from ..steps import Said, Step, Text
from .changing import Changing, asks_about
from .playing import begin, play
from .season import heading_of, untouched
from .spec_00_base import IMAGE_OUTPUTS, opening
from .story import CALENDAR, Round, Story

NAME = "03-modules-off-and-on"
LAST = 25

ONE, TWO = "Division 1", "Division 2"
(D1R1, D1R2, D1R3), (D2R1, D2R2, D2R3) = CALENDAR.values()

STORY = Story(rounds=(
    (0, ONE, CALENDAR[ONE]), (0, TWO, CALENDAR[TWO]),
    # The first round of each is over by then, with no results.
    (14, ONE, (D1R1, *(each.but(called_off=True) for each in (D1R2, D1R3)))),
    (14, TWO, (D2R1, *(each.but(called_off=True) for each in (D2R2, D2R3)))),
))

RELOAD = (
    "🔄 Reload Discord (Ctrl+R on desktop) before using the `/driver` and `/signup` commands, which have just changed. "
    "Reloading clears every reply only you can see, this one included."
)
RELOADING = "Reloading Discord: the fake one always offers the commands as last synced"


def calendar_text(rounds: Sequence[Round]) -> str:
    """The calendar of a division as text, each round called off struck through."""
    lines = [f"Round {each.number}: {each.track.name} — <t:{each.start.timestamp():.0f}:F>" for each in rounds]
    return "\n".join([f"📅 **{rounds[0].division} — Race Calendar**", *(
        f"~~{line}~~ — Cancelled" if each.called_off else line for line, each in zip(lines, rounds, strict=True)
    )])


def holds(*lines: str) -> Text:
    """A check of a text that has each of *lines* among its own."""
    def check(text: str) -> list[str]:
        came = text.split("\n")
        return [f"has no line {line!r}" for line in lines if line not in came]
    return check


class ModulesOffAndOn(Changing):
    """The spec's parts."""

    # ── Parts A and B — Restoring the base, and two settings ──────────────

    async def part_a(self) -> None:
        async with self.spec.step(1) as step:
            await begin(self, step)
        async with self.spec.step(2) as step:
            for name, points, called, before in (
                ("no-rsvp-penalty", 2, "No-RSVP penalty", "1 point(s)"), ("autoreserve", 6, "Auto-reserve threshold", "disabled"),
            ):
                await self.setting(
                    step, f"/attendance config {name} points:{points}", f"✅ {called} set to **{points}** point(s).",
                    f"{called[0].lower()}{called[1:]}: {points} point(s) (was {before})", logged=f"/attendance config {name}",
                )

    async def switch(self, step: Step, module: str, reply: str, *, on: bool = False, channels: Sequence[str] = ()) -> None:
        """Switch *module* on, or off, with nothing left to do after it."""
        act = "enable" if on else "disable"
        await self.setting(step, f"/module {act} module_name:{module}", reply, logged=f"/module {act} {module}", channels=channels)

    async def withdraw(
        self, step: Step, module: str, reply: str, done: str, note: str, what: str, *beneath: str,
    ) -> None:
        """Switch *module* off while something of Division 1's stands in its channel for *what*: the *note* takes its place,
        and the log says it is *done*, with the lines *beneath*."""
        channel = D1R1.here(what)
        old = self.standing(channel)
        step.check(len(old) == 1, f"#{channel} holds {len(old)} messages before the switch")
        await step.command(f"/module disable module_name:{module}")
        seen = await step.expect(
            replies=[reply], posts={channel: [Said(note, silent=True)]}, deleted=old,
            log=[
                self.success(f"/module disable {module}"),
                "\n".join([f"{self.you} | /module disable {module} | {done}", *(f"  {line}" for line in beneath)]),
            ],
        )
        step.check_deleted_after(old, seen.posts.get(channel, []))

    # ── Part C — Weather off ──────────────────────────────────────────────

    async def part_c(self) -> None:
        async with self.spec.step(3) as step:
            await self.forecast(step, D1R1, 1)
        async with self.spec.step(4) as step:
            await self.withdraw(
                step, "weather",
                "✅ Weather module disabled. All scheduled weather jobs have been cancelled.\n"
                "The forecasts still posted will be replaced by a note that they are no longer valid.",
                "Forecasts withdrawn",
                f"📢 **Weather Forecasts Withdrawn: {ONE}**\n"
                "The weather module has been switched off. The forecasts posted here are no longer valid, and no further "
                "forecasts will be posted this season.",
                "weather",
            )
        async with self.spec.step(5) as step:
            await self.status(step, *(
                [heading_of(division, rounds[0]), *(line for each in rounds for line in untouched(each, weather=False))]
                for division, rounds in CALENDAR.items()
            ))
        async with self.spec.step(6) as step:
            await step.command(f"/weather channel name:{ONE} channel:#d1-weather")
            why = "The Weather module is not enabled."
            await step.expect(replies=[f"❌ {why}"], log=[f"⛔ `/weather channel` refused for {self.you} — {why}"])
        async with self.spec.step(7) as step:
            await self.open_check_in(step, D1R1)

    # ── Parts D and E — Attendance and images off ─────────────────────────

    async def part_d(self) -> None:
        async with self.spec.step(8) as step:
            await self.withdraw(
                step, "attendance",
                "✅ Attendance module disabled.\n"
                "The check-in calls still posted will be replaced by a note that they are no longer valid.",
                "Check-in calls withdrawn",
                f"📢 **Check-in Closed: {ONE}**\n"
                "The attendance module has been switched off. The check-in calls posted here are no longer valid: there is "
                "nothing further to answer this season, and no further attendance points will be charged.",
                "rsvp", *self.answers_beneath(D1R1, step.number),
            )

        async with self.spec.step(9) as step:
            await self.switch(
                step, "images",
                "✅ Image module disabled. Every aspect reverts to text output.\n"
                "Your configuration is kept — re-enabling restores it exactly.",
            )
        async with self.spec.step(10) as step:
            before = self.standing("d1-calendar")
            await step.command(f"/division calendar-sync name:{ONE}")
            seen = await step.expect(
                replies=[f"✅ Calendar for **{ONE}** reposted as text."],
                posts={"d1-calendar": [calendar_text(CALENDAR[ONE])]}, deleted=before,
                log=[self.success("/division calendar-sync", f"division: {ONE}", "posted as: text")],
            )
            step.check_deleted_after(before, seen.posts.get("d1-calendar", []))

    # ── Part F — Results off ──────────────────────────────────────────────

    async def part_f(self) -> None:
        async with self.spec.step(11) as step:
            await self.open_submission(step, D1R1)

        async with self.spec.step(12) as step:
            button = "🔌 Disable and delete the results"
            question = await self.ask(step, "/module disable module_name:results", (
                "⚠️ **Disabling Results & Standings destroys this season's results.**\n"
                "The season is running, and switching the module off does not pause it. If you continue:\n"
                "- every classification recorded this season is deleted, and every standing computed from them;\n"
                "- every results and standings message already posted is removed from its channel;\n"
                "- every penalty and appeal verdict already announced is removed from the verdicts channel, with the banner "
                "heading it;\n"
                "- every round still waiting on results, report verdicts or appeal verdicts is closed as final with no "
                "results;\n"
                "- no further results are collected for the rest of the season.\n"
                "**None of this can be undone**, and the module cannot be switched back on until the season ends.\n"
                "Your points configurations, the season's copy of them, and every division's channels are kept, and so are any "
                "auto-sack and auto-reserve announcements in the verdicts channel."
            ), button)
            tables = [each for tier in (1, 2) for each in self.standing(f"d{tier}-standings")]
            step.check(len(tables) == 4, f"{len(tables)} opening classifications stand before the switch")
            await self.confirm_it(
                step, question, button,
                "✅ Results & Standings module disabled.\n"
                "🗑️ This season's results are gone: 0 session result(s) and 0 standings row(s) deleted, 4 results and standings "
                "message(s) and 0 verdict(s) removed, 1 round(s) closed with no results.\n"
                "Points configurations, division channels and the standings setting are kept.",
                log=[
                    self.success(
                        "/module disable results", "season results deleted: 0 session results, 0 standings rows",
                        "rounds closed with no results: 1", "messages to remove: 4 results and standings, 0 verdicts",
                    ),
                    f"{self.you} | /module disable results | Messages removed\n"
                    "  results and standings messages removed: 4\n  verdicts removed: 0",
                ],
                log_in_any_order=False, deleted=tables, removed=[D1R1.results_channel()],
            )

        async with self.spec.step(13) as step:
            await self.advance(
                step,
                f"⏩ The start of **{TWO}** — **Round 1** (**{D2R1.track.name}**) is on the change queue: with results off, the "
                "round closes as final as soon as the queue reaches it.",
                "phase: round start (on the change queue)", f"division: {TWO}", "round: Round 1",
            )
            await step.command("/season status")
            await step.expect(replies=[Said(holds("  🏁 Round start — ✅ Start done", heading_of(TWO, D2R2)), goes_on=True)])

    # ── Part G — Ending the season, and back on ───────────────────────────

    async def part_g(self) -> None:
        async with self.spec.step(14) as step:
            button = "🗑️ Cancel the season"
            question = await self.ask(step, "/season cancel", asks_about(), button)
            before = {f"d{tier}-calendar": self.standing(f"d{tier}-calendar") for tier in (1, 2)}
            seen = await self.confirm_it(
                step, question, button, f"✅ Season cancelled.\n\n{RELOAD}", log=[self.success("/season cancel")],
                posts={
                    f"d{tier}-calendar": [calendar_text(self.story.rounds_of(division, step.number))]
                    for tier, division in ((1, ONE), (2, TWO))
                },
                deleted=[each for messages in before.values() for each in messages],
            )
            for channel, messages in before.items():
                step.check_deleted_after(messages, seen.posts.get(channel, []))
            step.passed_over.append(RELOADING)

        async with self.spec.step(15) as step:
            why = "The Attendance module requires the Results & Standings module to be enabled first."
            await step.command("/module enable module_name:attendance")
            await step.expect(replies=[f"❌ {why}"], log=[f"⛔ `/module enable` refused for {self.you} — {why}"])
        async with self.spec.step(16) as step:
            await self.results_and_attendance_on(step)
            await self.switch(step, "weather", "✅ Weather module enabled.", on=True)
            await self.switch(
                step, "images",
                "✅ Image module enabled. Your configuration is kept as it stood, each output aspect on or off as you left it — "
                "`/images config view` shows which are on.", on=True,
            )

        async with self.spec.step(17) as step:
            await step.command("/attendance config show")
            await step.expect(replies=[holds(
                "  No-RSVP: **2** pt(s)", "  Absent penalty: **1** pt(s)", "  No-show (ACCEPTED + absent): **1** pt(s)",
                "  Auto-reserve threshold: **6**",
            )])
            await step.command("/images config view")
            await step.expect(replies=[Said(holds(*(f"  ✅ {output}" for output in IMAGE_OUTPUTS)), goes_on=True)])
            await step.command("/results config list scope:Server")
            await step.expect(replies=[holds("**Half Points**", "**Standard**", "2 configurations.")])

        async with self.spec.step(18) as step:
            button = "🔌 Disable both"
            question = await self.ask(step, "/module disable module_name:results", (
                "⚠️ **Attendance goes with it.** Attendance depends on Results & Standings and cannot run alone. If you "
                "continue:\n"
                "- every check-in call, last notice and deadline still to come will stop;\n"
                "- every check-in call still posted is replaced by a note that it is no longer valid;\n"
                "- Attendance cannot be switched back on once a season's placements are confirmed.\n"
                "Its settings and every division's check-in and attendance channels are kept for when it is switched back on; "
                "any channel deleted or put to another use meanwhile will be named, for you to set again."
            ), button)
            await self.confirm_it(
                step, question, button,
                "✅ Results & Standings module disabled.\n"
                "✅ Attendance module disabled with it. Its settings and its per-division check-in and attendance channels are "
                "kept.",
                log=[self.success("/module disable results"), self.success("/module disable attendance")],
                log_in_any_order=False,
            )
        async with self.spec.step(19) as step:
            await self.results_and_attendance_on(step)

    async def results_and_attendance_on(self, step: Step) -> None:
        await self.switch(step, "results", "✅ Results & Standings module enabled.", on=True)
        await self.switch(step, "attendance", "✅ Attendance module enabled.", on=True)

    async def signup_off_and_on(self) -> None:
        async with self.spec.step(20) as step:
            await self.setting(
                step, "/signup time-type", "✅ Time type: **Short Qualification**.",
                "time type: Short Qualification (was Time Trial)", logged="/signup time-type",
            )
        async with self.spec.step(21) as step:
            await self.switch(
                step, "signup",
                "✅ Signup module disabled. Its channel, time slots and question settings are kept, and so are the league's base "
                "role and driver role. The channel stays hidden as it was; the manager role and the league admin role are no "
                "longer given Send Messages there, which switching the module on again gives back.",
                channels=["signup"],
            )
            self.check_signup(step, "view", "use commands")
        async with self.spec.step(22) as step:
            await self.switch(step, "signup", "✅ Signup module enabled.", on=True, channels=["signup"])
            self.check_signup(step, "view", "send", "use commands")
        async with self.spec.step(23) as step:
            await step.command("/signup config view")
            await step.expect(replies=[holds("  Time type: **Short Qualification**", f"  Channel: {self.channel('signup')}")])

    def check_signup(self, step: Step, *managers_may: str) -> None:
        """Check who may do what in `#signup`, where the league's managers and admins are allowed what *managers_may*."""
        step.check_permissions("signup", {
            "@everyone": ((), ("view",)),
            self.run.discord.state.bot.username: (("view", "send", "mention all roles"), ()),
            "Members": (("view", "use commands"), ("send",)),
            "League Manager": (managers_may, ()), "League Admin": (managers_may, ()),
        })

    # ── Part H — A configuration review with images off ───────────────────

    async def part_h(self) -> None:
        async with self.spec.step(24) as step:
            await self.setting(
                step, "/season setup game_edition:25",
                "✅ Season setup started. **Season #2 (F1 25)** is being configured.\n\n"
                "Settle its team list, its modules and their settings, and test mode, then run `/season config-review` to "
                "confirm the configuration.\n"
                "Its divisions and rounds are added once it reaches placements.",
                "season: Season #2 (F1 25)", logged="/season setup",
            )
            await self.setting(
                step, "/test-mode toggle",
                "✅ Test mode **enabled**. Use `/test-mode advance` to step through phases, or `/season status` to see where "
                f"each round stands.\n\n{RELOAD}",
                "test mode: enabled (was disabled)", logged="/test-mode toggle",
            )
            step.passed_over.append(RELOADING)
            await self.switch(
                step, "images",
                "✅ Image module disabled. Every aspect reverts to text output.\n"
                "Your configuration is kept — re-enabling restores it exactly.",
            )

        async with self.spec.step(25) as step:
            later = "can be switched off later, but not back on once placements are confirmed"
            await step.command("/season config-review")
            await step.expect(
                replies=["✅ Configuration review posted."],
                posts={"bot-commands": [
                    opens_with("**Configuration Review (Season #2 — F1 25)**", holds(
                        f"  Weather: ✅ Enabled — {later}",
                        "  Signup: ✅ Enabled — fixed for the season once the configuration is confirmed "
                        f"| Channel: {self.channel('signup')}",
                        f"  Results: ✅ Enabled — {later}", f"  Attendance: ✅ Enabled — {later}",
                        "  Images: ❌ Disabled — can be switched on only until placements are confirmed",
                    )),
                    opening("**Signup Config**\n"), opening("**Attendance Config**\n"), opening("**Points Configs:** "),
                    opening("**Weather Config**\n"), "**Image output**\n  ✅ Nationality switch: on",
                    "⛔ **The configuration cannot be confirmed yet.**\n"
                    "- No points configuration is attached to this season — `/results config append`.\n"
                    "Put these right, then run `/season config-review` again.",
                ]},
            )


def opens_with(line: str, more: Text) -> Text:
    """A check of a text whose first line is *line*, and that passes the check *more*."""
    def check(text: str) -> list[str]:
        wrong = [] if text.startswith(f"{line}\n") else [f"does not open with {line!r}"]
        return wrong + (more(text) if callable(more) else [])
    return check


#: The spec's parts, in order, by the step each ends with.
PARTS = (
    (2, ModulesOffAndOn.part_a), (7, ModulesOffAndOn.part_c), (10, ModulesOffAndOn.part_d), (13, ModulesOffAndOn.part_f),
    (19, ModulesOffAndOn.part_g), (23, ModulesOffAndOn.signup_off_and_on), (LAST, ModulesOffAndOn.part_h),
)


async def script(run: Run) -> None:
    await play(ModulesOffAndOn(run, NAME, LAST, STORY), PARTS)
