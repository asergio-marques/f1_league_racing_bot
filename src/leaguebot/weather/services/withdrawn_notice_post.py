"""The notice that a round's posted forecasts no longer stand, as a kind of post: owed where an
amendment withdraws a forecast [WTH-AMD-025], and saying what it changed [WTH-AMD-027].

It stands until a forecast given after the amendment is up, or a mystery round's notice
[WTH-STD-003]. A forecast posted again with the figures it had was drawn before the amendment and
does not count, and one refused or discarded was never up. Once one has been up the notice is
answered for good, whatever becomes of that forecast.

A later amendment that changes the circuit, the date or the format while the notice stands owes a
new one, which replaces it [WTH-AMD-032, WTH-AMD-033]; a mystery round that stays one and whose
own notice is up is owed none [WTH-AMD-034]. `withdraw_on` judges both in the amendment's save,
and counts the notices there, so that comparing sees a new post.

It goes up even once the race has started, and then promises nothing of an updated forecast; what
a notice said of that as it was posted stays [WTH-AMD-028]. Otherwise it stands and comes down as
a forecast does (`forecast_post`). The round's number and the division's role need an edit alone.
"""
from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import aiosqlite
import discord

from leaguebot.core.models.post_order import PostPlace
from leaguebot.core.models.queues import division_queue
from leaguebot.core.models.round import RoundFormat, RoundStatus
from leaguebot.core.services.cancellations.cancellation_notice_service import round_label
from leaguebot.core.services.rounds.round_moments import clean_up_moment
from leaguebot.core.services.seasons.season_service import round_facts_on
from leaguebot.framework.models.posts import (
    LEAVE,
    NOTHING,
    Moment,
    NoPost,
    PostRecord,
    PostState,
    Wanted,
)
from leaguebot.framework.services.posting.post_kinds import PostKind
from leaguebot.framework.services.posting.poster import held, issued
from leaguebot.weather.models.forecast import Withdrawal
from leaguebot.weather.services.forecast_post import FORECAST_POST
from leaguebot.weather.services.mystery_notice_post import MYSTERY_NOTICE_POST
from leaguebot.weather.services.weather_rounds import (
    FORECAST_CHANNEL,
    WeatherRounds,
    nothing_stands,
    round_of,
    round_subject,
    weather_rounds_on,
)
from leaguebot.weather.stores import withdrawal_store
from leaguebot.weather.utils.message_builder import (
    NO_UPDATE_FOLLOWS,
    UPDATE_FOLLOWS,
    invalidation_message,
)

WITHDRAWN_NOTICE_POST = "weather.withdrawn_notice"


def _answered(
    withdrawal: Withdrawal, forecasts: Sequence[PostRecord], mysteries: Sequence[PostRecord]
) -> bool:
    """Whether a forecast drawn since the amendment, or a mystery round's notice, has been up."""
    return any(
        each.first_up_at is not None and each.facts.get("draw", 0) > withdrawal.draw_mark
        for each in forecasts
    ) or any(
        each.first_up_at is not None and each.first_up_at >= withdrawal.amended_at
        for each in mysteries
    )


async def _stands(db: aiosqlite.Connection, round_id: int) -> bool:
    """Whether a notice of the round is up, or on its way up, and not yet answered."""
    withdrawal = (await withdrawal_store.of_rounds(db, [round_id])).get(round_id)
    if withdrawal is None:
        return False
    subject = round_subject(round_id)
    notices = (await issued(db, WITHDRAWN_NOTICE_POST)).get(subject, ())
    return any(
        each.state in (PostState.UP, PostState.WAITING) for each in notices
    ) and not _answered(
        withdrawal,
        (await issued(db, FORECAST_POST)).get(subject, ()),
        (await issued(db, MYSTERY_NOTICE_POST)).get(subject, ()),
    )


async def withdraw_on(
    db: aiosqlite.Connection, round_id: int, *, withdrew: bool,
    changed: Sequence[Sequence[Any]], at: datetime,
) -> None:
    """Record, in the amendment's save and once the round is written, the notice it owes: one where
    it *withdrew* a forecast, or where it *changed* something while a notice stands. A mystery round
    that stays one and whose own notice is up has been told by that."""
    if not withdrew:
        if not changed or not await _stands(db, round_id):
            return
        facts = await round_facts_on(db, round_id)
        stays_mystery = (
            facts is not None and facts.format == RoundFormat.MYSTERY
            and all(name != "format" for name, _old, _new in changed)
        )
        mysteries = (await issued(db, MYSTERY_NOTICE_POST)).get(round_subject(round_id), ())
        if stays_mystery and any(each.state is PostState.UP for each in mysteries):
            return
    await withdrawal_store.record(db, round_id, changed, at=at)


