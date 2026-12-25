"""`/signup open` and `/signup close` — the window a league's drivers sign up through.

Issue #208. `tests/signup/test_signup_close_time_group.py` covers the auto-close timer and the
refusal it causes; `tests/signup/test_signup_slot_guard.py` covers changing slots mid-signup.
What neither covers is opening the window at all, or closing it while drivers are part-way
through — the two commands themselves.

**`/signup open` refuses for six different reasons before it posts anything, and each refusal
has to name what is wrong.** A manager opening signups is usually doing it once a season,
under time pressure, and "it didn't work" is useless to them. The missing-configuration
refusal is the one that matters most and is tested hardest: it names **every** missing setting
at once, with the command that fixes each. Naming only the first would send a manager round
the loop three times.

**Test mode blocks opening**, for the same reason the Sign Up button is blocked under it: no
real driver may sign up while the server is under test, so a window opened then is one nobody
can use.

**`/signup close` asks while anyone is mid-signup, and says what the close does to each of
them.** Drivers still filling in the form are returned to Not Signed Up, which cannot be undone
— they would have to start again. Drivers in review (awaiting approval, awaiting a correction
parameter, or correcting) keep their place. The confirmation lists the two groups apart. It
used to warn that everyone in one list would be dropped (issue #128), and
`test_the_confirmation_counts_only_the_drivers_the_close_will_return` holds that. The list of
states that counts as "in progress" is four long and each was added for a reason;
`AWAITING_CORRECTION_PARAMETER` in particular was issue #129, where a driver parked there alone
let the close go through with no confirmation at all.
`test_every_in_progress_state_forces_a_confirmation` holds all four together.

Each group is truncated at ten with a count of the rest, because a division of thirty
mid-signup would otherwise overflow the message Discord will accept.

**Both commands run on the league's change queue** (#439, slice 6b, C68–C69). The bot here has
a real queue: `/signup open` asks `signup.open`, whose check holds the refusals below, and the
helpers run the queue after each command, so the information message and the window it opens are
read once the queue has run. A close goes on the queue as `signup.close`, its confirmation still
the command's own reply; the close tests run on `tests.support.season_league`'s league.
`tests/signup/test_window_changes.py` holds the queue's own rules for both.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.signup.cogs.signup_cog import SignupCog
from leaguebot.signup.cogs.signup_commands import ConfirmCloseView
from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.signup.services.signup_module_service import SignupModuleService
from tests.support.change_queue import (
    INTERACTION_CHANNEL_ID,
    LOG_CHANNEL_ID,
    SERVER_ID,
    Clock,
    change_rows,
    lapses_at_next_start,
    league_bot,
    league_queue,
    member_interaction,
    panel_closings,
    run_queue,
    settle_background,
    stopped_job,
    tier_member,
    updated_reply,
)
from tests.support.review_league import channel as recording_channel
from tests.support.season_league import SIGNUP_CHANNEL_BASE, setup_league, signing_up
from tests.support.undecorate import undecorate
from tests.support.switches import answer_switch

CHANNEL_ID = 777001
BASE_ROLE_ID = 555001
DRIVER_ROLE_ID = 555002


def _future(days: int = 7) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


async def _seed(
    tmp_path,
    *,
    config: bool = True,
    signups_open: bool = False,
    channel: int | None = CHANNEL_ID,
    base_role: int | None = BASE_ROLE_ID,
    driver_role: int | None = DRIVER_ROLE_ID,
    slots: int = 1,
    close_at: str | None = None,
    test_mode: bool = False,
    in_progress: tuple[str, ...] = (),
    stage: str | None = None,
) -> str:
    db_path = os.path.join(str(tmp_path), "signup_open.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        # The two roles are the league's, on the server configuration (issue #276).
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id, test_mode_active, base_role_id, "
            "driver_role_id) VALUES (?, 900, 100, 101, ?, ?, ?)",
            (SERVER_ID, int(test_mode), base_role, driver_role),
        )
        if config:
            await db.execute(
                "INSERT INTO signup_module_config (id, signup_channel_id, "
                "signups_open, close_at) VALUES (?, ?, ?, ?)",
                (1, channel, int(signups_open), close_at),
            )
        # The table holds only the day and the time; the durable id, the display ordinal
        # and the label are all derived from those (issue #126), so seeding them here
        # would be seeding columns that no longer exist.
        for index in range(slots):
            await db.execute(
                "INSERT INTO signup_availability_slots "
                "(day_of_week, time_hhmm) VALUES (1, ?)",
                (f"{19 + index}:00",),
            )
        # The season the window belongs to (issue #220): awaiting its window unless told
        # otherwise, or already in signups where the window stands open.
        await db.execute(
            "INSERT INTO seasons (start_date, status, season_number, stage) "
            "VALUES ('2026-09-17', ?, 1, ?)",
            (
                "ACTIVE" if stage in ("ONGOING", "ONGOING_SIGNUPS", "ONGOING_PLACEMENTS",
                                      "PENDING_COMPLETION") else "SETUP",
                stage or ("SIGNUPS" if signups_open else "WAITING"),
            ),
        )
        for offset, state in enumerate(in_progress):
            await db.execute(
                "INSERT INTO driver_profiles "
                "(discord_user_id, current_state) VALUES (?, ?)",
                (str(7000 + offset), state),
            )
        await db.commit()
    return db_path


async def _cog(db_path: str) -> SignupCog:
    """The cog, its bot (`league_bot`) carrying the league's log channel, a real output router,
    its configuration read from the database, and a real change queue (#439, slice 6b)."""
    bot = await league_bot(db_path, real_config=True)
    answer_switch(bot.module_service, "signup", True)
    league_queue(bot, db_path, now=Clock(datetime.now(timezone.utc)))

    cog = SignupCog.__new__(SignupCog)
    cog.bot = bot
    return cog


def _wire(cog, interaction) -> None:
    """Let the bot find the interaction's server and its signup channel, as the queue's jobs
    look them up, and make the bot the interaction's client."""
    bot = cog.bot
    interaction.client = bot
    channels = {LOG_CHANNEL_ID: bot.log_channel, INTERACTION_CHANNEL_ID: bot.interaction_channel}
    found = interaction.guild.get_channel(CHANNEL_ID)
    if found is not None:
        channels[CHANNEL_ID] = found
    bot.get_channel = MagicMock(side_effect=channels.get)
    bot.get_guild = MagicMock(return_value=interaction.guild)


def _role(role_id: int, *, above_the_bot: bool = False) -> MagicMock:
    """A role on the server, one the bot can grant unless *above_the_bot* says otherwise."""
    role = MagicMock()
    role.id = role_id
    role.mention = "@drivers"
    role.is_default.return_value = False
    role.managed = False
    role.guild.me.guild_permissions.manage_roles = True
    role.guild.me.top_role.__gt__ = lambda _self, _other: not above_the_bot
    return role


def _interaction(
    *,
    channel_found: bool = True,
    members: dict | None = None,
    gone_roles: tuple[int, ...] = (),
    driver_role_above_the_bot: bool = False,
):
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.user = MagicMock()
    interaction.user.id = 42
    interaction.user.display_name = "Manager"
    interaction.user.__str__ = lambda self: "Manager#0001"  # type: ignore[assignment]

    posted = MagicMock()
    posted.id = 990099
    signup_channel = MagicMock(spec=discord.TextChannel)
    signup_channel.mention = "#signups"
    signup_channel.send = AsyncMock(return_value=posted)
    signup_channel.fetch_message = AsyncMock(return_value=MagicMock(delete=AsyncMock()))
    signup_channel.get_partial_message = MagicMock(return_value=MagicMock(delete=AsyncMock()))

    roles = {
        BASE_ROLE_ID: _role(BASE_ROLE_ID),
        DRIVER_ROLE_ID: _role(DRIVER_ROLE_ID, above_the_bot=driver_role_above_the_bot),
    }
    for role_id in gone_roles:
        roles.pop(role_id)

    guild = MagicMock()
    guild.id = SERVER_ID
    guild.get_channel = MagicMock(return_value=signup_channel if channel_found else None)
    guild.get_role = MagicMock(side_effect=roles.get)
    guild.get_member = MagicMock(
        side_effect=lambda uid: (members or {}).get(int(uid))
    )
    interaction.guild = guild

    state = {"done": False}

    async def _answer(*_args, **_kwargs):
        state["done"] = True

    interaction.response = MagicMock()
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.response.is_done = MagicMock(side_effect=lambda: state["done"])
    interaction.edit_original_response = AsyncMock()
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock()
    interaction._signup_channel = signup_channel
    return interaction


def _replied(interaction) -> str:
    """Everything the member was answered with: the response, its edits and the follow-ups."""
    calls = (
        interaction.response.send_message.await_args_list
        + interaction.edit_original_response.await_args_list
        + interaction.followup.send.await_args_list
    )
    parts = [
        str(call.args[0]) if call.args else str(call.kwargs.get("content") or "")
        for call in calls
    ]
    return "\n".join(part for part in parts if part)


async def _open(cog, interaction, track_ids=None, close_time=None):
    """The manager runs `/signup open`, and the queue runs whatever it asked."""
    _wire(cog, interaction)
    await undecorate(SignupCog.signup_open)(cog, interaction, track_ids, close_time)
    await run_queue(cog.bot)


async def _close(cog, interaction):
    """The manager runs `/signup close`, and the queue runs whatever it asked."""
    _wire(cog, interaction)
    await undecorate(SignupCog.signup_close)(cog, interaction)
    await run_queue(cog.bot)


async def _close_changes(db_path: str) -> list[dict]:
    """Every `signup.close` change asked of the queue."""
    return [row for row in await change_rows(db_path) if row["kind"] == "signup.close"]


def _information(interaction) -> str:
    """The text of the information message posted in the signup channel, a plain message with no
    embed, so that the mention in it notifies (#825)."""
    call = interaction._signup_channel.send.await_args
    assert "embed" not in call.kwargs, "the information message is still an embed"
    return call.args[0] if call.args else call.kwargs["content"]


async def _is_open(db_path: str) -> bool:
    cfg = await SignupModuleService(db_path).get_config()
    return bool(cfg and cfg.signups_open)


# ---------------------------------------------------------------------------
# /signup open — the refusal ladder
# ---------------------------------------------------------------------------


async def test_every_missing_setting_is_named_at_once(tmp_path):
    """Naming only the first would send a manager round the loop three times, and each
    refusal names the command that fixes it."""
    db_path = await _seed(tmp_path, channel=None, base_role=None, driver_role=None)
    interaction = _interaction()

    await _open(await _cog(db_path), interaction)

    replied = _replied(interaction)
    assert "/signup channel" in replied
    assert "/bot base-role" in replied
    assert "/bot driver-role" in replied


@pytest.mark.parametrize(
    "missing,expected",
    [
        ("channel", "/signup channel"),
        ("base_role", "/bot base-role"),
        ("driver_role", "/bot driver-role"),
    ],
)
async def test_each_setting_alone_is_enough_to_refuse(tmp_path, missing, expected):
    db_path = await _seed(tmp_path, **{missing: None})
    interaction = _interaction()

    await _open(await _cog(db_path), interaction)

    assert expected in _replied(interaction)


@pytest.mark.parametrize(
    "gone,expected",
    [
        (BASE_ROLE_ID, "**base role** is no longer on the server"),
        (DRIVER_ROLE_ID, "**driver role** is no longer on the server"),
    ],
)
async def test_a_role_gone_from_the_server_is_refused(tmp_path, gone, expected):
    """Stored is not enough (#374). A base role gone opens a channel its members cannot see
    and pings nobody; a driver role gone lets every approval of the window grant nothing."""
    db_path = await _seed(tmp_path)
    interaction = _interaction(gone_roles=(gone,))

    await _open(await _cog(db_path), interaction)

    assert expected in _replied(interaction)
    assert not await _is_open(db_path)
    interaction._signup_channel.send.assert_not_awaited()


async def test_a_driver_role_the_bot_cannot_grant_is_refused(tmp_path):
    """`wizard_service.approve_signup` only logs a grant Discord refuses, so every approval of
    the window would grant nothing with nobody told."""
    db_path = await _seed(tmp_path)
    interaction = _interaction(driver_role_above_the_bot=True)

    await _open(await _cog(db_path), interaction)

    assert "Move my role above it" in _replied(interaction)
    assert not await _is_open(db_path)


async def test_every_role_fault_is_named_at_once_beside_what_is_not_set(tmp_path):
    db_path = await _seed(tmp_path, channel=None)
    interaction = _interaction(gone_roles=(BASE_ROLE_ID, DRIVER_ROLE_ID))

    await _open(await _cog(db_path), interaction)

    replied = _replied(interaction)
    assert "/signup channel" in replied
    assert "**base role** is no longer on the server" in replied
    assert "**driver role** is no longer on the server" in replied


# ---------------------------------------------------------------------------
# /signup open — the happy path
# ---------------------------------------------------------------------------


async def test_opening_signups_posts_the_button_and_records_the_window(tmp_path):
    db_path = await _seed(tmp_path)
    interaction = _interaction()

    await _open(await _cog(db_path), interaction)

    interaction._signup_channel.send.assert_awaited_once()
    assert await _is_open(db_path)


#: Test mode off, and on: a season configured in test mode opens signup windows as any other
#: (#600), so that its fake drivers sign up through them.
_TEST_MODE_OR_NOT = [
    pytest.param(False, id="test mode off"),
    pytest.param(True, id="test mode on"),
]


@pytest.mark.parametrize("test_mode", _TEST_MODE_OR_NOT)
async def test_opening_signups_moves_a_waiting_season_to_signups(tmp_path, test_mode):
    """Issue #220: the window belongs to the season, and opening it moves the season on. The
    season is in Waiting, the server in test mode or not; `/signup open` opens the window, and
    the season is in Signups."""
    from leaguebot.core.services.seasons.season_lifecycle_service import live_season_stage

    db_path = await _seed(tmp_path, test_mode=test_mode)

    await _open(await _cog(db_path), _interaction())

    assert await _is_open(db_path)
    assert (await live_season_stage(db_path))[1].value == "SIGNUPS"


@pytest.mark.parametrize("test_mode", _TEST_MODE_OR_NOT)
async def test_opening_mid_season_moves_the_season_to_ongoing_signups(tmp_path, test_mode):
    """The season is Ongoing, the server in test mode or not; `/signup open` opens the window,
    and the season is in Ongoing Signups."""
    from leaguebot.core.services.seasons.season_lifecycle_service import live_season_stage

    db_path = await _seed(tmp_path, stage="ONGOING", test_mode=test_mode)

    await _open(await _cog(db_path), _interaction())

    assert await _is_open(db_path)
    assert (await live_season_stage(db_path))[1].value == "ONGOING_SIGNUPS"


@pytest.mark.parametrize(
    "stage", ["CONFIGURATION", "PLACEMENTS", "ONGOING_PLACEMENTS", "PENDING_COMPLETION"]
)
async def test_signups_cannot_be_opened_outside_waiting_or_ongoing(tmp_path, stage):
    db_path = await _seed(tmp_path, stage=stage)
    interaction = _interaction()

    await _open(await _cog(db_path), interaction)

    assert "can only be opened" in _replied(interaction)
    interaction._signup_channel.send.assert_not_awaited()
    assert not await _is_open(db_path)


async def test_signups_cannot_be_opened_with_no_season(tmp_path):
    db_path = await _seed(tmp_path)
    async with get_connection(db_path) as db:
        await db.execute("DELETE FROM seasons")
        await db.commit()
    interaction = _interaction()

    await _open(await _cog(db_path), interaction)

    assert "can only be opened" in _replied(interaction)


@pytest.mark.parametrize(
    ("accepted", "nationality"),
    [
        pytest.param(None, "Required", id="fresh league"),
        pytest.param(True, "Required", id="image switch on"),
        pytest.param(False, "Not required", id="image switch off"),
    ],
)
async def test_the_posted_message_describes_what_a_driver_is_agreeing_to(
    tmp_path, accepted, nationality
):
    """The slots, the time type and whether a screenshot is needed — a driver decides
    whether to sign up from this message alone, posted as plain text with no embed (#825).
    Whether a nationality is asked follows the image module's nationality switch
    (`/images config nationality-toggle`), on for a league that never set it."""
    db_path = await _seed(tmp_path, slots=2)
    if accepted is not None:
        async with get_connection(db_path) as db:
            await db.execute("INSERT OR IGNORE INTO image_config (id) VALUES (1)")
            await db.execute(
                "UPDATE image_config SET nationality_accepted = ?", (int(accepted),)
            )
            await db.commit()
    interaction = _interaction()

    await _open(await _cog(db_path), interaction)

    text = _information(interaction)
    assert text.startswith("**🏁 Driver Signups Are Open!**")
    assert "Monday 19:00" in text
    assert "Monday 20:00" in text
    assert "Time type" in text
    assert f"**Nationality:** {nationality}" in text.splitlines()


async def test_selected_tracks_are_named_in_the_message(tmp_path):
    db_path = await _seed(tmp_path)
    interaction = _interaction()

    await _open(await _cog(db_path), interaction, track_ids="1")

    assert "No tracks specified" not in _information(interaction)


async def test_no_tracks_says_so_rather_than_leaving_the_section_blank(tmp_path):
    db_path = await _seed(tmp_path)
    interaction = _interaction()

    await _open(await _cog(db_path), interaction)

    assert "No tracks specified" in _information(interaction)


async def test_the_base_role_is_pinged_in_the_message_text_and_no_one_else(tmp_path):
    """The base role (555001) is on the server. `/signup open` posts the information message as
    plain text, ending with the base role's mention and "click below to sign up!", so that the
    mention notifies its members (Discord notifies none inside an embed, #825); the allowed
    mentions name that role alone — a stray `@everyone` in a track name would otherwise ping the
    server."""
    db_path = await _seed(tmp_path)
    interaction = _interaction()
    base_role = interaction.guild.get_role(BASE_ROLE_ID)
    base_role.mention = f"<@&{BASE_ROLE_ID}>"

    await _open(await _cog(db_path), interaction)

    assert _information(interaction).endswith(f"<@&{BASE_ROLE_ID}> — click below to sign up!")
    allowed = interaction._signup_channel.send.await_args.kwargs["allowed_mentions"]
    assert allowed.roles == [base_role]


async def test_opening_without_a_close_time_arms_nothing(tmp_path):
    db_path = await _seed(tmp_path)
    cog = await _cog(db_path)

    await _open(cog, _interaction())

    assert [c for c in cog.bot.scheduler_service.arm_once.call_args_list
            if c.args[:1] == ("signup.close_timer",)] == []


async def test_opening_is_audited_with_the_tracks_chosen(tmp_path):
    db_path = await _seed(tmp_path)

    await _open(await _cog(db_path), _interaction(), track_ids="1")

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT change_type, new_value FROM audit_entries",
        )
        row = await cursor.fetchone()
    assert row["change_type"] == "SIGNUP_OPEN"
    assert json.loads(row["new_value"])["track_ids"] == ["1"]


