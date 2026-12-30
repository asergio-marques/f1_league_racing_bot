"""The script of `tests/e2e/07-endings-and-a-new-league.md`, step by step and by the same numbers. The two are changed
together.

It restores the saved base and ends its season, ends another before it is raced, packs the bot and claims the server
again, and resets it to a fresh install. There it sets a second league up, without signups and without reserves.
"""
from __future__ import annotations

import re
import sqlite3
from collections import Counter
from collections.abc import Iterable, Sequence
from contextlib import closing
from pathlib import Path

from ..fake_discord.messages import Message
from ..fake_discord.state import EDITED, POSTED
from ..notices import EMPTIED, Lacking, Notices
from ..run import Run
from ..steps import DIRECT, Expected, Said, Step, Text, deleted, posted
from .changing import Changing, asks_about
from .fixture import RESERVE, TEAMS, Team, full_name
from .league import last_of
from .playing import begin, play
from .season import driver
from .setting_up import CHANNEL_SETTINGS, MODULES, PLACEMENTS, RELOAD, RELOADING, Drawn
from .story import CALENDAR, Story

NAME = "07-endings-and-a-new-league"
LAST = 29

ONE, TWO = "Division 1", "Division 2"
#: The step the second league begins with.
FRESH = 13

STORY = Story(rounds=(
    *((0, division, rounds) for division, rounds in CALENDAR.items()),
    *((2, division, tuple(each.but(called_off=True) for each in rounds)) for division, rounds in CALENDAR.items()),
    *((FRESH, division, rounds) for division, rounds in CALENDAR.items()),
))

CLOSED = "🔒 Signups are now closed."
#: The fake driver step 5 makes, whose ID is none of the Fixture's.
NEW_DRIVER = 9000000000000000047


