"""The script of `tests/e2e/06-signup-and-drivers.md`, step by step and by the same numbers. The two are changed together.

It restores the saved base and opens signups while its season runs. Four fake drivers are signed up, question by question
or not to the end, and a fifth from a list; the approved ones are seated and confirmed, and then sacked, moved and given
another seat.
"""
from __future__ import annotations

import re
import struct
import zlib
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from ..fake_discord.messages import Message, Upload
from ..notices import Notices, not_as_logged
from ..run import Run
from ..steps import Expected, Said, Step, Text, deleted, posted
from ..tester import buttons_of, menus_of
from .fixture import DIVISIONS, NEWCOMERS, TEAMS, Team, full_name
from .league import last_of
from .playing import begin, play
from .season import Season, driver
from .setting_up import PLACEMENTS, SettingUp
from .story import Story

NAME = "06-signup-and-drivers"
LAST = 37

ONE, TWO = DIVISIONS
WADE, XAVI, YURI, ZENO, VITO = (each.name for each in NEWCOMERS)
TRACK = (12, "Silverstone Circuit")
SLOT = "Monday 20:00 UTC"

STORY = Story(seat_changes=(
    # Seated at step 31, and drawn from the review of step 33 on.
    (33, WADE, TWO, "BRV"), (33, YURI, TWO, "BRV"), (33, ZENO, TWO, "CHL"),
    (35, ZENO, TWO, None), (36, WADE, TWO, "CHL"), (37, YURI, ONE, "Reserve"),
))

TAKEN = "✅ Your answer has been taken."
CANCEL = "Cancel Signup"
GOING = "This channel will be automatically deleted in 24 hours."