async def test_opening_with_a_close_time_states_it_in_the_line_and_the_audit_row(tmp_path):
    """A manager opens signups with track 1 and a close time a week out: the close timer is
    armed, the SIGNUP_OPEN audit row carries the close time armed, and the Success line names
    the track by its name and gives the close time as a Discord timestamp, never `track_ids:`
    or `close_time:` (#803)."""
    db_path = await _seed(tmp_path)
    cog = await _cog(db_path)
    async with get_connection(db_path) as db:
        [track] = await (await db.execute("SELECT name FROM tracks WHERE id = 1")).fetchall()

    await _open(cog, _interaction(), track_ids="1", close_time=_future(7))

    assert [c.args[0] for c in cog.bot.scheduler_service.arm_once.call_args_list
            ].count("signup.close_timer") == 1
    armed = (await SignupModuleService(db_path).get_config()).close_at
    assert armed is not None
    [line] = _lines(cog)
    assert line.startswith("`Manager` (`<@42>`) | /signup open | Success")
    stamp = f"<t:{int(datetime.fromisoformat(armed).timestamp())}:F>"
    assert f"\n  tracks: {track['name']}" in line, line
    assert f"\n  close time: {stamp}" in line, line
    assert "track_ids" not in line and "close_time" not in line, line
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT new_value FROM audit_entries WHERE change_type = 'SIGNUP_OPEN'",
        )
        row = await cursor.fetchone()
    assert armed in json.loads(row["new_value"]).values()


