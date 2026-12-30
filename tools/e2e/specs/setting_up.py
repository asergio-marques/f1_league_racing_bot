"""What a league does to set itself up, for `00-base` and for a spec that builds a league of its own: claiming the server,
the modules and the teams, a season's configuration, its divisions and calendar, and the two reviews that confirm them.
Each is as `tests/e2e/00-base.md` has it.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from ..fake_discord.messages import Message
from ..fake_discord.state import made_at
from ..notices import Lacking, Notices, all_of, not_as_logged
from ..steps import Expected, Picture, Said, Seen, Step
from .fixture import DIVISIONS, TEAMS
from .league import League, last_of

#: The calendar of the base, as XML.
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

#: The image outputs, as they are switched on and a review lists them.
IMAGE_OUTPUTS = (
    "Calendar", "Lineup", "Session results", "Standings", "Attendance sheet", "Check-in call", "Weather forecasts",
    "Verdicts", "Verdict banner",
)
#: The modules, in the order they are switched on, each with what the bot answers.
MODULES = {
    "results": "✅ Results & Standings module enabled.", "attendance": "✅ Attendance module enabled.",
    "weather": "✅ Weather module enabled.", "signup": "✅ Signup module enabled.",
    "images": "✅ Image module enabled. All output aspects start disabled — use `/images config toggle`.",
}
#: The channels of a division: the command that sets each, what it is for, and what the bot calls it.
CHANNEL_SETTINGS = (
    ("/division calendar-channel", "calendar", "Calendar channel"), ("/division lineup-channel", "lineup", "Lineup channel"),
    ("/weather channel", "weather", "Weather forecast channel"), ("/results channel results", "results", "Results channel"),
    ("/results channel standings", "standings", "Standings channel"),
    ("/results channel verdicts", "verdicts", "Verdicts channel"), ("/attendance channel rsvp", "rsvp", "RSVP channel"),
    ("/attendance channel attendance", "attendance", "Attendance channel"),
)

RELOAD = (
    "🔄 Reload Discord (Ctrl+R on desktop) before using the `/driver` and `/signup` commands, which have just changed. "
    "Reloading clears every reply only you can see, this one included."
)
RELOADING = "Reloading Discord: the fake one always offers the commands as last synced"

PLACEMENTS = "/season placements-review"
#: The points configurations a new league is given, as a review names them.
BOTH = "Half Points, Standard"


def opening(line: str) -> Callable[[str], list[str]]:
    """A check that a message opens with *line* and refuses nothing."""
    def check(text: str) -> list[str]:
        wrong = [] if text.startswith(line) else [f"does not open with {line!r}"]
        return wrong + [f"holds {mark}" for mark in ("⛔", "⚠️") if mark in text]
    return check


def settings_of(*, signup: bool, points: str) -> list[Callable[[str], list[str]]]:
    """How the messages of a review open that hold the settings of a module each, the image module's last. The season has
    the configurations *points* attached."""
    return [opening(heading) for heading in (
        *(["**Signup Config**\n"] if signup else []), "**Attendance Config**\n", f"**Points Configs:** {points}",
        "**Weather Config**\n", "\n".join(["**Image output**", *(f"  ✅ {output}" for output in IMAGE_OUTPUTS), ""]),
    )]


@dataclass(frozen=True)
class Drawn:
    """A picture of a review, and what it has no artwork for."""

    picture: Picture
    notices: Lacking


class SettingUp(League):
    """A league as it is set up."""

    # ── The bot, its modules and the teams ────────────────────────────────

    async def claim(self, step: Step) -> None:
        """Have the bot serve this server, with the roles and the channels of the Fixture."""
        admin, manager = self.role("League Admin"), self.role("League Manager")
        await self.setting(
            step,
            "/bot init manager_role:@League Manager league_admin_role:@League Admin "
            "interaction_channel:#bot-commands log_channel:#bot-log",
            "✅ Bot configuration saved!\n"
            f"**League admin role**: {admin}\n**Manager role**: {manager}\n"
            f"**Interaction channel**: {self.channel('bot-commands')}\n**Log channel**: {self.channel('bot-log')}",
            f"league admin role: League Admin ({admin})", f"manager role: League Manager ({manager})",
            f"interaction channel: {self.channel('bot-commands')}", f"log channel: {self.channel('bot-log')}",
            logged="/bot init",
        )

    async def league_role(self, step: Step, which: str, to: str, was: str = "", *channels: str) -> None:
        """Give the league's *which* role, base or driver, to the role *to*, in place of the one it *was*, where there was
        one. It sets the permissions of *channels*."""
        await self.setting(
            step, f"/bot {which}-role role:@{to}", f"✅ **{which.capitalize()} role** set to {self.role(to)}.",
            f"role: {to} ({self.role(to)}) (was {self.role(was) if was else 'not set'})", logged=f"/bot {which}-role",
            channels=channels,
        )

    async def enable(self, step: Step, module: str) -> None:
        await self.setting(step, f"/module enable module_name:{module}", MODULES[module], logged=f"/module enable {module}")

    async def image_outputs_on(self, step: Step) -> None:
        for label in IMAGE_OUTPUTS:
            await self.setting(
                step, f"/images config toggle aspect:{label}", f"✅ **{label}** image output **enabled**.",
                f"{label} image output: enabled (was disabled)", logged="/images config toggle",
            )

    async def add_teams(self, step: Step) -> None:
        for team in TEAMS:
            form = await step.command("/team add")
            await step.fill_in(form, "Add a team", {
                "Shorthand": team.shorthand, "Full name": team.name, "Role": f"@{team.name}",
            })
            await step.expect(
                replies=[f'✅ Team "{team.name}" added as `{team.shorthand}`, with role {self.role(team.name)}.'],
                log=[self.success(
                    "/team add", f"team: {team.name}", f"shorthand: {team.shorthand}",
                    f"role: {team.name} ({self.role(team.name)})",
                )],
            )

    # ── A season and its configuration ────────────────────────────────────

    async def set_up_season(self, step: Step, number: int) -> None:
        await self.setting(
            step, "/season setup game_edition:25",
            f"✅ Season setup started. **Season #{number} (F1 25)** is being configured.\n\n"
            "Settle its team list, its modules and their settings, and test mode, then run `/season config-review` to "
            "confirm the configuration.\n"
            "Its divisions and rounds are added once it reaches placements.",
            f"season: Season #{number} (F1 25)", logged="/season setup",
        )

    async def test_mode_on(self, step: Step, *, seeds: bool = False) -> None:
        """Switch test mode on, which *seeds* the points configurations of a league that has none."""
        await self.setting(
            step, "/test-mode toggle",
            "✅ Test mode **enabled**. Use `/test-mode advance` to step through phases, or `/season status` to see where "
            "each round stands.\n"
            + ("📌 Added default point configs: **Standard, Half Points**\n" if seeds else "") + f"\n{RELOAD}",
            "test mode: enabled (was disabled)",
            *(["points configurations seeded: Standard, Half Points"] if seeds else []), logged="/test-mode toggle",
        )
        step.passed_over.append(RELOADING)

    def module_lines(self, *, signup: bool = True, images: bool = True) -> list[str]:
        """The five modules as a review lists them, each with its note on whether it can still be switched. All are on, but
        for *signup* and *images* where they are not."""
        others = "can be switched off later, but not back on once placements are confirmed"
        fixed = "fixed for the season once the configuration is confirmed"
        return [
            "**Modules**", f"  Weather: ✅ Enabled — {others}",
            f"  Signup: ✅ Enabled — {fixed} | Channel: {self.channel('signup')}" if signup else
            f"  Signup: ❌ Disabled — {fixed}",
            *(f"  {module}: ✅ Enabled — {others}" for module in ("Results", "Attendance")),
            f"  Images: ✅ Enabled — {others}" if images else
            "  Images: ❌ Disabled — can be switched on only until placements are confirmed",
        ]

    def configuration(self, number: int, *, signup: bool = True, images: bool = True, teams: Sequence[str] = ()) -> str:
        """The first message of a review of the configuration of season *number*, with the *teams* as they are listed."""
        return "\n".join([
            f"**Configuration Review (Season #{number} — F1 25)**", "", "  Test mode: ✅ On", "",
            *self.module_lines(signup=signup, images=images), "", "**Roles**", f"  Base role: {self.role('Members')}",
            f"  Driver role: {self.role('Driver')}", "", "**Teams**", *(teams or self.team_lines()),
        ])

    async def review_configuration(
        self, step: Step, number: int, *, signup: bool = True, teams: Sequence[str] = (), points: str = BOTH,
    ) -> list[Message]:
        """Have the configuration of season *number* reviewed, with the *teams* as they are listed and the configurations
        *points* attached. Gives the review, its question last."""
        await step.command("/season config-review")
        review = await step.expect(
            replies=["✅ Configuration review posted."],
            posts={"bot-commands": [
                self.configuration(number, signup=signup, teams=teams), *settings_of(signup=signup, points=points),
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
        return review.posts.get("bot-commands", [])

    async def confirm_configuration(self, step: Step, report: Sequence[Message], number: int, then: str, stage: str) -> None:
        """Confirm what the review *report* shows of season *number*, which is then at *stage*, as the reply says with *then*."""
        step.check_thinking(await step.press(last_of(report), "✅ Confirm configuration"))
        await step.expect(
            replies=[f"✅ Season #{number}'s configuration is confirmed. {then}"],
            log=[f"{self.you} | /season config-review | Confirmed\n  season: Season #{number}\n  stage: {stage}"],
            deleted=report,
        )

    async def open_signups(self, step: Step, *closed: Message, track: tuple[int, str] | None = None) -> list[Message]:
        """Open signups, where the notice *closed* stood, if there was any, with a time asked for on *track*, by its number
        and its name, or on none. Gives the message with the button to sign up."""
        await step.command("/signup open" + (f" track_ids:{track[0]}" if track else ""))
        opened = await step.expect(
            replies=[f"✅ Signups opened. Button posted in {self.channel('signup')}."],
            posts={"signup": [Said(
                "**🏁 Driver Signups Are Open!**\n\n"
                "**Available time slots:**\n- Monday 20:00 UTC\n\n"
                f"**Tracks:**\n{f'- {track[1]}' if track else 'No tracks specified'}\n\n"
                "**Time type:** Time Trial\n**Time image proof:** Required\n**Nationality:** Required\n\n"
                f"{self.role('Members')} — click below to sign up!",
                buttons=("Sign Up",), pings=("Members",),
            )]},
            log=[self.success("/signup open", *([f"tracks: {track[1]}"] if track else []))], deleted=closed,
        )
        button = opened.posts.get("signup", [])
        step.check_deleted_after(closed, button)
        return button

    async def sign_up(self, step: Step, *lines: str, number: int) -> None:
        """Sign up a *number* of fake drivers with the *lines* of a paste."""
        form = await step.command("/test-mode roster sign-up-bulk")
        await step.fill_in(form, "Sign up fake drivers", {"Paste ID,Driver name,Nationality": "\n".join(lines)})
        await step.expect(
            replies=[f"✅ Signed up and approved **{number}** fake driver(s). Close signups with `/signup close`, then "
                     "seat each with `/driver assign`."],
            log=[self.success("/test-mode roster sign-up-bulk", f"drivers signed up: {number}")],
        )

    async def close_signups(self, step: Step, opened: Sequence[Message]) -> None:
        """Close signups: what was *opened* gives way to the notice of the close."""
        await step.command("/signup close")
        await step.expect(
            replies=["✅ Signups closed."], posts={"signup": ["🔒 Signups are now closed."]},
            log=[self.success("/signup close", "drivers returned to Not Signed Up: 0")], deleted=opened,
        )

    # ── The divisions and the calendar ────────────────────────────────────

    async def add_division(self, step: Step, tier: int) -> None:
        """Add the division of *tier*, those above it being there."""
        name = DIVISIONS[tier - 1]
        held = [f"  📂 **{each}** (Tier {at}) | {self.role(each)}" for at, each in enumerate(DIVISIONS[:tier], start=1)]
        await self.setting(
            step, f"/division add name:{name} role:@{name} tier:{tier}",
            "\n".join([f"✅ Division **{name}** (Tier {tier}) added.", f"Role: {self.role(name)}", "", "**Divisions:**", *held]),
            f"division: {name}, tier: {tier}", logged="/division add",
        )

    async def add_calendar(self, step: Step) -> None:
        form = await step.command("/round add-xml")
        await step.fill_in(form, "Add rounds from XML", {"XML payload": CALENDAR})
        await step.expect(
            replies=["\n".join([
                "✅ Added rounds to 2 division(s).", *(f"  **{name}**: 3 round(s) in total" for name in DIVISIONS),
            ])],
            log=[self.success("/round add-xml", *(f"division: {name}, now holds 3 round(s)" for name in DIVISIONS))],
        )

    async def set_channels(self, step: Step, tier: int) -> None:
        for command, what, called in CHANNEL_SETTINGS:
            await self.set_channel(step, DIVISIONS[tier - 1], command, called, f"d{tier}-{what}")

    async def set_channel(self, step: Step, name: str, command: str, called: str, to: str, was: str = "") -> None:
        """Set the channel of the division *name* that the bot calls *called* to the channel *to*, in place of the one it
        *was*, where there was one."""
        await self.setting(
            step, f"{command} name:{name} channel:#{to}",
            f"✅ {called} for **{name}** {'updated' if was else 'set'} to {self.channel(to)}.",
            f"division: {name}", f"channel: #{to} (was {self.channel(was) if was else 'not set'})", logged=command,
        )

    # ── The placements and their approval ─────────────────────────────────

    def division_lines(self, tier: int, name: str, elsewhere: Mapping[str, str]) -> str:
        """A division's role and channels, as the placements review lists them: each its own, but for those *elsewhere*."""
        return "\n".join([
            "📂 **Configuration**",
            f"  Role: {self.role(name)}",
            *(f"  {called} channel: {self.channel(elsewhere.get(f'd{tier}-{what}', f'd{tier}-{what}'))}" for called, what in (
                ("Calendar", "calendar"), ("Lineup", "lineup"), ("Results", "results"), ("Standings", "standings"),
                ("Verdicts", "verdicts"), ("RSVP", "rsvp"), ("Attendance", "attendance"), ("Weather", "weather"),
            )),
        ])

    async def review_placements(
        self, step: Step, drawn: Mapping[str, tuple[Drawn, Drawn]], *, besides: Mapping[str, Sequence[str]] | None = None,
        signup: bool = True, elsewhere: Mapping[str, str] | None = None,
    ) -> list[Message]:
        """Have the placements of season 1 reviewed, with the calendar and the lineup *drawn* of each division. A lineup
        has what stands *besides* among its notices. Gives the review, its question last."""
        await step.command(PLACEMENTS)
        notices = Notices({
            name: each.notices for division, (calendar, lineup) in drawn.items() for name, each in (
                (f"Season 1 {division} calendar", calendar), (f"{division} lineup", lineup),
            )
        }, besides or {})
        seen = await step.expect(
            replies=[Said(notices.after("✅ Placements review posted."), goes_on=True)],
            posts={"bot-commands": [
                Said("🎨 Drawing the graphics for this review — one moment.", gone=True),
                "\n".join(["**Season Review (Season #1 — F1 25)**", "", *self.module_lines(signup=signup)]),
                *settings_of(signup=signup, points=BOTH),
                *(each for tier, (name, (calendar, lineup)) in enumerate(drawn.items(), start=1) for each in (
                    f"{'─' * 35}\n# {name.upper()} (Tier {tier})\n{'─' * 35}",
                    self.division_lines(tier, name, elsewhere or {}),
                    Said("📅 **Calendar**", pictures=(calendar.picture,)), Said("🏎️ **Lineup**", pictures=(lineup.picture,)),
                )),
                Said(
                    "📋 **Do you accept this season configuration?**\n"
                    f"Reviewed by {self.me}. Approval is open to them or to a league admin for the next 5 "
                    "minutes, after which this review expires and must be run again.",
                    buttons=("✅ Approve",),
                ),
            ]},
            log=[*notices.entries(f"{self.you} | {PLACEMENTS}"), f"{self.you} | {PLACEMENTS} | Review posted"],
        )
        step.wrong += not_as_logged(self.run.discord.state, seen.replies, seen.log)
        came = seen.posts.get("bot-commands", [])
        step.check_deleted_after(came[:1], [post for post in came if post.attachments])
        return came[1:]

    async def ask_to_approve(
        self, step: Step, report: Sequence[Message], saved: str = "Nothing is saved yet.",
    ) -> Message:
        """Press **Approve** on the review *report*. Gives the question that brings, whether to save first, which says of
        the backup what *saved* does."""
        question = last_of(report)
        step.check_thinking(await step.press(question, "✅ Approve"))
        seen = await step.expect(replies=[Said(
            _backup_question(question, saved), buttons=("💾 Save, then approve", "Approve without saving", "❌ Cancel"),
        )])
        return last_of(seen.replies)

    async def approve(
        self, step: Step, report: Sequence[Message], question: Message, jobs: Sequence[Notices],
        opened: Mapping[str, Sequence[Expected]],
    ) -> Seen:
        """Approve the season the review *report* is of, unsaved, by the *question* it brought: the posts *opened* go up,
        with the notices of the *jobs* that draw them."""
        await step.press(question, "Approve without saving")
        approving = f"{self.you} | the ✅ Approve button of `{PLACEMENTS}`"
        seen = await step.expect(
            replies=[Said(all_of(jobs).after("✅ **Season approved and activated!**\nSeason #1 (ID: 1)"), goes_on=True)],
            posts={
                "bot-commands": [
                    Said("🎨 Posting lineups, calendars and opening classifications — one moment.", gone=True),
                ],
                **opened,
            },
            log=[
                *(job.entry(approving) for job in jobs), f"{self.you} | {PLACEMENTS} | Placements confirmed\n  season: 1",
            ],
            changed=[(question, "✅ Approving without saving.")], deleted=report,
        )
        step.check_deleted_after(
            seen.posts.get("bot-commands", []), [each for channel in opened for each in seen.posts.get(channel, [])],
        )
        step.wrong += not_as_logged(self.run.discord.state, seen.replies, seen.log)
        return seen


def _backup_question(review: Message, saved: str) -> Callable[[str], list[str]]:
    """A check of the question whether to save before approving, which says what is *saved* and when
    *review* expires."""
    def check(text: str) -> list[str]:
        told = re.fullmatch(
            r"💾 \*\*Save the databases before approving\?\*\*\n"
            r"Approving arms the schedule, grants the roles and posts the lineups, which is a laborious thing to "
            r"build again\. " + re.escape(saved) + r"\n"
            r"This review expires <t:(\d+):F> whichever you choose, so answer before then\.", text,
        )
        if told is None:
            return ["does not ask whether to save before approving, as the spec quotes it"]
        late = int(told[1]) - (made_at(review.id).timestamp() + 300)
        return [] if abs(late) <= 5 else [f"puts the review's end {late:.0f} seconds from five minutes after it"]
    return check
