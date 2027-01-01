"""`/bot pack` — what travels with the league, and what stays with the server (issue #247).

A Discord user id means the same on every server; a channel, role or message id does not.
Pack keeps the first kind and clears the second, and is refused while the league has a
current season in any stage short of completed or cancelled, or while the change queue holds a
job (#439). Each module clears its own rows through the bot's hook for the pack (#283), which every
test hands as the builder makes it.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.core.models.season import SeasonStage
from leaguebot.core.services.upkeep.pack_service import PackRefused, pack
from tests.support.pack_hook import pack_hook
from tests.support.review_prompts import store_review_prompt
from tests.support.weather_posts import DRAW, FORECAST, phase_subject

SERVER = 4242

#: The member who packs. Nothing but a member's command packs the bot, so it is required.
ACTOR = {"actor_id": 7, "actor_name": "admin"}

#: The time the command hands the pack, well before the host's clock, so that a stamp read from the
#: host shows.
NOW = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)


def _scheduler() -> MagicMock:
    scheduler = MagicMock()
    scheduler.cancel_all.return_value = 3
    return scheduler


async def _seed(db_path: str, *, stage: str = "COMPLETED", test_mode: int = 0) -> None:
    """A league with one past season and one of everything pack keeps or clears."""
    status = {
        "COMPLETED": "COMPLETED", "CANCELLED": "CANCELLED",
        "CONFIGURATION": "SETUP", "WAITING": "SETUP", "SIGNUPS": "SETUP",
        "PLACEMENTS": "SETUP", "ONGOING": "ACTIVE", "ONGOING_SIGNUPS": "ACTIVE",
        "ONGOING_PLACEMENTS": "ACTIVE", "PENDING_COMPLETION": "ACTIVE",
    }[stage]
    async with get_connection(db_path) as db:
        await db.executescript(f"""
            INSERT INTO server_configs (server_id, manager_role_id, interaction_channel_id,
                log_channel_id, league_admin_role_id, test_mode_active,
                weather_module_enabled, signup_module_enabled, base_role_id, driver_role_id,
                hub_channel_id, hub_message_id)
            VALUES ({SERVER}, 1, 2, 3, 4, {test_mode}, 1, 1, 5, 6, 7, 8);
            INSERT INTO seasons (id, start_date, status, season_number, stage)
            VALUES (1, '2026-01-01', '{status}', 1, '{stage}');
            INSERT INTO divisions (id, season_id, name, mention_role_id, lineup_channel_id,
                lineup_message_id, calendar_channel_id, calendar_message_ids)
            VALUES (1, 1, 'Pro', 50, 51, 52, 53, '[54]');
            INSERT INTO rounds (id, division_id, round_number, format, scheduled_at)
            VALUES (1, 1, 1, 'NORMAL', '2026-01-08T18:00:00+00:00');
            INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id,
                posted_at) VALUES (1, 1, '61', '62', '2026-01-03');
            INSERT INTO attendance_division_config (division_id, attendance_channel_id,
                attendance_message_ids) VALUES (1, '63', '[64]');
            INSERT INTO round_submission_channels (round_id, channel_id, created_at, closed,
                results_posted, prompt_message_id, resubmit_prompt_message_id)
            VALUES (1, 65, '2026-01-08', 1, 1, 66, 67);
            INSERT INTO driver_profiles (id, discord_user_id, current_state, is_test_driver)
            VALUES (1, '900', 'NOT_SIGNED_UP', 0), (2, '901', 'NOT_SIGNED_UP', 1);
            INSERT INTO driver_accounts (driver_profile_id, discord_user_id) VALUES (1, '902');
            INSERT INTO driver_history_entries (discord_user_id, driver_profile_id,
                season_number, division_name) VALUES ('900', 1, 1, 'Pro');
            INSERT INTO driver_portraits (discord_user_id, avatar_key)
            VALUES ('900', 'abc');
            INSERT INTO default_teams (name, full_name) VALUES ('Echo', 'Echo');
            INSERT INTO team_role_configs (team_name, role_id, updated_at) VALUES ('Echo', 70, '2031-03-04T05:06:07+00:00');
            INSERT INTO points_config_store (config_name) VALUES ('standard');
            INSERT INTO signup_module_config (id, signup_channel_id,
                signup_button_message_id, signup_closed_message_id,
                selected_tracks_json) VALUES (1, 80, 83, 84, '["1"]');
            INSERT INTO signup_module_settings (id, time_type) VALUES (1, 'SHORT_QUALI');
            INSERT INTO signup_wizard_records (created_at, last_activity_at, discord_user_id, signup_channel_id)
            VALUES ('2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00', '903', 85);
            INSERT INTO pending_messages (channel_id, content, failure_reason, enqueued_at)
            VALUES (86, 'hello', 'Forbidden', '2026-01-01');
            INSERT INTO audit_entries (actor_id, actor_name, change_type, timestamp)
            VALUES (1, 'a', 'X', '2026-01-01');
        """)
        await store_review_prompt(
            db, season_id=1, channel_id=87, message_id=88, reviewer_id=89, posted_at="2026-01-01"
        )
        await db.commit()


@pytest.fixture
async def db_path(tmp_path) -> str:
    path = os.path.join(str(tmp_path), "test.db")
    await run_migrations(path)
    return path


async def _one(db_path: str, sql: str):
    async with get_connection(db_path) as db:
        return await (await db.execute(sql)).fetchone()


async def _all(db_path: str, sql: str) -> list:
    async with get_connection(db_path) as db:
        return await (await db.execute(sql)).fetchall()


async def _count(db_path: str, table: str) -> int:
    return (await _one(db_path, f"SELECT COUNT(*) FROM {table}"))[0]


async def _tables(db_path: str) -> dict[str, list[str]]:
    """Every row of every table, for a test that expects nothing changed."""
    async with get_connection(db_path) as db:
        names = [r[0] for r in await (await db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )).fetchall()]
        return {
            name: sorted(
                repr(tuple(r)) for r in await (await db.execute(f"SELECT * FROM {name}")).fetchall()
            )
            for name in names
        }


# ── Refused while a season is current ──────────────────────────────────────


@pytest.mark.parametrize(
    ("stage", "queued", "expected"),
    [
        pytest.param("COMPLETED", False, None, id="nothing"),
        pytest.param(
            "ONGOING", False, (1, SeasonStage.ONGOING, None, False, "league"), id="season"
        ),
        pytest.param("ONGOING", True, (None, None, 12, False, "league"), id="season-and-job"),
    ],
)
async def test_what_stops_a_pack_is_asked_of_the_service_by_the_database_s_path(
    db_path, stage, queued, expected
):
    """The refusal `/bot pack` asks before it writes its log line, read by the service on a
    connection of its own (#283): the one that applies, as the pack itself would raise it. A
    finished season and an empty queue stop nothing. A current season, Ongoing, is refused by
    its number and its stage, parsed (#867). With a job waiting in the queue as well, the job is
    judged first (#867): the refusal names the job by its number, whether it is stopped and its
    lane, and names no season."""
    from leaguebot.core.services.upkeep.pack_service import what_stops_a_pack

    await _seed(db_path, stage=stage)
    if queued:
        async with get_connection(db_path) as db:
            cursor = await db.execute(
                "INSERT INTO queued_changes (kind, dedup_key, origin, state, actor_id, "
                "actor_name, actor_display, what) VALUES ('dummy', 'dummy', 'MEMBER', "
                "'QUEUED', 8, 'member', 'Member', '`/dummy`')"
            )
            await db.execute(
                "INSERT INTO queued_change_steps (id, change_id, position, name) "
                "VALUES (12, ?, 0, 'a')",
                (cursor.lastrowid,),
            )
            await db.commit()

    refusal = await what_stops_a_pack(db_path)

    if expected is None:
        assert refusal is None
    else:
        assert isinstance(refusal, PackRefused)
        assert (
            refusal.season_number, refusal.stage, refusal.job_id, refusal.stopped, refusal.lane
        ) == expected
        assert refusal.stage is None or type(refusal.stage) is SeasonStage


@pytest.mark.parametrize(
    "stage",
    [s.value for s in SeasonStage if s not in (SeasonStage.COMPLETED, SeasonStage.CANCELLED)],
)
async def test_pack_is_refused_while_a_season_is_current(db_path, stage):
    """Nothing is cleared, and nothing is recorded: the audit entry shares the pack's
    transaction, so a pack that did not happen is not audited as though it had. The refusal
    carries the season's stage parsed where it was read (#867)."""
    await _seed(db_path, stage=stage)
    scheduler = _scheduler()

    with pytest.raises(PackRefused) as refused:
        await pack(db_path, scheduler, bot_packed=pack_hook(), now=NOW, **ACTOR)

    assert refused.value.stage is SeasonStage(stage)
    assert refused.value.season_number == 1
    scheduler.cancel_all.assert_not_called()
    assert (await _one(db_path, "SELECT server_id FROM server_configs"))[0] == SERVER
    assert await _count(db_path, "team_role_configs") == 1
    rows = await _all(db_path, "SELECT change_type FROM audit_entries")
    assert [r["change_type"] for r in rows] == ["X"]


@pytest.mark.parametrize("stage", ["COMPLETED", "CANCELLED"])
async def test_pack_proceeds_once_the_season_is_over(db_path, stage):
    await _seed(db_path, stage=stage)

    await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    assert (await _one(db_path, "SELECT server_id FROM server_configs"))[0] is None


async def test_pack_proceeds_in_test_mode(db_path):
    """Decided 2026-09-19: test drivers travel with the league like every other profile."""
    await _seed(db_path, test_mode=1)

    await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    assert (await _one(db_path, "SELECT test_mode_active FROM server_configs"))[0] == 1
    assert await _count(db_path, "driver_profiles") == 2


# ── What stays with the server ────────────────────────────────────────────


async def test_pack_frees_the_claim_and_the_four_settings(db_path):
    await _seed(db_path)

    await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    row = await _one(db_path, "SELECT * FROM server_configs")
    assert (
        row["server_id"], row["manager_role_id"], row["interaction_channel_id"],
        row["log_channel_id"], row["league_admin_role_id"],
    ) == (None, None, None, None, None)


async def test_pack_clears_the_team_roles_and_the_signup_channel(db_path):
    await _seed(db_path)

    result = await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    assert result.team_roles == 1
    assert await _count(db_path, "team_role_configs") == 0
    row = await _one(db_path, "SELECT * FROM signup_module_config")
    assert (
        row["signup_channel_id"],
        row["signup_button_message_id"], row["signup_closed_message_id"],
    ) == (None, None, None)


async def test_a_pack_clears_both_league_roles(db_path):
    """They are the league's (issue #276), but a role belongs to its server: kept, the next
    server's configuration would name roles that do not exist there."""
    await _seed(db_path)

    await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    row = await _one(db_path, "SELECT base_role_id, driver_role_id FROM server_configs")
    assert (row["base_role_id"], row["driver_role_id"]) == (None, None)


async def test_a_pack_clears_the_hub_and_the_record_of_its_panel(db_path):
    """The hub is a channel of the server left behind (issue #279), and its panel a message
    there: the next server's hub is set afresh."""
    await _seed(db_path)

    await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    row = await _one(db_path, "SELECT hub_channel_id, hub_message_id FROM server_configs")
    assert (row["hub_channel_id"], row["hub_message_id"]) == (None, None)


async def test_pack_clears_wizards_the_retry_queue_and_the_review_prompt(db_path):
    await _seed(db_path)

    result = await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    assert (result.wizards, result.queued_messages) == (1, 1)
    assert await _count(db_path, "signup_wizard_records") == 0
    assert await _count(db_path, "pending_messages") == 0
    assert await _count(db_path, "season_review_prompts") == 0


async def test_pack_clears_the_confirmations_left_open(db_path):
    """A manager's `/round amend` confirmation was left open when the league packed: the pack
    clears its record with the rest, so no lapse of it is recorded after the next start (#750)."""
    await _seed(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO open_confirmations (token, member_named, member_id, what, detail) "
            "VALUES ('t-1', '`Admin` (<@4242>)', 4242, '`/round amend` of round 3', "
            "'Nothing was changed.')")
        await db.commit()

    await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    assert await _count(db_path, "open_confirmations") == 0


async def test_pack_clears_the_stop_notices_and_what_is_being_ended(db_path):
    """A stop notice was never closed and a season's ending never lifted, with no job left that
    would do either. The pack clears both, so that the next league meets neither."""
    await _seed(db_path)
    async with get_connection(db_path) as db:
        await db.execute("INSERT INTO stop_notices (name, channel_id, message_id, words) "
                         "VALUES ('queue:division:1', 101, 9001, 'stopped')")
        await db.execute(
            "INSERT INTO ending_marks (name, words) VALUES ('season:1', 'It is ending.')")
        await db.commit()

    await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    assert await _count(db_path, "stop_notices") == 0
    assert await _count(db_path, "ending_marks") == 0


@pytest.mark.xfail(
    strict=True, reason="#1206: there is no record of posts and timed steps to empty yet")
async def test_pack_empties_the_records_of_posts_and_timed_steps(db_path):
    """The past season's record holds a post still up, one discarded and one deleted by hand, and
    two draws reached. Packing leaves no row of either record, as the posts are in the server the
    bot leaves."""
    await _seed(db_path)
    async with get_connection(db_path) as db:
        for message_id, state in ((60, "UP"), (61, "DISCARDED"), (62, "GONE")):
            await db.execute(
                "INSERT INTO posts (kind, subject, queue, channel_id, message_ids, facts, state) "
                "VALUES (?, 'round:1', 'division:1', 59, ?, '{}', ?)",
                (FORECAST, f"[{message_id}]", state))
        for phase, state in ((1, "DONE"), (2, "DISCARDED")):
            await db.execute(
                "INSERT INTO timed_steps (kind, subject, due_at, state) "
                "VALUES (?, ?, '2026-01-03T18:00:00+00:00', ?)", (DRAW, phase_subject(1, phase), state))
        await db.commit()

    await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    assert await _count(db_path, "posts") == 0
    assert await _count(db_path, "timed_steps") == 0


@pytest.mark.parametrize("split", [
    pytest.param(False, id="one-message"),
    pytest.param(True, id="prompt-in-two-parts"),
])
async def test_pack_clears_the_message_ids_the_bot_edits_by(db_path, split):
    """Packing clears every id the bot edits a posted message by. Where round 1's penalty review
    prompt stood in two parts (68, then 66 carrying its buttons), the ids of both go (#722)."""
    await _seed(db_path)
    if split:
        async with get_connection(db_path) as db:
            await db.execute("UPDATE round_submission_channels SET prompt_message_ids = '[68, 66]'")
            await db.commit()

    await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    assert await _count(db_path, "rsvp_embed_messages") == 0
    division = await _one(db_path, "SELECT * FROM divisions")
    assert (division["lineup_message_id"], division["calendar_message_ids"]) == (None, None)
    attendance = await _one(db_path, "SELECT * FROM attendance_division_config")
    assert attendance["attendance_message_ids"] is None
    submission = await _one(db_path, "SELECT * FROM round_submission_channels")
    assert submission["prompt_message_id"] is None
    assert submission["resubmit_prompt_message_id"] is None
    if split:
        assert submission["prompt_message_ids"] is None


async def test_pack_clears_the_scheduled_work_but_the_portrait_refresh_and_the_amendment_sweep(
    db_path,
):
    """Every module signed up to the pack as the builder signs them up: the scheduled work is
    cleared but for image's daily portrait refresh (`pfp_daily`) and results' sweep of lapsed
    amendments (`amend_sweep`), the jobs the modules hand back to keep, and the pack reports the
    jobs cleared."""
    await _seed(db_path)
    scheduler = _scheduler()

    result = await pack(db_path, scheduler, bot_packed=pack_hook(), now=NOW, **ACTOR)

    scheduler.cancel_all.assert_called_once()
    assert frozenset(scheduler.cancel_all.call_args.kwargs["keep"]) == frozenset(
        {"pfp_daily", "amend_sweep"}
    )
    assert result.scheduled_jobs == 3


async def test_the_pack_keeps_every_job_each_part_hands_back(db_path):
    """Two parts signed up to the pack each hand back a job of their own to keep, one of them
    two: the pack clears the scheduled work but the three, the union of what the parts handed
    back rather than the last answer, and keeps no job no part named."""
    from leaguebot.core.services.upkeep.pack_service import KEPT_JOB_IDS
    from leaguebot.framework.utils.hooks import AwaitedHook

    await _seed(db_path)
    scheduler = _scheduler()
    hook = AwaitedHook()

    async def _first(db):
        return {KEPT_JOB_IDS: frozenset({"a_standing_job", "another_standing_job"})}

    async def _second(db):
        return {KEPT_JOB_IDS: frozenset({"a_third_standing_job"})}

    hook.subscribe(_first)
    hook.subscribe(_second)

    await pack(db_path, scheduler, bot_packed=hook, now=NOW, **ACTOR)

    scheduler.cancel_all.assert_called_once()
    assert frozenset(scheduler.cancel_all.call_args.kwargs["keep"]) == frozenset(
        {"a_standing_job", "another_standing_job", "a_third_standing_job"}
    )


async def test_pack_drops_the_league_state_held_in_memory(db_path, monkeypatch):
    """A pack clears what the bot holds in memory, handing the clear the hook every module's
    part of it is signed up to and the change queue, both as it was handed them (#439 slice 6b,
    fold-in 6)."""
    await _seed(db_path)
    cleared = []
    monkeypatch.setattr(
        "leaguebot.core.services.upkeep.pack_service.clear_in_memory_state",
        lambda hook, *, queue: cleared.append((hook, queue)),
    )
    hook = object()
    queue = object()

    await pack(
        db_path, _scheduler(), in_memory_state_cleared=hook, queue=queue,
        bot_packed=pack_hook(), now=NOW, **ACTOR,
    )

    assert cleared == [(hook, queue)]


async def test_a_fault_after_the_modules_have_cleared_their_rows_changes_nothing(db_path):
    """One transaction, the modules' parts included. A league with one past season and one of
    everything the pack clears; signup, weather, attendance and results have each cleared their
    own rows through the bot's hook, on the pack's connection (the rows they delete gone, the
    message and channel ids they clear set to nothing), when a part signed up after them fails.
    No table is changed, the pack is not recorded, and the scheduled work is left armed."""
    await _seed(db_path)
    hook = pack_hook()
    left_when_it_failed = []

    async def fails(db):
        for sql in (
            "SELECT COUNT(*) FROM signup_wizard_records",
            "SELECT COUNT(*) FROM signup_module_config WHERE signup_channel_id IS NOT NULL"
            " OR signup_button_message_id IS NOT NULL OR signup_closed_message_id IS NOT NULL",
            "SELECT COUNT(*) FROM forecast_messages",
            "SELECT COUNT(*) FROM rsvp_embed_messages",
            "SELECT COUNT(*) FROM attendance_division_config"
            " WHERE attendance_message_ids IS NOT NULL",
            "SELECT COUNT(*) FROM round_submission_channels"
            " WHERE prompt_message_id IS NOT NULL OR resubmit_prompt_message_id IS NOT NULL",
        ):
            left_when_it_failed.append((await (await db.execute(sql)).fetchone())[0])
        raise RuntimeError("a module's part failed")

    hook.subscribe(fails)
    before = await _tables(db_path)
    scheduler = _scheduler()

    with pytest.raises(RuntimeError, match="a module's part failed"):
        await pack(db_path, scheduler, bot_packed=hook, now=NOW, **ACTOR)

    assert left_when_it_failed == [0, 0, 0, 0, 0, 0]
    assert await _tables(db_path) == before
    scheduler.cancel_all.assert_not_called()


# ── What travels with the league ──────────────────────────────────────────


async def test_pack_keeps_every_driver_with_their_accounts_history_and_portrait(db_path):
    await _seed(db_path)

    await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    assert await _count(db_path, "driver_profiles") == 2
    account = await _one(
        db_path, "SELECT driver_profile_id FROM driver_accounts WHERE discord_user_id = '902'"
    )
    assert account[0] == 1
    assert await _count(db_path, "driver_history_entries") == 1
    assert await _count(db_path, "driver_portraits") == 1


async def test_pack_keeps_the_past_season_whole(db_path):
    await _seed(db_path)

    await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    assert await _count(db_path, "seasons") == 1
    assert await _count(db_path, "divisions") == 1
    assert await _count(db_path, "rounds") == 1
    submission = await _one(db_path, "SELECT * FROM round_submission_channels")
    assert (submission["closed"], submission["results_posted"]) == (1, 1)
    assert await _count(db_path, "audit_entries WHERE change_type = 'X'") == 1


async def test_pack_keeps_the_teams_points_and_module_settings(db_path):
    """The server's team list travels with the league: Echo, and the Reserve team a new
    database holds."""
    await _seed(db_path)

    await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    teams = await _all(db_path, "SELECT name FROM default_teams ORDER BY name")
    assert [row["name"] for row in teams] == ["Echo", "Reserve"]
    assert await _count(db_path, "points_config_store") == 1
    row = await _one(db_path, "SELECT * FROM server_configs")
    assert (row["weather_module_enabled"], row["signup_module_enabled"]) == (1, 1)
    signup = await _one(db_path, "SELECT * FROM signup_module_config")
    assert signup["selected_tracks_json"] == '["1"]'
    settings = await _one(db_path, "SELECT * FROM signup_module_settings")
    assert settings["time_type"] == "SHORT_QUALI"


# ── The record of the pack ────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("signup_configured", "signup_channel", "wizards"),
    [(True, 80, 1), (False, None, 0)],
    ids=["signup configured", "signup never configured"],
)
async def test_pack_is_audited_with_every_setting_and_role_it_cleared(
    db_path, signup_configured, signup_channel, wizards
):
    """Issue #383. The log line goes to a server the league is leaving; the audit entry is
    what keeps who packed and what the settings held. Message ids are the bot's record of
    its own posts, not configuration, and are not in it. Each value is JSON with its keys sorted.
    A league whose signup holds no configuration (never enabled, or disabled since) keeps the
    signup channel's key in the entry, empty before and after, and packs no signup wizard
    (#283)."""
    await _seed(db_path)
    if not signup_configured:
        async with get_connection(db_path) as db:
            await db.execute("DELETE FROM signup_wizard_records")
            await db.execute("DELETE FROM signup_module_config")
            await db.commit()

    result = await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    assert result.wizards == wizards

    row = await _one(db_path, "SELECT * FROM audit_entries WHERE change_type = 'BOT_PACKED'")
    assert (row["actor_id"], row["actor_name"], row["division_id"]) == (7, "admin", None)
    assert row["timestamp"] == NOW.isoformat()
    assert json.loads(row["old_value"]) == {
        "server_id": SERVER,
        "manager_role_id": 1,
        "interaction_channel_id": 2,
        "log_channel_id": 3,
        "league_admin_role_id": 4,
        "base_role_id": 5,
        "driver_role_id": 6,
        "hub_channel_id": 7,
        "signup_channel_id": signup_channel,
        "team_roles": {"Echo": 70},
    }
    assert json.loads(row["new_value"]) == {
        "server_id": None,
        "manager_role_id": None,
        "interaction_channel_id": None,
        "log_channel_id": None,
        "league_admin_role_id": None,
        "base_role_id": None,
        "driver_role_id": None,
        "hub_channel_id": None,
        "signup_channel_id": None,
        "team_roles": {},
    }
    assert (row["old_value"], row["new_value"]) == (
        json.dumps(json.loads(row["old_value"]), sort_keys=True),
        json.dumps(json.loads(row["new_value"]), sort_keys=True),
    )


# ── The change queue (#439) ────────────────────────────────────────────────


async def _queue_change(db_path: str, state: str) -> None:
    """A member's `/dummy` in the change queue in *state*, with one job named after the state."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, origin, state, what) "
            "VALUES ('dummy', ?, 'MEMBER', ?, '`/dummy`')",
            (state, state),
        )
        await db.execute(
            "INSERT INTO queued_change_steps (change_id, position, name) VALUES (?, 0, ?)",
            (cursor.lastrowid, state),
        )
        await db.commit()


@pytest.mark.parametrize(
    "stage",
    [
        pytest.param("COMPLETED", id="no-current-season"),
        pytest.param("ONGOING", id="season-current"),
    ],
)
@pytest.mark.parametrize("state", ["QUEUED", "RUNNING"])
async def test_pack_is_refused_while_the_queue_holds_a_job(db_path, state, stage):
    """A job still to run, queued or in a change under way (a stopped job's change among them),
    would go on changing Discord on a server the bot no longer serves. The pack is refused
    inside its own transaction, as for a current season, so a change asked for between the
    command's check and the pack cannot be dropped: nothing is cleared, nothing is recorded.
    The refusal names the job, and no season, whether the league's season is over or still
    Ongoing: the job is judged first (#867)."""
    await _seed(db_path, stage=stage)
    await _queue_change(db_path, state)
    scheduler = _scheduler()

    with pytest.raises(PackRefused) as refused:
        await pack(db_path, scheduler, bot_packed=pack_hook(), now=NOW, **ACTOR)

    job = (await _one(db_path, f"SELECT id FROM queued_change_steps WHERE name = '{state}'"))[0]
    assert (refused.value.job_id, refused.value.season_number) == (job, None)
    scheduler.cancel_all.assert_not_called()
    assert (await _one(db_path, "SELECT server_id FROM server_configs"))[0] == SERVER
    assert [r[0] for r in await _all(db_path, "SELECT state FROM queued_changes")] == [state]
    assert [r[0] for r in await _all(db_path, "SELECT name FROM queued_change_steps")] == [state]
    rows = await _all(db_path, "SELECT change_type FROM audit_entries")
    assert [r["change_type"] for r in rows] == ["X"]


async def test_pack_keeps_every_finished_change(db_path):
    """A pack is refused while the queue holds a job, so the changes it finds are finished ones:
    history, kept with their jobs."""
    await _seed(db_path)
    for state in ("DONE", "REFUSED", "DROPPED", "DISCARDED"):
        await _queue_change(db_path, state)

    await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    kept = [r[0] for r in await _all(db_path, "SELECT state FROM queued_changes ORDER BY id")]
    assert kept == ["DONE", "REFUSED", "DROPPED", "DISCARDED"]
    steps = [r[0] for r in await _all(db_path, "SELECT name FROM queued_change_steps ORDER BY name")]
    assert steps == ["DISCARDED", "DONE", "DROPPED", "REFUSED"]


# ── Every lane (#439, 6b) ──────────────────────────────────────────────────


async def _on_lane(db_path: str, lane: str, *, stopped: bool) -> int:
    """A member's `/dummy` on *lane*: waiting its turn with one job not yet run, or *stopped*,
    under way and stopped at its one job, which Discord refused. Gives the job's number."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, origin, state, what, lane) "
            "VALUES ('dummy', ?, 'MEMBER', ?, '`/dummy`', ?)",
            (lane, "RUNNING" if stopped else "QUEUED", lane),
        )
        cursor = await db.execute(
            "INSERT INTO queued_change_steps (change_id, position, name, tries, failing_since, "
            "last_failure) VALUES (?, 0, 'a', ?, ?, ?)",
            (cursor.lastrowid, 1 if stopped else 0,
             "2026-10-01T12:00:00+00:00" if stopped else None, "Forbidden" if stopped else None),
        )
        await db.commit()
        return int(cursor.lastrowid)


async def test_a_pack_is_refused_while_any_lane_holds_a_job_naming_it_and_its_lane(db_path):
    """The league's lane is empty, but a turn in channel 7 waits its turn there. The pack is
    refused all the same, naming that job and channel 7's lane, and nothing is cleared."""
    await _seed(db_path)
    job = await _on_lane(db_path, "channel:7", stopped=False)
    scheduler = _scheduler()

    with pytest.raises(PackRefused) as refused:
        await pack(db_path, scheduler, bot_packed=pack_hook(), now=NOW, **ACTOR)

    assert (refused.value.job_id, refused.value.stopped) == (job, False)
    assert refused.value.lane == "channel:7"
    scheduler.cancel_all.assert_not_called()
    assert (await _one(db_path, "SELECT server_id FROM server_configs"))[0] == SERVER


async def test_the_refusal_names_a_stopped_job_first(db_path):
    """A league change waits its turn, asked first; a turn in channel 8, asked after it, is
    stopped at a job Discord refused. The pack's refusal names the stopped job on channel 8's
    lane, which needs Retry or Discard, not the league's waiting job."""
    await _seed(db_path)
    await _on_lane(db_path, "league", stopped=False)
    job = await _on_lane(db_path, "channel:8", stopped=True)

    with pytest.raises(PackRefused) as refused:
        await pack(db_path, _scheduler(), bot_packed=pack_hook(), now=NOW, **ACTOR)

    assert (refused.value.job_id, refused.value.stopped) == (job, True)
    assert refused.value.lane == "channel:8"


async def test_a_pack_drops_only_the_queued_open_note_it_is_told_to_pass_over(db_path):
    """Two confirmation panels' open notes wait in the queue, one asked under the key "panel-a"
    and one under "panel-b", each with its job not yet run, beside a change already done. A pack
    told to pass over "panel-a" alone is refused, naming "panel-b"'s job, and drops nothing: the
    refusal rolls its transaction back, so "panel-a"'s note is still queued. A pack told to pass
    over both goes through: both notes end DROPPED, and the finished change keeps its state."""
    from leaguebot.framework.services.posting.open_confirmations import OPEN

    await _seed(db_path)
    await _queue_change(db_path, "DONE")
    jobs = {}
    async with get_connection(db_path) as db:
        for key in ("panel-a", "panel-b"):
            cursor = await db.execute(
                "INSERT INTO queued_changes (kind, dedup_key, origin, state, what) "
                "VALUES (?, ?, 'BOT', 'QUEUED', 'a confirmation panel')",
                (OPEN, key),
            )
            cursor = await db.execute(
                "INSERT INTO queued_change_steps (change_id, position, name) VALUES (?, 0, ?)",
                (cursor.lastrowid, key),
            )
            jobs[key] = int(cursor.lastrowid)
        await db.commit()

    async def states() -> list[tuple[str, str]]:
        rows = await _all(db_path, "SELECT dedup_key, state FROM queued_changes ORDER BY id")
        return [(row[0], row[1]) for row in rows]

    with pytest.raises(PackRefused) as refused:
        await pack(
            db_path, _scheduler(), bot_packed=pack_hook(), now=NOW,
            passing_over=["panel-a"], **ACTOR,
        )

    assert refused.value.job_id == jobs["panel-b"]
    assert await states() == [("DONE", "DONE"), ("panel-a", "QUEUED"), ("panel-b", "QUEUED")]
    assert (await _one(db_path, "SELECT server_id FROM server_configs"))[0] == SERVER

    await pack(
        db_path, _scheduler(), bot_packed=pack_hook(), now=NOW,
        passing_over=["panel-a", "panel-b"], **ACTOR,
    )

    assert await states() == [("DONE", "DONE"), ("panel-a", "DROPPED"), ("panel-b", "DROPPED")]
