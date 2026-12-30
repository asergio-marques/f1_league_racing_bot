"""The script of `tests/e2e/04-settings-and-teams.md`, step by step and by the same numbers. The two are changed together.

It restores the saved base and changes what is the bot's own: its channels and roles, `!sync`, how a picture writes a
moment, and the teams. A second season is being set up at its end.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from ..fake_discord import permissions
from ..fake_discord.interactions import Interaction
from ..fake_discord.messages import Message
from ..fake_discord.state import made_at
from ..run import Run
from ..steps import Said, Step, deleted, posted
from .changing import Changing
from .fixture import GRANTED
from .playing import begin, play
from .season import in_utc
from .setting_up import RELOAD, RELOADING
from .story import CALENDAR, Story

NAME = "04-settings-and-teams"
LAST = 37

ONE, TWO = "Division 1", "Division 2"

STORY = Story(rounds=(
    *((0, division, rounds) for division, rounds in CALENDAR.items()),
    *((27, division, tuple(each.but(called_off=True) for each in rounds)) for division, rounds in CALENDAR.items()),
))

#: The tracks of the base, and the first and the last of the list, as `/track list` has them.
TRACKS_LISTED = (
    "01 | Albert Park Circuit | Australian Grand Prix", "12 | Silverstone Circuit | British Grand Prix",
    "13 | Circuit de Spa-Francorchamps | Belgian Grand Prix", "14 | Hungaroring | Hungarian Grand Prix",
    "15 | Circuit Zandvoort | Dutch Grand Prix", "16 | Autodromo Nazionale Monza | Italian Grand Prix",
    "28 | Circuit Paul Ricard | French Grand Prix",
)

SECONDS_UP = 15
CLOSED = "🔒 Signups are now closed."


def tracks(text: str) -> list[str]:
    """What is wrong with the list of the tracks in *text*."""
    held = re.fullmatch(r"\*\*Tracks \(28\)\*\*\n```\n(.+)\n```", text, re.DOTALL)
    if held is None:
        return ["is not the heading and a block of 28 tracks"]
    lines = held[1].split("\n")
    wrong = [f"has no line {line!r}" for line in TRACKS_LISTED if line not in lines]
    wrong += [f"has a line that is no track: {line!r}" for line in lines if not re.fullmatch(r"\d\d \| [^|]+ \| [^|]+", line)]
    if [line[:2] for line in lines] != [f"{number:02}" for number in range(1, 29)]:
        wrong.append("does not list the tracks 01 to 28 in that order")
    return wrong


class SettingsAndTeams(Changing):
    """The spec's parts."""

    def written(self, moment: datetime, step: int) -> tuple[str, str]:
        """How a picture writes *moment* once *step* is over: the zone, the clock and the date change one by one."""
        if step < 18:
            return in_utc(moment)
        # Tokyo is nine hours ahead all year.
        there = moment.astimezone(UTC) + timedelta(hours=9)
        return (
            f"{there:%Y-%m-%d}" if step >= 20 else f"{there:%a %d %b %Y}",
            f"{there:%I:%M %p} JST" if step >= 19 else f"{there:%H:%M} JST",
        )

    async def refused(self, step: Step, what: str, why: str, *, mark: str = "⛔") -> None:
        """Hold the bot's answer to *what* against a refusal that says *why*, which the log names too."""
        await step.expect(replies=[f"{mark} {why}"], log=[f"⛔ {what} refused for {self.you} — {why}"])

    # ── Parts A and B — The server, the base and the tracks ───────────────

    async def part_a(self) -> None:
        async with self.spec.step(1) as step:
            seen = permissions.VIEW_CHANNEL
            shut = permissions.SEND_MESSAGES | permissions.ATTACH_FILES
            for name, allow, deny in (
                ("bot-commands-2", GRANTED, 0), ("bot-log-2", GRANTED, 0),
                *((hub, seen | permissions.SEND_MESSAGES | permissions.EMBED_LINKS, 0) for hub in ("hub", "hub-2")),
                ("bot-locked", seen, shut),
            ):
                await step.by_hand(f"make the channel #{name}", self.tester.make_channel(name, allow=allow, deny=deny))
            for name in ("Stand-in", "Lima Racing"):
                await step.by_hand(f"make the role @{name}", self.tester.make_role(name))
        async with self.spec.step(2) as step:
            await begin(self, step)
        async with self.spec.step(3) as step:
            await step.command("/track list")
            await step.expect(replies=[tracks])

    # ── Part C — The hub ──────────────────────────────────────────────────

    async def part_c(self) -> None:
        async with self.spec.step(4) as step:
            await step.command("/bot hub-channel channel:#bot-locked")
            await self.refused(step, "`/bot hub-channel`", (
                f"The bot is missing permissions it needs in {self.channel('bot-locked')} as the hub channel: Send Messages, "
                "Embed Links. Give the bot them there, or pick another channel. Nothing was changed."
            ), mark="❌")
        async with self.spec.step(5) as step:
            await self.move_hub(step, "hub", "was not set", ["hub"])
            self.check_hub(step, "hub", "Members", "League Manager", "League Admin")

        async with self.spec.step(6) as step:
            await step.press(self.panel("hub"), "About")
            # The version is told without the commit it was made from.
            described, made = (self.run.folder.bot / "VERSION").read_text(encoding="utf-8").splitlines()
            await step.expect(replies=[
                f"**F1 League Racing Bot**\nVersion: {re.sub(r'-g[0-9a-f]+$', '', described)}\n"
                f"Dated: <t:{datetime.fromisoformat(made).timestamp():.0f}:F>\n"
                "Source: <https://github.com/asergio-marques/f1_league_racing_bot>"
            ])
        async with self.spec.step(7) as step:
            old = self.panel("hub")
            up = await self.move_hub(step, "hub-2", f"was {self.channel('hub')}", ["hub", "hub-2"], old)
            step.check_order(posted(up), deleted([old]))
            step.check_permissions("hub", {})
            self.check_hub(step, "hub-2", "Members", "League Manager", "League Admin")

    async def move_hub(self, step: Step, name: str, was: str, channels: Sequence[str], *old: Message) -> list[Message]:
        """Set the hub to the channel *name*, where its panel comes up. Gives the panel."""
        await step.command(f"/bot hub-channel channel:#{name}")
        seen = await step.expect(
            replies=[f"✅ **Hub channel** set to {self.channel(name)}. Its panel follows on the change queue."],
            posts={name: [Said("🏁 **League hub**\nPress an option below.", buttons=("About",))]}, deleted=old,
            log=[self.success("/bot hub-channel", f"channel: {self.channel(name)} ({was})")], channels=channels,
        )
        return seen.posts.get(name, [])

    def panel(self, channel: str) -> Message:
        return self.one([each for each in self.standing(channel) if each.components], "the hub's panel")

    def check_hub(self, step: Step, channel: str, *readers: str) -> None:
        """Check that nobody but the bot can write in *channel*, and only the roles *readers* see it besides."""
        step.check_permissions(channel, {
            "@everyone": ((), ("view", "send")),
            self.run.discord.state.bot.username: (("view", "send", "embed links"), ()),
            **{role: (("view",), ("send",)) for role in readers},
        })

    # ── Part D — The manager role and the league admin role ───────────────

    async def tier(self, step: Step, which: str, called: str, to: str, was: str) -> None:
        """Give the setting *which*, called *called*, the role *to*, *was* being the one before."""
        await self.setting(
            step, f"/bot {which} role:@{to}", f"✅ **{called[0].upper()}{called[1:]}** set to {self.role(to)}.",
            f"{called}: {self.role(to)} (was {self.role(was)})", logged=f"/bot {which}", channels=["hub-2"],
        )

    async def holds(self, step: Step, role: str, held: bool) -> None:
        await step.by_hand(
            f"{'take on' if held else 'take off'} the role @{role}", self.tester.set_role(role, held=held),
        )

    async def team_list(self, step: Step) -> None:
        await step.command("/team list")
        await step.expect(replies=["\n".join(["**Server team list:**", *self.team_lines()])])

    async def part_d(self) -> None:
        async with self.spec.step(8) as step:
            await self.tier(step, "manager-role", "manager role", "Stand-in", "League Manager")
            self.check_hub(step, "hub-2", "Members", "Stand-in", "League Admin")
        async with self.spec.step(9) as step:
            await self.holds(step, "League Admin", False)
            await step.command("/team list")
            await step.expect(replies=[
                "⛔ You don't have permission to use this command. You need **Stand-in**, or **League Admin**.",
            ])
        async with self.spec.step(10) as step:
            await self.holds(step, "Stand-in", True)
            await self.team_list(step)
            await self.holds(step, "Stand-in", False)
            await self.holds(step, "League Admin", True)
            await self.tier(step, "manager-role", "manager role", "League Manager", "Stand-in")

        async with self.spec.step(11) as step:
            await self.tier(step, "admin-role", "league admin role", "Stand-in", "League Admin")
            self.check_hub(step, "hub-2", "Members", "League Manager", "Stand-in")
        async with self.spec.step(12) as step:
            await step.command("/bot pack")
            await self.refused(step, "`/bot pack`", "This command is a league admin's. You need **Stand-in**.")
            await step.command("/team list")
            await step.expect(replies=[
                "⛔ You don't have permission to use this command. You need **League Manager**, or **Stand-in**.",
            ])
        async with self.spec.step(13) as step:
            await self.tier(step, "admin-role", "league admin role", "League Admin", "Stand-in")
            self.check_hub(step, "hub-2", "Members", "League Manager", "League Admin")

    # ── Part E — The log channel and the interaction channel ──────────────

    async def part_e(self) -> None:
        async def moved(step: Step, which: str, to: str, was: str) -> None:
            called = which.replace("-", " ")
            await self.setting(
                step, f"/bot {which} channel:#{to}", f"✅ **{called.capitalize()}** set to {self.channel(to)}.",
                f"{called}: {self.channel(to)} (was {self.channel(was)})", logged=f"/bot {which}",
            )

        async with self.spec.step(14) as step:
            for to, was in (("bot-log-2", "bot-log"), ("bot-log", "bot-log-2")):
                self.spec.log_channel = to
                await moved(step, "log-channel", to, was)
        async with self.spec.step(15) as step:
            await moved(step, "interaction-channel", "bot-commands-2", "bot-commands")
        async with self.spec.step(16) as step:
            why = "This command can only be used in the configured interaction channel."
            await step.command("/team list")
            await step.expect(replies=[f"⛔ {why}"])
            await step.command("/bot pack")
            await self.refused(step, "`/bot pack`", why)
            here, there = (self.tester.find_channel(name).id for name in ("bot-commands", "bot-commands-2"))
            me, server = self.run.discord.state.tester, self.run.discord.state.server
            for tier, command in (("league manager", "team_list"), ("league admin", "handle_pack")):
                step.expect_warning(
                    f"leaguebot.core.utils.channel_guard: {tier}: command /{command} blocked — wrong channel "
                    f"(channel_id={here}, expected={there}) by user {me.username} (id={me.id}) in guild {server.id}"
                )
            self.tester.channel = self.tester.find_channel("bot-commands-2")
            await moved(step, "interaction-channel", "bot-commands", "bot-commands-2")
            self.tester.channel = self.tester.find_channel("bot-commands")

    # ── Part F — `!sync` ──────────────────────────────────────────────────

    async def part_f(self) -> None:
        async with self.spec.step(17) as step:
            commands = self.run.discord.state.commands
            before = {place: sorted(each["name"] for each in held) for place, held in commands.items()}
            synced = [found[1] for line in self.run.bot.log_since_start() if (found := re.search(r"Synced (\d+) slash", line))]
            typed = await step.send("bot-commands", "!sync")
            seen = await step.expect(
                posts={"bot-commands": [Said(
                    f"✅ Cleared guild overrides and synced {synced[-1]} global command(s).\n\n{RELOAD}", gone=True,
                )]}, deleted=[typed], within=SECONDS_UP + 60,
            )
            for answer in seen.posts.get("bot-commands", []):
                stood = (datetime.now(UTC) - made_at(answer.id)).total_seconds()
                step.check(stood >= SECONDS_UP - 1, f"The answer was gone within {stood:.0f} seconds")
            after = {place: sorted(each["name"] for each in held) for place, held in commands.items()}
            step.check(after == before, f"The commands offered are {after}, and were {before}")
            names = [name for held in after.values() for name in held]
            step.check(len(set(names)) == len(names), f"A command is offered twice: {sorted(names)}")
            step.passed_over.append(RELOADING)

    # ── Part G — The time zone, the clock and the date ────────────────────

    async def part_g(self) -> None:
        for number, line, says, logged, change in (
            (18, "time-zone zone:Asia/Tokyo", (
                "Time zone set to `Asia/Tokyo`.\nTimes are shown in the offset that zone carries **on the date displayed**, "
                "so a season spanning a daylight-saving change stays correct."
            ), "time-zone", "Time zone: Asia/Tokyo (was UTC)"),
            (19, "time-format clock:12-hour (2:30 PM)", "Clock format set to **12-hour (2:30 PM)**.",
             "time-format", "Clock format: 12-hour (2:30 PM) (was 24-hour (14:30))"),
            (20, "date-format style:2026-06-14", "Date format set to **2026-06-14**.",
             "date-format", "Date format: 2026-06-14 (was Sun 14 Jun 2026)"),
        ):
            async with self.spec.step(number) as step:
                await self.restyle(step, line, says, logged, change)

    async def restyle(self, step: Step, line: str, says: str, logged: str, change: str) -> None:
        """Change how a picture writes a moment: the calendar of each division is posted again, and the reply is changed
        once they are up."""
        posts = {f"d{tier}-calendar": [self.calendar_as(division, step.number)] for tier, division in ((1, ONE), (2, TWO))}
        if step.number == 20:
            # The step asks whether the longest date and time still fit their boxes.
            [calendar] = posts["d1-calendar"]
            posts["d1-calendar"] = [replace(calendar, pictures=tuple(replace(each, to_be_seen=True) for each in calendar.pictures))]
        jobs = [self.calendar_notices(division, step.number) for division in CALENDAR]
        before = {f"d{tier}-calendar": self.standing(f"d{tier}-calendar") for tier in (1, 2)}
        await step.command(f"/images config {line}")
        await self.pictures_told(
            step, f"✅ {says}\nThe calendars already up are being posted again.", jobs,
            f"{self.you} | Drawing the standing pictures again", log=[self.success(f"/images config {logged}", change)],
            posts=posts,
            deleted=[each for messages in before.values() for each in messages],
        )
        for channel, messages in before.items():
            step.check_deleted_after(messages, self.standing(channel))

    # ── Part H — The teams while the season runs ──────────────────────────

    async def part_h(self) -> None:
        role = self.role
        async with self.spec.step(21) as step:
            await step.command("/team add")
            await self.refused(step, "`/team add`", (
                "The team list is fixed for Season 1 now that its configuration has been confirmed. `/team add` is available "
                "again once the season has ended, or while a new season is in configuration."
            ))
        async with self.spec.step(22) as step:
            await self.change_role(step, "Alpha Racing", "Lima Racing")
        async with self.spec.step(23) as step:
            await step.fill_in(await self.team_form(step, "ALP", {"Role": "Lima Racing"}), "Modify a team", {
                "Role": "@Bravo Motorsport",
            })
            await self.refused(step, "the “Modify a team” form", (
                f'{role("Bravo Motorsport")} is already the role of "Bravo Motorsport". A role belongs to one team only. '
                "Nothing was written."
            ))
        async with self.spec.step(24) as step:
            await self.change_role(step, "Lima Racing", "Alpha Racing")

        async with self.spec.step(25) as step:
            await self.show_lineups(step, "", ONE, TWO)
        async with self.spec.step(26) as step:
            await self.show_lineups(step, " division:2 public:True", TWO, public=True)

    async def team_form(self, step: Step, team: str, filled: dict[str, str]) -> Interaction:
        """Open the form to change *team*, which must hold the fields *filled*, by their labels and as they are."""
        form = await step.command(f"/team modify team:{team}", picks=("team",))
        state = self.run.discord.state
        came = {
            field["label"]: field.get("value") or ", ".join(
                state.server.roles[str(each["id"])].name for each in field.get("default_values") or []
            ) for field in form.fields
        }
        step.check(came == filled, f"The form holds {came}, not {filled}")
        return form

    async def change_role(self, step: Step, was: str, to: str) -> None:
        """Give Alpha Racing the role *to* in place of the one it *was* given."""
        form = await self.team_form(step, "ALP", {"Role": was})
        await step.fill_in(form, "Modify a team", {"Role": f"@{to}"})
        change = f"{was} ({self.role(was)}) → {to} ({self.role(to)})"
        await step.expect(
            replies=[f'✅ Team "Alpha Racing" updated.\n  Role: {change}'],
            log=[self.success(
                "/team modify", "team: Alpha Racing", "shorthand: ALP", f"role: {change}", "seated drivers moved: 0",
            )],
        )

    async def show_lineups(self, step: Step, options: str, *divisions: str, public: bool = False) -> None:
        """Have `/team lineup` with its *options* draw *divisions*, for the tester alone or for all to see."""
        await step.command(f"/team lineup{options}")
        opening = f"{self.you} | `/team lineup`"
        await step.expect(
            replies=[Said("", pictures=tuple(
                each for division in divisions for each in self.lineup(division, step.number).pictures
            ), public=public)],
            log=[self.lineup_notices(division, step.number).entry(opening) for division in divisions],
        )

    # ── Part I — No season live: the team list, open ──────────────────────

    async def part_i(self) -> None:
        async with self.spec.step(27) as step:
            question = await self.ask_to_cancel_the_season(step)
            await self.keep(step, question, "`/season cancel`")
            await self.cancel_season(step)

        async with self.spec.step(28) as step:
            form = await step.command("/team add")
            await step.fill_in(form, "Add a team", {"Shorthand": "LMA", "Full name": "Lima Racing", "Role": "@Lima Racing"})
            await step.expect(
                replies=[f'✅ Team "Lima Racing" added as `LMA`, with role {self.role("Lima Racing")}.'],
                log=[self.success(
                    "/team add", "team: Lima Racing", "shorthand: LMA", f"role: Lima Racing ({self.role('Lima Racing')})",
                )],
            )
        async with self.spec.step(29) as step:
            form = await self.team_form(step, "LMA", {
                "Shorthand": "LMA", "Full name": "Lima Racing", "Role": "Lima Racing",
            })
            await step.fill_in(form, "Modify a team", {
                "Shorthand": "LIM", "Full name": "Lima Motorsport", "Role": "@Lima Racing",
            })
            await step.expect(
                replies=[
                    '✅ Team "Lima Motorsport" updated.\n  Full name: "Lima Racing" → "Lima Motorsport"\n'
                    "  Shorthand: `LMA` → `LIM`\n"
                    "  Its artwork is now looked for as `lim`, not `lma` — rename the file in the team image directory."
                ],
                log=[self.success(
                    "/team modify", "team: Lima Racing → Lima Motorsport", "shorthand: LMA → LIM", "seated drivers moved: 0",
                )],
            )
        async with self.spec.step(30) as step:
            await self.setting(
                step, "/team remove team:LIM", '✅ Team "Lima Motorsport" removed from the server list.',
                "team: Lima Motorsport", "shorthand: LIM", logged="/team remove",
            )
            await self.team_list(step)

    # ── Part J — Season #2 in configuration ───────────────────────────────

    async def part_j(self) -> None:
        async with self.spec.step(31) as step:
            await self.set_up_season(step, 2)
            await self.test_mode_on(step)

        async with self.spec.step(32) as step:
            await self.setting(
                step, "/images config nationality-toggle enable:False",
                "✅ The nationality switch is now **off**. The signup wizard asks no driver their nationality, and the graphics "
                "draw no driver's flag.",
                "Nationality switch: off (was on)", logged="/images config nationality-toggle",
            )
            await self.setting(
                step, "/signup time-type", "✅ Time type: **Short Qualification**.",
                "time type: Short Qualification (was Time Trial)", logged="/signup time-type",
            )
            await self.setting(
                step, "/signup time-image", "✅ Time image requirement: **OFF**.",
                "time image requirement: off (was on)", logged="/signup time-image",
            )
            await self.signup_settings(step, driver_role="Driver")

        async with self.spec.step(33) as step:
            await self.setting(
                step, "/signup time-slot remove slot_id:1", "No availability slots configured.",
                "slot: Monday 20:00 UTC (#1 in the list)", logged="/signup time-slot remove",
            )
            await self.setting(
                step, "/signup time-slot add day:Wednesday time:8pm",
                "**Availability Time Slots**\n#1 — Wednesday 20:00 UTC",
                "day: Wednesday", "time: 20:00", logged="/signup time-slot add",
            )
        async with self.spec.step(34) as step:
            await self.setting(
                step, "/signup time-slot add day:Monday time:19:30",
                "**Availability Time Slots**\n#1 — Monday 19:30 UTC\n#2 — Wednesday 20:00 UTC",
                "day: Monday", "time: 19:30", logged="/signup time-slot add",
            )

        async with self.spec.step(35) as step:
            for to, was in (("bot-commands-2", "signup"), ("signup", "bot-commands-2")):
                old = self.one([each for each in self.standing(was) if each.content == CLOSED], "the notice of the close")
                await step.command(f"/signup channel channel:#{to}")
                seen = await step.expect(
                    replies=[f"✅ Signup channel set to {self.channel(to)}."], posts={to: [CLOSED]}, deleted=[old],
                    log=[self.success("/signup channel", f"channel: #{to} (was {self.channel(was)})")], channels=[to, was],
                )
                step.check_deleted_after([old], seen.posts.get(to, []))
                step.check_permissions(was, {})
                self.check_signup(step, to, "Members")

        async with self.spec.step(36) as step:
            await self.league_role(step, "driver", "Stand-in", "Driver")
            await self.signup_settings(step, driver_role="Stand-in")
        async with self.spec.step(37) as step:
            for to, was in (("Stand-in", "Members"), ("Members", "Stand-in")):
                await self.league_role(step, "base", to, was, "signup", "hub-2")
                self.check_signup(step, "signup", to)
                self.check_hub(step, "hub-2", to, "League Manager", "League Admin")
            step.passed_over.append(
                "Deleting the hub's panel and the notice in #signup by hand: each run has a server of its own"
            )

    def check_signup(self, step: Step, channel: str, base_role: str) -> None:
        """Check who may do what in *channel*, the signup channel, where *base_role* is the league's."""
        step.check_permissions(channel, {
            "@everyone": ((), ("view",)),
            self.run.discord.state.bot.username: (("view", "send", "mention all roles"), ()),
            base_role: (("view", "use commands"), ("send",)),
            "League Manager": (("view", "send"), ()), "League Admin": (("view", "send"), ()),
        })

    async def signup_settings(self, step: Step, *, driver_role: str) -> None:
        await step.command("/signup config view")
        await step.expect(replies=["\n".join([
            "**Signup module configuration**", "", "**Channel and roles**", f"  Channel: {self.channel('signup')}",
            f"  Base role: {self.role('Members')}", f"  Driver role: {self.role(driver_role)}", "", "**Signups**",
            "  Open: **No**", "", "**Questions**",
            "  Nationality required: **OFF** — `/images config nationality-toggle`", "  Time type: **Short Qualification**",
            "  Time image required: **OFF**",
        ])])


#: The spec's parts, in order, by the step each ends with.
PARTS = (
    (3, SettingsAndTeams.part_a), (7, SettingsAndTeams.part_c), (13, SettingsAndTeams.part_d), (16, SettingsAndTeams.part_e),
    (17, SettingsAndTeams.part_f), (20, SettingsAndTeams.part_g), (26, SettingsAndTeams.part_h),
    (30, SettingsAndTeams.part_i), (LAST, SettingsAndTeams.part_j),
)


async def script(run: Run) -> None:
    await play(SettingsAndTeams(run, NAME, LAST, STORY), PARTS)
