"""The test roster's four commands on the change queue: `core.test_roster_add`,
`core.test_roster_add_bulk`, `core.test_roster_remove` and `core.test_roster_clear`.

Each is a change type of its own on the league lane, registered by the builder, judged without a
write at the ask and again as the change starts, and one SAVE of its rows and its audit entries on
the connection the queue hands it. A fault in a save stops the lane, and the discard reply says
nothing was changed. What the add-bulk, remove and clear kinds judge and write is in their
factories' docstrings; what follows is `core.test_roster_add`'s.

`/test-mode roster add` is **a change carrying the fake driver's name**, and nothing more: the
driver is created at Not Signed Up with no seat and no nationality, its ID allocated by the bot,
stepping past any ID that holds a signup.
Its division, team and seat are decided as any driver's, by `/driver assign` once its signup is
approved, and its nationality is the one that approval gives it.

**The refusals are the check's**, judged at the ask and again as the change starts, in the league's
log channel either time, in the words the command has always used: test mode not on, and what
creating the driver is refused for (`judge_add_on`): the name and no live season. The ID given out
holds no signup, which the `signed_up_read` hook, handed to the change type, answers. The save
judges once more on its own connection, ending the change in the same words where one has come up
since, changing nothing and not stopping the lane.

**One SAVE** creates the driver (`seat_on`) and writes the `TEST_DRIVER_ADDED` audit entry, which
records the driver and its ID, and the log line, stamped by the queue's clock. The synthetic id is
allocated inside the save, so two drivers never share one.

**A fault in the save stops the lane**, as a failed job does, for the reason `/division delete`'s
does: a league admin exists to discard the job and clear the stop, and nothing is saved. The reply
once it is discarded says nobody was added.
"""

from __future__ import annotations

import json
from enum import Enum
from typing import Any

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    AuditRecord,
    LEAGUE_LANE,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.core.services.rounds.round_add_changes import saved_result
from leaguebot.core.services.drivers.driver_service import SIGNUP_IN_PROGRESS
from leaguebot.core.services.test_mode.test_mode_service import NOT_IN_TEST_MODE
from leaguebot.core.services.test_mode.test_roster_service import (
    AddPlan,
    BulkPlan,
    FakeDriver,
    delete_test_drivers_on,
    fake_drivers_in_division_on,
    find_test_driver_on,
    judge_add_on,
    judge_bulk_on,
    locate_division_on,
    seat_bulk_on,
    seat_on,
    signed_up_among,
)
from leaguebot.framework.services.switches.module_service import ModuleService
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.framework.utils.log_lines import refusal_line, reply_reason
from leaguebot.framework.utils.member_names import member_named
from leaguebot.core.utils.roster_import import ParsedDriver, format_roster_errors

TEST_ROSTER_ADD = "core.test_roster_add"
TEST_ROSTER_ADD_BULK = "core.test_roster_add_bulk"
TEST_ROSTER_REMOVE = "core.test_roster_remove"
TEST_ROSTER_CLEAR = "core.test_roster_clear"

#: The name of the step that creates the driver and writes its audit entry and its line.
SAVE = "save"

#: `/test-mode roster add` as the line names it.
ADD_COMMAND = "/test-mode roster add"


class KeptReason(Enum):
    """Why a fake driver is kept, in the order the reasons are told: the most final first."""

    RACED = "raced"
    FORMER_DRIVER = "former driver"
    CONFIRMED_SEAT = "confirmed seat"


#: What `roster remove` answers a fake driver who has signed up, ahead of every other reason, a
#: signup once made being kept for good.
SIGNED_UP_REMOVAL = (
    "⛔ **{driver_name}** has signed up, and a fake driver who has signed up is never "
    "removed."
)

#: What `roster remove` answers a fake driver part way through a signup.
SIGNUP_UNDER_WAY = (
    "⛔ **{driver_name}** has a signup in progress. Finish it — approve or reject it — or cancel "
    "it first."
)

