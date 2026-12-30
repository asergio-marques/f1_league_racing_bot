"""The script of `tests/e2e/00-base.md`, step by step and by the same numbers. The two are changed together.

It builds the base from no database file, seats and approves its season, saves it as a locked backup, and
previews each kind of picture once. Once its last step is done, the bot is stopped, and what it and the server
hold is saved as the base of every other spec (`base.py`), and proved to be one (`restoring.py`).
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence

from ..base import save
from ..check_start import check_up
from ..fake_discord.messages import Message
from ..fake_discord.state import made_at
from ..notices import Lacking, Notices, not_as_logged
from ..run import Run
from ..steps import Picture, Said, Spec, Step
from ..tester import CannotDo, Tester
from .fixture import (
    DIVISIONS, DRIVERS, ROUNDS, TEAMS, badges, drivers_of, flags, full_name, in_calendar, in_driver_table, in_lineup,
    in_results, in_team_table, prepare_server,
)
from .restoring import prove

NAME = "00-base"
LAST = 46

#: What step 27 pastes.
CALENDAR = """<config>
  <division name="Division 1">
    <round>
      <datetime>2035-03-01T20:00</datetime>
      <timezone>Europe/London</timezone>
      <format>Normal</format>
      <track>12</track>
    </round>
    <round>
      <datetime>2035-03-08T20:00</datetime>
      <timezone>Europe/London</timezone>
      <format>Sprint</format>
      <track>14</track>
    </round>
    <round>
      <datetime>2035-03-15T20:00</datetime>
      <timezone>Europe/London</timezone>
      <format>Mystery</format>
    </round>
  </division>
  <division name="Division 2">
    <round>
      <datetime>2035-03-01T21:00</datetime>
      <timezone>Europe/London</timezone>
      <format>Normal</format>
      <track>16</track>
    </round>
    <round>
      <datetime>2035-03-08T21:00</datetime>
      <timezone>Europe/London</timezone>
      <format>Sprint</format>
      <track>13</track>
    </round>
    <round>
      <datetime>2035-03-15T21:00</datetime>
      <timezone>Europe/London</timezone>
      <format>Normal</format>
      <track>15</track>
    </round>
  </division>