class EndingsAndANewLeague(Changing):
    """The spec's parts."""

    # ── What the second league is ─────────────────────────────────────────

    def teams(self, step: int) -> Sequence[Team]:
        if step < FRESH:
            return super().teams(step)
        # It has no reserves, and one team is renamed.
        return [Team(team.shorthand, "Kilo Motorsport") if team.shorthand == "KLO" and step >= 15 else team for team in TEAMS]

    def seats(self, division: str, step: int) -> dict[str, str | None]:
        if step < FRESH:
            return super().seats(division, step)
        if division == TWO:
            return {"Dirk Dekker": "CHL"}
        carlos: dict[str, str | None] = {"Carlos Cortes": "BRV" if step < 25 else "DLT"}
        first: dict[str, str | None] = {"Adam Archer": "ALP", "Bruno Bianchi": "ALP"}
        return {**first, **carlos, "Dirk Dekker": "CHL"} if step < 25 else {**first, "Dirk Dekker": "CHL", **carlos}

    def flags_of(self, names: Iterable[str], step: int) -> Lacking:
        # The second league never asked a driver for a nationality, so each flag is left empty.
        return super().flags_of(names, step) if step < FRESH else Counter({EMPTIED: len(list(names))})

    def team_lines_as(self, step: int, *, roles: bool = True) -> list[str]:
        """The teams as a list of them reads once *step* is over, those that race with *roles* or without, and Reserve
        with none."""
        return [
            *(f"  {team.name} — `{team.shorthand}` → {self.role(full_name(team.shorthand)) if roles else 'no role'}"
              for team in self.teams(step) if team is not RESERVE),
            "  Reserve — `Reserve` → no role",
        ]

    # ── On the host ───────────────────────────────────────────────────────

    def asked(self, database: Path | str, query: str) -> list[tuple[object, ...]]:
        """What *database*, in the bot host folder, answers to *query*. It is only read."""
        with closing(sqlite3.connect(f"{(self.run.folder.bot / database).as_uri()}?mode=ro", uri=True)) as db:
            return db.execute(query).fetchall()

    def check_answer(self, step: Step, database: Path | str, query: str, *wanted: tuple[object, ...]) -> None:
        came = self.asked(database, query)
        step.check(came == list(wanted), f"{Path(database).name} answers {came} to {query!r}, not {list(wanted)}")

    def check_backup_kept(self, step: Step) -> None:
        self.check_on_host(step, "bot.bkup.db", "scheduler.bkup.db", "backup.lock")

    def check_on_host(self, step: Step, *names: str) -> None:
        lacking = [name for name in names if not (self.run.folder.bot / name).is_file()]
        step.check(not lacking, f"These are not in the bot host folder: {lacking}")

    # ── Parts A to C — The base, and three seasons that end ───────────────

    async def part_a(self) -> None:
        async with self.spec.step(1) as step:
            await begin(self, step)
        async with self.spec.step(2) as step:
            await self.cancel_season(step)
            self.check_backup_kept(step)
            self.check_answer(
                step, "bot.db", "SELECT season_number, status, stage FROM seasons", (1, "CANCELLED", "CANCELLED"),
            )
            self.check_answer(
                step, "bot.db",
                "SELECT season_number, division_name, cancelled, COUNT(*) FROM driver_history_entries GROUP BY 1, 2, 3",
                (1, ONE, 1, 24), (1, TWO, 1, 21),
            )

    async def part_c(self) -> None:
        async with self.spec.step(3) as step:
            await self.set_up_season(step, 2)
            question = await self.ask(step, "/season abort", asks_about("**season 2**"), "⛔ Abort the season")
            await self.confirm_it(
                step, question, "⛔ Abort the season",
                "✅ The season has been aborted. Nothing of it remains, and a new season may be set up with `/season setup`.",
                log=[self.success("/season abort", "drivers returned to Not Signed Up: 0", "drivers deleted: 0")],
            )
        async with self.spec.step(4) as step:
            await self.set_up_season(step, 2)

        async with self.spec.step(5) as step:
            await self.test_mode_on(step)
            await self.setting(
                step, "/results config append name:Standard", "✅ Config **Standard** attached to the current season.",
                "config: Standard", logged="/results config append",
            )
            report = await self.review_configuration(step, 2, points="Standard")
            await self.confirm_configuration(
                step, report, 2, "The season now waits for its signup window — open it with `/signup open`.", "WAITING",
            )
            opened = await self.open_signups(step, *self.standing("signup"))
            self.run.nobody |= {str(NEW_DRIVER)}
            await self.sign_up(
                step, f"{NEW_DRIVER},Bruno Bianchi,", f"{driver('Carlos Cortes').id},Carlos Cortes,Spanish", number=2,
            )
            await self.close_signups(step, opened)
            who = driver("Carlos Cortes").id
            self.check_answer(
                step, "bot.db",
                "SELECT discord_user_id, test_display_name, COALESCE(nationality, '') FROM driver_profiles "
                f"WHERE discord_user_id IN ('{NEW_DRIVER}', '{who}') ORDER BY test_display_name",
                (str(NEW_DRIVER), "Bruno Bianchi", ""), (str(who), "Carlos Cortes", "Spanish"),
            )
            self.check_answer(
                step, "bot.db", f"SELECT season_number FROM driver_history_entries WHERE discord_user_id = '{who}'", (1,),
            )
        async with self.spec.step(6) as step:
            question = await self.ask(step, "/season cancel", asks_about("**season 2**"), "🗑️ Cancel the season")
            await self.confirm_it(
                step, question, "🗑️ Cancel the season",
                "✅ The season has been cancelled. Nothing of it remains, and a new season may be set up with "
                f"`/season setup`.\n\n{RELOAD}",
                log=[self.success("/season cancel", "drivers returned to Not Signed Up: 2", "drivers deleted: 0")],
            )
            step.passed_over.append(RELOADING)
            self.check_backup_kept(step)

    # ── Part D — Packing the bot, and claiming the server again ───────────

    async def part_d(self) -> None:
        async with self.spec.step(7) as step:
            # The timers of the reviews of the last five minutes, the base's among them where it was made just now.
            keeps = ("amend_sweep", "pfp_daily")
            jobs = [str(job) for (job,) in self.asked("scheduler.db", "SELECT id FROM apscheduler_jobs") if job not in keeps]
            outlived = [job for job in jobs if not job.startswith("once:review_expiry:")]
            step.check(not outlived, f"These scheduled jobs outlived the season: {outlived}")
            question = await self.ask(step, "/bot pack", asks_about(
                "The bot stops serving it", "the four bot settings", "the base and driver roles", "the team roles",
                "the hub and signup channels", "the signup wizards", "undelivered messages", "scheduled jobs",
            ), "📦 Pack")
            await self.confirm_it(
                step, question, "📦 Pack",
                "✅ The bot no longer serves this server.\n"
                "Cleared: the four bot settings, the base role and the driver role, **12** team role(s), the hub channel, the "
                f"signup channel, **0** signup wizard(s), **0** undelivered message(s) and **{len(jobs)}** scheduled job(s).\n"
                "Kept: every driver, past seasons, the team list, points configurations and module settings.\n"
                "Run `/bot init` on the league's new server to claim it. The bot's messages stay on this server, and their "
                "buttons now refuse.",
                log=[
                    f"{self.you} | /bot pack | Pack under way\n"
                    "  Clearing the four bot settings, the base and driver roles, the team roles, the hub and signup channels, "
                    "the signup wizards, undelivered messages and scheduled jobs. The bot will no longer serve this server; "
                    "`/bot init` on another claims it.",
                ],
            )
        async with self.spec.step(8) as step:
            await self.claim(step)
            self.check_answer(
                step, "scheduler.db", "SELECT id FROM apscheduler_jobs WHERE id = 'amend_sweep'", ("amend_sweep",),
            )
        async with self.spec.step(9) as step:
            await step.command("/team list")
            await step.expect(replies=[
                "\n".join(["**Server team list:**", *self.team_lines_as(step.number, roles=False)]),
            ])
            await step.command("/results config list scope:Server")
            await step.expect(replies=[_opens_and_holds(
                "**Points configurations — this server**", "Half Points", "Standard", "2 configurations.",
            )])
        async with self.spec.step(10) as step:
            await self.league_role(step, "base", "Members")
            await self.setting(
                step, "/signup channel channel:#signup", f"✅ Signup channel set to {self.channel('signup')}.",
                "channel: #signup (was not set)", logged="/signup channel", channels=("signup",),
            )
            await self.set_up_season(step, 2)

    # ── Part E — The factory reset ────────────────────────────────────────

    async def part_e(self) -> None:
        run, state = self.run, self.run.discord.state
        async with self.spec.step(11) as step:
            question = await self.ask(
                step, "/bot factory-reset", asks_about(
                    "every season and driver", "every team but Reserve", "every setting", "every scheduled job",
                    "the bot serves no server", "the channels and messages it made on this server are deleted",
                ), "💥 Erase everything",
            )
            cleared = ["bot-commands", "bot-log", "signup", *(
                f"d{tier}-{what}" for tier in (1, 2) for _command, what, _called in CHANNEL_SETTINGS
            )]
            # The bot goes through them by their IDs, which is the order they were made in.
            cleared = [each.name for each in state.server.channels.values() if each.name in cleared]
            mine = [message for name in cleared for message in self.standing(name) if message.author_id == state.bot.id]
            step.check(len(mine) > len(cleared), f"Only {len(mine)} messages of the bot's stand before the reset")
            progress = [
                f"🧹 Factory reset: cleaning up Discord — {at} of {len(cleared)} channel(s) done, now clearing #{name}.\n"
                "If this message stops changing, the clean-up stopped there; every channel before it was finished."
                for at, name in enumerate(cleared)
            ]
            cleaned = (
                f"✅ Factory reset: Discord cleaned up — 0 channel(s) deleted and {len(mine)} of the bot's message(s) "
                f"deleted, across {len(cleared)} channel(s)."
            )
            seen = await self.confirm_it(
                step, question, "💥 Erase everything", re.compile(
                    r"✅ The bot is back to a fresh install, and serves no server\.\n"
                    r"A backup was taken first, as `bot\.factory-(\d{8}T\d{6}Z)\.db` and `scheduler\.factory-\1\.db`, beside "
                    r"the live database on the host; restoring it is the host's job\.\n"
                    r"The bot's channels and messages on this server are being deleted now\. That can take a long while, and "
                    r"progress is reported in a direct message to you\."
                ),
                posts={DIRECT: [Said(progress[-1], gone=True), cleaned]},
                deleted=mine,
                log=[
                    f"{self.you} | /bot factory-reset | Clean-up finished\n"
                    "  Erased: the league's database and its scheduled jobs, after a backup was taken.\n"
                    f"  Discord: 0 channel(s) and {len(mine)} message(s) deleted.",
                ],
            )
            answer = "\n".join(each.content for each in seen.replies)
            for each in (self.factory_backup("bot"), self.factory_backup("scheduler")):
                step.check(f"`{each}`" in answer, f"The reply does not name the backup {each}")
            told = seen.posts.get(DIRECT, [])
            if told:
                said = [each.content for each in state.happenings if each.subject is told[0] and each.kind in (POSTED, EDITED)]
                wanted = ["🧹 Factory reset: starting the Discord clean-up.", *progress]
                step.check(said == wanted, f"The progress said {said}, not {wanted}")
            opened = "leaguebot.core.cogs.bot_cog: factory reset: "
            in_the_log = [each.partition(opened)[2] for each in run.bot.log_since_start() if opened in each]
            wanted = [each.partition("\n")[0] for each in (*progress, cleaned)]
            step.check(in_the_log == wanted, f"The host log records {in_the_log} of the progress, not {wanted}")
            me = state.tester
            step.expect_warning(
                f"leaguebot.core.cogs.bot_cog: /bot factory-reset by {me.username} (id={me.id}): the league was erased; "
                f"backup at {self.factory_backup('bot')}"
            )

        async with self.spec.step(12) as step:
            league, jobs = self.factory_backup("bot"), self.factory_backup("scheduler")
            step.check(
                league.removeprefix("bot") == jobs.removeprefix("scheduler"), f"{league} and {jobs} are not of one moment",
            )
            self.check_on_host(
                step, league, jobs, "bot.db", "scheduler.db", "bot.bkup.db", "scheduler.bkup.db", "backup.lock",
                "bot.prerestore.db", "scheduler.prerestore.db",
            )
            beside = [each.name for each in run.folder.bot.glob("*.factory-*.db-*")]
            step.check(not beside, f"The backups have files beside them: {beside}")
            self.check_answer(step, "bot.db", "SELECT COUNT(*) FROM seasons", (0,))
            self.check_answer(step, "bot.db", "SELECT COUNT(*) FROM default_teams", (1,))
            self.check_answer(step, "bot.db", "SELECT COUNT(*) FROM server_configs WHERE server_id IS NOT NULL", (0,))
            self.check_answer(step, "scheduler.db", "SELECT COUNT(*) FROM apscheduler_jobs", (0,))
            self.check_answer(
                step, league, "SELECT season_number, status FROM seasons ORDER BY id", (1, "CANCELLED"), (2, "SETUP"),
            )

    def factory_backup(self, of: str) -> str:
        """The name of the backup of *of* that the factory reset made."""
        found = [each.name for each in self.run.folder.bot.glob(f"{of}.factory-*.db")]
        return found[0] if len(found) == 1 else f"(one of {found})"

    # ── Part F — A second league: no signup module, no reserves ───────────

    async def part_f(self) -> None:
        async with self.spec.step(13) as step:
            await self.claim(step)
            await self.league_role(step, "base", "Members")
            await self.league_role(step, "driver", "Driver")
            for module in MODULES:
                if module != "signup":
                    await self.enable(step, module)
            await self.image_outputs_on(step)
            await self.add_teams(step)
            await self.set_up_season(step, 1)
            await self.test_mode_on(step, seeds=True)

        async with self.spec.step(14) as step:
            await self.review_configuration(step, 1, signup=False, teams=self.team_lines_as(step.number))
        async with self.spec.step(15) as step:
            report = self.standing("bot-commands")
            await self.setting(
                step, "/attendance config no-show-penalty points:2", "✅ No-show penalty set to **2** point(s).",
                "no-show penalty: 2 point(s) (was 1 point(s))", logged="/attendance config no-show-penalty",
            )
            form = await step.command("/team modify team:KLO")
            await step.fill_in(form, "Modify a team", {
                "Shorthand": "KLO", "Full name": "Kilo Motorsport", "Role": "@Kilo Racing",
            })
            await step.expect(
                replies=['✅ Team "Kilo Motorsport" updated.\n  Full name: "Kilo Racing" → "Kilo Motorsport"'],
                log=[self.success(
                    "/team modify", "team: Kilo Racing → Kilo Motorsport", "shorthand: KLO", "seated drivers moved: 0",
                )],
            )
            await self.outrun(
                step, report, "✅ Confirm configuration", "/season config-review",
                "The season has changed since this review:", "confirm", "Nothing has been confirmed.",
                "the attendance configuration", "the team list and its roles",
            )
        async with self.spec.step(16) as step:
            report = await self.review_configuration(step, 1, signup=False, teams=self.team_lines_as(step.number))
            await self.confirm_configuration(
                step, report, 1,
                "The season is now in placements — build its divisions and calendar, place its drivers, then run "
                f"`{PLACEMENTS}`.", "PLACEMENTS",
            )

        async with self.spec.step(17) as step:
            for tier in (1, 2):
                await self.add_division(step, tier)
            faults = (
                "Line 1: unknown format `Rally`. Choose from: NORMAL, SPRINT, MYSTERY, ENDURANCE.",
                "Line 2: a Mystery round names no track: its circuit is decided when it is run. Leave the track out.",
            )
            form = await step.command(f"/round add-bulk division_name:{ONE}")
            await step.fill_in(form, "Add rounds in bulk", {
                "datetime UTC, format, track — one per line": "2035-03-29T20:00, Rally, 12\n2035-04-05T20:00, Mystery, 12",
            })
            await step.expect(
                replies=["\n".join([
                    "❌ Import rejected — 2 problem(s). **No rounds were added.**", *(f"- {fault}" for fault in faults),
                ])],
                log=["\n".join([f"⛔ the “Add rounds in bulk” form refused for {self.you} — {faults[0]}", faults[1]])],
            )
            await self.add_calendar(step)
            for tier in (1, 2):
                await self.set_channels(step, tier)

    async def outrun(
        self, step: Step, report: Sequence[Message], button: str, review: str, says: str, act: str, nothing: str,
        *changed: str,
    ) -> None:
        """Press *button* on the review *report* that *review* posted, once what it shows has *changed*: it is taken down, and
        a post says so."""
        changes = "\n".join(f"- {each}" for each in changed)
        await step.press(last_of(report), button)
        seen = await step.expect(
            replies=[f"⛔ {says}\n{changes}\nRun `{review}` again and {act} from the fresh report. **{nothing}**"],
            posts={"bot-commands": [Said(
                f"⛔ {self.me} your review was closed because the season has changed. Run `{review}` again.",
                pings=(self.run.discord.state.tester.username,),
            )]},
            log=[
                f"⛔ the {button} button of `{review}` refused for {self.you} — the season has changed since this review:\n"
                f"{changes}",
            ],
            deleted=report,
        )
        step.check_order(deleted(report), posted(seen.posts.get("bot-commands", [])))

    # ── Part G — Placing drivers straight from Not Signed Up ──────────────

    async def assign(self, step: Step, name: str, division: str, team: str) -> None:
        await self.placement(
            step, f"/driver assign user:<@{driver(name).id}> division:{division} team:{team}",
            f"✅ Assigned **`{name}`** to **{full_name(team)}** in **{division}**.",
            self.success("/driver assign", _user(name), f"team: {full_name(team)}", f"division: {division}"),
        )

    async def unassign(self, step: Step, name: str, division: str, team: str) -> None:
        await self.placement(
            step, f"/driver unassign user:<@{driver(name).id}> division:{division}",
            f"✅ Removed **`{name}`** from **{full_name(team)}** in **{division}**.",
            self.success("/driver unassign", _user(name), f"division: {division}"),
        )

    async def placement(self, step: Step, line: str, reply: str, logged: Text) -> None:
        # A fake driver is typed as a mention, and is none of the names offered.
        await step.command(line, typed_out=("user",))
        await step.expect(replies=[reply], log=[logged])

    async def part_g(self) -> None:
        carlos, dirk = "Carlos Cortes", "Dirk Dekker"
        async with self.spec.step(18) as step:
            form = await step.command("/test-mode roster add-bulk")
            await step.fill_in(form, "Import a test roster", {"Paste roster.csv, header and all": "\n".join([
                "ID,Driver name",
                *(f"{driver(name).id},{name}" for name in ("Adam Archer", "Bruno Bianchi", carlos, dirk)),
            ])})
            await step.expect(
                replies=["✅ Added **4** test driver(s).\n"
                         "`/test-mode roster list` shows them with the mentions result submission wants."],
                log=[self.success("/test-mode roster add-bulk", "drivers added: 4")],
            )
        async with self.spec.step(19) as step:
            for name, team in (("Adam Archer", "ALP"), ("Bruno Bianchi", "ALP"), (carlos, "BRV")):
                await self.assign(step, name, ONE, team)
        async with self.spec.step(20) as step:
            await self.unassign(step, carlos, ONE, "BRV")
        async with self.spec.step(21) as step:
            why = "Driver must be in Assigned state to be unassigned (current state: Not Signed Up)."
            await self.placement(
                step, f"/driver unassign user:<@{driver(carlos).id}> division:{ONE}", f"⛔ {why}",
                f"⛔ `/driver unassign` refused for {self.you} — {why}",
            )
        async with self.spec.step(22) as step:
            for division in (ONE, TWO):
                await self.assign(step, dirk, division, "CHL")
            await self.placement(
                step, f"/driver reject user:<@{driver(dirk).id}>",
                f"✅ Turned down **`{dirk}`**. They are no longer signed up.", self.success("/driver reject", _user(dirk)),
            )
        async with self.spec.step(23) as step:
            for name, division, team in ((carlos, ONE, "BRV"), (dirk, ONE, "CHL"), (dirk, TWO, "CHL")):
                await self.assign(step, name, division, team)

    # ── Part H — Confirming the placements ────────────────────────────────

    async def review_drawn(self, step: Step, **elsewhere: str) -> list[Message]:
        """Have the placements reviewed. Gives the review."""
        return await self.review_placements(
            step, {
                division: (
                    Drawn(
                        self.calendar_as(division, step.number).pictures[0],
                        self.calendar_notices(division, step.number).blocks[0][1],
                    ),
                    Drawn(self.lineup(division, step.number).pictures[0], self.in_a_lineup(division, step.number)),
                ) for division in (ONE, TWO)
            },
            signup=False, elsewhere=elsewhere,
        )

    async def part_h(self) -> None:
        async with self.spec.step(24) as step:
            await self.review_drawn(step)
        async with self.spec.step(25) as step:
            report = [each for each in self.standing("bot-commands") if "your review was closed" not in each.content]
            await self.set_channel(step, TWO, "/division calendar-channel", "Calendar channel", "signup", "d2-calendar")
            await self.unassign(step, "Carlos Cortes", ONE, "BRV")
            await self.assign(step, "Carlos Cortes", ONE, "DLT")
            await self.outrun(
                step, report, "✅ Approve", PLACEMENTS,
                "Your season has changed since this review, so the report above no longer describes it:", "approve",
                "Nothing has been approved.", "the channels", "the seated drivers",
            )
        async with self.spec.step(26) as step:
            report = await self.review_drawn(step, **{"d2-calendar": "signup"})
            question = await self.ask_to_approve(step, report, "The saved backup is locked and will not be replaced.")
            jobs: list[Notices] = []
            opened: dict[str, Sequence[Expected]] = {}
            for tier, division in ((1, ONE), (2, TWO)):
                tables, table_notices = self.opening_standings(division, step.number)
                sheet, sheet_notices = self.opening_sheet(division, step.number)
                jobs += [
                    self.lineup_notices(division, step.number), self.calendar_notices(division, step.number), table_notices,
                    sheet_notices,
                ]
                opened |= {
                    f"d{tier}-lineup": [self.lineup(division, step.number)],
                    "d1-calendar" if tier == 1 else "signup": [self.calendar_as(division, step.number)],
                    f"d{tier}-standings": tables, f"d{tier}-attendance": [sheet],
                }
            await self.approve(step, report, question, jobs, opened)
        async with self.spec.step(27) as step:
            first = self.story.round(ONE, 1, step.number)
            await self.forecast(step, first, 1)
            await self.open_check_in(step, first)

    # ── Part I — A nationality set by a league manager ────────────────────

    async def part_i(self) -> None:
        adam = "Adam Archer"
        for number, option, now, was in (
            (28, " nationality:British", "British", "not set"), (29, "", "not set", "British"),
        ):
            async with self.spec.step(number) as step:
                await self.placement(
                    step, f"/driver nationality user:<@{driver(adam).id}>{option}",
                    f"✅ **`{adam}`**'s nationality is now **{now}** (was **{was}**).",
                    self.success(
                        "/driver nationality", f"driver: `{adam}` (<@{driver(adam).id}>)", f"nationality: {now} (was {was})",
                    ),
                )
                if number == LAST:
                    step.passed_over.append(
                        "Clearing away the factory reset's own backups: each run has a bot host folder of its own"
                    )


def _user(name: str) -> str:
    return f"user: `{name}` (<@{driver(name).id}>)"


def _opens_and_holds(line: str, *parts: str) -> Text:
    """A check of a text that opens with *line* and has each of *parts* in it."""
    def check(text: str) -> list[str]:
        wrong = [] if text.startswith(line) else [f"does not open with {line!r}"]
        return wrong + [f"has nothing of {part!r}" for part in parts if part not in text]
    return check


#: The spec's parts, in order, by the step each ends with.
PARTS = (
    (2, EndingsAndANewLeague.part_a), (6, EndingsAndANewLeague.part_c), (10, EndingsAndANewLeague.part_d),
    (12, EndingsAndANewLeague.part_e), (17, EndingsAndANewLeague.part_f), (23, EndingsAndANewLeague.part_g),
    (27, EndingsAndANewLeague.part_h), (LAST, EndingsAndANewLeague.part_i),
)


async def script(run: Run) -> None:
    await play(EndingsAndANewLeague(run, NAME, LAST, STORY), PARTS)