async def test_a_closed_notice_already_deleted_does_not_stop_the_open(tmp_path):
    db_path = await _seed(tmp_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE signup_module_config SET signup_closed_message_id = 9001 "
            "",
        )
        await db.commit()
    interaction = _interaction()
    interaction._signup_channel.fetch_message = AsyncMock(
        side_effect=discord.NotFound(MagicMock(), "gone")
    )
    interaction._signup_channel.get_partial_message = MagicMock(
        return_value=MagicMock(delete=AsyncMock(side_effect=discord.NotFound(MagicMock(), "gone")))
    )

    await _open(await _cog(db_path), interaction)

    assert await _is_open(db_path)
    assert await stopped_job(db_path) is None


async def test_a_failed_post_leaves_signups_closed(tmp_path):
    """The button is how a driver signs up. Recording the window as open without one would
    leave a league believing signups were running with no way in. A fault in the post is the
    bot's: the queue stops at the `post_info` job that posts it (#439, slice 6b), the window
    stays closed, and no reply carries the error's text."""
    db_path = await _seed(tmp_path)
    interaction = _interaction()
    interaction._signup_channel.send = AsyncMock(side_effect=RuntimeError("gateway closed"))

    await _open(await _cog(db_path), interaction)

    job = await stopped_job(db_path)
    assert job is not None and job["name"] == "post_info"
    assert not await _is_open(db_path)
    assert "gateway closed" not in _replied(interaction)