</config>"""

#: The image outputs, as step 13 switches them on and a review lists them.
IMAGE_OUTPUTS = (
    "Calendar", "Lineup", "Session results", "Standings", "Attendance sheet", "Check-in call", "Weather forecasts",
    "Verdicts", "Verdict banner",
)
#: How the messages of a review open that hold the settings of a module each, the image module's last.
SETTINGS = (
    "**Signup Config**\n", "**Attendance Config**\n", "**Points Configs:** Half Points, Standard",
    "**Weather Config**\n", "\n".join(["**Image output**", *(f"  ✅ {output}" for output in IMAGE_OUTPUTS), ""]),
)

#: What the file of a picture is named after, where it is not its template.
SUBJECTS = {
    "results_qualifying": "qualifying_results", "results_race": "race_results", "rsvp": "checkin",
    "verdicts": "verdict",
}

#: What step 2 has deleted.
DATABASE_FILES = (
    "bot.db", "bot.db-wal", "bot.db-shm", "scheduler.db", "scheduler.db-wal", "scheduler.db-shm", "bot.bkup.db",
    "scheduler.bkup.db", "backup.lock", "bot.staged.db", "scheduler.staged.db", "bot.prerestore.db",
    "scheduler.prerestore.db",
)


def opening(line: str) -> Callable[[str], list[str]]:
    """A check that a message opens with *line* and refuses nothing."""
    def check(text: str) -> list[str]:
        wrong = [] if text.startswith(line) else [f"does not open with {line!r}"]
        return wrong + [f"holds {mark}" for mark in ("⛔", "⚠️") if mark in text]
    return check


def picture(template: str, division: str, round_: int | None = None) -> Picture:
    """The picture drawn from *template* for *division*, whose file says what it shows, and of whom."""
    of = f"season1_division{DIVISIONS.index(division) + 1}" + ("" if round_ is None else f"_round{round_}")
    return Picture(template, f"{of}_{SUBJECTS.get(template, template)}.png")


def last_of(messages: Sequence[Message]) -> Message:
    if not messages:
        raise CannotDo("The message with the button never came")
    return messages[-1]


class Base:
    """The names of this run's server, as the bot writes them, and the spec's parts."""

    def __init__(self, run: Run) -> None:
        prepare_server(run.discord.state)
        self.run = run
        run.nobody = frozenset(str(driver.id) for driver in DRIVERS)
        self.tester = Tester(run.discord, "#bot-commands")
        self.spec = Spec(NAME, run, self.tester, "bot-log", LAST)
        me = run.discord.state.tester
        self.me = f"<@{me.id}>"
        self.you = f"`{me.display_name}` ({self.me})"

    def role(self, name: str) -> str:
        return f"<@&{self.tester.find_role(name).id}>"

    def channel(self, name: str) -> str:
        return f"<#{self.tester.find_channel(name).id}>"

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
                "channel: #signup (was not set)", logged="/signup channel", channels=("signup",),
            )
            step.check_permissions("signup", {
                "@everyone": ((), ("view",)), run.discord.state.bot.username: (("view", "send"), ()),
                "Members": (("view", "use commands"), ("send",)), "League Manager": (("view", "send"), ()),
                "League Admin": (("view", "send"), ()),
            })
        async with self.spec.step(13) as step:
            for label in IMAGE_OUTPUTS:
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
        run, role, channel, setting = self.run, self.role, self.channel, self.setting

        async with self.spec.step(17) as step:
            await setting(
                step, "/season setup game_edition:25",
                "✅ Season setup started. **Season #1 (F1 25)** is being configured.\n\n"
                "Settle its team list, its modules and their settings, and test mode, then run `/season config-review` "
                "to confirm the configuration.\n"
                "Its divisions and rounds are added once it reaches placements.",
                "season: Season #1 (F1 25)", logged="/season setup",
            )
        async with self.spec.step(18) as step:
            await setting(
                step, "/test-mode toggle",
                "✅ Test mode **enabled**. Use `/test-mode advance` to step through phases, or `/season status` to see "
                "where each round stands.\n"
                "📌 Added default point configs: **Standard, Half Points**\n\n"
                "🔄 Reload Discord (Ctrl+R on desktop) before using the `/driver` and `/signup` commands, which have "
                "just changed. Reloading clears every reply only you can see, this one included.",
                "test mode: enabled (was disabled)", "points configurations seeded: Standard, Half Points",
                logged="/test-mode toggle",
            )
            step.passed_over.append("Reloading Discord: the fake one always offers the commands as last synced")

        async with self.spec.step(19) as step:
            await setting(
                step, "/signup time-slot add day:Monday time:20:00",
                "**Availability Time Slots**\n#1 — Monday 20:00 UTC",
                "day: Monday", "time: 20:00", logged="/signup time-slot add",
            )

        async with self.spec.step(20) as step:
            await step.command("/season config-review")
            first = "\n".join([
                "**Configuration Review (Season #1 — F1 25)**",
                "",
                "  Test mode: ✅ On",
                "",
                *self.module_lines(),
                "",
                "**Roles**",
                f"  Base role: {role('Members')}",
                f"  Driver role: {role('Driver')}",
                "",
                "**Teams**",
                *self.team_lines(),
            ])
            review = await step.expect(
                replies=["✅ Configuration review posted."],
                posts={"bot-commands": [
                    first,
                    *(opening(heading) for heading in SETTINGS),
                    Said(
                        "📋 **Do you confirm this season's configuration?**\n"
                        f"Reviewed by {self.me}. Confirmation is open to them or to a league admin for the next 5 "
                        "minutes. Once confirmed, the team list, the game edition, test mode and the signup module, "
                        "save its time slots, are fixed for this season.",
                        buttons=("✅ Confirm configuration",),
                    ),
                ]},
                log=[f"{self.you} | /season config-review | Review posted"],
            )
            report = review.posts.get("bot-commands", [])
        async with self.spec.step(21) as step:
            step.check_thinking(await step.press(last_of(report), "✅ Confirm configuration"))
            await step.expect(
                replies=["✅ Season #1's configuration is confirmed. The season now waits for its signup window — open "
                         "it with `/signup open`."],
                log=[f"{self.you} | /season config-review | Confirmed\n  season: Season #1\n  stage: WAITING"],
                deleted=report,
            )

        async with self.spec.step(22) as step:
            await step.command("/signup open")
            opened = await step.expect(
                replies=[f"✅ Signups opened. Button posted in {channel('signup')}."],
                posts={"signup": [Said(
                    "**🏁 Driver Signups Are Open!**\n\n"
                    "**Available time slots:**\n- Monday 20:00 UTC\n\n"
                    "**Tracks:**\nNo tracks specified\n\n"
                    "**Time type:** Time Trial\n**Time image proof:** Required\n**Nationality:** Required\n\n"
                    f"{role('Members')} — click below to sign up!",
                    buttons=("Sign Up",), pings=("Members",),
                )]},
                log=[self.success("/signup open")],
            )
        async with self.spec.step(23) as step:
            form = await step.command("/test-mode roster sign-up-bulk")
            await step.fill_in(form, "Sign up fake drivers", {"Paste ID,Driver name,Nationality": "\n".join([
                "ID,Driver name,Nationality",
                *(f"{driver.id},{driver.name},{driver.nationality}" for driver in DRIVERS),
            ])})
            await step.expect(
                replies=["✅ Signed up and approved **45** fake driver(s). Close signups with `/signup close`, then "
                         "seat each with `/driver assign`."],
                log=[self.success("/test-mode roster sign-up-bulk", "drivers signed up: 45")],
            )
        async with self.spec.step(24) as step:
            await step.command("/signup close")
            await step.expect(
                replies=["✅ Signups closed."], posts={"signup": ["🔒 Signups are now closed."]},
                log=[self.success("/signup close", "drivers returned to Not Signed Up: 0")],
                deleted=opened.posts.get("signup", []),
            )

        divisions = [f"  📂 **{name}** (Tier {tier}) | {role(name)}" for tier, name in enumerate(DIVISIONS, start=1)]
        for number, tier, name in ((25, 1, "Division 1"), (26, 2, "Division 2")):
            async with self.spec.step(number) as step:
                await setting(
                    step, f"/division add name:{name} role:@{name} tier:{tier}",
                    "\n".join([
                        f"✅ Division **{name}** (Tier {tier}) added.", f"Role: {role(name)}", "", "**Divisions:**",
                        *divisions[:tier],
                    ]),
                    f"division: {name}, tier: {tier}", logged="/division add",
                )

        async with self.spec.step(27) as step:
            form = await step.command("/round add-xml")
            await step.fill_in(form, "Add rounds from XML", {"XML payload": CALENDAR})
            await step.expect(
                replies=["✅ Added rounds to 2 division(s).\n"
                         "  **Division 1**: 3 round(s) in total\n  **Division 2**: 3 round(s) in total"],
                log=[self.success(
                    "/round add-xml", "division: Division 1, now holds 3 round(s)",
                    "division: Division 2, now holds 3 round(s)",
                )],
            )

        for number, tier, name in ((28, 1, "Division 1"), (29, 2, "Division 2")):
            async with self.spec.step(number) as step:
                for command, what, called in (
                    ("/division calendar-channel", "calendar", "Calendar channel"),
                    ("/division lineup-channel", "lineup", "Lineup channel"),
                    ("/weather channel", "weather", "Weather forecast channel"),
                    ("/results channel results", "results", "Results channel"),
                    ("/results channel standings", "standings", "Standings channel"),
                    ("/results channel verdicts", "verdicts", "Verdicts channel"),
                    ("/attendance channel rsvp", "rsvp", "RSVP channel"),
                    ("/attendance channel attendance", "attendance", "Attendance channel"),
                ):
                    here = f"d{tier}-{what}"
                    await setting(
                        step, f"{command} name:{name} channel:#{here}",
                        f"✅ {called} for **{name}** set to {channel(here)}.",
                        f"division: {name}", f"channel: #{here} (was not set)", logged=command,
                    )

    # ── Part C — The seating, the approval and the backup ─────────────────

    async def part_c(self) -> None:
        run, role, channel = self.run, self.role, self.channel
        review = "/season placements-review"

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
            await step.command(review)
            drawn = Notices({
                name: lacking for division in DIVISIONS for name, lacking in (
                    (f"Season 1 {division} calendar", in_calendar(division)),
                    (f"{division} lineup", in_lineup(division)),
                )
            })
            seen = await step.expect(
                replies=[Said(drawn.after("✅ Placements review posted."), goes_on=True)],
                posts={"bot-commands": [
                    Said("🎨 Drawing the graphics for this review — one moment.", gone=True),
                    "\n".join(["**Season Review (Season #1 — F1 25)**", "", *self.module_lines()]),
                    *(opening(heading) for heading in SETTINGS),
                    *(each for tier, name in enumerate(DIVISIONS, start=1) for each in (
                        f"{'─' * 35}\n# {name.upper()} (Tier {tier})\n{'─' * 35}",
                        self.division_lines(tier, name),
                        Said("📅 **Calendar**", pictures=(picture("calendar", name),)),
                        Said("🏎️ **Lineup**", pictures=(picture("lineup", name),)),
                    )),
                    Said(
                        "📋 **Do you accept this season configuration?**\n"
                        f"Reviewed by {self.me}. Approval is open to them or to a league admin for the next 5 "
                        "minutes, after which this review expires and must be run again.",
                        buttons=("✅ Approve",),
                    ),
                ]},
                log=[*drawn.entries(f"{self.you} | {review}"), f"{self.you} | {review} | Review posted"],
            )
            step.wrong += not_as_logged(run.discord.state, seen.replies, seen.log)
            report = seen.posts.get("bot-commands", [])
            step.check_deleted_after(report[:1], [post for post in report if post.attachments])
        async with self.spec.step(32) as step:
            question = last_of(report)
            step.check_thinking(await step.press(question, "✅ Approve"))
            seen = await step.expect(replies=[Said(
                self.backup_question(question), buttons=("💾 Save, then approve", "Approve without saving", "❌ Cancel"),
            )])
        async with self.spec.step(33) as step:
            backup = last_of(seen.replies)
            await step.press(backup, "Approve without saving")
            approving = f"{self.you} | the ✅ Approve button of `{review}`"
            jobs = [Notices(lacking) for division in DIVISIONS for lacking in (
                {f"lineup — {division}": in_lineup(division)},
                {f"calendar — Season 1 {division}": in_calendar(division)},
                {
                    f"Season 1 {division} — Opening Classification — drivers standings": in_driver_table(division),
                    f"Season 1 {division} — Opening Classification — constructors standings": in_team_table(division),
                },
                {f"Season 1 {division} — attendance, Opening Classification": in_driver_table(division)},
            )]
            drawn = Notices({name: lacking for job in jobs for name, lacking in job.lacking.items()})
            opened = {
                f"d{tier}-{what}": [Said("", pictures=(picture(template, division),)) for template in templates]
                for tier, division in enumerate(DIVISIONS, start=1) for what, templates in (
                    ("lineup", ("lineup",)), ("calendar", ("calendar",)),
                    ("standings", ("standings_drivers", "standings_constructors")), ("attendance", ("attendance",)),
                )
            }
            seen = await step.expect(
                replies=[Said(
                    drawn.after("✅ **Season approved and activated!**\nSeason #1 (ID: 1)"), goes_on=True,
                )],
                posts={
                    "bot-commands": [
                        Said("🎨 Posting lineups, calendars and opening classifications — one moment.", gone=True),
                    ],
                    **opened,
                },
                log=[
                    *(job.entry(approving) for job in jobs),
                    f"{self.you} | {review} | Placements confirmed\n  season: 1",
                ],
                changed=[(backup, "✅ Approving without saving.")],
                deleted=report[1:],
            )
            step.check_deleted_after(
                seen.posts.get("bot-commands", []), [each for channel in opened for each in seen.posts.get(channel, [])],
            )
            step.wrong += not_as_logged(run.discord.state, seen.replies, seen.log)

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
        preview = self.preview
        # Every preview of a round is of the second of Division 2, and the verdicts are on its first driver.
        spa = ROUNDS["Division 2"][1]
        flag: Lacking = Counter([("flag", spa.country)])
        judged = drivers_of("Division 2")[0]

        await preview(36, "calendar", "Division 2", None, "Calendar", {
            "Calendar": ("calendar", in_calendar("Division 2")),
        })
        await preview(37, "lineup", "Division 2", None, "Lineup", {
            "Lineup": ("lineup", in_lineup("Division 2")),
        })
        await preview(38, "results", "Division 2", 2, "Results", {
            f"Results — {session} {kind}": (f"results_{template}", in_results("Division 2"))
            for session in ("Sprint", "Feature") for kind, template in (("Qualifying", "qualifying"), ("Race", "race"))
        })
        await preview(39, "standings", "Division 2", 2, "Standings", {
            "Standings — drivers": ("standings_drivers", in_driver_table("Division 2", stand_in=True)),
            "Standings — constructors": ("standings_constructors", in_team_table("Division 2")),
        })
        await preview(40, "attendance", "Division 2", 2, "Attendance sheet", {
            "Attendance sheet": ("attendance", in_driver_table("Division 2", stand_in=True)),
        })
        await preview(41, "rsvp", "Division 2", 2, "Check-in call", {
            "Check-in call": ("rsvp", flag + Counter([("track", spa.name)])),
        })
        await preview(42, "verdict", "Division 2", 2, "Verdict", {
            f"Verdict {number} — {sanction}": ("verdicts", flags([judged]) + badges([judged.team]))
            for number, sanction in enumerate((
                "5 seconds added", "10 seconds added", "3 seconds removed", "Disqualified", "No further action",
            ), start=1)
        }, shrunk={"Verdict 3 — 3 seconds removed": "justification", "Verdict 4 — Disqualified": "description"})
        await preview(43, "verdict-banner", "Division 2", 2, "Verdict banner", {
            "Verdict banner": ("verdict_banner", flag),
        })
        async with self.spec.step(44) as step:
            for phase, template in ((1, "weather_p1"), (2, "weather_p2_sprint"), (3, "weather_p3_sprint")):
                title = f"Weather — phase {phase}"
                await self.draw(step, f"weather-p{phase}", "Division 2", 2, title, {title: (template, flag)}, {})
        async with self.spec.step(45) as step:
            # The mystery notice draws no artwork a league could supply, and so brings no notices.
            await step.command("/images test weather-mystery division:Division 1 round:3", picks=("division",))
            await step.expect(replies=[Said(
                "**Preview — Mystery notice** for `Division 1`, round 3 — season 1\n✅ Mystery notice",
                pictures=(picture("weather_mystery", "Division 1", 3),),
            )])
        async with self.spec.step(46) as step:
            await step.command("/images test weather-mystery division:Division 2 round:2", picks=("division",))
            await step.expect(replies=[
                "⛔ Round 2 of `Division 2` is not a mystery round, so there is no mystery notice to draw."
            ])

    async def preview(
        self, number: int, kind: str, division: str, round_: int | None, title: str,
        drawn: Mapping[str, tuple[str, Lacking]], shrunk: Mapping[str, str] | None = None,
    ) -> None:
        async with self.spec.step(number) as step:
            await self.draw(step, kind, division, round_, title, drawn, shrunk or {})

    async def draw(
        self, step: Step, kind: str, division: str, round_: int | None, title: str,
        drawn: Mapping[str, tuple[str, Lacking]], shrunk: Mapping[str, str],
    ) -> None:
        """Preview *kind*, which answers under *title* with the pictures *drawn*, each by its label, with its template
        and what it has no artwork for. Those *shrunk* set the text of a field, given by its ID, far too small."""
        at = "" if round_ is None else f", round {round_}"
        await step.command(f"/images test {kind} division:{division}" + ("" if round_ is None else f" round:{round_}"),
                           picks=("division",))
        notices = Notices(
            {f"{label} — {division}{at}": lacking for label, (_template, lacking) in drawn.items()},
            besides={f"{label} — {division}{at}": (
                "Text set smaller",
                f"- `{field}` — set to 4px to hold its value, below the 8.5px floor of the 17px it declares.",
            ) for label, field in shrunk.items()},
        )
        reply = "\n".join([
            f"**Preview — {title}** for `{division}`{at} — season 1", *(f"✅ {label}" for label in drawn),
        ])
        seen = await step.expect(
            replies=[Said(
                notices.after(reply), goes_on=True,
                pictures=tuple(picture(template, division, round_) for template, _lacking in drawn.values()),
            )],
            log=[notices.entry(f"{self.you} | `/images test {kind}`")],
        )
        step.wrong += not_as_logged(self.run.discord.state, seen.replies, seen.log)

    def division_lines(self, tier: int, name: str) -> str:
        """A division's role and channels, as the placements review lists them."""
        return "\n".join([
            "📂 **Configuration**",
            f"  Role: {self.role(name)}",
            *(f"  {called} channel: {self.channel(f'd{tier}-{what}')}" for called, what in (
                ("Calendar", "calendar"), ("Lineup", "lineup"), ("Results", "results"), ("Standings", "standings"),
                ("Verdicts", "verdicts"), ("RSVP", "rsvp"), ("Attendance", "attendance"), ("Weather", "weather"),
            )),
        ])

    def backup_question(self, review: Message) -> Callable[[str], list[str]]:
        """A check of the question whether to save before approving, which says when *review* expires."""
        def check(text: str) -> list[str]:
            told = re.fullmatch(
                r"💾 \*\*Save the databases before approving\?\*\*\n"
                r"Approving arms the schedule, grants the roles and posts the lineups, which is a laborious thing to "
                r"build again\. Nothing is saved yet\.\n"
                r"This review expires <t:(\d+):F> whichever you choose, so answer before then\.", text,
            )
            if told is None:
                return ["does not ask whether to save before approving, as the spec quotes it"]
            late = int(told[1]) - (made_at(review.id).timestamp() + 300)
            return [] if abs(late) <= 5 else [f"puts the review's end {late:.0f} seconds from five minutes after it"]
        return check

    def module_lines(self) -> list[str]:
        """The five modules as a review lists them, each with its note on whether it can still be switched."""
        others = "can be switched off later, but not back on once placements are confirmed"
        return [
            "**Modules**",
            f"  Weather: ✅ Enabled — {others}",
            "  Signup: ✅ Enabled — fixed for the season once the configuration is confirmed "
            f"| Channel: {self.channel('signup')}",
            *(f"  {module}: ✅ Enabled — {others}" for module in ("Results", "Attendance", "Images")),
        ]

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
        await base.part_b()
        await base.part_c()
        await base.part_d()
    if base.spec.reached_its_end and run.bot.running:
        await run.bot.stop()
        base.spec.nothing_more()
        run.wrong += [f"The saved base: {each}" for each in save(run) or await prove(run)]
