"""pack_service — ready the bot to serve its league from another Discord server.

**What is the league's travels; what is the server's stays behind.** A Discord user id is the
same on every server, so a driver's profile, accounts, history and portrait mean the same
thing on the next one, as do completed and cancelled seasons, which stay whole, their divisions,
rounds and results with the channel and role ids those rows carry (history, which nothing acts
on), the team list, the points configurations and every module setting that is not a channel
or a role. What is cleared is what the bot acts on and edits by: the claim and the four
settings, the league's two roles, the hub, the team roles and the signup channel, the record of
the messages the bot posted (those of past seasons' rows too), and the scheduled work that would
post into them.

**Each module clears its own rows.** The pack calls the bot's hook (*bot_packed*) on its one
connection, and signup, weather, attendance and results each clear what is theirs, in that order
(`__main__._sign_up_to_pack`). Signup hands back what the reply and the audit entry report: the
signup wizards it cleared and the signup channel's id as it stood. The pack itself clears
only core's own: the team roles, the review prompts, the server's roles, hub and claim, and the
divisions' lineup and calendar message ids, with the queued messages, which are the framework's
and cleared through it.

**The refusals are judged in one order, the queue's job first.** `refusal_in_hand` hands back the
one refusal that applies, and both `what_stops_a_pack` (read-only, for the command and the press)
and `pack` (in its transaction) take it from there, so no caller picks an order of its own. The
job comes first because a season whose ending is queued would otherwise be told to run a command
that the queue itself refuses until the job has finished.

**Refused while the league has a current season**: a season in any stage short of completed or
cancelled, which is read off the lifecycle `stage` rather than the coarser `status`. A current
season's divisions are built on this server's roles and channels, and a league does not pack up and
leave with one under way.

**Refused while the queue holds a job**: a change in the queue (`change_queue`) that has not
finished, queued, running or stopped on a failed job, would go on changing Discord on a server the
bot no longer serves. A pack does not drop it: it is refused, naming the job it would wait on, so
that the admin lets the queue empty, or presses Retry or Discard on a stopped job's notice, and
packs again. A pack therefore finds only finished changes, which are history and stay with their
jobs, and has none to delete. **One change is passed over: the open note of the pack's own
confirmation panel** (`passing_over`, the key it was asked under), while it is still queued. The
panel is posted before the press, so its note is in the queue by then, and a pack that refused it
would refuse itself. The pack drops that note in its transaction (`queue_records.drop_queued_on`),
and the panel asks no end note after a pack: nothing of the old server can run once the pack has
gone through. A note that has started, or stopped on a failure, holds the lane as any job does,
and so does the note of any other panel. **A failed edit of a post is not waited for**: it offers
Retry alone, so one stuck on a bug would keep the pack out for good. The pack ends it in its
transaction (`queue_records.end_failed_edits_on`), and loses nothing, as it forgets the post anyway.

**One transaction.** The checks and every write share one `BEGIN IMMEDIATE`, so a season or a
change set up between the checks and the release cannot be stranded on a server the bot has
left, nor go on changing a server it has. The audit entry shares it too: every pack that takes
effect is recorded, and a refused one records nothing.

**The framework's tables are reached through the framework.** The queue's job a pack would wait
on is read with `queue_records.pending_job_on`, the log lines still waiting for delivery are
cleared with `retry_service.clear_pending_on`, the confirmations left open with
`open_confirmations.clear_open_confirmations_on`, recording no lapse for them, the stop notices by
`queue_records.clear_stop_notices_on`, the marks of what is being ended by
`queue_records.clear_ending_marks_on`, the records of posts and timed steps by
`poster.clear_records`, and the audit entry is written by `audit_service.record_change_on`, each
on the pack's one connection and so in its one transaction. The pack holds no SQL of its own
against `queued_changes`, `queued_change_steps`, `pending_messages`, `open_confirmations`, `posts`,
`timed_steps` or `audit_entries`.

The Discord side is left as it is: the old server keeps the bot's messages and buttons, which
refuse from then on (see `leaguebot.framework.utils.league_server.LeagueView`). Pack touches only the database.
"""

from __future__ import annotations

import logging
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import LEAGUE_LANE
from leaguebot.core.models.season import SeasonStage
from leaguebot.framework.services.posting.open_confirmations import clear_open_confirmations_on
from leaguebot.framework.services.posting.poster import clear_records
from leaguebot.framework.services.posting.retry_service import clear_pending_on
from leaguebot.framework.services.queue.audit_service import record_change_on
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.framework.services.queue.queue_records import (
    clear_ending_marks_on,
    clear_stop_notices_on,
    drop_queued_on,
    end_failed_edits_on,
    pending_job_on,
)
from leaguebot.core.stores import division_store, league_store, season_store, team_store
from leaguebot.core.services.upkeep.in_memory_state import clear_in_memory_state
from leaguebot.framework.utils.hooks import AwaitedHook, Hook