#: What `roster remove` answers a fake driver kept for the reason that holds, the most final one.
#: Only a confirmed seat is undone by `/driver sack`, so only its text says to run it.
KEPT_REMOVAL = {
    KeptReason.RACED: (
        "⛔ **{driver_name}** has raced, and a fake driver who has raced is never removed."
    ),
    KeptReason.FORMER_DRIVER: (
        "⛔ **{driver_name}** carries the former-driver flag, and a fake driver who carries it is "
        "never removed."
    ),
    KeptReason.CONFIRMED_SEAT: (
        "⛔ **{driver_name}** holds a confirmed seat. Run `/driver sack` first."
    ),
}

#: What `roster clear` answers a division holding fake drivers kept for each reason, one sentence
#: per reason in the order of `KeptReason`, each driver named in the sentence of the reason that
#: holds of it alone.
KEPT_CLEARING = {
    KeptReason.RACED: (
        "⛔ **{division}** holds fake drivers who have raced: {names}. A fake driver who has "
        "raced is never removed."
    ),
    KeptReason.FORMER_DRIVER: (
        "⛔ **{division}** holds fake drivers who carry the former-driver flag: {names}. A fake "
        "driver who carries it is never removed."
    ),
    KeptReason.CONFIRMED_SEAT: (
        "⛔ **{division}** holds fake drivers in a confirmed seat: {names}. "
        "Run `/driver sack` first."
    ),
}

#: What `roster clear` answers, first and in a sentence of its own, a division holding fake drivers
#: who have signed up; the sentences of those kept for each other reason follow it.
SIGNED_UP_CLEARING = (
    "⛔ **{division}** holds fake drivers who have signed up: {names}. A fake driver who has "
    "signed up is never removed."
)

#: `/test-mode roster add-bulk` as the line names it.
ADD_BULK_COMMAND = "/test-mode roster add-bulk"

#: The reply once a league admin has discarded the stopped save of a roster: nobody was added.
ROSTER_NOT_ADDED = (
    "Nothing was added: no test driver was created. Run `/test-mode roster add-bulk` again."
)

#: The reply to a roster whose every driver the server already holds: nothing was created.
ROSTER_ALL_HELD = "ℹ️ Nothing changed: every driver of the roster is already on this server."

#: `/test-mode roster remove` as the line names it.
REMOVE_COMMAND = "/test-mode roster remove"

#: The reply once a league admin has discarded the stopped save: nobody was removed. The first form
#: names the division the driver is seated in, the second serves a driver who holds no seat.
NOBODY_REMOVED = (
    "Nothing was removed: **{driver_name}** is still seated in **{division}**. "
    "Run `/test-mode roster remove` again."
)
NOBODY_REMOVED_UNSEATED = (
    "Nothing was removed: **{driver_name}** is still on the server. "
    "Run `/test-mode roster remove` again."
)

#: `/test-mode roster clear` as the line names it.
CLEAR_COMMAND = "/test-mode roster clear"

#: The reply once a league admin has discarded the stopped save: nobody was removed.
NOBODY_CLEARED = (
    "Nothing was removed: the fake drivers in **{division}** are still seated. "
    "Run `/test-mode roster clear` again."
)

#: The reply once a league admin has discarded the stopped save: nobody was added.
NOBODY_ADDED = (
    "Nothing was added: **{driver_name}** was not created. Run `/test-mode roster add` again."
)


async def standing_refusal_on(db: aiosqlite.Connection) -> str | None:
    """What a roster command is refused for before it looks at what it names, in its words: test mode
    not on. The roster changes in any stage of the season while it is."""
    cursor = await db.execute("SELECT test_mode_active FROM server_configs")
    config = await cursor.fetchone()
    if config is None or not config["test_mode_active"]:
        return NOT_IN_TEST_MODE
    return None