# ---------------------------------------------------------------------------
# /signup open — every refusal reaches the log channel (#442)
# ---------------------------------------------------------------------------


def _lines(cog) -> list[str]:
    """The lines the log channel was sent."""
    return list(cog.bot.log_channel.sent)


#: Every refusal `/signup open` makes: how the server is seeded, how the interaction is built,
#: the arguments, and a fragment of the reply.
SIGNUP_OPEN_REFUSALS = [
    pytest.param({"config": False}, {}, {}, "not configured", id="not-configured"),
    pytest.param({"signups_open": True}, {}, {}, "already open", id="already-open"),
    pytest.param({"stage": "PLACEMENTS"}, {}, {}, "can only be opened", id="wrong-stage"),
    pytest.param({"channel": None}, {}, {}, "put right", id="configuration-incomplete"),
    pytest.param({"slots": 0}, {}, {}, "time slot", id="no-time-slots"),
    pytest.param(
        {}, {}, {"close_time": "next tuesday-ish"}, "not a valid ISO 8601 datetime",
        id="unparseable-close-time",
    ),
    pytest.param({}, {}, {"track_ids": "1, 99999"}, "99999", id="unknown-track"),
    pytest.param({}, {"channel_found": False}, {}, "not found", id="channel-gone"),
]


@pytest.mark.parametrize("seed, built, args, said", SIGNUP_OPEN_REFUSALS)
async def test_every_signup_open_refusal_reaches_the_log_channel(
    tmp_path, seed, built, args, said
):
    """Each refusal answers the manager as before, opens nothing, leaves the window as it stood
    (closed, or open for the already-open case), and writes one line in the standard form.

    - Opening twice would post a second button and leave the first standing.
    - The wizard asks which slots a driver is available for; with none configured that question
      has no answers and the driver could not finish.
    - A channel configured and since deleted is refused after the defer, so the refusal
      arrives as a follow-up rather than a first response.
    """
    db_path = await _seed(tmp_path, **seed)
    cog = await _cog(db_path)
    interaction = _interaction(**built)
    interaction.client = cog.bot
    interaction.command.qualified_name = "signup open"

    await _open(cog, interaction, **args)

    assert said in _replied(interaction)
    interaction._signup_channel.send.assert_not_awaited()
    assert await _is_open(db_path) is bool(seed.get("signups_open"))
    [line] = _lines(cog)
    assert line.startswith("⛔ ")
    assert "/signup open" in line
    assert "refused for `Manager` (`<@42>`)" in line


# ---------------------------------------------------------------------------
# /signup close
# ---------------------------------------------------------------------------


async def test_closing_signups_that_are_not_open_is_refused(tmp_path):
    db_path = await _seed(tmp_path, signups_open=False)
    interaction = _interaction()

    await _close(await _cog(db_path), interaction)

    assert "not currently open" in _replied(interaction)


