"""The script of `tests/e2e/00-base.md`, step by step and by the same numbers. The two are changed together.

It builds the base from no database file, seats and approves its season, saves it as a locked backup, and
previews each kind of picture once.
"""
from __future__ import annotations

from ..check_start import check_up
from ..run import Run
from ..steps import Spec, Step
from ..tester import Tester
from .fixture import TEAMS, prepare_server

NAME = "00-base"
LAST = 46

#: What step 2 has deleted.
DATABASE_FILES = (
    "bot.db", "bot.db-wal", "bot.db-shm", "scheduler.db", "scheduler.db-wal", "scheduler.db-shm", "bot.bkup.db",
    "scheduler.bkup.db", "backup.lock", "bot.staged.db", "scheduler.staged.db", "bot.prerestore.db",
    "scheduler.prerestore.db",
)


class Base:
    """The names of this run's server, as the bot writes them, and the spec's parts."""

    def __init__(self, run: Run) -> None:
        prepare_server(run.discord.state)
        self.run = run
        self.tester = Tester(run.discord, "#bot-commands")
        self.spec = Spec(NAME, run, self.tester, "bot-log", LAST)
        me = run.discord.state.tester
        self.you = f"`{me.display_name}` (<@{me.id}>)"

    def role(self, name: str) -> str:
        return f"<@&{self.tester.find_role(name).id}>"

    def channel(self, name: str) -> str:
        return f"<#{self.tester.find_channel(name).id}>"

    def success(self, command: str, *beneath: str) -> str:
        """The log entry of *command*, done, with the lines *beneath*."""
        return "\n".join([f"{self.you} | {command} | Success", *(f"  {each}" for each in beneath)])

    async def setting(self, step: Step, line: str, reply: str, *beneath: str, logged: str) -> None:
        """Run the command *line*, which answers *reply* and is *logged* as done, with the lines *beneath*."""
        await step.command(line)
        await step.expect(replies=[reply], log=[self.success(logged, *beneath)])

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
            admin, manager = role("League Admin"), role("League Manager")
            await setting(
                step,
                "/bot init manager_role:@League Manager league_admin_role:@League Admin "
                "interaction_channel:#bot-commands log_channel:#bot-log",
                "✅ Bot configuration saved!\n"
                f"**League admin role**: {admin}\n"
                f"**Manager role**: {manager}\n"
                f"**Interaction channel**: {channel('bot-commands')}\n"
                f"**Log channel**: {channel('bot-log')}",
                f"league admin role: League Admin ({admin})",
                f"manager role: League Manager ({manager})",
                f"interaction channel: {channel('bot-commands')}",
                f"log channel: {channel('bot-log')}",
                logged="/bot init",
            )
        async with self.spec.step(5) as step:
            await setting(
                step, "/bot base-role role:@Members", f"✅ **Base role** set to {role('Members')}.",
                f"role: Members ({role('Members')}) (was not set)", logged="/bot base-role",
            )
        async with self.spec.step(6) as step:
            await setting(
                step, "/bot driver-role role:@Driver", f"✅ **Driver role** set to {role('Driver')}.",
                f"role: Driver ({role('Driver')}) (was not set)", logged="/bot driver-role",
            )

        for number, module, reply in (
            (7, "results", "✅ Results & Standings module enabled."),
            (8, "attendance", "✅ Attendance module enabled."),
            (9, "weather", "✅ Weather module enabled."),
            (10, "signup", "✅ Signup module enabled."),
            (11, "images", "✅ Image module enabled. All output aspects start disabled — use `/images config toggle`."),
        ):
            async with self.spec.step(number) as step:
                await setting(step, f"/module enable module_name:{module}", reply, logged=f"/module enable {module}")

        async with self.spec.step(12) as step:
            await setting(
                step, "/signup channel channel:#signup", f"✅ Signup channel set to {channel('signup')}.",
                "channel: #signup (was not set)", logged="/signup channel",
            )
        async with self.spec.step(13) as step:
            for label in (
                "Calendar", "Lineup", "Session results", "Standings", "Attendance sheet", "Check-in call",
                "Weather forecasts", "Verdicts", "Verdict banner",
            ):
                await setting(
                    step, f"/images config toggle aspect:{label}", f"✅ **{label}** image output **enabled**.",
                    f"{label} image output: enabled (was disabled)", logged="/images config toggle",
                )
        async with self.spec.step(14) as step:
            for team in TEAMS:
                form = await step.command("/team add")
                await step.fill_in(form, "Add a team", {
                    "Shorthand": team.shorthand, "Full name": team.name, "Role": f"@{team.name}",
                })
                await step.expect(
                    replies=[f'✅ Team "{team.name}" added as `{team.shorthand}`, with role {role(team.name)}.'],
                    log=[self.success(
                        "/team add", f"team: {team.name}", f"shorthand: {team.shorthand}",
                        f"role: {team.name} ({role(team.name)})",
                    )],
                )
        async with self.spec.step(15) as step:
            form = await step.command("/team modify team:Reserve")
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

    def team_lines(self) -> list[str]:
        """The teams as a list of them reads: alphabetically by full name, and Reserve last."""
        return [
            f"  {name} — `{shorthand}` → {self.role(name)}"
            for shorthand, name in [*((team.shorthand, team.name) for team in TEAMS), ("Reserve", "Reserve")]
        ]


async def script(run: Run) -> None:
    """Run the spec in *run*, from step 1 to the last that can be done."""
    base = Base(run)
    async with base.spec.going():
        await base.part_a()
