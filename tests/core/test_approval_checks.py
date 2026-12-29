"""The checks a season's approval makes, read by a service rather than the cog (#439, slice 4a).

The approval is judged twice: at the press, by the cog, and again when it comes up to run on the
change queue, by the change type, which may import no cog. So the two reads both make, the
divisions' channels and the unsettled signups, live in `core/services/seasons/approval_checks.py`, and the
cog's methods call them. The cog's own tests (`test_placements_confirmation.py`) still pin every
case through the cog; these pin that the service gives the same answers on its own.
"""
from __future__ import annotations

from collections.abc import Mapping
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.channel_faults import answer_attachments, server_holding, server_without
from tests.support.division_roles import role_server
from tests.support.switches import answer_switch

SERVER_ID = 22071
SEASON_ID = 7


@pytest.fixture
async def db_path(tmp_path):
    """Season id 7 in Placements: Pro with its lineup channel 100 and calendar channel 101, Am
    with no lineup channel, and Gone, cancelled, with neither."""
    path = str(tmp_path / "approval_checks.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, 1, 2, 3)",
            (SERVER_ID,),
        )
        await db.execute(
            "INSERT INTO seasons (id, start_date, status, season_number, stage) "
            "VALUES (?, '2026-11-01', 'SETUP', 3, 'PLACEMENTS')",
            (SEASON_ID,),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, mention_role_id, tier, "
            "lineup_channel_id, calendar_channel_id, status) VALUES "
            "(1, ?, 'Pro', 1, 1, 100, 101, 'SETUP'), "
            "(2, ?, 'Am', 1, 2, NULL, 201, 'SETUP'), "
            "(3, ?, 'Gone', 1, 3, NULL, NULL, 'CANCELLED')",
            (SEASON_ID, SEASON_ID, SEASON_ID),
        )
        await db.commit()
    return path


def _modules(*, weather=False, results=False, attendance=False):
    modules = MagicMock()
    answer_switch(modules, "weather", weather)
    answer_switch(modules, "results", results)
    answer_switch(modules, "attendance", attendance)
    return modules


def _guild(
    *,
    gone: tuple[int, ...] = (),
    unreadable: tuple[int, ...] = (),
    unusable: Mapping[int, tuple[str, ...]] = {},
):
    """A server holding every channel but those *gone*, which a fetch reports not found, and
    those *unreadable*, out of the cache and whose fetch fails with a server error. A channel in
    *unusable* is there, the bot denied the permissions it maps to in it."""
    return server_holding(gone=gone, unreadable=unreadable, unusable=unusable)


def _faults_bot(db_path, modules):
    """A bot carrying *modules*, the database, attendance's service and the image module's drawing,
    no picture attaching a file, and the hook a division's channel faults are read through, core's
    part and each module's signed up to it by the builder's own sign-up."""
    from types import SimpleNamespace

    from leaguebot.__main__ import _sign_up_to_division_channel_faults_read
    from leaguebot.attendance.services.check_in.attendance_config_service import AttendanceService

    bot = SimpleNamespace(
        module_service=modules,
        db_path=db_path,
        attendance_service=AttendanceService(db_path),
        image_drawing=answer_attachments(MagicMock()),
    )
    _sign_up_to_division_channel_faults_read(bot)
    return bot


@pytest.mark.parametrize("pro_lineup", [
    "deleted",
    "cannot be told",
    "unusable",
    "no picture to attach",
    "no picture can be attached",
])
async def test_the_channel_faults_are_read_by_the_service(db_path, pro_lineup):
    """With every module off, Am has no lineup channel and Pro's lineup channel 100 has been
    deleted from the server. The service names both, with the command that sets each, and asks
    nothing of the cancelled division. Where Discord cannot say whether channel 100 is there (a
    server error), it is taken as there: a check that could not tell does not refuse a season.
    Where channel 100 is there but the bot lacks Embed Links in it, which a lineup needs, Pro's
    lineup channel is named with the permission it lacks. Where the bot lacks Attach Files there,
    Pro's lineup channel is named for it only with lineup pictures on, a lineup otherwise
    attaching nothing. Core's part and each module's are asked through the hook the builder signs
    them up to, and each module, being off, names none."""
    from tests.support.review_workflows import run_check

    guild = {
        "deleted": _guild(gone=(100,)),
        "cannot be told": _guild(unreadable=(100,)),
        "unusable": _guild(unusable={100: ("embed_links",)}),
        "no picture to attach": _guild(unusable={100: ("attach_files",)}),
        "no picture can be attached": _guild(unusable={100: ("attach_files",)}),
    }[pro_lineup]
    bot = _faults_bot(db_path, _modules())
    if pro_lineup == "no picture can be attached":
        answer_attachments(bot.image_drawing, "lineup")

    faults = await run_check("division_channel_faults", bot, db_path, SEASON_ID, guild)

    pro = {
        "deleted": [
            "**Pro**'s lineup channel is no longer on the server — `/division lineup-channel`."
        ],
        "cannot be told": [],
        "unusable": [
            "**Pro**'s lineup channel is missing permissions the bot needs there: Embed Links — "
            "give the bot them, or `/division lineup-channel`."
        ],
        "no picture to attach": [],
        "no picture can be attached": [
            "**Pro**'s lineup channel is missing permissions the bot needs there: Attach Files — "
            "give the bot them, or `/division lineup-channel`."
        ],
    }[pro_lineup]
    assert faults == pro + [
        "**Am** has no lineup channel — `/division lineup-channel`.",
    ]


