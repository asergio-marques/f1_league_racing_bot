"""What several specs do to a running season: an amendment or a cancellation, asked for and then confirmed."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..fake_discord.messages import Message
from ..notices import Notices, all_of, not_as_logged
from ..steps import Expected, Said, Seen, Step, Text, deleted, in_code, posted
from .fixture import DIVISIONS
from .league import last_of
from .season import FINAL, Season, driver, named
from .setting_up import RELOAD, RELOADING, SettingUp
from .story import Round

#: What a question says once its button is pressed.
CONFIRMED = "✅ Confirmed. The outcome follows."
UNDONE = "**This cannot be undone.**"


def asks_about(*names: str) -> Text:
    """A check of a question that names each of *names* and says at its end that there is no way back."""
    def check(text: str) -> list[str]:
        wrong = [f"does not name {each}" for each in names if each not in text]
        return wrong if text.endswith(UNDONE) else [*wrong, f"does not end with {UNDONE}"]
    return check


def is_up(*called: str) -> str:
    """How a reply ends once the weather posts *called* that followed it are up."""
    names = " and ".join([", ".join(called[:-1]), called[-1]] if len(called) > 1 else called)
    return f"\n\n✅ Saved, and {names} {'are' if len(called) > 1 else 'is'} posted."


def ending(check: Text, ends: str) -> Text:
    """A check that a reply ends with *ends*, and is before that as *check* has it."""
    def both(text: str) -> list[str]:
        if not text.endswith(ends):
            return [f"does not end with {ends!r}"]
        told = text.removesuffix(ends)
        return check(told) if callable(check) else [] if told == check else [f"says {told!r} and not {check!r}"]
    return both


class Changing(Season, SettingUp):
    """A season that is changed while it runs."""

    async def ask(
        self, step: Step, line: str, question: Text, button: str, *, typed_out: Sequence[str] = (),
    ) -> Message:
        """Run the command *line*, which brings a *question* with *button* and one to keep things as they are. Gives the
        question."""
        await step.command(line, typed_out=typed_out)
        return last_of((await step.expect(replies=[Said(question, buttons=(button, "Keep it"))])).replies)

    async def confirm_it(
        self, step: Step, question: Message, button: str, reply: Text | Said, *, log: Sequence[Text],
        jobs: Sequence[Notices] = (), caused: str = "", log_in_any_order: bool = True, up: str = "", **expected: Any,
    ) -> Seen:
        """Press *button* on the *question*, which closes, and is answered *reply*. The pictures this draws bring the
        notices of the *jobs*, one entry of the log for each, for the change *caused*. The reply ends by saying that
        the weather post named *up* is posted, where one is."""
        await step.press(question, button)
        if jobs:
            assert isinstance(reply, str)
            told = all_of(jobs).after(reply)
            reply = Said(ending(told, is_up(up)) if up else told, goes_on=True)
        seen = await step.expect(
            replies=[reply], changed=[(question, CONFIRMED)],
            log=[*log, *(job.entry(f"{self.you} | {caused}") for job in jobs)], log_in_any_order=log_in_any_order,
            **expected,
        )
        if jobs:
            step.wrong += not_as_logged(self.run.discord.state, seen.replies, seen.log, ends=is_up(up) if up else "")
        return seen

    async def keep(self, step: Step, question: Message, what: str) -> None:
        """Press **Keep it** on the *question* about *what*, which closes with nothing done."""
        await step.press(question, "Keep it")
        opens = in_code(f"↩️ {what} cancelled by {self.you}")

        def opening(entry: str) -> list[str]:
            return [] if entry.startswith(opens) else [f"does not open with {opens!r}"]
        await step.expect(changed=[(question, "↩️ Kept. Nothing was done from this confirmation.")], log=[opening])

    def round_list(self, division: str, step: int) -> list[str]:
        """The rounds of *division* as an amendment's reply lists them."""
        return ["**Rounds:**", *(
            f"  Round {each.number}: {each.format} @ {'TBD' if each.is_mystery else each.track.name} — "
            f"<t:{each.start.timestamp():.0f}:F>" for each in self.story.rounds_of(division, step)
        )]

    async def amend(
        self, step: Step, round_: Round, question: Message, *beneath: str, invalidated: str = "",
    ) -> None:
        """Go through with the *question* whether to amend *round_*, as it stands before: its calendar is posted again. A
        call that is up is taken down, and the notice that its forecast is *invalidated* goes up before that comes down.
        The log has the lines *beneath* the round's own."""
        division = round_.division
        calendar, before = round_.here("calendar"), self.standing(round_.here("calendar"))
        calls, forecasts = (self.standing(round_.here(what)) if invalidated else [] for what in ("rsvp", "weather"))
        posts: dict[str, list[Expected]] = {calendar: [self.calendar_as(division, step.number)]}
        if invalidated:
            posts[round_.here("weather")] = [Said(invalidated, pings=(division,))]
        seen = await self.confirm_it(
            step, question, f"✏️ Amend round {round_.number}",
            "\n".join(["✅ Round amended successfully.", "", *self.round_list(division, step.number)]),
            log=[self.success("/round amend", f"round {round_.number} in **{division}**", *beneath)],
            jobs=[self.calendar_notices(division, step.number)], caused=f"`/round amend` of round {round_.number}",
            posts=posts, deleted=[*calls, *forecasts, *before],
            up=f"the invalidation notice of round {round_.number} in **{division}**" if invalidated else "",
        )
        # The weather's posts are work of the division's own, beside the amendment's.
        step.check_order(deleted(calls), posted(seen.posts.get(calendar, [])), deleted(before))
        step.check_order(posted(seen.posts.get(round_.here("weather"), [])), deleted(forecasts))

    @staticmethod
    def called_off(round_: Round, says: str) -> Said:
        """The notice, in one of the division's channels, that *round_* was called off."""
        return Said(
            f"📢 **Round {round_.number} Cancelled: {round_.division}**\n{round_.titled} has been cancelled. {says}", silent=True,
        )

    @staticmethod
    def division_over(division: str, says: str) -> Said:
        """The notice, in one of its channels, that *division* was cancelled."""
        return Said(f"📢 **Division Cancelled: {division}**\n{says}", silent=True)

    async def cancel_round(self, step: Step, round_: Round, *beneath: str, notices: Sequence[tuple[str, Said]] = ()) -> None:
        """Cancel *round_*, whose log entry has the lines *beneath* its own (`_cancel`)."""
        number, division = round_.number, round_.division
        await self._cancel(
            step, division, f"/round cancel division_name:{division} round_number:{number}",
            asks_about(f"round {number} of **{division}**"), f"🗑️ Cancel round {number}",
            f"✅ Round **{number}** in **{division}** cancelled.",
            [self.success("/round cancel", *round_.lines, *beneath)], notices,
            f"the cancellation note of round {number} in **{division}**",
        )

    async def cancel_division(self, step: Step, division: str, *beneath: str, notices: Sequence[tuple[str, Said]] = ()) -> None:
        """Cancel *division*, whose log entry has the lines *beneath* its own (`_cancel`)."""
        await self._cancel(
            step, division, f"/division cancel name:{division}", asks_about(f"**{division}**"), "🗑️ Cancel the division",
            f"✅ Division **{division}** cancelled.",
            [self.success("/division cancel", f"division: {division}", *beneath)], notices,
            f"the division cancellation note of **{division}**",
        )

    async def _cancel(
        self, step: Step, division: str, line: str, question: Text, button: str, reply: str, log: Sequence[Text],
        notices: Sequence[tuple[str, Said]], note: str,
    ) -> None:
        """Run the command *line* and go through with its *question*. The calendar and the tables of *division* are posted
        again (`redrawn`), and each of the *notices* goes up in the division's channel for what it is given with, where
        whatever stood is deleted after it. The reply names the weather's *note* where it is among them."""
        asked = await self.ask(step, line, question, button)
        jobs, posts, old = self.redrawn(division, step.number)
        tier = self.story.rounds_of(division, step.number)[0].tier
        told = {f"d{tier}-{what}": said for what, said in notices}
        gone = {channel: self.standing(channel) for channel in told}
        seen = await self.confirm_it(
            step, asked, button, reply, log=log, jobs=jobs, caused=f"`/{line[1:].split(' ')[0]} cancel`",
            posts={**posts, **{channel: [said] for channel, said in told.items()}},
            deleted=[*old, *(each for messages in gone.values() for each in messages)],
            up=note if any(what == "weather" for what, _said in notices) else "",
        )
        self.check_replaced_by(step, old, seen)
        for channel, messages in gone.items():
            step.check_deleted_after(messages, seen.posts.get(channel, []))

    async def ask_to_cancel_the_season(self, step: Step) -> Message:
        return await self.ask(step, "/season cancel", asks_about("**season 1**"), "🗑️ Cancel the season")

    async def cancel_season(self, step: Step) -> None:
        """Cancel the season while nothing of it is raced and no call is up: each division is told, and its calendar and
        its tables are posted again."""
        question = await self.ask_to_cancel_the_season(step)
        jobs: list[Notices] = []
        posts: dict[str, list[Expected]] = {}
        old: list[Message] = []
        for tier, division in enumerate(DIVISIONS, start=1):
            drawn, redrawn, before = self.redrawn(division, step.number)
            jobs, posts, old = [*jobs, *drawn], {**posts, **redrawn}, [*old, *before]
            says = "📢 **Season Cancelled**\n"
            posts |= {
                f"d{tier}-rsvp": [Said(
                    f"{self.role(division)}\n{says}The season has been cancelled. There are no further check-ins to answer.",
                    pings=(division,),
                )],
                f"d{tier}-weather": [Said(f"{says}No further weather forecasts will be posted this season.", silent=True)],
                f"d{tier}-results": [Said(f"{says}No further results will be posted this season.", silent=True)],
            }
        told = all_of(jobs).after("✅ Season cancelled.")

        def says_so(text: str) -> list[str]:
            notes = is_up(*(f"the season cancellation note of **{division}**" for division in DIVISIONS))
            return ending(told, f"\n\n{RELOAD}{notes}")(text)
        await step.press(question, "🗑️ Cancel the season")
        seen = await step.expect(
            replies=[Said(says_so, goes_on=True)], changed=[(question, CONFIRMED)], posts=posts, deleted=old,
            log=[self.success("/season cancel"), *(job.entry(f"{self.you} | `/season cancel`") for job in jobs)],
            log_in_any_order=True,
        )
        self.check_replaced_by(step, old, seen)
        step.passed_over.append(RELOADING)

    async def pictures_told(
        self, step: Step, reply: str, jobs: Sequence[Notices], opening: str, *, log: Sequence[Text], **expected: Any,
    ) -> Seen:
        """Hold what comes of a command against *expected*: it answers *reply*, with the notices of the *jobs* beneath it
        once their pictures are drawn, and the log has them too, an entry for each job, *opening* alike."""
        seen = await step.expect(
            replies=[Said(all_of(jobs).after(reply), goes_on=True)],
            log=[*log, *(job.entry(opening) for job in jobs)], log_in_any_order=True, **expected,
        )
        step.wrong += not_as_logged(self.run.discord.state, seen.replies, seen.log)
        return seen

    def redrawn(self, division: str, step: int) -> tuple[list[Notices], dict[str, list[Expected]], list[Message]]:
        """What is posted again where a round of *division* is called off: the notices of each job, the posts by channel,
        and what stood there until then. The tables are those of the last round raced, or the opening ones before
        any is, and the calendar comes last."""
        tier = self.story.rounds_of(division, step)[0].tier
        attendance, standings, calendar = (f"d{tier}-{what}" for what in ("attendance", "standings", "calendar"))
        last = self.last_raced(division, step)
        if last is None:
            sheet, sheet_notices = self.opening_sheet(division, step)
            tables, table_notices = self.opening_standings(division, step)
            sheets, jobs, before = [sheet], [sheet_notices, table_notices], self.standing(standings)
        else:
            sheets, jobs = self.sheets_as(last, step)
            lacking, tables = self.standings_as(last, FINAL, step)
            jobs, before = [*jobs, Notices(lacking)], self.standings_up(last, step - 1)
        return (
            [*jobs, self.calendar_notices(division, step)],
            {attendance: [*sheets], standings: [*tables], calendar: [self.calendar_as(division, step)]},
            [*self.standing(attendance), *before, *self.standing(calendar)],
        )

    def last_raced(self, division: str, step: int) -> Round | None:
        """The last round of *division* whose results are in once *step* is over."""
        raced = [
            number for (where, number), sessions in self.story.raced.items()
            if where == division and all(min(at for at, _paste in each) <= step for each in sessions.values())
        ]
        return self.story.round(division, max(raced), step) if raced else None

    def check_replaced_by(self, step: Step, old: Sequence[Message], seen: Seen) -> None:
        """Check that whatever of the *old* messages stood in a channel did until its place was taken."""
        for channel, messages in seen.posts.items():
            where = self.tester.find_channel(channel).id
            step.check_deleted_after([each for each in old if each.channel_id == where], [
                each for each in messages if each.attachments
            ])

    def answers_beneath(self, round_: Round, step: int) -> list[str]:
        """The check-in of *round_* once *step* is over, as the log keeps it when its call comes down."""
        given = self.answers(round_, step)
        names = list(self.seats(round_.division, step))

        def held(answer: str | None) -> str:
            found = sorted((name for name in names if given.get(name) == answer), key=lambda name: driver(name).id)
            return ", ".join(named(name) for name in found) or "none"
        return [
            f"check-in, {round_.division}, {round_.titled}:", f"  accepted: {held('accept')}",
            f"  tentative: {held('tentative')}", f"  declined: {held('decline')}", f"  no answer: {held(None)}",
        ]
