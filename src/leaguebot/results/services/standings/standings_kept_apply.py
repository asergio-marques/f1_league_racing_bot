"""`results.standings.kept_apply`: a division's standings channel put right once the league's
standings setting is switched (#721).

`/results standings keep` saves the setting as any setting does, never holding up the queue, and
asks this change as the bot's own follow-on for each division of the live season. It is a change
of its own on the league lane, so it waits behind any stopped job as a sync does, and it posts as
a sync does: `plan_division_posts` plans the division's standings, which it reads the setting for.
Under "only the latest" that is one table, the latest raced round's, and the posting job then
takes the earlier rounds' standings and the opening classification down after it; under "every
round" it is every raced round's, in round order, each old message deleted after its new one. The
final classification is never touched. The payload is `{"division_id", "division_name", "kept"}`,
`kept` being the `StandingsKept` value the setting was switched to. The change is repeatable, as a
repost is, for it reads what it posts when it runs and so is never a repeat of the one before.

**Whether the apply is still due is judged as it starts, never at the ask**, for a change ahead of
it may have switched results off, switched the setting again, opened an amendment or taken the
division away. An apply no longer due is dropped and the log channel told why (`Verdict.not_due`'s
line). A division with an amendment open is left to the amendment's rebuild, which applies the
setting when it is approved: an apply now would publish the amendment's unapproved standings. A
division with no standings channel, or with nothing raced, is left as it stands, the opening
classification being the latest thing its channel holds. A standings channel that is set but gone,
or that the bot cannot post in, is refused, which stops the lane at the apply for the league to
put the channel right and press Retry, as the carry's is.

The jobs' remedy lines name `/results rounds amend` where the season is pending completion
(`review_posting`), the standings sync being refused then; the apply itself still runs there.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import aiosqlite

from leaguebot.core.services.settings.channel_registry_service import (
    ChannelUse,
    unusable_refusal,
)
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult, Verdict
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.results.models.standings_kept import StandingsKept
from leaguebot.results.models.switch import SWITCH_KEY
from leaguebot.results.services.module.channel_settings import held_channel
from leaguebot.results.services.module.division_channels import channel_needs
from leaguebot.results.services.review import review_posting
from leaguebot.results.services.round_amendment.amendment_writes import open_amendment_in_division
from leaguebot.results.services.standings.season_standings_posts import final_round_on
from leaguebot.results.services.standings.standings_settings import (
    KEPT_APPLY,
    apply_what,
    standings_kept_on,
)

if TYPE_CHECKING:
    from leaguebot.core.services.seasons.season_service import SeasonService
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.image.services.render.image_drawing import ImageDrawing

PLAN_APPLY = "plan_apply"
CLOSE = "close"

_COMMAND = "results standings keep"

#: The words of each value in a log line.
_WORDS = {StandingsKept.EVERY_ROUND.value: "every round", StandingsKept.LATEST.value: "only the latest"}


def _left(payload: dict[str, object], why: str) -> str:
    """The log channel's line of an apply dropped: the channel is left as it stands, and *why*."""
    return (
        f"ℹ️ The standings channel of **{payload['division_name']}** was not changed to keep "
        f"{_WORDS[str(payload['kept'])]}: {why}."
    )


def standings_kept_apply_change(
    seasons: "SeasonService", modules: "ModuleService", drawing: "ImageDrawing | None" = None,
    driver_names_read: AwaitedHook | None = None,
) -> ChangeType:
    """`results.standings.kept_apply`: the bot's own change that posts a division's standings as
    the league's setting now asks, and takes down what it no longer keeps."""

    async def check(ctx: CheckContext) -> Verdict:
        payload = ctx.payload
        division_id = int(payload["division_id"])
        if not await modules.is_enabled(SWITCH_KEY):
            return Verdict.not_due(
                "results is off",
                line=_left(
                    payload, "the Results & Standings module was switched off, which takes its "
                    "posts down"
                ),
            )
        async with get_connection(ctx.db_path) as db:
            kept = await standings_kept_on(db)
        if kept.value != payload["kept"]:
            return Verdict.not_due(
                "setting changed",
                line=_left(payload, "the setting has changed since; the later change asked its own"),
            )
        season = await seasons.get_setup_or_active_season()
        if season is None:
            return Verdict.not_due(
                "no season", line=_left(payload, "there is no season in progress")
            )
        division = next(
            (each for each in await seasons.get_divisions(season.id) if each.id == division_id), None
        )
        if division is None:
            return Verdict.not_due(
                "no division", line=_left(payload, "the division is no longer in the season")
            )
        amendment = await open_amendment_in_division(ctx.db_path, division_id)
        if amendment is not None:
            return Verdict.not_due(
                "amendment open",
                line=_left(
                    payload,
                    f"round {amendment['round_number']} is being amended in "
                    f"<#{amendment['channel_id']}>, and the amendment's rebuild applies the "
                    "setting once it is approved; run `/results standings sync` once it ends if "
                    "it is not",
                ),
            )
        standings_channel = await held_channel(ctx.db_path, division_id, "standings_channel_id")
        if standings_channel is None:
            return Verdict.not_due(
                "no channel", line=_left(payload, "it has no standings channel")
            )
        async with get_connection(ctx.db_path) as db:
            raced = await final_round_on(db, division_id)
        if raced is None:
            return Verdict.not_due(
                "nothing raced", line=_left(payload, "no round of it has been raced yet")
            )
        refusal = await unusable_refusal(
            await league_guild(ctx.bot), standings_channel, (await channel_needs(drawing))["standings"],
            ChannelUse("standings", division.name),
        )
        if refusal is not None:
            return Verdict.refuse(refusal)
        return Verdict.go()

    async def plan_apply(ctx: StepContext) -> StepResult:
        payload = ctx.payload
        async with get_connection(ctx.db_path) as db:
            planned = await review_posting.plan_division_posts(
                db, int(payload["division_id"]), division_name=str(payload["division_name"]),
                standings_only=True,
            )
        return StepResult(result={"planned": len(planned)}, then=tuple(planned))

    async def describe_plan(ctx: StepContext) -> str:
        return f"finding the standings of {ctx.payload['division_name']} to post"

    async def close(_db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        left = review_posting.not_done(ctx)
        outcome = "Incomplete" if left else "Success"
        line = "\n".join((
            f"{ctx.named} | {ctx.what} | {outcome}",
            f"  division: {ctx.payload['division_name']}",
            f"  kept: {_WORDS[str(ctx.payload['kept'])]}",
            *(f"  {each}" for each in left),
        ))
        return StepResult(
            result={"closed": True}, lines=(review_posting.with_drawn_notices(ctx, line),)
        )

    async def describe_close(_ctx: StepContext) -> str:
        return "recording the change to the standings channel"

    def outcome(_ctx: OutcomeContext) -> str:
        return ""

    steps: dict[str, Step] = {
        **review_posting.posting_steps(drawing, driver_names_read),
        PLAN_APPLY: Step(PLAN_APPLY, StepKind.ACT, plan_apply, describe=describe_plan),
        CLOSE: Step(CLOSE, StepKind.SAVE, close, describe=describe_close),
    }
    return ChangeType(
        kind=KEPT_APPLY,
        opening=(PlannedStep(PLAN_APPLY), PlannedStep(CLOSE)),
        steps=steps,
        check=check,
        key=lambda payload: f"{KEPT_APPLY}:{payload['division_id']}:{payload['kept']}",
        doing=apply_what,
        outcome=outcome,
        repeatable=True,
    )


__all__ = ["CLOSE", "KEPT_APPLY", "PLAN_APPLY", "standings_kept_apply_change"]