async def _close_league(tmp_path, *drivers: int, stage: str = "SIGNUPS"):
    """`setup_league` at *stage* with the window open, on a real change queue; each of *drivers*
    still filling in the wizard (Pending Signup Completion), their signup channel standing."""
    os.makedirs(str(tmp_path), exist_ok=True)
    league = await setup_league(tmp_path, stage=stage, signups_open=True)
    for user_id in drivers:
        await signing_up(league, user_id, state="PENDING_SIGNUP_COMPLETION")
        cid = SIGNUP_CHANNEL_BASE + user_id
        held = league._recording(recording_channel(cid, league.events))
        held.guild = league.guild
        held.set_permissions = AsyncMock()
        league.channels[cid] = held
    return league


def _league_manager(league):
    interaction = member_interaction(league.bot, user=tier_member("manager", member_id=77))
    interaction.guild = league.guild
    interaction.command = MagicMock(qualified_name="signup close")
    return interaction


async def _league_close(league):
    """League manager 77 runs `/signup close` on *league*; gives his interaction."""
    cog = SignupCog.__new__(SignupCog)
    cog.bot = league.bot
    interaction = _league_manager(league)
    await undecorate(SignupCog.signup_close)(cog, interaction)
    return interaction


async def test_an_empty_window_closes_without_asking(tmp_path):
    """Nobody is mid-signup, so there is nothing to confirm: manager 77's `/signup close` asks
    the close of the queue at once, named "Closing signups" for every line the queue writes of
    it, and once the queue has run the window is closed and his reply says signups closed."""
    league = await _close_league(tmp_path)

    interaction = await _league_close(league)

    assert [change["what"] for change in await _close_changes(league.db_path)] == [
        "Closing signups"
    ]
    await run_queue(league.bot)
    [window] = await league.rows("SELECT signups_open FROM signup_module_config WHERE id = 1")
    assert not window["signups_open"]
    assert "Signups closed" in updated_reply(interaction)


@pytest.mark.parametrize(
    "state",
    [
        "PENDING_SIGNUP_COMPLETION",
        "PENDING_ADMIN_APPROVAL",
        "AWAITING_CORRECTION_PARAMETER",
        "PENDING_DRIVER_CORRECTION",
    ],
)
async def test_every_in_progress_state_forces_a_confirmation(tmp_path, state):
    """Four states, each added for a reason. `AWAITING_CORRECTION_PARAMETER` was issue
    #129 — a driver parked there alone let the close go through with no confirmation."""
    db_path = await _seed(tmp_path, signups_open=True, in_progress=(state,))
    cog = await _cog(db_path)
    interaction = _interaction()

    await _close(cog, interaction)

    assert await _close_changes(db_path) == []
    assert isinstance(
        interaction.response.send_message.await_args.kwargs["view"], ConfirmCloseView
    )


async def test_the_confirmation_counts_and_names_the_drivers(tmp_path):
    """Under test mode, Liam (7000) is filling the wizard in and Marco (7001) awaits approval, both
    members of the server, and the fake driver Mock Alpha (7002), no member holding its ID, is
    filling its wizard in. The manager runs `/signup close`. The confirmation says the close will
    return 2 drivers to Not Signed Up, naming Liam and Mock Alpha by its test name and never by
    its ID, and that Marco keeps his place."""
    db_path = await _seed(
        tmp_path,
        signups_open=True,
        test_mode=True,
        in_progress=(
            "PENDING_SIGNUP_COMPLETION", "PENDING_ADMIN_APPROVAL", "PENDING_SIGNUP_COMPLETION",
        ),
    )
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE driver_profiles SET is_test_driver = 1, test_display_name = 'Mock Alpha' "
            "WHERE discord_user_id = '7002'"
        )
        await db.commit()
    liam, max_ = MagicMock(), MagicMock()
    liam.display_name = "Liam"
    max_.display_name = "Marco"
    interaction = _interaction(members={7000: liam, 7001: max_})

    await _close(await _cog(db_path), interaction)

    returned, kept = _replied(interaction).split("keep their place")
    assert "return 2 driver(s) to Not Signed Up" in returned
    assert "Liam" in returned
    assert "Mock Alpha" in returned
    assert "7002" not in returned
    assert "Marco" in kept


async def test_the_confirmation_counts_only_the_drivers_the_close_will_return(tmp_path):
    """Issue #128: it warned that every driver mid-signup would go to Not Signed Up, when the
    close returns only those still filling the form in. The three in review keep their place,
    and a manager told otherwise could abandon a close that was perfectly safe."""
    db_path = await _seed(
        tmp_path,
        signups_open=True,
        in_progress=(
            "PENDING_SIGNUP_COMPLETION",
            "PENDING_ADMIN_APPROVAL",
            "AWAITING_CORRECTION_PARAMETER",
            "PENDING_DRIVER_CORRECTION",
        ),
    )
    interaction = _interaction(members={})

    await _close(await _cog(db_path), interaction)

    replied = _replied(interaction)
    assert "return 1 driver(s) to Not Signed Up" in replied
    assert "3 driver(s) awaiting approval or a correction will keep their place" in replied


async def test_a_close_with_only_drivers_in_review_says_nobody_loses_their_signup(tmp_path):
    """The close is still confirmed — the spec lists every driver mid-signup — but nothing in
    it may suggest the driver is about to be dropped."""
    db_path = await _seed(
        tmp_path, signups_open=True, in_progress=("PENDING_ADMIN_APPROVAL",)
    )
    interaction = _interaction(members={})

    await _close(await _cog(db_path), interaction)

    assert await _close_changes(db_path) == []
    replied = _replied(interaction)
    assert "Nobody will lose their signup" in replied
    assert "7000" in replied
    assert "Not Signed Up" not in replied
    assert isinstance(
        interaction.response.send_message.await_args.kwargs["view"], ConfirmCloseView
    )


async def _give_signup_channel(db_path: str, discord_user_id: str, channel_id: int) -> None:
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO signup_wizard_records (created_at, last_activity_at, discord_user_id, signup_channel_id) "
            "VALUES ('2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00', ?, ?)",
            (discord_user_id, channel_id),
        )
        await db.commit()