@dataclass(frozen=True)
class WithdrawnRead:
    """The rounds in hand; by subject, the issues of the notice, of the forecasts and of the
    mystery round's notice; and the subjects whose notice is up or was given up."""

    weather: WeatherRounds
    notices: Mapping[str, Sequence[PostRecord]]
    forecasts: Mapping[str, Sequence[PostRecord]]
    mysteries: Mapping[str, Sequence[PostRecord]]
    held: frozenset[str]
    now: datetime


def _called(number: int, division: str) -> str:
    return f"the invalidation notice of round {number} in **{division}**"


class WithdrawnNoticePost(PostKind):
    """The notice that a round's forecasts no longer stand; see the module."""

    kind = WITHDRAWN_NOTICE_POST
    place = PostPlace.FORECAST_AND_CHECK_IN
    channel = FORECAST_CHANNEL

    async def read(
        self, db: aiosqlite.Connection, queues: Collection[str] | None, now: datetime
    ) -> WithdrawnRead:
        return WithdrawnRead(
            await weather_rounds_on(db, queues),
            await issued(db, self.kind),
            await issued(db, FORECAST_POST),
            await issued(db, MYSTERY_NOTICE_POST),
            await held(db, self.kind),
            now,
        )

    def subjects(self, read: WithdrawnRead) -> Mapping[str, str]:
        return {
            round_subject(round_id): division_queue(rnd.division.id)
            for round_id, rnd in read.weather.rounds.items()
        }

    def wanted(self, read: WithdrawnRead, subject: str) -> Wanted | NoPost:
        round_id = round_of(subject)
        if round_id in read.weather.unreadable:
            return LEAVE
        rnd = read.weather.rounds.get(round_id)
        withdrawal = read.weather.withdrawals.get(round_id)
        if (rnd is None or withdrawal is None or nothing_stands(read.weather, rnd, read.now)
                or _answered(withdrawal, read.forecasts.get(subject, ()),
                             read.mysteries.get(subject, ()))):
            return NOTHING
        facts = rnd.facts
        if facts.status == RoundStatus.CANCELLED:
            return LEAVE
        up = next((
            each for each in reversed(read.notices.get(subject, ()))
            if each.state is PostState.UP and each.facts["notice"] == withdrawal.notice
        ), None)
        follows: str | None = None
        if up is not None:
            follows = up.facts["follows"]
        elif facts.scheduled_at > read.now:
            follows = (
                NO_UPDATE_FOLLOWS if facts.format == RoundFormat.MYSTERY else UPDATE_FOLLOWS
            )
        role = rnd.division.mention_role_id
        return Wanted(
            new={"notice": withdrawal.notice},
            edit={"round_number": facts.round_number, "role": role},
            shown={
                "round_id": round_id, "division": facts.division_name,
                "track": facts.track_name, "changes": withdrawal.changes, "follows": follows,
            },
            notify=(role,) if role else (),
            due_at=withdrawal.amended_at,
        )

    def called(self, read: WithdrawnRead, subject: str) -> str:
        facts = read.weather.rounds[round_of(subject)].facts
        return _called(facts.round_number, facts.division_name)

    def called_of(self, read: WithdrawnRead, record: PostRecord) -> str:
        facts = record.facts
        rnd = read.weather.rounds.get(facts["round_id"])
        if rnd is None:
            return _called(facts["round_number"], facts["division"])
        return _called(rnd.facts.round_number, rnd.facts.division_name)

    def moments(self, read: WithdrawnRead) -> Sequence[Moment]:
        """A day after each round that has a notice, when it comes down."""
        return [
            Moment(round_subject(round_id), clean_up_moment(rnd.facts.scheduled_at))
            for round_id, rnd in read.weather.rounds.items()
            if round_subject(round_id) in read.held
        ]

    def caption(self, facts: Mapping[str, Any]) -> str:
        return ""

    def text(self, facts: Mapping[str, Any]) -> str:
        return invalidation_message(
            round_label(facts["round_number"], facts["track"]),
            facts["changes"], facts["follows"], facts["role"],
        )

    async def picture(
        self, facts: Mapping[str, Any]
    ) -> tuple[discord.File | None, Sequence[str]]:
        """None: the notice is text whatever the league's picture settings [WTH-AMD-030]."""
        return None, ()
