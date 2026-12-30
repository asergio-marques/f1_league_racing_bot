"""The script of `tests/e2e/00-base.md`, step by step and by the same numbers. The two are changed together.

It builds the base from no database file, seats and approves its season, saves it as a locked backup, and
previews each kind of picture once. Once its last step is done, the bot is stopped, and what it and the server
hold is saved as the base of every other spec (`base.py`), and proved to be one (`restoring.py`).
"""
from __future__ import annotations


from ..base import mark_proved, save
from ..check_start import check_up
from ..notices import Notices
from ..run import Run
from ..steps import Said
from .fixture import (
    DIVISIONS, DRIVERS, full_name, in_calendar, in_driver_table, in_lineup,
    in_team_table, prepare_server,
)
from .league import picture
from .previewing import Previewing
from .restoring import prove
from .setting_up import MODULES, Drawn, SettingUp

NAME = "00-base"
LAST = 46

#: What step 2 has deleted.
DATABASE_FILES = (
    "bot.db", "bot.db-wal", "bot.db-shm", "scheduler.db", "scheduler.db-wal", "scheduler.db-shm", "bot.bkup.db",
    "scheduler.bkup.db", "backup.lock", "bot.staged.db", "scheduler.staged.db", "bot.prerestore.db",
    "scheduler.prerestore.db",
)