async def test_each_driver_is_listed_with_their_signup_channel(tmp_path):
    """The spec names the drivers *and their signup channels*: a link a manager can follow to
    nudge a driver to finish before the window shuts on them."""
    db_path = await _seed(
        tmp_path,
        signups_open=True,
        in_progress=("PENDING_SIGNUP_COMPLETION", "PENDING_ADMIN_APPROVAL"),
    )
    await _give_signup_channel(db_path, "7000", 880001)
    await _give_signup_channel(db_path, "7001", 880002)
    interaction = _interaction(members={})

    await _close(await _cog(db_path), interaction)

    returned, kept = _replied(interaction).split("keep their place")
    assert "7000 — <#880001>" in returned
    assert "7001 — <#880002>" in kept


async def test_a_driver_with_no_signup_channel_is_listed_by_name_alone(tmp_path):
    """No wizard record — or one whose channel was never made — must not print a link to
    nowhere, nor drop the driver from the list."""
    db_path = await _seed(
        tmp_path,
        signups_open=True,
        in_progress=("PENDING_SIGNUP_COMPLETION", "PENDING_SIGNUP_COMPLETION"),
    )
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO signup_wizard_records (created_at, last_activity_at, discord_user_id, signup_channel_id) "
            "VALUES ('2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00', '7001', NULL)"
        )
        await db.commit()
    interaction = _interaction(members={})

    await _close(await _cog(db_path), interaction)

    replied = _replied(interaction)
    assert "- 7000\n" in replied
    assert "- 7001\n" in replied
    assert "<#" not in replied


def test_every_state_the_close_returns_is_one_the_confirmation_lists():
    """A state added to the close alone would drop drivers the confirmation never named, and
    one of them parked alone would let the close through with no confirmation at all."""
    from leaguebot.signup.services.window_close import RETURNED_BY_CLOSE
    from leaguebot.signup.services.signup_views import IN_PROGRESS_STATES

    assert RETURNED_BY_CLOSE <= IN_PROGRESS_STATES


async def test_a_driver_who_has_left_is_listed_by_id(tmp_path):
    """`get_member` gives nothing for someone who has left; the list must still name them
    so the count and the names agree."""
    db_path = await _seed(
        tmp_path, signups_open=True, in_progress=("PENDING_SIGNUP_COMPLETION",)
    )
    interaction = _interaction(members={})

    await _close(await _cog(db_path), interaction)

    assert "7000" in _replied(interaction)


async def test_a_long_list_of_drivers_is_truncated(tmp_path):
    """A division of thirty mid-signup would otherwise overflow the message Discord will
    accept, and the manager would see nothing at all."""
    db_path = await _seed(
        tmp_path,
        signups_open=True,
        in_progress=tuple("PENDING_SIGNUP_COMPLETION" for _ in range(13)),
    )
    interaction = _interaction(members={})

    await _close(await _cog(db_path), interaction)

    replied = _replied(interaction)
    assert "13 driver(s)" in replied
    assert "and 3 more" in replied


async def test_each_list_is_truncated_on_its_own(tmp_path):
    """A long review queue must not push a driver about to be dropped out of view."""
    db_path = await _seed(
        tmp_path,
        signups_open=True,
        in_progress=("PENDING_SIGNUP_COMPLETION",) * 12 + ("PENDING_ADMIN_APPROVAL",) * 12,
    )
    interaction = _interaction(members={})

    await _close(await _cog(db_path), interaction)

    returned, kept = _replied(interaction).split("keep their place")
    assert "return 12 driver(s)" in returned
    assert "and 2 more" in returned
    assert "and 2 more" in kept


async def test_the_confirmation_warns_what_closing_will_do(tmp_path):
    """The drivers are transitioned to Not Signed Up and would have to start again, so the
    warning is the manager's only chance to think better of it. The confirmation is the bot's
    shared confirm-or-keep panel whose press asks the queue (`AskOnConfirmView`), with
    "🔒 Close signups" and "Keep it" (#830)."""
    from leaguebot.framework.services.posting.one_shot_view import AskOnConfirmView

    db_path = await _seed(
        tmp_path, signups_open=True, in_progress=("PENDING_SIGNUP_COMPLETION",)
    )
    interaction = _interaction(members={})

    await _close(await _cog(db_path), interaction)

    assert "Not Signed Up" in _replied(interaction)
    view = interaction.response.send_message.await_args.kwargs["view"]
    assert isinstance(view, AskOnConfirmView)
    assert [button.label for button in view.children] == [CLOSE_SIGNUPS, KEEP]


BUTTON_MESSAGE_ID = 880088


async def _confirmation(tmp_path, *, in_progress=("PENDING_SIGNUP_COMPLETION",)):
    """Signups open on the Sign Up button message `BUTTON_MESSAGE_ID`, with *in_progress*
    drivers mid-signup: `/signup close` asks, and the view it asks with is returned with the
    database, the cog and the asking interaction. The close behind the view is the real one."""
    db_path = await _seed(tmp_path, signups_open=True, in_progress=in_progress)
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE signup_module_config SET signup_button_message_id = ?", (BUTTON_MESSAGE_ID,)
        )
        await db.commit()
    cog = await _cog(db_path)
    asked = _interaction(members={})
    asked.client = cog.bot
    asked.edit_original_response = AsyncMock()
    cog.bot.get_guild = MagicMock(return_value=asked.guild)

    await _close(cog, asked)

    view = asked.response.send_message.await_args.kwargs["view"]
    assert isinstance(view, ConfirmCloseView)
    return db_path, cog, asked, view


def _pressed(cog, *, member_id: int = 42, display_name: str = "Manager"):
    """A press on the confirmation's buttons by *member_id* (the manager who asked, unless told
    otherwise): its own interaction, whose response knows whether it has been used, whether by a
    reply or by editing the message its buttons are on, as a panel closes in place, and whose
    client is the bot, so a refusal's line lands where it is read."""
    interaction = _interaction()
    interaction.client = cog.bot
    interaction.user.id = member_id
    interaction.user.display_name = display_name
    state = {"done": False}

    async def _answer(*_args, **_kwargs):
        state["done"] = True

    interaction.response.is_done = MagicMock(side_effect=lambda: state["done"])
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.response.edit_message = AsyncMock(side_effect=_answer)
    return interaction