async def test_each_division_s_module_channels_follow_its_own_in_the_modules_order(db_path):
    """Every module on. Pro's lineup channel 100, results channel 120 and attendance channel 131
    are gone from the server, its other channels there; Am has no lineup, weather, results,
    standings, verdicts, RSVP or attendance channel. Each module answers for its own channels
    through the hook the builder signs them up to, and the faults read division by division, in
    tier order: the division's own lineup and calendar channels first, then weather's, results'
    and attendance's, as they read before the modules answered for them. The cancelled division
    is asked nothing."""
    from tests.support.review_workflows import run_check

    async with get_connection(db_path) as db:
        await db.execute("UPDATE divisions SET forecast_channel_id = 110 WHERE id = 1")
        await db.execute(
            "INSERT INTO division_results_config (division_id, results_channel_id, "
            "standings_channel_id, penalty_channel_id) VALUES (1, 120, 121, '122')"
        )
        await db.execute(
            "INSERT INTO attendance_division_config (division_id, rsvp_channel_id, "
            "attendance_channel_id) VALUES (1, '130', '131')"
        )
        await db.commit()
    bot = _faults_bot(db_path, _modules(weather=True, results=True, attendance=True))

    faults = await run_check(
        "division_channel_faults", bot, db_path, SEASON_ID, _guild(gone=(100, 120, 131))
    )

    assert faults == [
        "**Pro**'s lineup channel is no longer on the server — `/division lineup-channel`.",
        "**Pro**'s results channel is no longer on the server — `/results channel results`.",
        "**Pro**'s attendance channel is no longer on the server — "
        "`/attendance channel attendance`.",
        "**Am** has no lineup channel — `/division lineup-channel`.",
        "**Am** has no weather channel — `/weather channel`.",
        "**Am** has no results channel — `/results channel results`.",
        "**Am** has no standings channel — `/results channel standings`.",
        "**Am** has no verdicts channel — `/results channel verdicts`.",
        "**Am** has no RSVP channel — `/attendance channel rsvp`.",
        "**Am** has no attendance channel — `/attendance channel attendance`.",
    ]


def _cannot_grant(division: str, why: str) -> str:
    return f"**{division}**'s role: {why}"


_ABOVE = (
    "<@&{}> sits at or above my own highest role, so Discord will not let me grant it. "
    "Move my role above it in the server's role list, then try again."
)
_NO_MANAGE_ROLES = (
    "I cannot grant any role: the bot is missing the **Manage Roles** permission. "
    "Grant it, then try again."
)