async def why_kept_on(
    db: aiosqlite.Connection, driver: FakeDriver, divisions_raced_read: AwaitedHook
) -> KeptReason | None:
    """Why the fake driver is never removed, or `None` where it may be. The reasons are tried in
    the order of `KeptReason`, and **the first that holds is the one returned**, so that the most
    final wins and `/driver sack` is advised only where it frees the driver: it frees a confirmed
    seat and nothing else. Raced: a module asked through *divisions_raced_read* holds a record of
    them in some division. Former driver: the flag is set, which counts as having raced and may be
    set by hand. Confirmed seat: they hold a committed placement now. A membership row a
    confirmed placement once left is no reason: a driver `/driver sack` freed without their racing
    is removable. A placement of a finished season is that season's record, not a seat held now,
    so a fake driver kept from one is judged by the live season's placements alone."""
    if any(await divisions_raced_read.call(db, [driver.discord_user_id])):
        return KeptReason.RACED
    if driver.former_driver:
        return KeptReason.FORMER_DRIVER
    cursor = await db.execute(
        "SELECT 1 FROM driver_season_assignments WHERE driver_profile_id = ? AND committed = 1 "
        "AND season_id IN (SELECT id FROM seasons WHERE status IN ('ACTIVE', 'SETUP'))",
        (driver.profile_id,),
    )
    if await cursor.fetchone() is not None:
        return KeptReason.CONFIRMED_SEAT
    return None


