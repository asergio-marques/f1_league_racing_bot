"""The league's standings setting (#721): how many rounds' standings a channel keeps.

`standings_kept_on` reads it and `set_standings_kept_on` writes it, on a connection already open.
It is one setting for the league, not a season's, kept when results is switched off. A league
that never chose keeps every round's standings.

`results.setting.standings_kept` is `/results standings keep`: the payload names the value asked
for (`kept`, a `StandingsKept` value). Its check refuses only where the results module is off; it
has no season gate, so the setting may be changed any time results is on.

**A changed value changes the channels at once.** The setting's `After` step, `ask_apply`, asks the
bot's own change `results.standings.kept_apply` once for each division of the live season (set up,
being raced or pending completion) and none with no live season: a completed season is an archive
and is never changed. The step reads the server's seasons and may fail, and then no apply is asked:
the setting stays saved and the reply says what was not done, a setting never stopping the queue.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from leaguebot.framework.models.change import (
    AuditRecord,
    FollowOn,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.framework.services.queue.change_types import CheckContext, Step, StepContext
from leaguebot.framework.services.queue.setting_change import SAVE, After, Saved, Setting
from leaguebot.framework.utils.log_lines import replaced
from leaguebot.results.models.standings_kept import StandingsKept
from leaguebot.results.models.switch import SWITCH_KEY

if TYPE_CHECKING:
    import aiosqlite

    from leaguebot.core.services.seasons.season_service import SeasonService
    from leaguebot.framework.services.switches.module_service import ModuleService

STANDINGS_KEPT = "results.setting.standings_kept"
#: The bot's own change that puts one division's standings channel right once the setting is
#: switched (`standings_kept_apply`); held here so that the setting asks it without importing it.
KEPT_APPLY = "results.standings.kept_apply"
ASK_APPLY = "ask_apply"

#: The refusal where results is off, worded as the points settings' own (`points_settings.MODULE_OFF`)
#: and held here rather than imported: the review posting reads this module's `standings_kept_on`,
#: and importing the points settings from here would close a cycle through the channel settings.
MODULE_OFF = "\u274c The Results & Standings module is not enabled on this server."

#: How a value reads in a reply and in an acknowledgement.
_REPLY_WORDS = {StandingsKept.EVERY_ROUND: "every round's", StandingsKept.LATEST: "only the latest"}
#: How a value reads in a log line: the setting's own line and each division's apply alike.
LOG_WORDS = {StandingsKept.EVERY_ROUND.value: "every round", StandingsKept.LATEST.value: "only the latest"}


def apply_what(payload: dict[str, Any]) -> str:
    """What the apply of *payload* is called in the log: the division whose channel it puts right."""
    return f"putting {payload['division_name']}'s standings channel right"


async def standings_kept_on(db: "aiosqlite.Connection") -> StandingsKept:
    """What the league's standings channels keep, read on *db*; no row reads as every round."""
    cursor = await db.execute("SELECT standings_kept FROM results_module_config WHERE id = 1")
    row = await cursor.fetchone()
    if row is None or row[0] is None:
        return StandingsKept.EVERY_ROUND
    return StandingsKept(row[0])


async def set_standings_kept_on(db: "aiosqlite.Connection", kept: StandingsKept) -> Saved:
    """Set what the standings channels keep, on *db*, committing nothing.

    A value already held writes nothing and comes back unchanged. Otherwise the row is upserted
    (it is made, results off, if there is none) and one `STANDINGS_KEPT_SET` entry records the
    value from its old to its new. The new value is in the result as `kept`, and the one it replaced,
    where it changed, as `was`.
    """
    current = await standings_kept_on(db)
    if current is kept:
        return Saved(changed=False, result={"kept": kept.value})
    await db.execute(
        """
        INSERT INTO results_module_config (id, standings_kept) VALUES (1, ?)
        ON CONFLICT (id) DO UPDATE SET standings_kept = excluded.standings_kept
        """,
        (kept.value,),
    )
    return Saved(
        changed=True,
        audits=(
            AuditRecord(
                "STANDINGS_KEPT_SET",
                {"standings_kept": current.value},
                {"standings_kept": kept.value},
            ),
        ),
        result={"kept": kept.value, "was": current.value},
    )


def _kept(payload: dict[str, Any]) -> StandingsKept:
    return StandingsKept(payload["kept"])


def _standings_kept(modules: "ModuleService", seasons: "SeasonService") -> Setting:
    """`/results standings keep`: whether the standings channels keep every round or the latest.

    A value already held changes nothing and says so. The check refuses only where results is off:
    the setting is the league's, so no season gates it. A changed value asks each division of the
    live season's standings channel to be put right (`ask_apply`).
    """

    async def check(_ctx: CheckContext) -> Verdict:
        if not await modules.is_enabled(SWITCH_KEY):
            return Verdict.refuse(MODULE_OFF)
        return Verdict.go()

    async def save(db: "aiosqlite.Connection", payload: dict[str, Any]) -> Saved:
        saved = await set_standings_kept_on(db, _kept(payload))
        line = f"standings kept: {LOG_WORDS[_kept(payload).value]}"
        if saved.changed:
            line = replaced(line, LOG_WORDS[saved.result["was"]])
        return dataclasses.replace(
            saved,
            details=(line,),
            then=(PlannedStep(ASK_APPLY),) if saved.changed else (),
        )

    def reply(payload: dict[str, Any], results: Mapping[str, dict[str, Any]]) -> str:
        words = _REPLY_WORDS[_kept(payload)]
        if not results[SAVE]["changed"]:
            return (
                f"\u2139\ufe0f Nothing changed: the standings channels already keep "
                f"**{words}** standings."
            )
        said = f"\u2705 The standings channels now keep **{words}** standings."
        if results.get(ASK_APPLY, {}).get("asking"):
            said += " Each division's standings channel is being changed to match."
        return said

    async def ask_apply(ctx: StepContext) -> StepResult:
        season = await seasons.get_setup_or_active_season()
        if season is None:
            return StepResult(result={"asking": False})
        follow_ons = []
        for division in await seasons.get_divisions(season.id):
            apply = {
                "division_id": division.id, "division_name": division.name,
                "kept": _kept(ctx.payload).value,
            }
            follow_ons.append(FollowOn(KEPT_APPLY, apply, apply_what(apply)))
        return StepResult(result={"asking": bool(follow_ons)}, follow_ons=tuple(follow_ons))

    def apply_fault_reply(_payload: dict[str, Any], reply: str) -> str:
        # The step reads the server's seasons before it asks, so it can fail, and then no apply is
        # asked: the reply says what was not done and the commands that do it.
        return (
            f"{reply} The standings channels were not changed: run `/results standings sync`, or "
            "where the season is pending completion amend a round again with "
            "`/results rounds amend`."
        )

    return Setting(
        kind=STANDINGS_KEPT,
        command=lambda _payload: "/results standings keep",
        doing=lambda payload: (
            f"Setting the standings channels to keep **{_REPLY_WORDS[_kept(payload)]}** standings"
        ),
        check=check,
        save=save,
        reply=reply,
        writes=("results_module_config",),
        after={ASK_APPLY: After(Step(ASK_APPLY, StepKind.ACT, ask_apply), apply_fault_reply)},
    )


def standings_settings(
    *, modules: "ModuleService", seasons: "SeasonService"
) -> tuple[Setting, ...]:
    """The standings settings: the module's switch and the live season are read through the
    services handed in."""
    return (_standings_kept(modules, seasons),)
