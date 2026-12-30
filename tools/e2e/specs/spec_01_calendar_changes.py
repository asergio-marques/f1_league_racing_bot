"""The script of `tests/e2e/01-calendar-changes.md`, step by step and by the same numbers. The two are changed together.

It restores the saved base and changes the calendar of its season. The season is still running at its end.
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from ..run import Run
from ..steps import Said, Step
from .changing import Changing
from .fixture import GRANTED, TRACKS
from .playing import begin, play
from .season import heading_of, told_of, untouched
from .story import CALENDAR, Round, Story

NAME = "01-calendar-changes"
LAST = 27

ANSWERS = """<@9000000000000000001>, accept
<@9000000000000000002>, decline
<@9000000000000000003>, tentative"""

ONE, TWO = "Division 1", "Division 2"
(SILVERSTONE, HUNGARORING, MYSTERY), (MONZA, SPA, ZANDVOORT) = CALENDAR.values()
SUZUKA = SILVERSTONE.but(track=TRACKS[3])

#: The mystery round comes before Hungaroring once that is moved past it.
MOVED = MYSTERY.but(number=2), HUNGARORING.but(number=3, start=HUNGARORING.start + timedelta(weeks=2))
MONZA_SPRINT = MONZA.but(format="Sprint")

STORY = Story(
    rounds=(
        (0, ONE, CALENDAR[ONE]), (0, TWO, CALENDAR[TWO]),
        (5, ONE, (SILVERSTONE, *MOVED)),
        (7, TWO, (MONZA_SPRINT, SPA, ZANDVOORT)),
        (17, ONE, (SUZUKA, *MOVED)),
        (20, TWO, (MONZA_SPRINT, SPA, ZANDVOORT.but(called_off=True))),
        (22, ONE, (SUZUKA.but(called_off=True), *MOVED)),
        (25, TWO, tuple(each.but(called_off=True) for each in (MONZA_SPRINT, SPA, ZANDVOORT))),
    ),
    answers=((15, (ONE, 1), ANSWERS),),
)


def moment(at: datetime) -> str:
    return f"<t:{at.timestamp():.0f}:F>"


class CalendarChanges(Changing):
    """The spec's parts."""

    # ── Part A — Restoring the base ───────────────────────────────────────

    async def part_a(self) -> None:
        async with self.spec.step(1) as step:
            await begin(self, step)

    # ── Part B — Amending a round before its work begins ──────────────────

    async def part_b(self) -> None:
        async with self.spec.step(2) as step:
            await self.refused_to_amend(step, SILVERSTONE, "scheduled_at:2020-03-01T20:00:00", (
                "A round cannot be moved into the past. Its result submission would open late, at once, and not at the "
                "round's moment. Give it a moment still to come.",
                "The check-in deadline for that moment has already passed, so the round would have no check-in at all. Move "
                "it further out, or shorten the deadline.",
            ))

        async with self.spec.step(3) as step:
            near = (datetime.now(UTC) + timedelta(days=2)).replace(second=0, microsecond=0)
            question = await self.ask(
                step, f"/round amend division_name:{ONE} round_number:1 scheduled_at:{near:%Y-%m-%dT%H:%M:%S}",
                f"**Amend Round 1** in division **{ONE}**:\n- `time` → {moment(near)}\n"
                "⚠️ The check-in call for that moment is already due, so it will be posted at once.",
                "✏️ Amend round 1",
            )
            await self.keep(step, question, "`/round amend` of round 1")

        later = MOVED[1].start
        moving = f"/round amend division_name:{ONE} round_number:2 scheduled_at:{later:%Y-%m-%dT%H:%M:%S}"
        asked = f"**Amend Round 2** in division **{ONE}**:\n- `time` → {moment(later)}"
        async with self.spec.step(4) as step:
            question = await self.ask(step, moving, asked, "✏️ Amend round 2")
            await step.expect(within=WAITED, changed=[(
                question,
                "⏱️ This confirmation lapsed. Nothing was done from it. Run `/round amend` again if it is still needed.",
            )], log=[
                f"⌛ `/round amend` of round 2 lapsed unconfirmed (started by {self.you})\n"
                "  Nothing was done from this confirmation. Run `/round amend` again if it is still needed.",
            ])

        async with self.spec.step(5) as step:
            question = await self.ask(step, moving, asked, "✏️ Amend round 2")
            await self.amend(step, HUNGARORING, question, f"time: {moment(later)} (was {moment(HUNGARORING.start)})")

        async with self.spec.step(6) as step:
            await self.refused_to_amend(step, MOVED[1], f"scheduled_at:{MYSTERY.start:%Y-%m-%dT%H:%M:%S}", (
                f"This division already holds round 2 at {moment(MYSTERY.start)}. Two rounds of one division cannot share a "
                "moment.",
            ))

        async with self.spec.step(7) as step:
            question = await self.ask(
                step, f"/round amend division_name:{TWO} round_number:1 format:SPRINT",
                f"**Amend Round 1** in division **{TWO}**:\n- `format` → `Sprint`", "✏️ Amend round 1",
            )
            await self.amend(step, MONZA, question, "format: Sprint (was Normal)")

        async with self.spec.step(8) as step:
            await self.status(step, *(
                [heading_of(division, rounds[0]), *(line for each in rounds for line in untouched(each))]
                for division in (ONE, TWO) for rounds in [self.story.rounds_of(division, step.number)]
            ))

        async with self.spec.step(9) as step:
            before, notices = self.standing("d1-calendar"), self.calendar_notices(ONE, step.number)
            await step.command(f"/division calendar-sync name:{ONE}")
            seen = await step.expect(
                replies=[Said(notices.after(f"✅ Calendar for **{ONE}** reposted as image."), goes_on=True)],
                posts={"d1-calendar": [self.calendar_as(ONE, step.number)]}, deleted=before,
                log=[
                    self.success("/division calendar-sync", f"division: {ONE}", "posted as: image"),
                    notices.entry(f"{self.you} | posting the calendar of **{ONE}** again"),
                ],
                log_in_any_order=True,
            )
            step.check_deleted_after(before, seen.posts.get("d1-calendar", []))

    async def refused_to_amend(self, step: Step, round_: Round, to: str, faults: Sequence[str]) -> None:
        """Ask for *round_* to be amended *to* what it cannot be, for each of the *faults*."""
        await step.command(f"/round amend division_name:{round_.division} round_number:{round_.number} {to}")
        await step.expect(
            replies=["\n".join([
                f"⛔ **Round {round_.number}** in **{round_.division}** cannot be amended:",
                *(f"- {each}" for each in faults), "", "**Nothing has been changed.**",
            ])],
            log=[f"⛔ `/round amend` of round {round_.number} in {round_.division} refused for {self.you} — "
                 + "\n".join(faults)],
        )

    # ── Part C — Moving a division's channels ─────────────────────────────

    async def part_c(self) -> None:
        moving = f"/division calendar-channel name:{ONE} channel:#"
        async with self.spec.step(10) as step:
            why = (
                f"{self.channel('d2-calendar')} is already the calendar channel for **{TWO}**. A channel does one job — pick "
                "one that is not in use, or clear the other setting first."
            )
            await step.command(f"{moving}d2-calendar")
            await step.expect(
                replies=[f"❌ {why}"], log=[f"⛔ `/division calendar-channel` refused for {self.you} — {why}"],
            )

        async with self.spec.step(11) as step:
            await step.by_hand("make #d1-calendar-new", self.tester.make_channel("d1-calendar-new", allow=GRANTED))
            await step.expect()

        async with self.spec.step(12) as step:
            await self.move_calendar(step, moving, "d1-calendar-new", "d1-calendar")
        async with self.spec.step(13) as step:
            await self.move_calendar(step, moving, "d1-calendar", "d1-calendar-new")
            await step.by_hand("delete #d1-calendar-new", self.tester.delete_channel("d1-calendar-new"))
            await step.expect()

    async def move_calendar(self, step: Step, moving: str, to: str, was: str) -> None:
        await self.setting(
            step, moving + to, f"✅ Calendar channel for **{ONE}** updated to {self.channel(to)}.", f"division: {ONE}",
            f"channel: #{to} (was {self.channel(was)})", logged="/division calendar-channel",
        )

    # ── Part D — Amending a round whose work has begun ────────────────────

    async def part_d(self) -> None:
        async with self.spec.step(14) as step:
            await self.forecast(step, SILVERSTONE, 1)
            await self.open_check_in(step, SILVERSTONE)
        async with self.spec.step(15) as step:
            await self.answer(step, SILVERSTONE, ANSWERS)

        track = SUZUKA.track.name
        async with self.spec.step(16) as step:
            question = await self.ask(
                step, f"/round amend division_name:{ONE} round_number:1 track:3",
                f"**Amend Round 1** in division **{ONE}**:\n- `track` → `{track}`\n\n"
                "⚠️ This will withdraw and redraw Phase 1 for this round.",
                "✏️ Amend round 1", typed_out=("track",),
            )
        async with self.spec.step(17) as step:
            await self.amend(step, SILVERSTONE, question, f"track: {track} (was {SILVERSTONE.track.name})", invalidated=(
                f"{self.role(ONE)} ⚠️ **Weather Forecast Invalidated**\n"
                f"Round 1 ({track}) has been amended, and the forecasts posted for it no longer stand.\n"
                f"**Track:** {SILVERSTONE.track.name} → {track}\n"
                "An updated forecast will be posted automatically."
            ))

        async with self.spec.step(18) as step:
            await self.forecast(step, SUZUKA, 1, invalidated=True)
        async with self.spec.step(19) as step:
            await self.open_check_in(step, SUZUKA)

    # ── Part E — Cancelling rounds ────────────────────────────────────────

    async def part_e(self) -> None:
        async with self.spec.step(20) as step:
            await self.cancel_round(step, ZANDVOORT)

        async with self.spec.step(21) as step:
            why = f"Round 3 in **{TWO}** is already cancelled."
            await step.command(f"/round cancel division_name:{TWO} round_number:3")
            await step.expect(replies=[f"❌ {why}"], log=[f"⛔ `/round cancel` refused for {self.you} — {why}"])

        async with self.spec.step(22) as step:
            await self.cancel_round(step, SUZUKA, *self.answers_beneath(SUZUKA, step.number), notices=[
                ("rsvp", self.called_off(
                    SUZUKA, "There is no check-in to answer for it, and nobody is charged for it.",
                )),
                ("weather", self.called_off(SUZUKA, "No weather forecast will be posted for it.")),
            ])

        async with self.spec.step(23) as step:
            await self.advance(
                step,
                f"📢 The **cancellation notes** for **{ONE}** — **Round 1** are on the change queue: they go to the results "
                "and standings channels as soon as the queue reaches them.",
                "phase: cancellation notes", *SUZUKA.lines,
                posts={
                    "d1-results": [self.called_off(SUZUKA, "No results will be posted for it.")],
                    "d1-standings": [self.called_off(SUZUKA, "The standings do not change for it.")],
                },
            )

        async with self.spec.step(24) as step:
            await self.forecast(step, MONZA_SPRINT, 1)
            await self.open_check_in(step, MONZA_SPRINT)

    # ── Part F — Cancelling a division ────────────────────────────────────

    async def part_f(self) -> None:
        async with self.spec.step(25) as step:
            await self.cancel_division(step, TWO, *self.answers_beneath(MONZA_SPRINT, step.number), notices=[
                ("rsvp", Said(
                    f"{self.role(TWO)}\n📢 **Division Cancelled: {TWO}**\n"
                    "This division has been cancelled. There are no further check-ins to answer.", pings=(TWO,),
                )),
                ("results", self.division_over(TWO, "No further results will be posted for this division.")),
                ("weather", self.division_over(TWO, "No further weather forecasts will be posted for this division.")),
            ])

        async with self.spec.step(26) as step:
            first, second = (self.story.rounds_of(division, step.number) for division in (ONE, TWO))
            await self.status(
                step,
                [heading_of(ONE, first[1]), *told_of(first[0]), *untouched(first[1]), *untouched(first[2])],
                [heading_of(TWO, None, cancelled=True), *(line for each in second for line in told_of(each))],
            )

        async with self.spec.step(27) as step:
            await self.mystery_notice(step, MOVED[0])


#: How long the lapse of a question is waited for, which comes two minutes after it was asked.
WAITED = 150.0

#: The spec's parts, in order, by the step each ends with.
PARTS = (
    (1, CalendarChanges.part_a), (9, CalendarChanges.part_b), (13, CalendarChanges.part_c),
    (19, CalendarChanges.part_d), (24, CalendarChanges.part_e), (LAST, CalendarChanges.part_f),
)


async def script(run: Run) -> None:
    await play(CalendarChanges(run, NAME, LAST, STORY), PARTS)