def test_roster_add_change(*, signed_up_read: AwaitedHook) -> ChangeType:
    """The `core.test_roster_add` change type, for the builder to register: *signed_up_read* is the
    hook signup signs up to so that the ID given out holds no signup."""

    async def judge(db: aiosqlite.Connection, payload: dict[str, Any]) -> AddPlan | str:
        """The plan to create the driver, or the reply refusing it."""
        refusal = await standing_refusal_on(db)
        if refusal is not None:
            return refusal
        judged = await judge_add_on(db, str(payload["driver_name"]), signed_up_read)
        return f"⛔ {judged}" if isinstance(judged, str) else judged

    async def check(ctx: CheckContext) -> Verdict:
        """The refusals, in the order they come, each read from the database."""
        async with get_connection(ctx.db_path) as db:
            judged = await judge(db, ctx.payload)
        return Verdict.refuse(judged) if isinstance(judged, str) else Verdict.go()

    async def save(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Create the driver, and write the audit entry and the line."""
        judged = await judge(db, ctx.payload)
        if isinstance(judged, str):
            return StepResult(
                result={"refused": judged},
                lines=(refusal_line(ctx.named, ctx.what, reply_reason(judged)),),
            )
        created = await seat_on(db, judged)
        new = {"driver": created["display_name"], "user_id": str(created["discord_user_id"])}
        line = (
            f"{ctx.named} | {ADD_COMMAND} | Success\n"
            f"  driver: {created['display_name']}"
        )
        return StepResult(
            result={"saved": True, **new},
            audits=(AuditRecord("TEST_DRIVER_ADDED", dict.fromkeys(new), new),),
            lines=(line,),
        )

    def doing(payload: dict[str, Any]) -> str:
        return f"Adding fake driver **{payload['driver_name']}**"

    def outcome(ctx: OutcomeContext) -> str:
        saved = saved_result(ctx)
        if saved.get("refused"):
            return str(saved["refused"])
        if not saved.get("saved"):
            return NOBODY_ADDED.format(**ctx.payload)
        return (
            f"✅ Added fake driver **{saved['driver']}**.\n"
            f"Mention string (copy-paste into results): `<@{saved['user_id']}>`"
        )

    return ChangeType(
        kind=TEST_ROSTER_ADD,
        opening=(PlannedStep(SAVE),),
        steps={SAVE: Step(SAVE, StepKind.SAVE, save)},
        check=check,
        key=lambda payload: f"{TEST_ROSTER_ADD}|{json.dumps(str(payload['driver_name']))}",
        doing=doing,
        outcome=outcome,
        lane=lambda _payload: LEAGUE_LANE,
    )


# ─── /test-mode roster add-bulk ───────────────────────────────────────────────


def bulk_payload(drivers: list[ParsedDriver]) -> dict[str, Any]:
    """The request the import form makes: every driver the file names, as the file names them."""
    return {
        "drivers": [
            {
                "line": driver.line,
                "discord_user_id": driver.discord_user_id,
                "driver_name": driver.driver_name,
            }
            for driver in drivers
        ]
    }


def _drivers_of(payload: dict[str, Any]) -> list[ParsedDriver]:
    return [ParsedDriver(**driver) for driver in payload["drivers"]]


def test_roster_add_bulk_change(
    *, signed_up_read: AwaitedHook, modules: ModuleService
) -> ChangeType:
    """The `core.test_roster_add_bulk` change type, for the builder to register: *signed_up_read* is
    the hook signup signs up to so that an ID holding a signup is refused, and *modules* the
    league's modules, asked whether signup is on to word the refusal of a held driver past Not
    Signed Up.

    **The refusals are the check's**, judged at the ask and again as the change starts: test mode
    not on, and every fault the database shows in the roster (`judge_bulk_on`), listed together as
    the form has always listed them. A fault the file shows on its own is refused by the form,
    before the ask. **One SAVE** judges once more on its own connection, creates every driver the
    server does not already hold (`seat_bulk_on`) and writes a `TEST_DRIVER_ADDED` audit entry for
    each created, in the file's order, and the line, which counts the drivers already held beside
    those added where there are any. A roster whose every driver is held writes nothing and no audit
    entry, and is answered "Nothing changed". A fault in the save stops the lane, as in
    `/test-mode roster add`.
    """

    async def judge(db: aiosqlite.Connection, payload: dict[str, Any]) -> BulkPlan | str:
        """The plan to create the roster, or the reply refusing it."""
        refusal = await standing_refusal_on(db)
        if refusal is not None:
            return refusal
        judged = await judge_bulk_on(db, _drivers_of(payload), signed_up_read, modules)
        return format_roster_errors(judged) if isinstance(judged, list) else judged

    async def check(ctx: CheckContext) -> Verdict:
        """The refusals, in the order they come, each read from the database."""
        async with get_connection(ctx.db_path) as db:
            judged = await judge(db, ctx.payload)
        return Verdict.refuse(judged) if isinstance(judged, str) else Verdict.go()

    async def save(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Create every driver, and write the audit entries and the line."""
        judged = await judge(db, ctx.payload)
        if isinstance(judged, str):
            return StepResult(
                result={"refused": judged},
                lines=(refusal_line(ctx.named, ctx.what, reply_reason(judged)),),
            )
        created = await seat_bulk_on(db, judged)
        held = len(judged.held)
        if not created:
            return StepResult(
                result={"saved": True, "added": 0, "held": held},
                lines=(f"{ctx.named} | {ADD_BULK_COMMAND} | Nothing changed",),
            )
        audits = []
        for driver in judged.created:
            new = {"driver": driver.driver_name, "user_id": str(driver.discord_user_id)}
            audits.append(AuditRecord("TEST_DRIVER_ADDED", dict.fromkeys(new), new))
        line = (
            f"{ctx.named} | {ADD_BULK_COMMAND} | Success\n"
            f"  drivers added: {created}"
            + (f"\n  drivers already on the server: {held}" if held else "")
        )
        return StepResult(
            result={"saved": True, "added": created, "held": held},
            audits=tuple(audits),
            lines=(line,),
        )

    def doing(payload: dict[str, Any]) -> str:
        count = len(payload["drivers"])
        return f"Adding {count} test driver{'' if count == 1 else 's'}"

    def outcome(ctx: OutcomeContext) -> str:
        saved = saved_result(ctx)
        if saved.get("refused"):
            return str(saved["refused"])
        if not saved.get("saved"):
            return ROSTER_NOT_ADDED
        held = saved["held"]
        if not saved["added"]:
            return ROSTER_ALL_HELD
        already = (
            "" if not held else
            " **1** was already on this server and is left as it is." if held == 1 else
            f" **{held}** were already on this server and are left as they are."
        )
        return (
            f"✅ Added **{saved['added']}** test driver(s).{already}\n"
            f"`/test-mode roster list` shows them with the mentions result submission wants."
        )

    return ChangeType(
        kind=TEST_ROSTER_ADD_BULK,
        opening=(PlannedStep(SAVE),),
        steps={SAVE: Step(SAVE, StepKind.SAVE, save)},
        check=check,
        key=lambda payload: f"{TEST_ROSTER_ADD_BULK}|{json.dumps(payload['drivers'])}",
        doing=doing,
        outcome=outcome,
        lane=lambda _payload: LEAGUE_LANE,
    )


# ─── /test-mode roster remove ─────────────────────────────────────────────────


def _removed_entry(found: FakeDriver) -> dict[str, Any]:
    """What the audit entry of a fake driver's removal records of them, as it stood."""
    return {
        "driver": found.display_name,
        "user_id": found.discord_user_id,
        "team": found.team_name,
        "division": found.division_name,
    }


def test_roster_remove_change(
    *,
    profiles_deleted: AwaitedHook,
    divisions_raced_read: AwaitedHook,
    signed_up_read: AwaitedHook,
) -> ChangeType:
    """The `core.test_roster_remove` change type, for the builder to register: *profiles_deleted*
    is the hook each module signs up to so that it deletes its own rows of the drivers deleted,
    *divisions_raced_read* the one results signs up to so that a driver who has raced is known, and
    *signed_up_read* the one signup signs up to so that a driver who has signed up is known.

    A change type of its own on the league lane, **carrying the synthetic id typed** (`user_id`),
    which the form of the command has read as a number. The ask reads the driver's name and
    division into the payload (`fill`), for the reply of a save a league admin discarded.

    **The refusals are the check's**, judged at the ask and again as the change starts: test mode
    not on, no fake driver holding the id (a real driver's id is one), a driver who has signed up
    (never removed, whatever else holds of them, so said first), a signup in progress
    (finish it, or cancel it, first), and a driver kept for the most final reason that holds: it
    has raced, carries the former-driver flag or holds a confirmed seat, which alone
    `/driver sack` undoes first. **One SAVE** judges once more on its own connection, deletes the driver, keeping
    their history, and writes the `TEST_DRIVER_REMOVED` audit entry, on the division they were
    seated in, and the line; a driver who holds no seat has no team, which the reply, the line and
    the entry then leave out. A fault in the save stops the lane.
    """

    async def judge(db: aiosqlite.Connection, payload: dict[str, Any]) -> FakeDriver | str:
        refusal = await standing_refusal_on(db)
        if refusal is not None:
            return refusal
        found = await find_test_driver_on(db, int(payload["user_id"]))
        if isinstance(found, str):
            return f"⛔ {found}"
        if await signed_up_among(db, signed_up_read, [found.discord_user_id]):
            return SIGNED_UP_REMOVAL.format(driver_name=found.display_name)
        if found.state in SIGNUP_IN_PROGRESS:
            return SIGNUP_UNDER_WAY.format(driver_name=found.display_name)
        kept = await why_kept_on(db, found, divisions_raced_read)
        if kept is not None:
            return KEPT_REMOVAL[kept].format(driver_name=found.display_name)
        return found

    async def fill(ctx: CheckContext) -> None:
        async with get_connection(ctx.db_path) as db:
            found = await judge(db, ctx.payload)
        if not isinstance(found, str):
            ctx.payload["driver_name"] = found.display_name
            ctx.payload["division"] = found.division_name

    async def check(ctx: CheckContext) -> Verdict:
        async with get_connection(ctx.db_path) as db:
            found = await judge(db, ctx.payload)
        return Verdict.refuse(found) if isinstance(found, str) else Verdict.go()

    async def save(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Delete the driver, and write the audit entry and the line."""
        found = await judge(db, ctx.payload)
        if isinstance(found, str):
            return StepResult(
                result={"refused": found},
                lines=(refusal_line(ctx.named, ctx.what, reply_reason(found)),),
            )
        await delete_test_drivers_on(db, [found.profile_id], profiles_deleted=profiles_deleted)
        old = _removed_entry(found)
        team_line = f"\n  team: {found.team_name}" if found.team_name else ""
        line = (
            f"{ctx.named} | {REMOVE_COMMAND} | Success\n"
            f"  driver: {member_named(found.display_name, int(found.discord_user_id))}"
            f"{team_line}"
        )
        return StepResult(
            result={"saved": True, "driver": found.display_name, "team": found.team_name},
            audits=(
                AuditRecord(
                    "TEST_DRIVER_REMOVED", old, dict.fromkeys(old), division_id=found.division_id
                ),
            ),
            lines=(line,),
        )

    def doing(payload: dict[str, Any]) -> str:
        return f"Removing fake driver **{payload.get('driver_name') or payload['user_id']}**"

    def outcome(ctx: OutcomeContext) -> str:
        saved = saved_result(ctx)
        if saved.get("refused"):
            return str(saved["refused"])
        if not saved.get("saved"):
            driver_name = ctx.payload.get("driver_name") or ctx.payload["user_id"]
            division = ctx.payload.get("division")
            if not division:
                return NOBODY_REMOVED_UNSEATED.format(driver_name=driver_name)
            return NOBODY_REMOVED.format(driver_name=driver_name, division=division)
        if not saved["team"]:
            return f"✅ Removed fake driver **{saved['driver']}**."
        return f"✅ Removed fake driver **{saved['driver']}** from **{saved['team']}**."

    return ChangeType(
        kind=TEST_ROSTER_REMOVE,
        opening=(PlannedStep(SAVE),),
        steps={SAVE: Step(SAVE, StepKind.SAVE, save)},
        check=check,
        key=lambda payload: f"{TEST_ROSTER_REMOVE}|{payload['user_id']}",
        doing=doing,
        outcome=outcome,
        fill=fill,
        lane=lambda _payload: LEAGUE_LANE,
    )


# ─── /test-mode roster clear ──────────────────────────────────────────────────


def test_roster_clear_change(
    *,
    profiles_deleted: AwaitedHook,
    divisions_raced_read: AwaitedHook,
    signed_up_read: AwaitedHook,
) -> ChangeType:
    """The `core.test_roster_clear` change type, for the builder to register: *profiles_deleted*
    is the hook each module signs up to so that it deletes its own rows of the drivers deleted,
    *divisions_raced_read* the one results signs up to so that a driver who has raced is known, and
    *signed_up_read* the one signup signs up to so that a driver who has signed up is known.

    A change type of its own on the league lane, **carrying the division as typed**.

    **The refusals are the check's**, judged at the ask and again as the change starts: test mode
    not on, no such division in the live season, and a fake driver in it who has signed up (never
    removed, so named first, in a sentence of its own) or is kept for another reason, which
    refuses the whole division. The others follow in one sentence per reason, in `KeptReason`'s
    order (raced, former-driver flag, confirmed seat), each driver named once, under the first
    reason that holds of it; only the confirmed-seat sentence advises `/driver sack`. **One SAVE**
    judges once more on its own connection, deletes every fake driver seated in the division,
    keeping their history, and writes a `TEST_DRIVER_REMOVED` audit entry for each, in the order
    they were created, and the line. A division holding no fake driver is an ordinary answer: it
    is said, and the line says nothing changed, with no audit entry. A fault in the save stops
    the lane.
    """

    async def judge(
        db: aiosqlite.Connection, payload: dict[str, Any]
    ) -> tuple[int, list[FakeDriver]] | str:
        """The division's id and the fake drivers seated in it, or the reply refusing the clear."""
        refusal = await standing_refusal_on(db)
        if refusal is not None:
            return refusal
        located = await locate_division_on(db, str(payload["division"]))
        if isinstance(located, str):
            return f"⛔ {located}"
        division_id, division_name = located
        drivers = await fake_drivers_in_division_on(db, division_id)
        signed_up = await signed_up_among(
            db, signed_up_read, [str(driver.discord_user_id) for driver in drivers]
        )
        signed_up_names = [d for d in drivers if str(d.discord_user_id) in signed_up]
        kept: dict[KeptReason, list[FakeDriver]] = {reason: [] for reason in KeptReason}
        for driver in drivers:
            if str(driver.discord_user_id) in signed_up:
                continue
            reason = await why_kept_on(db, driver, divisions_raced_read)
            if reason is not None:
                kept[reason].append(driver)
        if signed_up_names or any(kept.values()):
            sentences = []
            if signed_up_names:
                sentences.append(
                    SIGNED_UP_CLEARING.format(
                        division=division_name,
                        names=", ".join(f"**{d.display_name}**" for d in signed_up_names),
                    )
                )
            for reason, held in kept.items():
                if held:
                    sentence = KEPT_CLEARING[reason].format(
                        division=division_name,
                        names=", ".join(f"**{driver.display_name}**" for driver in held),
                    )
                    sentences.append(sentence[2:] if sentences else sentence)
            return " ".join(sentences)
        return division_id, drivers

    async def check(ctx: CheckContext) -> Verdict:
        async with get_connection(ctx.db_path) as db:
            judged = await judge(db, ctx.payload)
        return Verdict.refuse(judged) if isinstance(judged, str) else Verdict.go()

    async def save(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Delete the drivers, and write the audit entries and the line."""
        judged = await judge(db, ctx.payload)
        if isinstance(judged, str):
            return StepResult(
                result={"refused": judged},
                lines=(refusal_line(ctx.named, ctx.what, reply_reason(judged)),),
            )
        _division_id, drivers = judged
        division = str(ctx.payload["division"])
        if not drivers:
            line = (
                f"{ctx.named} | {CLEAR_COMMAND} | Nothing changed\n"
                f"  division: {division}\n"
                "  reason: no fake drivers to remove"
            )
            return StepResult(result={"saved": True, "removed": 0}, lines=(line,))
        await delete_test_drivers_on(
            db, [driver.profile_id for driver in drivers], profiles_deleted=profiles_deleted
        )
        removed = len(drivers)
        audits = []
        for driver in drivers:
            old = _removed_entry(driver)
            audits.append(
                AuditRecord(
                    "TEST_DRIVER_REMOVED", old, dict.fromkeys(old), division_id=driver.division_id
                )
            )
        line = (
            f"{ctx.named} | {CLEAR_COMMAND} | Success\n"
            f"  division: {division}\n"
            f"  drivers removed: {removed}"
        )
        return StepResult(
            result={"saved": True, "removed": removed}, audits=tuple(audits), lines=(line,)
        )

    def doing(payload: dict[str, Any]) -> str:
        return f"Clearing the fake drivers from **{payload['division']}**"

    def outcome(ctx: OutcomeContext) -> str:
        saved = saved_result(ctx)
        division = ctx.payload["division"]
        if saved.get("refused"):
            return str(saved["refused"])
        if not saved.get("saved"):
            return NOBODY_CLEARED.format(division=division)
        if not saved["removed"]:
            return f"ℹ️ No fake drivers found in **{division}**."
        return f"✅ Removed **{saved['removed']}** fake driver(s) from **{division}**."

    return ChangeType(
        kind=TEST_ROSTER_CLEAR,
        opening=(PlannedStep(SAVE),),
        steps={SAVE: Step(SAVE, StepKind.SAVE, save)},
        check=check,
        key=lambda payload: f"{TEST_ROSTER_CLEAR}|{json.dumps(payload['division'])}",
        doing=doing,
        outcome=outcome,
        lane=lambda _payload: LEAGUE_LANE,
    )


__all__ = [
    "TEST_ROSTER_ADD",
    "TEST_ROSTER_ADD_BULK",
    "TEST_ROSTER_CLEAR",
    "TEST_ROSTER_REMOVE",
    "bulk_payload",
    "standing_refusal_on",
    "test_roster_add_bulk_change",
    "test_roster_add_change",
    "test_roster_clear_change",
    "test_roster_remove_change",
]