if TYPE_CHECKING:
    from leaguebot.framework.services.jobs.scheduler import SchedulerService

log = logging.getLogger(__name__)

#: The stages that end a season. Any other stage — or none yet — is a current season.
_FINISHED_STAGES: tuple[str, ...] = (SeasonStage.COMPLETED.value, SeasonStage.CANCELLED.value)

#: What a module's part of the pack hands back, as a mapping, for the reply and the audit entry:
#: the number of signup wizards cleared, and the signup channel's id as it stood (None where the
#: league has none). A part that has neither hands back nothing.
CLEARED_WIZARDS = "wizards"
CLEARED_SIGNUP_CHANNEL_ID = "signup_channel_id"

#: What a part of the pack hands back, as a set of job ids, for the scheduled work the pack leaves
#: armed: a module's standing job from a setting the pack keeps (image's daily portrait refresh,
#: which does nothing while no server is claimed). The pack keeps the union of every part's set.
KEPT_JOB_IDS = "kept_job_ids"


class PackRefused(Exception):
    """The pack is refused, for one of two reasons the command words for the admin.

    The league has a current season: *season_number* and *stage* say which, the stage as the
    service parsed it where it read it (None for a season with no stage). Or the queue
    holds a job: *job_id* is the job the pack would wait on, *lane* the lane it is on, and
    *stopped* says it failed and holds that lane until Retry, Discard or a try of the bot's own
    clears it. The other pair is then None (or False).
    """

    def __init__(
        self,
        season_number: int | None = None,
        stage: SeasonStage | None = None,
        *,
        job_id: int | None = None,
        stopped: bool = False,
        lane: str = LEAGUE_LANE,
    ) -> None:
        self.season_number = season_number
        self.stage = stage
        self.job_id = job_id
        self.stopped = stopped
        self.lane = lane
        if job_id is not None:
            super().__init__(f"the queue holds job #{job_id}" + (" (stopped)" if stopped else ""))
        else:
            super().__init__(
                f"season {season_number} is current (stage {stage.value if stage else None})"
            )


@dataclass(frozen=True)
class PackResult:
    """What pack cleared, for the reply and the log."""

    team_roles: int
    wizards: int
    queued_messages: int
    scheduled_jobs: int