def _screenshot() -> Upload:
    """An image to stand for the screenshot of a lap time: one grey pixel."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    head = struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0)
    return Upload("lap.png", "image/png", b"\x89PNG\r\n\x1a\n" + b"".join(
        (chunk(b"IHDR", head), chunk(b"IDAT", zlib.compress(b"\x00\x80")), chunk(b"IEND", b"")),
    ))


@dataclass(frozen=True)
class Question:
    """A question of the signup wizard, and what stands beneath it beside Cancel Signup."""

    title: str
    asks: str
    buttons: tuple[str, ...] = ()
    menu: tuple[str, tuple[str, ...]] | None = None
    #: What the title says after its number and name.
    so_far: str = ""

    def numbered(self, number: int) -> Said:
        return Said(
            f"**Step {number} — {self.title}**{self.so_far}\n{self.asks}", buttons=(*self.buttons, CANCEL),
            menus=(self.menu,) if self.menu else (),
        )


@dataclass(frozen=True)
class Answer:
    """What is typed, pressed or picked for a question, and the line the log has of it, or None."""

    how: str
    what: str
    logged: str | None = None
    screenshot: bool = False


def typed(text: str, *, screenshot: bool = False) -> Answer:
    return Answer("type", text, screenshot=screenshot)


def pressed(label: str, logged: str | None = None) -> Answer:
    return Answer("press", label, logged)


PICKED = Answer("pick", SLOT, f"Availability: {SLOT}")

BY_NAME = tuple(team.name for team in TEAMS)
NATIONALITY = Question(
    "Nationality",
    "Enter your nationality (e.g. `British`) or country name (e.g. `United Kingdom`), or type `other`.",
)
PLATFORM = Question("Platform", "Select your platform using the buttons below.", ("Steam", "EA", "Xbox", "PlayStation"))
PLATFORM_ID = Question("Platform ID", "Enter your platform username / gamertag.")
AVAILABILITY = Question(
    "Availability", "Pick every time slot you can attend from the menu below.", menu=("Pick your time slots", (SLOT,)),
)
DRIVER_TYPE = Question(
    "Driver Type", "Select your driver type using the buttons below.", ("Full-Time Driver", "Reserve Driver"),
)
FIRST_TEAM = Question(
    "1st Preferred Team", "Select your 1st preferred team, or press **No Preference** to skip.", (*BY_NAME, "No Preference"),
)
TEAMMATE = Question(
    "Preferred Teammate", "Enter your preferred teammate's username, or press **No Preference**.", ("No Preference",),
)
TIME_TRIAL = Question(
    f"Time Trial (1/1: {TRACK[1]})", "Enter your time in `M:ss.mmm` format (e.g. `1:23.456`). **(attach screenshot)**",
)
NOTES = Question("Additional Notes", "Press **No Notes** or type any extra notes (max 50 chars).", ("No Notes",))

#: Every question of the wizard but the further teams, in order. A reserve is asked for no team.
FULL_TIME = (
    NATIONALITY, PLATFORM, PLATFORM_ID, AVAILABILITY, DRIVER_TYPE, FIRST_TEAM, TEAMMATE, TIME_TRIAL, NOTES,
)
AS_RESERVE = tuple(each for each in FULL_TIME if each is not FIRST_TEAM)


def panel(name: str, platform: str, platform_id: str, kind: str, teams: str, teammate: str, time: str, notes: str) -> Said:
    """The panel to review the signup of *name* by."""
    return Said(
        "\n".join([
            "**📋 Signup Review**", f"**Driver:** `{name}`", f"**Display name:** `{name}`",
            f"**Nationality:** {driver(name).nationality}", f"**Platform:** {platform}", f"**Platform ID:** `{platform_id}`",
            f"**Availability:** {SLOT}", f"**Driver type:** {kind}", f"**Preferred teams:** {teams}",
            f"**Preferred teammate:** {teammate}", "**Lap times:**", f"- {TRACK[1]}: `{time}`", f"**Notes:** {notes}", "",
            "Please wait for an admin to validate your signup.",
        ]),
        buttons=("Approve", "Request Changes", "Reject"),
    )


def yuris_panel(platform_id: str) -> Said:
    return panel(YURI, "PlayStation", platform_id, "Full-Time Driver", "No Preference", "No Preference", "1:29.000", "None")


class SignupAndDrivers(Season, SettingUp):
    """The spec's parts."""

    def __init__(self, run: Run) -> None:
        super().__init__(run, NAME, LAST, STORY)
        run.nobody |= {str(each.id) for each in NEWCOMERS}

    def in_seats(self, team: Team, division: str, step: int) -> list[str]:
        held = super().in_seats(team, division, step)
        # The move takes the driver of its first seat from Bravo Motorsport, and the other keeps the second.
        return ["", *held] if (team.shorthand, division) == ("BRV", TWO) and step >= 36 else held

    # ── A driver's signup channel ─────────────────────────────────────────

    def here(self, name: str) -> str:
        return f"{name.lower().replace(' ', '-')}-signup"

    def signup_line(self, name: str, what: str, *beneath: str) -> str:
        """The log's line on *what* was done in the signup of *name*."""
        return "\n".join([f"{self.you} | Signup | {what}", f"  driver: {name}", *(f"  {each}" for each in beneath)])

    def to_answer(self, name: str) -> Message:
        """The last message in the driver's channel with something to press or to pick."""
        return last_of([each for each in self.standing(self.here(name)) if each.components])

    def without_buttons(self, name: str) -> list[tuple[Message, Expected]]:
        """Every message in the driver's channel that has buttons, as it reads once they are taken off."""
        return [(each, Said(each.content)) for each in self.standing(self.here(name)) if each.components]

    async def answer(
        self, step: Step, name: str, answer: Answer, then: Said, *, logged: Sequence[Text] = (),
        changed: Sequence[tuple[Message, Expected]] = (),
    ) -> None:
        """Give the *answer* to the question that stands in the channel of *name*, which brings up what comes *then*, and
        these lines *logged*. The question keeps only its Cancel Signup, and other messages are *changed*."""
        asked, here = self.to_answer(name), self.here(name)
        answered = Said(asked.content, buttons=(CANCEL,))
        offered = len(buttons_of(asked)) + len(menus_of(asked)) > 1
        sent: list[Message] = []
        if answer.how == "type":
            sent.append(await step.send(here, answer.what, *([_screenshot()] if answer.screenshot else [])))
        elif answer.how == "press":
            await step.press(asked, answer.what)
        else:
            await step.pick(asked, menus_of(asked)[0]["placeholder"], answer.what)
        await step.expect(
            replies=[] if sent else [TAKEN], posts={here: [then]}, marked=sent, unmarked=sent,
            changed=[*([(asked, answered)] if offered else []), *changed],
            log=[*([self.signup_line(name, answer.logged)] if answer.logged else []), *logged],
        )

    async def turned_away(self, step: Step, name: str, text: str, at: str, why: str) -> None:
        """Type *text* in the channel of *name*, which the question *at* does not take: its message stays, and the channel
        says *why*."""
        sent = await step.send(self.here(name), text)
        await step.expect(
            posts={self.here(name): [f"❌ {why}"]}, marked=[sent], unmarked=[sent],
            log=[f"⛔ the {at} step of `{name}`'s signup wizard refused for {self.you} — {why}"],
        )

    async def answer_all(
        self, step: Step, name: str, questions: Sequence[Question], answers: Sequence[Answer], review: Said,
    ) -> None:
        """Answer all the *questions*, the first of which stands, one after another, up to the *review* of the signup."""
        after = [each.numbered(number) for number, each in enumerate(questions, start=1)][1:]
        for at, (answer, then) in enumerate(zip(answers, [*after, review], strict=True), start=1):
            submitted = [self.signup_line(name, "Submitted")] if at == len(answers) else []
            await self.answer(step, name, answer, then, logged=submitted)

    # ── Parts A to D — The window, the drivers, and their signups ─────────

    async def part_a(self) -> None:
        async with self.spec.step(1) as step:
            await begin(self, step)
        async with self.spec.step(2) as step:
            await self.open_signups(step, *self.standing("signup"), track=TRACK)

        async with self.spec.step(3) as step:
            first, second = (int(datetime(2035, 1, day, 20, tzinfo=UTC).timestamp()) for day in (1, 2))
            await self.setting(
                step, "/signup close-time add close_time:2035-01-01T20:00:00",
                f"✅ Signups will auto-close at <t:{first}:F> (<t:{first}:R>).",
                f"close time: <t:{first}:F> (was not set)", logged="/signup close-time add",
            )
            await self.setting(
                step, "/signup close-time modify close_time:2035-01-02T20:00:00",
                f"✅ Signups will now auto-close at <t:{second}:F> (<t:{second}:R>).",
                f"close time: <t:{second}:F> (was <t:{first}:F>)", logged="/signup close-time modify",
            )
            await self.setting(
                step, "/signup close-time cancel",
                "✅ Auto-close time cleared. Signups stay open until you close them with `/signup close`.",
                f"close time: not set (was <t:{second}:F>)", logged="/signup close-time cancel",
            )

        async with self.spec.step(4) as step:
            for name in (WADE, XAVI, YURI, ZENO):
                await self.setting(
                    step, f"/test-mode roster add driver_name:{name}",
                    f"✅ Added fake driver **{name}**.\nMention string (copy-paste into results): `<@{driver(name).id}>`",
                    f"driver: {name}", logged="/test-mode roster add",
                )

        async with self.spec.step(5) as step:
            for name in (WADE, XAVI, YURI, ZENO):
                await self.start_signup(step, name)

        async with self.spec.step(6) as step:
            form = await step.command(f"/signup cancel user:<@{driver(ZENO).id}>", typed_out=("user",))
            buttons = self.without_buttons(ZENO)
            await step.fill_in(form, "Cancel signup", {"Reason (told to the driver)": ""})
            await step.expect(
                replies=["✅ Signup cancelled."], changed=buttons, posts={self.here(ZENO): [
                    f"**{ZENO}** ❌ Your signup has been cancelled by **`{self.my_name}`**.\n{GOING}",
                ]},
                log=[self.signup_line(ZENO, "Cancelled")],
            )

    @property
    def my_name(self) -> str:
        return self.run.discord.state.tester.display_name

    async def start_signup(self, step: Step, name: str) -> None:
        here = self.here(name)
        await step.command(f"/signup start user:<@{driver(name).id}>", typed_out=("user",))
        asked = NATIONALITY.numbered(1)
        seen = await step.expect(
            replies=[re.compile(rf"✅ \*\*{name}\*\*'s signup channel has been created: <#\d+>")], made=[here],
            posts={here: [replace(asked, text=f"Welcome to the signup wizard, **{name}**!\n{asked.text}")]},
            log=[self.signup_line(name, "Started")],
        )
        channel, signup = self.tester.find_channel(here), self.tester.find_channel("signup")
        step.check(
            [each for each in seen.replies if f"<#{channel.id}>" in each.content] != [], f"The reply does not link to #{here}",
        )
        step.check(channel.parent_id == signup.parent_id, f"#{here} is not in the category of #signup")
        step.check_permissions(here, {
            "@everyone": ((), ("view",)), self.run.discord.state.bot.username: (("view", "send"), ()),
            **{role: (("view", "send"), ()) for role in ("League Manager", "League Admin")},
        })

    # ── Part E — Wade Walsh's wizard, question by question ────────────────

    async def part_e(self) -> None:
        async with self.spec.step(7) as step:
            await self.turned_away(
                step, WADE, "Martian", "Nationality",
                "Invalid nationality. Please enter your full nationality (e.g. `British`) or country name (e.g. "
                "`United Kingdom`), or type `other`.",
            )
        second = Question(
            "2nd Preferred Team", "Select your 2nd preferred team, or press **No Preference** to finish.",
            (*(each for each in BY_NAME if each != "Bravo Motorsport"), "No Preference"),
            so_far=" *(so far: Bravo Motorsport)*",
        )
        for number, answer, then in (
            (8, typed("British"), PLATFORM.numbered(2)),
            (9, pressed("Steam", "Platform: Steam"), PLATFORM_ID.numbered(3)),
            (10, typed("WadeW"), AVAILABILITY.numbered(4)),
            (11, PICKED, DRIVER_TYPE.numbered(5)),
            (12, pressed("Full-Time Driver", "Driver type: Full-Time Driver"), FIRST_TEAM.numbered(6)),
            (13, pressed("Bravo Motorsport", "Preferred team: Bravo Motorsport"), second.numbered(6)),
            (14, pressed("No Preference", "Preferred teams: Bravo Motorsport"), TEAMMATE.numbered(7)),
            (15, pressed("No Preference", "Preferred teammate: no preference"), TIME_TRIAL.numbered(8)),
        ):
            async with self.spec.step(number) as step:
                await self.answer(step, WADE, answer, then)
        async with self.spec.step(16) as step:
            await self.turned_away(
                step, WADE, "1:27.456", "Lap Times",
                "A screenshot of your lap time is required. Please attach an image along with your time.",
            )
        async with self.spec.step(17) as step:
            await self.answer(step, WADE, typed("1:27.456", screenshot=True), NOTES.numbered(9))
        async with self.spec.step(18) as step:
            await self.answer(
                step, WADE, typed("Prefers evening races"), panel(
                    WADE, "Steam", "WadeW", "Full-Time Driver", "Bravo Motorsport", "No Preference", "1:27.456",
                    "Prefers evening races",
                ), logged=[self.signup_line(WADE, "Submitted")],
            )

    # ── Part F — Xavi Ximenez's and Yuri Yashin's wizards ─────────────────

    async def part_f(self) -> None:
        async with self.spec.step(19) as step:
            await self.answer_all(step, XAVI, AS_RESERVE, (
                typed("Spanish"), pressed("EA", "Platform: EA"), typed("XaviX"), PICKED,
                pressed("Reserve Driver", "Driver type: Reserve Driver"), typed(WADE), typed("1:28.000", screenshot=True),
                pressed("No Notes"),
            ), panel(XAVI, "EA", "XaviX", "Reserve Driver", "Not collected", f"`{WADE}`", "1:28.000", "None"))
        async with self.spec.step(20) as step:
            await self.answer_all(step, YURI, FULL_TIME, (
                typed("Japanese"), pressed("PlayStation", "Platform: PlayStation"), typed("YuriY"), PICKED,
                pressed("Full-Time Driver", "Driver type: Full-Time Driver"),
                pressed("No Preference", "Preferred team: no preference"),
                pressed("No Preference", "Preferred teammate: no preference"), typed("1:29.000", screenshot=True),
                pressed("No Notes"),
            ), yuris_panel("YuriY"))

    # ── Part G — The review ───────────────────────────────────────────────

    async def approve_signup(self, step: Step, name: str) -> None:
        buttons = self.without_buttons(name)
        await step.press(self.to_answer(name), "Approve")
        await step.expect(
            replies=["✅ Signup approved."], changed=buttons, posts={self.here(name): [
                f"✅ Your signup has been approved by **`{self.my_name}`**! You are now an Unassigned driver. {GOING}",
            ]},
            log=[self.signup_line(name, "Approved", f"nationality: {driver(name).nationality} (was not set)")],
        )

    async def ask_for_reason(self, step: Step, name: str, button: str, of: str) -> None:
        """Press *button* on the review of *name*, which asks for the reason *of* it."""
        await step.press(self.to_answer(name), button)
        await step.expect(
            replies=[f"Please type the reason for {of} in this channel. Your message will be automatically deleted."],
            log=[f"{self.you} | the “{button}” button of `{name}`'s signup review | Asked for a reason"],
        )

    async def part_g(self) -> None:
        async with self.spec.step(21) as step:
            await self.approve_signup(step, WADE)
        async with self.spec.step(22) as step:
            await self.ask_for_reason(step, XAVI, "Reject", "rejecting this signup")
        async with self.spec.step(23) as step:
            why, buttons = "No free seat for a reserve this season", self.without_buttons(XAVI)
            sent = await step.send(self.here(XAVI), why)
            seen = await step.expect(
                replies=["✅ Signup rejected."], deleted=[sent], changed=buttons, posts={self.here(XAVI): [
                    f"**{XAVI}** ❌ Your signup has been rejected by **`{self.my_name}`**.\n**Reason:** {why}\n{GOING}",
                ]},
                log=[self.signup_line(XAVI, "Rejected", f"reason: {why}")],
            )
            step.check_order(deleted([sent]), posted(seen.posts.get(self.here(XAVI), [])))

        async with self.spec.step(24) as step:
            await self.ask_for_reason(step, YURI, "Request Changes", "requesting changes")
        why = "Give your in-game name"
        async with self.spec.step(25) as step:
            sent = await step.send(self.here(YURI), why)
            seen = await step.expect(
                replies=["✅ Correction requested."], deleted=[sent], posts={self.here(YURI): [Said(
                    f"**{YURI}** **`{self.my_name}`** has requested a correction.\n"
                    "Please select the parameter to correct (5-minute window):",
                    buttons=(
                        "Nationality", "Platform", "Platform ID", "Availability", "Driver Type", "Preferred Teams",
                        "Preferred Teammate", "Lap Times", "Notes",
                    ),
                )]},
                log=[self.signup_line(YURI, "Correction requested", f"reason: {why}")],
            )
            step.check_order(deleted([sent]), posted(seen.posts.get(self.here(YURI), [])))
        async with self.spec.step(26) as step:
            choices = self.to_answer(YURI)
            bare = Said(choices.content)
            await step.press(choices, "Platform ID")
            await step.expect(
                replies=["✅ Re-collecting **platform id**."], changed=[(choices, bare)], posts={self.here(YURI): [Said(
                    f"**{YURI}** Please re-submit your **platform id**:\n**Reason:** {why}\n**Platform ID**\n"
                    f"{PLATFORM_ID.asks}", buttons=(CANCEL,),
                )]},
                log=[f"{self.you} | the “Platform ID” button of `{YURI}`'s signup review | Correction requested: Platform ID"],
            )
        async with self.spec.step(27) as step:
            old = self.one(
                [each for each in self.standing(self.here(YURI)) if "Approve" in [held["label"] for held in buttons_of(each)]],
                "the panel of the first round",
            )
            await self.answer(
                step, YURI, typed("YuriY77"), yuris_panel("YuriY77"), changed=[(old, Said(old.content))],
                logged=[self.signup_line(YURI, "Correction submitted: Platform ID")],
            )
        async with self.spec.step(28) as step:
            await self.approve_signup(step, YURI)

    # ── Parts H and I — The quick route, and placing the drivers ──────────

    async def by_mention(self, step: Step, line: str, reply: Text, *beneath: str, logged: str) -> None:
        """Run the command *line*, which names a fake driver by mention, as nobody of the names offered."""
        await step.command(line, typed_out=("user",))
        await step.expect(replies=[reply], log=[self.success(logged, *beneath)])

    async def part_h(self) -> None:
        async with self.spec.step(29) as step:
            await self.sign_up(step, "ID,Driver name,Nationality", *(
                f"{driver(name).id},{name},{driver(name).nationality}" for name in (ZENO, VITO)
            ), number=2)
        async with self.spec.step(30) as step:
            await self.close_signups(step, self.standing("signup"))
        async with self.spec.step(31) as step:
            for name, team in ((WADE, "BRV"), (YURI, "BRV"), (ZENO, "CHL")):
                await self.by_mention(
                    step, f"/driver assign user:<@{driver(name).id}> division:{TWO} team:{team}",
                    f"✅ Assigned **`{name}`** to **{full_name(team)}** in **{TWO}**.", _user(name),
                    f"team: {full_name(team)}", f"division: {TWO}", logged="/driver assign",
                )
        async with self.spec.step(32) as step:
            await self.by_mention(
                step, f"/driver reject user:<@{driver(VITO).id}>",
                f"✅ Turned down **`{VITO}`**. They are no longer signed up.", _user(VITO), logged="/driver reject",
            )
        async with self.spec.step(33) as step:
            await self.review_mid_season(step)
        async with self.spec.step(34) as step:
            report = self.standing("bot-commands")
            old, drawn = self.standing("d2-lineup"), self.lineup_notices(TWO, step.number)
            step.check_thinking(await step.press(last_of(report), "✅ Confirm placements"))
            seen = await step.expect(
                replies=[Said(drawn.after(
                    "✅ 3 placement(s) confirmed, and the updated lineups posted in the lineup channel of each division that "
                    "gained a driver.",
                ), goes_on=True)],
                posts={"d2-lineup": [self.lineup(TWO, step.number)]}, deleted=[*report, *old],
                log=[
                    drawn.entry(f"{self.you} | the ✅ Confirm placements button of `{PLACEMENTS}`"),
                    f"{self.you} | {PLACEMENTS} | Confirmed\n  season: Season #1\n  placements: 3",
                ],
            )
            step.wrong += not_as_logged(self.run.discord.state, seen.replies, seen.log)

    async def review_mid_season(self, step: Step) -> None:
        """Have the placements reviewed while the season runs, which shows the lineups and who is to be confirmed."""
        await step.command(PLACEMENTS)
        notices = Notices({f"{each} lineup": self.in_a_lineup(each, step.number) for each in DIVISIONS})
        seen = await step.expect(
            replies=[Said(notices.after("✅ Placements review posted."), goes_on=True)],
            posts={"bot-commands": [
                Said("🎨 Drawing the graphics for this review — one moment.", gone=True),
                "**Placements Review (Season #1) — mid-season**",
                *(each for division in DIVISIONS for each in (
                    f"📂 **{division}** — lineup once confirmed",
                    replace(self.lineup(division, step.number), text="🏎️ **Lineup**"),
                )),
                "\n".join(["**Drivers to confirm**", *(
                    f"  {name} → **{full_name(team)}** in **{TWO}**" for name, team in (
                        (WADE, "BRV"), (YURI, "BRV"), (ZENO, "CHL"),
                    )
                )]),
                Said(
                    "📋 **Do you confirm these placements?**\n"
                    f"Reviewed by {self.me}. Confirmation is open to them or to a league admin for the next 5 minutes. "
                    "Confirming grants the new drivers their roles and posts each affected lineup.",
                    buttons=("✅ Confirm placements",),
                ),
            ]},
            log=[*notices.entries(f"{self.you} | {PLACEMENTS}"), f"{self.you} | {PLACEMENTS} | Review posted"],
        )
        step.wrong += not_as_logged(self.run.discord.state, seen.replies, seen.log)
        came = seen.posts.get("bot-commands", [])
        step.check_deleted_after(came[:1], [post for post in came if post.attachments])

    # ── Part J — The /driver commands on fake drivers ─────────────────────

    async def redrawn(self, step: Step, division: str, command: str, reply: str, *beneath: str) -> None:
        """What a *command* just given brings that changes the lineup of *division*: the *reply*, the lineup drawn anew in place
        of the one that stood, and the log's entry with the lines *beneath*."""
        channel, drawn = f"d{DIVISIONS.index(division) + 1}-lineup", self.lineup_notices(division, step.number)
        old = self.standing(channel)
        seen = await step.expect(
            replies=[Said(drawn.after(reply), goes_on=True)], posts={channel: [self.lineup(division, step.number)]},
            deleted=old, log=[drawn.entry(f"{self.you} | `{command}`"), self.success(command, *beneath)],
        )
        step.check_deleted_after(old, seen.posts.get(channel, []))
        step.wrong += not_as_logged(self.run.discord.state, seen.replies, seen.log)

    async def part_j(self) -> None:
        async with self.spec.step(35) as step:
            await step.command(f"/driver sack user:<@{driver(ZENO).id}>", typed_out=("user",))
            await self.redrawn(
                step, TWO, "/driver sack", f"✅ **`{ZENO}`** has been sacked. All roles and season assignments removed.",
                _user(ZENO),
            )
        async with self.spec.step(36) as step:
            await step.command(f"/driver move user:<@{driver(WADE).id}> from_division:{TWO} team:CHL", typed_out=("user",))
            await self.redrawn(
                step, TWO, "/driver move",
                f"✅ Moved **`{WADE}`** from **Bravo Motorsport** in **{TWO}** to **Charlie GP** in **{TWO}**.", _user(WADE),
                f"from: Bravo Motorsport, {TWO}", f"to: Charlie GP, {TWO}",
            )
        async with self.spec.step(37) as step:
            title, label = "Assign drivers in bulk", "<@driver>, division, team — one per line"
            sound, wrong = f"<@{driver(YURI).id}>, {ONE}, Reserve", f"<@{driver(WADE).id}>, {TWO}, BRV"
            fault = f"Line 2: Driver is already assigned to a team in **{TWO}**."
            await step.fill_in(await step.command("/driver assign-bulk"), title, {label: f"{sound}\n{wrong}"})
            await step.expect(
                replies=[f"⛔ The list was not placed — 1 problem(s). **No drivers were placed.**\n- {fault}"],
                log=[
                    f"⛔ `/driver assign-bulk` refused for {self.you} — The list was not placed — 1 problem(s). "
                    f"**No drivers were placed.**\n{fault}",
                ],
            )
            await step.fill_in(await step.command("/driver assign-bulk"), title, {label: sound})
            await self.redrawn(
                step, ONE, "/driver assign-bulk", "✅ Assigned **1** driver(s), **1** confirmed at once.", "placed: 1",
                f"`{YURI}` (<@{driver(YURI).id}>) → Reserve in {ONE} (confirmed at once)",
            )


def _user(name: str) -> str:
    return f"user: `{name}` (<@{driver(name).id}>)"


#: The spec's parts, in order, by the step each ends with.
PARTS = (
    (6, SignupAndDrivers.part_a), (18, SignupAndDrivers.part_e), (20, SignupAndDrivers.part_f),
    (28, SignupAndDrivers.part_g), (34, SignupAndDrivers.part_h), (LAST, SignupAndDrivers.part_j),
)


async def script(run: Run) -> None:
    await play(SignupAndDrivers(run), PARTS)