@pytest.mark.xfail(strict=True, reason="#1111: no check judges the divisions' roles")
@pytest.mark.parametrize("server, faults", [
    pytest.param({}, [], id="every-role-grantable"),
    pytest.param(
        {"gone": (872, 873)}, ["**Am**'s role is no longer on the server — `/division amend`."],
        id="deleted",
    ),
    pytest.param(
        {"above_the_bot": True},
        [_cannot_grant("Am", _ABOVE.format(872)), _cannot_grant("Pro", _ABOVE.format(871))],
        id="above-the-bot",
    ),
    pytest.param(
        {"manage_roles": False},
        [_cannot_grant("Am", _NO_MANAGE_ROLES), _cannot_grant("Pro", _NO_MANAGE_ROLES)],
        id="no-manage-roles",
    ),
    pytest.param(None, [], id="no-server"),
])
async def test_the_division_role_faults_are_read_by_the_service(db_path, server, faults):
    """Am (role 872) is the first tier, Pro (871) the fourth, and Gone (873), cancelled, the third.
    The service names each division whose role a driver could not be given, one line a division,
    lowest tier first: Am where its role has been deleted, and both where the roles sit above the
    bot's own or the bot is without Manage Roles, in the words the role is refused in when set.
    Gone is passed over, even with its role deleted too. Where every role can be granted it names
    none, and handed no server it judges nothing [COR-CNF-054]."""
    from leaguebot.core.services.seasons.approval_checks import division_role_faults

    async with get_connection(db_path) as db:
        await db.execute("UPDATE divisions SET mention_role_id = 870 + id")
        await db.execute("UPDATE divisions SET tier = 4 WHERE id = 1")
        await db.execute("UPDATE divisions SET tier = 1 WHERE id = 2")
        await db.commit()
    guild = None if server is None else role_server(MagicMock(), **server)

    assert await division_role_faults(db_path, SEASON_ID, guild) == faults


@pytest.mark.parametrize("found, denied, member, answer", [
    pytest.param("cached", (), True, ("PRESENT", ()), id="cached, every need held"),
    pytest.param(
        "cached", ("read_message_history",), True, ("UNUSABLE", ("Read Message History",)),
        id="cached, a needed permission missing",
    ),
    pytest.param(
        "cached", ("send_messages",), True, ("UNUSABLE", ("Send Messages",)),
        id="cached, cannot send",
    ),
    pytest.param(
        "cached", ("embed_links",), True, ("PRESENT", ()),
        id="cached, a permission not needed missing",
    ),
    pytest.param("fetched", (), True, ("PRESENT", ()), id="fetched"),
    pytest.param("not found", (), True, ("GONE", ()), id="not found"),
    pytest.param("forbidden", (), True, ("UNUSABLE", ("View Channel",)), id="forbidden"),
    pytest.param("server error", (), True, discord.HTTPException, id="server error"),
    pytest.param("cached", (), False, Exception, id="no member"),
])
async def test_channel_presence_answers_only_what_discord_proves(found, denied, member, answer):
    """Channel 100 is judged against what a channel needs to be reposted in: View Channel, Send
    Messages and Read Message History. Found in the cache, or fetched, with every one held it is
    there; lacking Read Message History, or Send Messages though it can see the channel, it is
    unusable, named by what it lacks, and lacking only
    Embed Links, which is not needed, it is there. A fetch Discord answers not found proves it
    gone, and one Discord refuses the bot proves it unusable, lacking View Channel. Anything else
    is not an answer: a server error, or a server whose bot member cannot be read, raises."""
    from leaguebot.core.models.channel_needs import READ_HISTORY, SEND, VIEW
    from leaguebot.core.services.seasons.approval_checks import channel_presence

    if found == "cached":
        guild = server_holding(unusable={100: denied})
    else:
        guild = server_holding(
            gone=(100,) if found == "not found" else (),
            unreadable=(100,) if found == "server error" else (),
            forbidden=(100,) if found == "forbidden" else (),
        )
        if found == "fetched":
            guild.get_channel = MagicMock(return_value=None)
            guild.fetch_channel = AsyncMock(return_value=MagicMock())
    if not member:
        guild.me = None
    needs = (VIEW, SEND, READ_HISTORY)

    if isinstance(answer, type):
        with pytest.raises(answer):
            await channel_presence(guild, 100, needs)
        return
    presence = await channel_presence(guild, 100, needs)
    assert (presence.state.name, tuple(presence.missing)) == answer


#: A fake driver's account: an ID no Discord account holds.
_GHOST = 9000000000000000001