async def current_season(db) -> tuple[int, SeasonStage | None] | None:
    """The league's current season as (number, stage), or None where it has none.

    The stage is parsed here, where it is read, so that no caller parses a stored value: it is
    None for a season with no stage, which only a damaged database gives. A stored stage that is
    no stage fails here, as a fault.
    """
    placeholders = ",".join("?" for _ in _FINISHED_STAGES)
    cursor = await db.execute(
        f"SELECT season_number, stage FROM seasons "
        f"WHERE stage IS NULL OR stage NOT IN ({placeholders}) "
        f"ORDER BY id DESC LIMIT 1",
        _FINISHED_STAGES,
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    stage = row["stage"]
    return int(row["season_number"]), None if stage is None else SeasonStage(stage)


async def refusal_in_hand(db, *, passing_over: Collection[str] = ()) -> PackRefused | None:
    """The one refusal a pack meets on *db*, or None where nothing stops it.

    The job the pack would wait on is judged before the current season: with the season's own
    ending queued, the season's refusal would name a command the queue refuses until the job has
    finished. The one place the order is decided; `pack` raises what it hands back.
    """
    job = await pending_job_on(db, passing_over=passing_over)
    if job is not None:
        return PackRefused(job_id=job[0], stopped=job[1], lane=job[2])
    season = await current_season(db)
    if season is not None:
        return PackRefused(*season)
    return None


async def what_stops_a_pack(
    db_path: str, *, passing_over: Collection[str] = ()
) -> PackRefused | None:
    """The refusal a pack would meet, read-only, on a connection of its own, as `pack` would
    raise it, or None where nothing stops it: the job it would wait on, else the current season.

    `/bot pack` asks this before it writes its log line, which the pack would clear. The pack
    asks again inside its own transaction. *passing_over* is the key its own panel's open note
    was asked under, which holds nothing while still queued (`pending_job_on`).
    """
    async with get_connection(db_path) as db:
        return await refusal_in_hand(db, passing_over=passing_over)


#: The settings a league set that pack clears from `server_configs`, as the audit names them.
#: The hub's panel is left out: a message id is the bot's record of its own post.
_AUDITED_SETTINGS: tuple[str, ...] = (
    "server_id",
    "manager_role_id",
    "interaction_channel_id",
    "log_channel_id",
    "league_admin_role_id",
    "base_role_id",
    "driver_role_id",
    "hub_channel_id",
)


async def _cleared_configuration(db, signup_channel_id: int | None) -> dict[str, Any]:
    """The configuration pack is about to clear, for its audit entry.

    Every setting and role a league set upon this server: the four settings and the claim,
    the two league roles, the hub, the signup channel (*signup_channel_id*, as the signup module
    handed it back) and each team's role. The next server's `/bot init` is audited as replacing
    nothing, so this entry is the only place in the database the values survive.
    """
    cursor = await db.execute(f"SELECT {', '.join(_AUDITED_SETTINGS)} FROM server_configs")
    row = await cursor.fetchone()
    cleared: dict[str, Any] = {
        column: None if row is None else row[column] for column in _AUDITED_SETTINGS
    }
    cleared["signup_channel_id"] = signup_channel_id
    cursor = await db.execute(
        "SELECT team_name, role_id FROM team_role_configs ORDER BY team_name"
    )
    cleared["team_roles"] = {r["team_name"]: r["role_id"] for r in await cursor.fetchall()}
    return cleared


async def pack(
    db_path: str,
    scheduler_service: "SchedulerService",
    in_memory_state_cleared: Hook | None = None,
    queue: ChangeQueue | None = None,
    *,
    bot_packed: AwaitedHook,
    actor_id: int,
    actor_name: str,
    now: datetime,
    passing_over: Collection[str] = (),
) -> PackResult:
    """Clear everything tied to this server and free the claim. Raises `PackRefused`.

    The refusals, the queue's job before the season (`refusal_in_hand`), are judged in the
    transaction that clears the server, so that no change can start between the judging and the
    clear. *bot_packed* is the bot's hook for the modules' own clear, called once on the pack's
    connection, after the refusals and before the claim is released; the catch of `PackRefused`
    in `BotCog._pack`, the handler of the panel's press, holds that hook, which is harmless
    because `PackRefused` is raised by this module alone, so no hook's fault can be taken for
    it. A part hands back the ids of the scheduled jobs it keeps under `KEPT_JOB_IDS`; the pack
    clears every other scheduled job, and keeps the union of what the parts handed back.

    *in_memory_state_cleared*, the bot's hook for the clear, where given with *queue*, has its
    in-memory league state dropped too; the command passes both, the queue being handed on to
    the clear, and a test of the database alone need not. The two travel together: given one
    without the other, the memory is left alone. *actor_id* and *actor_name* are the member
    who packed, and have no default: nothing but a member's command packs the bot. *now* stamps
    the audit entry. *passing_over* is the key the pack's own panel's open note was asked under:
    where still queued it is dropped with the pack, and a refusal rolls the drop back.
    """
    async with get_connection(db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            refusal = await refusal_in_hand(db, passing_over=passing_over)
            if refusal is not None:
                raise refusal
            await drop_queued_on(db, passing_over)
            await end_failed_edits_on(db)

            # Each module clears its own rows, on this connection, in this transaction.
            handed_back: dict[str, Any] = {}
            kept_jobs: set[str] = set()
            for answer in await bot_packed.call(db):
                handed = dict(answer or {})
                kept_jobs |= set(handed.pop(KEPT_JOB_IDS, ()))
                handed_back.update(handed)
            wizards = int(handed_back.get(CLEARED_WIZARDS, 0))

            cleared = await _cleared_configuration(db, handed_back.get(CLEARED_SIGNUP_CHANNEL_ID))

            team_roles = await team_store.clear_roles(db)
            queued = await clear_pending_on(db)
            await clear_open_confirmations_on(db)
            await clear_stop_notices_on(db)
            await clear_ending_marks_on(db)
            await clear_records(db)
            await season_store.clear_questions(db)
            # No change is open (refused above, the panel's own note dropped and the failed edits
            # ended), so the queue holds only history, which stays.

            # The league's two roles are core's, but a role belongs to its server: the next server's
            # `/bot init` finds none, as it finds no team role.
            await league_store.clear_roles(db)
            # The hub is a channel of this server, and its panel a message in it. The
            # panel stays where it is, its buttons refused while no server is claimed.
            await league_store.clear_hub(db)

            # The message ids the bot keeps to edit its own posts.
            await division_store.forget_posts(db)

            await league_store.release_claim(db)

            await record_change_on(
                db, actor_id=actor_id, actor_name=actor_name, change_type="BOT_PACKED",
                old_value=cleared, new_value={**dict.fromkeys(cleared), "team_roles": {}},
                now=now,
            )
        except BaseException:
            await db.rollback()
            raise
        await db.commit()

    jobs = scheduler_service.cancel_all(keep=frozenset(kept_jobs))
    if in_memory_state_cleared is not None and queue is not None:
        clear_in_memory_state(in_memory_state_cleared, queue=queue)

    result = PackResult(
        team_roles=team_roles, wizards=wizards, queued_messages=queued, scheduled_jobs=jobs
    )
    log.info("Packed: %s", result)
    return result