class Base(SettingUp, Previewing):
    """The spec's parts, on a server prepared for them."""

    def __init__(self, run: Run) -> None:
        prepare_server(run.discord.state)
        super().__init__(run, NAME, LAST)

    # ── Part A — The server, the modules and the teams ────────────────────

    async def part_a(self) -> None:
        run, role, channel, setting = self.run, self.role, self.channel, self.setting

        async with self.spec.step(1) as step:
            # The server is prepared (`fixture.prepare_server`), and the host was checked before the run began.
            step.check(not run.bot.running, "The bot runs already")
        async with self.spec.step(2) as step:
            left = [name for name in DATABASE_FILES if (run.folder.bot / name).exists()]
            step.check(not left, f"These are still in the bot host folder: {left}")
        async with self.spec.step(3) as step:
            step.wrong += check_up(await run.bot.start(), run.bot, run.discord)
            for name in ("bot.db", "scheduler.db"):
                step.check((run.folder.bot / name).is_file(), f"{name} is not in the bot host folder")
            await step.expect()

        async with self.spec.step(4) as step:
            await self.claim(step)
        async with self.spec.step(5) as step:
            await self.league_role(step, "base", "Members")
        async with self.spec.step(6) as step:
            await self.league_role(step, "driver", "Driver")

        for number, module in enumerate(MODULES, start=7):
            async with self.spec.step(number) as step:
                await self.enable(step, module)

        async with self.spec.step(12) as step:
            await setting(
                step, "/signup channel channel:#signup", f"✅ Signup channel set to {channel('signup')}.",
                "channel: #signup (was not set)", logged="/signup channel", channels=("signup",),
            )
            step.check_permissions("signup", {
                "@everyone": ((), ("view",)), run.discord.state.bot.username: (("view", "send", "mention all roles"), ()),
                "Members": (("view", "use commands"), ("send",)), "League Manager": (("view", "send"), ()),
                "League Admin": (("view", "send"), ()),
            })
        async with self.spec.step(13) as step:
            await self.image_outputs_on(step)
        async with self.spec.step(14) as step:
            await self.add_teams(step)
        async with self.spec.step(15) as step:
            form = await step.command("/team modify team:Reserve", picks=("team",))
            shown = [(field["label"], field["description"], field.get("default_values") or []) for field in form.fields]
            step.check(
                shown == [("Role", "Granted to every Reserve driver. Leave it empty to clear the role.", [])],
                f"The form does not hold the Role field alone, empty, with its description, but {shown}",
            )
            await step.fill_in(form, "Modify a team", {"Role": "@Reserve"})
            await step.expect(
                replies=[f"✅ Reserve team role: no role → Reserve ({role('Reserve')})."],
                log=[self.success("/team modify", f"role: no role → Reserve ({role('Reserve')})")],
            )
        async with self.spec.step(16) as step:
            await step.command("/team list")
            await step.expect(replies=["\n".join(["**Server team list:**", *self.team_lines()])])

    # ── Part B — The season, test mode, its signups and its calendar ──────

    async def part_b(self) -> None:
        setting = self.setting

        async with self.spec.step(17) as step:
            await self.set_up_season(step, 1)
        async with self.spec.step(18) as step:
            await self.test_mode_on(step, seeds=True)

        async with self.spec.step(19) as step:
            await setting(
                step, "/signup time-slot add day:Monday time:20:00",
                "**Availability Time Slots**\n#1 — Monday 20:00 UTC",
                "day: Monday", "time: 20:00", logged="/signup time-slot add",
            )

        async with self.spec.step(20) as step:
            report = await self.review_configuration(step, 1)
        async with self.spec.step(21) as step:
            await self.confirm_configuration(
                step, report, 1, "The season now waits for its signup window — open it with `/signup open`.", "WAITING",
            )

        async with self.spec.step(22) as step:
            opened = await self.open_signups(step)
        async with self.spec.step(23) as step:
            await self.sign_up(step, "ID,Driver name,Nationality", *(
                f"{driver.id},{driver.name},{driver.nationality}" for driver in DRIVERS
            ), number=len(DRIVERS))
        async with self.spec.step(24) as step:
            await self.close_signups(step, opened)

        for number, tier in ((25, 1), (26, 2)):
            async with self.spec.step(number) as step:
                await self.add_division(step, tier)
        async with self.spec.step(27) as step:
            await self.add_calendar(step)
        for number, tier in ((28, 1), (29, 2)):
            async with self.spec.step(number) as step:
                await self.set_channels(step, tier)

    # ── Part C — The seating, the approval and the backup ─────────────────

    async def part_c(self) -> None:
        run = self.run

        async with self.spec.step(30) as step:
            form = await step.command("/driver assign-bulk")
            await step.fill_in(form, "Assign drivers in bulk", {"<@driver>, division, team — one per line": "\n".join(
                f"<@{driver.id}>, {driver.division}, {driver.team}" for driver in DRIVERS
            )})
            await step.expect(
                replies=["✅ Assigned **45** driver(s)."],
                log=[self.success(
                    "/driver assign-bulk", "placed: 45",
                    *(f"`{driver.name}` (<@{driver.id}>) → {full_name(driver.team)} in {driver.division}"
                      for driver in DRIVERS),
                )],
            )

        async with self.spec.step(31) as step:
            report = await self.review_placements(step, {
                division: (
                    Drawn(picture("calendar", division), in_calendar(division)),
                    Drawn(picture("lineup", division), in_lineup(division)),
                ) for division in DIVISIONS
            })
        async with self.spec.step(32) as step:
            question = await self.ask_to_approve(step, report)
        async with self.spec.step(33) as step:
            jobs = [Notices(lacking) for division in DIVISIONS for lacking in (
                {f"lineup — {division}": in_lineup(division)},
                {f"calendar — Season 1 {division}": in_calendar(division)},
                {
                    f"Season 1 {division} — Opening Classification — drivers standings": in_driver_table(division),
                    f"Season 1 {division} — Opening Classification — constructors standings": in_team_table(division),
                },
                {f"Season 1 {division} — attendance, Opening Classification": in_driver_table(division)},
            )]
            await self.approve(step, report, question, jobs, {
                f"d{tier}-{what}": [Said("", pictures=(picture(template, division),)) for template in templates]
                for tier, division in enumerate(DIVISIONS, start=1) for what, templates in (
                    ("lineup", ("lineup",)), ("calendar", ("calendar",)),
                    ("standings", ("standings_drivers", "standings_constructors")), ("attendance", ("attendance",)),
                )
            })

        async with self.spec.step(34) as step:
            await step.command("/test-mode backup save")
            await self.spec.settled()
            for name in ("bot.bkup.db", "scheduler.bkup.db"):
                step.check((run.folder.bot / name).is_file(), f"{name} is not in the bot host folder")
            # The size told is that of the league's own database, the larger of the two.
            saved = run.folder.bot / "bot.bkup.db"
            size = saved.stat().st_size // 1024 if saved.is_file() else 0
            await step.expect(
                replies=[f"✅ Saved. The backup holds {size} KB and replaces whatever was there before.\n"
                         "Lock it with `/test-mode backup lock` if you want to keep this one."],
                log=[self.success("/test-mode backup save", f"size: {size} KB")],
            )
        async with self.spec.step(35) as step:
            await step.command("/test-mode backup lock")
            await step.expect(
                replies=["🔒 Locked. `/test-mode backup save` will refuse to overwrite it until you run this again."],
                log=[self.success("/test-mode backup lock", "backup: locked")],
            )
            step.check((run.folder.bot / "backup.lock").is_file(), "backup.lock is not in the bot host folder")

    # ── Part D — The pictures ─────────────────────────────────────────────

    async def part_d(self) -> None:
        # Every preview of a round is of the second of Division 2.
        for number, kind, round_ in (
            (36, "calendar", None), (37, "lineup", None), (38, "results", 2), (39, "standings", 2), (40, "attendance", 2),
            (41, "rsvp", 2), (42, "verdict", 2), (43, "verdict-banner", 2),
        ):
            async with self.spec.step(number) as step:
                await self.draw(step, kind, "Division 2", round_)
        async with self.spec.step(44) as step:
            for phase in (1, 2, 3):
                await self.draw(step, f"weather-p{phase}", "Division 2", 2)
        async with self.spec.step(45) as step:
            await self.draw(step, "weather-mystery", "Division 1", 3)
        async with self.spec.step(46) as step:
            await step.command("/images test weather-mystery division:Division 2 round:2", picks=("division",))
            await step.expect(replies=[
                "⛔ Round 2 of `Division 2` is not a mystery round, so there is no mystery notice to draw."
            ])


async def script(run: Run) -> None:
    """Run the spec in *run*, from step 1 to the last that can be done."""
    base = Base(run)
    async with base.spec.going():
        await base.part_a()
        await base.part_b()
        await base.part_c()
        await base.part_d()
    if base.spec.reached_its_end and run.bot.running:
        await run.bot.stop()
        base.spec.nothing_more()
        if wrong := save(run) or await prove(run):
            run.wrong += [f"The saved base: {each}" for each in wrong]
        else:
            mark_proved(run)