@pytest.mark.parametrize(
    "asked, gone, listed",
    [
        pytest.param(
            {}, None,
            ["**Alice** — not yet placed", "**Bob** — awaiting approval",
             "**3** — correcting their signup", "**Ghost** — not yet placed"],
            id="for the review",
        ),
        pytest.param(
            {"in_code": True}, None,
            ["**`Alice`** — not yet placed", "**`Bob`** — awaiting approval",
             "**`3`** — correcting their signup", "**`Ghost`** — not yet placed"],
            id="for a refusal",
        ),
        pytest.param(
            {}, {1, 2},
            ["**Alice** — not yet placed, and has left the server",
             "**Bob** — awaiting approval, and has left the server",
             "**3** — correcting their signup", "**Ghost** — not yet placed"],
            id="for the review, two having left",
        ),
        pytest.param(
            {"in_code": True}, {1, 2},
            ["**`Alice`** — not yet placed, and has left the server",
             "**`Bob`** — awaiting approval, and has left the server",
             "**`3`** — correcting their signup", "**`Ghost`** — not yet placed"],
            id="for a refusal, two having left",
        ),
    ],
)
async def test_the_unsettled_signups_are_read_by_the_service(db_path, asked, gone, listed):
    """Alice is not yet placed, Bob awaits approval, driver 3 is correcting their signup, and
    two others are placed or signed out; Ghost, a fake driver, is not yet placed. The service names
    the four unsettled, each by the name signup holds for them, asked through the hook a driver's
    name is read by as the builder makes it and signup's wiring signs signup up to it; driver 3,
    with no signup, by their user id; Ghost by its test name. Each is named plain for the
    placements review, which the league's members read, and in code where the caller asks for it
    (`in_code`), as a private refusal to confirm does. Handed no server, it marks nobody. Handed
    the league's, which Alice and Bob have left, it says of each beside where they stand that they
    have left it [COR-REV-073], and never of Ghost, whom Discord does not know either."""
    from types import SimpleNamespace

    from leaguebot.core.services.seasons.approval_checks import unsettled_signups
    from leaguebot.framework.utils.hooks import AwaitedHook
    from leaguebot.signup.services.signup_module_service import SignupModuleService
    from leaguebot.signup.wiring import sign_up_to_driver_names_read

    async with get_connection(db_path) as db:
        for user_id, state, name in (
            ("1", "UNASSIGNED", "Alice"),
            ("2", "PENDING_ADMIN_APPROVAL", "Bob"),
            ("3", "PENDING_DRIVER_CORRECTION", None),
            ("4", "ASSIGNED", "Placed"),
            ("5", "NOT_SIGNED_UP", "Left"),
        ):
            await db.execute(
                "INSERT INTO driver_profiles (discord_user_id, current_state) VALUES (?, ?)",
                (user_id, state),
            )
            if name:
                await db.execute(
                    "INSERT INTO signup_records (created_at, season_id, discord_user_id, "
                    "server_display_name) VALUES ('2026-01-01T00:00:00+00:00', ?, ?, ?)",
                    (SEASON_ID, user_id, name),
                )
        await db.execute(
            "INSERT INTO driver_profiles (discord_user_id, current_state, is_test_driver, "
            "test_display_name) VALUES (?, 'UNASSIGNED', 1, 'Ghost')",
            (str(_GHOST),),
        )
        await db.commit()

    if gone is not None:
        asked = {**asked, "guild": server_without({*gone, _GHOST})}
    bot = SimpleNamespace(db_path=db_path, signup_module_service=SignupModuleService(db_path),
                          driver_names_read=AwaitedHook())
    sign_up_to_driver_names_read(bot)

    unsettled = await unsettled_signups(db_path, bot.driver_names_read, **asked)

    assert sorted(unsettled) == sorted(listed)


def _division(division_id: int, name: str):
    from types import SimpleNamespace

    return SimpleNamespace(id=division_id, name=name)


def _round(at, status="NOT_RUN"):
    from types import SimpleNamespace

    return SimpleNamespace(scheduled_at=at, status=status)


def test_the_divisions_with_no_rounds_are_named_in_order():
    """The core specification's approval: a season is approved only with a round in every
    division. Pro holds one round, Am and Academy none; the check names Am and Academy, in the
    order given, and none where every division holds a round."""
    from datetime import datetime, timezone

    from leaguebot.core.services.seasons import approval_checks

    at = datetime(2026, 11, 20, 19, tzinfo=timezone.utc)
    divisions = [_division(1, "Pro"), _division(2, "Am"), _division(3, "Academy")]

    assert approval_checks.divisions_without_rounds(
        divisions, {1: [_round(at)], 2: [], 3: []}
    ) == ["Am", "Academy"]
    assert approval_checks.divisions_without_rounds(divisions[:1], {1: [_round(at)]}) == []