#: The close confirmation's two buttons: its act, and the shared "Keep it" (#830).
CLOSE_SIGNUPS = "\U0001f512 Close signups"
KEEP = "Keep it"
#: What the close confirmation itself reads once answered or lapsed, its buttons gone (#750);
#: kept, the shared panel's kept line (#830).
CLOSE_CONFIRMED = "✅ Confirmed. The outcome follows."
CLOSE_KEPT = "\u21a9\ufe0f Kept. Nothing was done from this confirmation."
CLOSE_LAPSED = (
    "⏱️ This confirmation lapsed. Nothing was done from it. "
    "Run `/signup close` again if it is still needed."
)
#: What the log says beneath its cancel or its lapse.
CLOSE_NOT_DONE = (
    "  Nothing was done from this confirmation. "
    "Run `/signup close` again if it is still needed."
)


async def test_confirming_reports_how_many_drivers_the_close_returned(tmp_path):
    """The reply and the log say what the close did, not what the confirmation feared. The log
    used to record `in_progress_drivers_discarded: true` whoever was waiting (issue #128).
    The number is the close's own, since a driver may have moved on while the buttons stood, and
    the log names it in words, "drivers returned to Not Signed Up" (#803). The
    line is headed "/signup close (force)", as a close confirmed over drivers still signing up
    always was.

    Kevin (105) and a second driver (107) are still filling in the wizard; manager 77 runs
    `/signup close`, presses "🔒 Close signups", and the queue runs the close, which returns both. The
    confirmation itself reads "✅ Confirmed. The outcome follows.", its buttons gone (#750). The
    close is named "Closing signups" for every line the queue writes of it, as a close asked with
    no confirmation and a timed close are: one change, named one way however it was asked."""
    league = await _close_league(tmp_path, 105, 107)
    asked = await _league_close(league)
    view = asked.response.send_message.await_args.kwargs["view"]
    press = _league_manager(league)

    await view.confirm.callback(press)
    assert panel_closings(press.response.edit_message) == [CLOSE_CONFIRMED]
    assert view.is_finished()
    assert [change["what"] for change in await _close_changes(league.db_path)] == [
        "Closing signups"
    ]
    await run_queue(league.bot)

    [window] = await league.rows("SELECT signups_open FROM signup_module_config WHERE id = 1")
    assert not window["signups_open"]
    assert "2 driver(s) still signing up were returned to Not Signed Up" in updated_reply(press)
    [log] = [line for line in league.bot.log_channel.sent if "| /signup close (force) |" in line]
    assert "| /signup close (force) | Success" in log
    assert "drivers returned to Not Signed Up: 2" in log
    assert "discarded" not in log


@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_cancelling_the_close_is_recorded_and_signups_stay_open(tmp_path):
    """A driver is mid-signup, `/signup close` asks, and the manager presses "Keep it": signups
    stay open, the confirmation itself reads "↩️ Kept. Nothing was done from this confirmation." with
    its buttons gone and no separate message sent (#750, #830), and one line records the cancel by
    them, saying the same and to run `/signup close` again if it is still needed."""
    db_path, cog, _asked, view = await _confirmation(tmp_path)
    press = _pressed(cog)

    await view.cancel.callback(press)

    assert await _is_open(db_path)
    assert panel_closings(press.response.edit_message) == [CLOSE_KEPT]
    press.response.send_message.assert_not_awaited()
    press.followup.send.assert_not_awaited()
    assert view.is_finished()
    [line] = _lines(cog)
    first, *beneath = line.splitlines()
    assert first.startswith("↩️ ")
    assert "/signup close" in first
    assert first.endswith("cancelled by `Manager` (`<@42>`)")
    assert beneath[0] == CLOSE_NOT_DONE


@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_a_close_confirmation_left_unanswered_is_recorded_and_its_buttons_taken_down(
    tmp_path,
):
    """A driver is mid-signup, `/signup close` asks, and nobody presses anything for five
    minutes: signups stay open, one line records the lapse as started by the manager, saying
    nothing was done from this confirmation, and the command's own reply itself reads "⏱️ This
    confirmation lapsed. Nothing was done from it. Run `/signup close` again if it is still
    needed.", its buttons gone (#750). The
    confirmation noted itself open on the queue as it was posted, naming the manager and the
    command as its lapse line does, so that a stop while it stood would have the next start record
    the same lapse, "It lapsed when the bot stopped." beneath (#750)."""
    db_path, cog, asked, view = await _confirmation(tmp_path)
    await settle_background()
    await run_queue(cog.bot)
    asked.edit_original_response.reset_mock()

    await view.on_timeout()

    assert await _is_open(db_path)
    [line] = _lines(cog)
    first, *beneath = line.splitlines()
    assert first.startswith("⌛ ")
    assert "/signup close" in first
    assert first.endswith("lapsed unconfirmed (started by `Manager` (`<@42>`))")
    assert beneath[0] == CLOSE_NOT_DONE
    assert panel_closings(asked.edit_original_response) == [CLOSE_LAPSED]
    lapse = line.removesuffix("\n" + chr(0x2015) * 36).replace("`<@42>`", "<@42>")
    assert lapses_at_next_start(await change_rows(db_path)) == [
        f"{lapse}\n  It lapsed when the bot stopped."
    ]


@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
@pytest.mark.parametrize("ending", ["lapsed", "kept"])
async def test_a_close_confirmation_never_says_signups_are_open_once_the_module_is_off(
    tmp_path, ending
):
    """The season is in Configuration, the one stage a live season lets the signup module be
    switched at. `/signup open` is refused there: the window stands open only because an earlier
    close was discarded, and Kevin (105) is still mid-signup. Manager 77 runs `/signup close` and
    leaves the confirmation unanswered; meanwhile `/module disable signup` closes signups and
    returns Kevin. The confirmation then lapses, or Manager presses "Keep it". Neither the panel
    nor the log says signups remain open: both say nothing was done from this confirmation, and
    the lapse and the log line say to run `/signup close` again if it is still needed (#979)."""
    from leaguebot.core.cogs.module_cog import ModuleCog

    league = await _close_league(tmp_path, 105, stage="CONFIGURATION")
    asked = await _league_close(league)
    view = asked.response.send_message.await_args.kwargs["view"]
    switching = _league_manager(league)
    switching.command = MagicMock(qualified_name="module disable")
    modules = ModuleCog.__new__(ModuleCog)
    modules.bot = league.bot
    await modules._disable_signup(switching)
    await run_queue(league.bot)
    assert not await league.bot.module_service.is_enabled("signup")
    [window] = await league.rows("SELECT signups_open FROM signup_module_config WHERE id = 1")
    assert not window["signups_open"]

    if ending == "lapsed":
        await view.on_timeout()
        closed, expected, mark = asked.edit_original_response, CLOSE_LAPSED, "⌛ "
    else:
        press = _league_manager(league)
        await view.cancel.callback(press)
        closed, expected, mark = press.response.edit_message, CLOSE_KEPT, "↩️ "
    await settle_background()

    assert panel_closings(closed) == [expected]
    lines = [str(line) for line in league.bot.log_channel.sent]
    [line] = [each for each in lines if each.startswith(f"{mark}`/signup close`")]
    assert line.splitlines()[1] == CLOSE_NOT_DONE
    assert not any("remain open" in each for each in lines)


async def test_a_close_run_again_replaces_the_older_confirmation(tmp_path):
    """A driver is mid-signup and Manager runs `/signup close`, then Sam does, neither answering:
    Manager's confirmation closes in place saying a newer one has replaced it, Sam's stays live,
    and signups stay open (#922)."""
    from tests.support.change_queue import another_manager, assert_only_the_newer_stands

    db_path, cog, first, older = await _confirmation(tmp_path)
    second = _interaction(members={})
    second.user = another_manager()
    second.client = cog.bot
    second.edit_original_response = AsyncMock()

    await _close(cog, second)
    await settle_background()

    newer = second.response.send_message.await_args.kwargs["view"]
    assert_only_the_newer_stands(older, newer, first.edit_original_response)
    assert await _is_open(db_path)


@pytest.mark.parametrize("button", ["confirm", "cancel"])
async def test_only_the_manager_who_asked_may_answer_the_close_confirmation(tmp_path, button):
    """A driver is mid-signup and Manager (42) runs `/signup close`, which asks. Sam (43), another
    member, presses "🔒 Close signups" or "Keep it" on it. Sam is told "⛔ Not your action.", one
    refusal line records it naming the command and Sam, as the shared confirm-or-keep panel names
    them (#830), and nothing else happens: no close is asked, no cancel is recorded, signups stay
    open, and the confirmation stands as it was, buttons and all."""
    db_path, cog, _asked, view = await _confirmation(tmp_path)
    press = _pressed(cog, member_id=43, display_name="Sam")

    await getattr(view, button).callback(press)

    assert "⛔ Not your action." in _replied(press)
    [line] = _lines(cog)
    assert line.startswith("⛔ ")
    assert line.startswith("⛔ `/signup close` refused for `Sam` (`<@43>`)")
    assert await _close_changes(db_path) == []
    assert await _is_open(db_path)
    assert panel_closings(press.response.edit_message) == []
    assert not view.is_finished()


async def test_a_close_confirmation_answers_one_press_only(tmp_path):
    """A driver is mid-signup and `/signup close` asks. The manager presses Confirm Close, and
    then, before the close has run, presses Cancel on the same confirmation. The Cancel is told
    "ℹ️ This confirmation has already been answered.", one refusal line records it, no cancel is
    recorded, and the one close the Confirm asked stands."""
    db_path, cog, _asked, view = await _confirmation(tmp_path)

    await view.confirm.callback(_pressed(cog))
    second = _pressed(cog)
    await view.cancel.callback(second)

    assert "ℹ️ This confirmation has already been answered." in _replied(second)
    [line] = _lines(cog)
    assert line.startswith("⛔ ")
    assert "refused for `Manager` (`<@42>`)" in line
    assert len(await _close_changes(db_path)) == 1


# (what changed after `/signup close` asked, as SQL on the window; what the refusal says)
_SINCE_ASKED = [
    pytest.param(
        "UPDATE signup_module_config SET signups_open = 0, signup_button_message_id = NULL",
        ("Signups are no longer open. Nothing was closed.",),
        id="closed since",
    ),
    pytest.param(
        f"UPDATE signup_module_config SET signup_button_message_id = {BUTTON_MESSAGE_ID + 1}",
        ("Signups were reopened since this was asked. Nothing was closed.", "/signup close"),
        id="reopened since",
    ),
    pytest.param(
        "UPDATE signup_module_config SET close_at = '2099-06-15T20:00:00+00:00'",
        ("auto-close", "<t:", "`/signup close-time cancel`"),
        id="close time armed since",
    ),
]


@pytest.mark.parametrize("change, refusal", _SINCE_ASKED)
async def test_confirming_a_close_whose_window_has_changed_is_refused(tmp_path, change, refusal):
    """A driver is mid-signup and `/signup close` asks. Before the manager presses "🔒 Close
    signups", the window changes: it was closed, closed and reopened on a new Sign Up button, or
    given a close time. The press is refused with the reason (the armed case in the command's
    own words, stating the time and naming `/signup close-time cancel`), one refusal line names
    the command, `/signup close`, and the manager (#830), and nothing is closed: the driver is not returned,
    no notice is posted and no close is asked of the queue, the window is as the change left it,
    and no close is audited."""
    db_path, cog, asked, view = await _confirmation(tmp_path)
    async with get_connection(db_path) as db:
        await db.execute(change)
        await db.commit()
    before = await SignupModuleService(db_path).get_config()
    press = _pressed(cog)

    await view.confirm.callback(press)

    replied = _replied(press)
    for text in refusal:
        assert text in replied
    [line] = _lines(cog)
    assert line.startswith("⛔ ")
    assert line.startswith("⛔ `/signup close` refused for `Manager` (`<@42>`)")
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT current_state FROM driver_profiles")
        assert [row[0] for row in await cursor.fetchall()] == ["PENDING_SIGNUP_COMPLETION"]
    asked._signup_channel.send.assert_not_awaited()
    assert [row for row in await change_rows(db_path) if row["kind"] == "signup.close"] == []
    assert await SignupModuleService(db_path).get_config() == before
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) FROM audit_entries WHERE change_type = 'SIGNUP_FORCE_CLOSE'"
        )
        assert (await cursor.fetchone())[0] == 0