def test_a_division_holding_two_rounds_at_one_moment_is_named_once():
    """No two rounds of a division may share a moment. Pro holds three rounds, two at 19:00 on
    20 November, and Am two at different moments; the check names Pro once, with the moment
    repeated as Discord shows it, and Am not at all. A cancelled round holds no moment: where Pro
    holds a cancelled round and a round still to be run at 19:00, the check names no division."""
    from datetime import datetime, timedelta, timezone

    from leaguebot.core.services.seasons import approval_checks
    from leaguebot.utils.messages import discord_ts

    at = datetime(2026, 11, 20, 19, tzinfo=timezone.utc)
    later = at + timedelta(days=7)
    divisions = [_division(1, "Pro"), _division(2, "Am")]

    assert approval_checks.duplicate_round_times(
        divisions, {1: [_round(at), _round(at), _round(later)], 2: [_round(at), _round(later)]}
    ) == [f"**Pro** has multiple rounds scheduled at {discord_ts(at)}"]
    assert approval_checks.duplicate_round_times(
        divisions[:1], {1: [_round(at, "CANCELLED"), _round(at), _round(later)]}
    ) == []


#: The refusal signup gives a season's approval while it is on and its signup channel unset: the
#: words the manager reads, and the reason the log line carries, as core gave them until #286.
_NO_SIGNUP_CHANNEL = (
    "\u274c Season cannot be approved \u2014 signup module is enabled but missing required "
    "configuration:\n- **Signup channel** (use `/signup channel`)",
    "signup module is enabled but missing required configuration:\n"
    "**Signup channel** (use `/signup channel`)",
)


@pytest.mark.parametrize(
    "enabled, config, refused",
    [
        pytest.param(True, MagicMock(signup_channel_id=None), [_NO_SIGNUP_CHANNEL],
                     id="no-signup-channel"),
        pytest.param(True, MagicMock(signup_channel_id=55), [], id="channel-set"),
        pytest.param(True, None, [], id="no-configuration"),
        pytest.param(False, MagicMock(signup_channel_id=None), [], id="signup-off"),
    ],
)
async def test_the_signup_module_lacks_only_its_channel_while_it_is_on(enabled, config, refused):
    """Results off; signup on with its signup channel unset, on with it set, on with no signup
    configuration at all, or off with the channel unset. Signup's refusals are read through the
    hook a season's confirmation is refused through, as signup's wiring signs them up: a season's
    approval is refused only while signup is on and its channel unset, in today's words, word for
    word; signup refuses the review only while its channel is unset, naming `/signup channel` and
    `/season placements-review`, and never the configuration's confirmation."""
    from leaguebot.core.services.seasons.confirmation_refusals import Confirmation, read_refusals
    from tests.support.review_workflows import (
        sign_up_confirmation_refused,
        sign_up_signup_refusals,
    )

    bot = MagicMock()
    bot.db_path = ":memory:"
    answer_switch(bot.module_service, "results", False)
    answer_switch(bot.module_service, "signup", enabled)
    bot.signup_module_service.get_config = AsyncMock(return_value=config)
    sign_up_confirmation_refused(bot)
    sign_up_signup_refusals(bot)

    approval = await read_refusals(bot.confirmation_refused, SEASON_ID, Confirmation.APPROVAL)
    assert [(r.message, r.reason) for r in approval] == refused
    review = await read_refusals(bot.confirmation_refused, SEASON_ID, Confirmation.REVIEW)
    if refused:
        assert len(review) == 1 and review[0].reason is None
        for words in ("No signup channel is set", "/signup channel", "/season placements-review"):
            assert words in review[0].message, words
    else:
        assert review == []
    configuration = Confirmation.CONFIGURATION
    assert await read_refusals(bot.confirmation_refused, SEASON_ID, configuration) == []


def test_core_names_no_signup_setting():
    """Core's season checks hold no signup rule: `approval_checks` defines no `SignupSettings`,
    `SignupModuleSettings` or `signup_prerequisite_problems`, and no function of it or of the
    season review's workflows is handed signup's service."""
    import inspect

    from leaguebot.core.services.seasons import approval_checks, season_review_workflows

    for name in ("SignupSettings", "SignupModuleSettings", "signup_prerequisite_problems"):
        assert not hasattr(approval_checks, name), name
    handed = sorted(
        f"{module.__name__}.{name}"
        for module in (approval_checks, season_review_workflows)
        for name, function in vars(module).items()
        if inspect.isfunction(function) and function.__module__ == module.__name__
        and "signup_module_service" in inspect.signature(function).parameters
    )
    assert handed == []
