"""Every refusal of the `/driver` commands is recorded in the log channel (#482).

The rule is the core specification's [COR-LOG-011]: a refusal is recorded as one
line naming the member, what was refused and why. Each case below turns a league manager away at
one of the driver cog's own checks, and expects today's reply, seen by them alone, and exactly one
standard refusal line. `/driver reassign`'s stage refusal goes through the shared season gate,
which already records it, and is not a case here. `/driver assign`, `unassign`, `move`, `release`,
`sack` and `reassign` are changes on the queue (#283), whose refusals beyond the cog's own are the
change's, pinned with their lines against a real database in `test_driver_assign.py`,
`test_driver_unassign.py`, `test_driver_move.py`, `test_driver_release.py`, `test_sack_driver.py`
and `test_driver_reassign.py`.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.core.cogs.driver_cog import DriverCog
from leaguebot.core.models.driver_profile import DriverState
from leaguebot.core.models.season import SeasonStage
from leaguebot.core.services.seasons.season_service import SeasonImmutableError
from leaguebot.core.services.drivers.team_service import TeamReference
from tests.support.teams import resolves_as_typed
from tests.support.undecorate import undecorate

MANAGER_ID = 4242
DRIVER_ID = 5151
PROFILE_ID = 55
DIVISIONS = {"Pro": (21, "Pro"), "Academy": (22, "Academy")}

#: The marks a reply may open with, which the refusal line leaves out of its reason.
_REPLY_MARKS = ("❌", "⛔", "⚠️", "⚠", "ℹ️", "ℹ", "⏳", "⛓", "⏸️", "⏸")


def _reason(reply: str) -> str:
    """The reason a refusal line gives: the reply's first line, without its opening mark."""
    first = reply.strip().splitlines()[0].strip()
    for mark in _REPLY_MARKS:
        if first.startswith(mark):
            return first[len(mark):].lstrip("️").strip()
    return first


def _cog() -> DriverCog:
    """A driver cog whose every check passes, until a case makes one refuse."""
    cog = DriverCog.__new__(DriverCog)
    bot = MagicMock()
    bot.driver_service.current_account = AsyncMock(side_effect=lambda a: str(a))
    bot.season_service.get_setup_or_active_season = AsyncMock(
        return_value=SimpleNamespace(id=7, stage=SeasonStage.PLACEMENTS)
    )
    bot.season_service.get_confirmed_season = AsyncMock(
        return_value=SimpleNamespace(id=7, stage=SeasonStage.ONGOING)
    )
    bot.season_service.assert_season_mutable = AsyncMock()
    bot.placement_service.resolve_division = AsyncMock(
        side_effect=lambda season_id, name: DIVISIONS.get(name)
    )
    bot.team_service.resolve_division_team = resolves_as_typed()
    bot.driver_service.get_profile = AsyncMock(
        return_value=SimpleNamespace(id=PROFILE_ID, current_state=DriverState.UNASSIGNED)
    )
    bot.output_router.post_log = AsyncMock()
    # The signup module is on: with it off, `/driver assign` takes a member with no profile and
    # `/driver reject` an Assigned driver (#624), both pinned in their own files.
    bot.module_service.is_enabled = AsyncMock(return_value=True)
    cog.bot = bot
    return cog


def _interaction(cog: DriverCog, command: str) -> MagicMock:
    """`/<command>` run by the manager Alex on the league's server, answering as Discord's does.

    The server is the bot's own stand-in, so that a case may make a member gone from it.
    """
    state = {"done": False}

    async def _answer(*_args, **_kwargs):
        state["done"] = True

    interaction = MagicMock()
    interaction.client = cog.bot
    interaction.guild = cog.bot.guild
    interaction.command.qualified_name = command
    interaction.user.id = MANAGER_ID
    interaction.user.display_name = "Alex"
    interaction.response.is_done = MagicMock(side_effect=lambda: state["done"])
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.followup.send = AsyncMock()
    return interaction


def _driver() -> MagicMock:
    member = MagicMock()
    member.id = DRIVER_ID
    member.display_name = "Racer"
    member.remove_roles = AsyncMock()
    return member


def _not_placing(bot):
    bot.season_service.get_setup_or_active_season = AsyncMock(
        return_value=SimpleNamespace(id=7, stage=SeasonStage.ONGOING)
    )


def _races_ended(bot):
    """The season's races have ended (Pending completion): no stage `/driver assign` places a
    driver in, seated or not."""
    bot.season_service.get_setup_or_active_season = AsyncMock(
        return_value=SimpleNamespace(id=7, stage=SeasonStage.PENDING_COMPLETION)
    )


def _archived(bot):
    bot.season_service.assert_season_mutable = AsyncMock(side_effect=SeasonImmutableError())


def _not_ongoing(bot):
    bot.season_service.get_confirmed_season = AsyncMock(return_value=None)


def _no_team(bot):
    bot.team_service.resolve_division_team = AsyncMock(
        return_value=TeamReference(refusal="No team of this division has the shorthand `X`.")
    )


def _no_profile(bot):
    bot.driver_service.get_profile = AsyncMock(return_value=None)


def _placed(bot):
    bot.driver_service.get_profile = AsyncMock(
        return_value=SimpleNamespace(id=PROFILE_ID, current_state=DriverState.ASSIGNED)
    )


def _past_account_gone(bot):
    """Racer's account is a past one, and the driver's current account has left the server."""
    bot.driver_service.current_account = AsyncMock(return_value="9999")
    bot.guild.get_member = MagicMock(return_value=None)
    bot.guild.fetch_member = AsyncMock(
        side_effect=discord.NotFound(MagicMock(status=404), "gone")
    )


# case id → (command, how it is called, how the cog is made to refuse, a phrase of today's reply)
_CASES = {
    "reassign bad old_user_id": (
        "driver reassign",
        lambda cog, i: undecorate(DriverCog.reassign)(cog, i, _driver(), None, "not-a-number"),
        None,
        "`old_account` must be a mention, typed as `<@id>`, of any account of the driver's.",
    ),
    "reassign no old account": (
        "driver reassign",
        lambda cog, i: undecorate(DriverCog.reassign)(cog, i, _driver(), None, None),
        None,
        "You must supply either `old_user` or `old_account` (a typed mention).",
    ),
    "assign past account gone": (
        "driver assign",
        lambda cog, i: undecorate(DriverCog.assign)(cog, i, _driver(), "Pro", "Reserve"),
        _past_account_gone,
        "is a past account of a driver",
    ),
    "assign not placing": (
        "driver assign",
        lambda cog, i: undecorate(DriverCog.assign)(cog, i, _driver(), "Pro", "Reserve"),
        _races_ended,
        "`/driver assign` is available only while the season is in placements",
    ),
    "assign archived": (
        "driver assign",
        lambda cog, i: undecorate(DriverCog.assign)(cog, i, _driver(), "Pro", "Reserve"),
        _archived,
        "This season is archived",
    ),
    "assign unknown division": (
        "driver assign",
        lambda cog, i: undecorate(DriverCog.assign)(cog, i, _driver(), "Nowhere", "Reserve"),
        None,
        "Division **Nowhere** not found",
    ),
    "assign unknown team": (
        "driver assign",
        lambda cog, i: undecorate(DriverCog.assign)(cog, i, _driver(), "Pro", "X"),
        _no_team,
        "No team of this division has the shorthand `X`.",
    ),
    "assign no profile": (
        "driver assign",
        lambda cog, i: undecorate(DriverCog.assign)(cog, i, _driver(), "Pro", "Reserve"),
        _no_profile,
        "No driver profile found for **`Racer`**",
    ),
    "unassign not placing": (
        "driver unassign",
        lambda cog, i: undecorate(DriverCog.unassign)(cog, i, user=_driver(), division="Pro"),
        _not_placing,
        "`/driver unassign` is available only while the season is in placements",
    ),
    "unassign archived": (
        "driver unassign",
        lambda cog, i: undecorate(DriverCog.unassign)(cog, i, user=_driver(), division="Pro"),
        _archived,
        "This season is archived",
    ),
    "unassign unknown division": (
        "driver unassign",
        lambda cog, i: undecorate(DriverCog.unassign)(
            cog, i, user=_driver(), division="Nowhere"
        ),
        None,
        "Division **Nowhere** not found",
    ),
    "unassign no profile": (
        "driver unassign",
        lambda cog, i: undecorate(DriverCog.unassign)(cog, i, user=_driver(), division="Pro"),
        _no_profile,
        "No driver profile found for **`Racer`**",
    ),
    "move not ongoing": (
        "driver move",
        lambda cog, i: undecorate(DriverCog.move)(cog, i, _driver(), "Pro", "Reserve", None),
        _not_ongoing,
        "`/driver move` is available only while the season is ongoing",
    ),
    "move from unknown division": (
        "driver move",
        lambda cog, i: undecorate(DriverCog.move)(cog, i, _driver(), "Nowhere", "Reserve", None),
        None,
        "Division **Nowhere** not found",
    ),
    "move into unknown division": (
        "driver move",
        lambda cog, i: undecorate(DriverCog.move)(cog, i, _driver(), "Pro", "Reserve", "Nowhere"),
        None,
        "Division **Nowhere** not found",
    ),
    "move unknown team": (
        "driver move",
        lambda cog, i: undecorate(DriverCog.move)(cog, i, _driver(), "Pro", "X", None),
        _no_team,
        "No team of this division has the shorthand `X`.",
    ),
    "move no profile": (
        "driver move",
        lambda cog, i: undecorate(DriverCog.move)(cog, i, _driver(), "Pro", "Reserve", None),
        _no_profile,
        "No driver profile found for **`Racer`**",
    ),
    "release not ongoing": (
        "driver release",
        lambda cog, i: undecorate(DriverCog.release)(cog, i, user=_driver(), division="Pro"),
        _not_ongoing,
        "`/driver release` is available only while the season is ongoing",
    ),
    "release unknown division": (
        "driver release",
        lambda cog, i: undecorate(DriverCog.release)(cog, i, user=_driver(), division="Nowhere"),
        None,
        "Division **Nowhere** not found",
    ),
    "release no profile": (
        "driver release",
        lambda cog, i: undecorate(DriverCog.release)(cog, i, user=_driver(), division="Pro"),
        _no_profile,
        "No driver profile found for **`Racer`**",
    ),
    "reject not placing": (
        "driver reject",
        lambda cog, i: undecorate(DriverCog.reject)(cog, i, _driver()),
        _not_placing,
        "`/driver reject` is available only while the season is in placements",
    ),
    "reject not an unassigned driver": (
        "driver reject",
        lambda cog, i: undecorate(DriverCog.reject)(cog, i, _driver()),
        _placed,
        "**`Racer`** is not an Unassigned driver",
    ),
    "move past account gone": (
        "driver move",
        lambda cog, i: undecorate(DriverCog.move)(cog, i, _driver(), "Pro", "Reserve", None),
        _past_account_gone,
        "is a past account of a driver",
    ),
    "nationality past account gone": (
        "driver nationality",
        lambda cog, i: undecorate(DriverCog.nationality)(cog, i, _driver(), "British"),
        _past_account_gone,
        "is a past account of a driver",
    ),
    "sack not ongoing": (
        "driver sack",
        lambda cog, i: undecorate(DriverCog.sack)(cog, i, _driver()),
        _not_ongoing,
        "`/driver sack` is available only while the season is ongoing",
    ),
    "sack no profile": (
        "driver sack",
        lambda cog, i: undecorate(DriverCog.sack)(cog, i, _driver()),
        _no_profile,
        "No driver profile found for **`Racer`**",
    ),
}


#: The refusals that name the driver, Racer, who is given in code.
_NAMING_THE_DRIVER = (
    "assign no profile", "move no profile", "reject not an unassigned driver",
    "release no profile", "sack no profile", "unassign no profile",
)


@pytest.mark.parametrize("case", [
    *sorted(set(_CASES).difference(_NAMING_THE_DRIVER)),
    *(pytest.param(case) for case in _NAMING_THE_DRIVER),
])
async def test_a_refusal_of_the_driver_cog_is_recorded_in_the_log_channel(case):
    """A manager the driver cog's own checks turn away is answered as today, seen by them
    alone, and one standard line records the refusal (#482)."""
    command, run, setup, phrase = _CASES[case]
    cog = _cog()
    if setup is not None:
        setup(cog.bot)
    interaction = _interaction(cog, command)

    await run(cog, interaction)

    sent = (
        interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
    )
    assert len(sent) == 1 and sent[0].kwargs.get("ephemeral") is True
    reply = sent[0].args[0]
    assert phrase in reply
    lines = [call.args[0] for call in cog.bot.output_router.post_log.await_args_list]
    assert lines == [f"⛔ `/{command}` refused for `Alex` (<@{MANAGER_ID}>) — {_reason(reply)}"]


# ---------------------------------------------------------------------------
# The four commands that settle a driver who has left, on a real league (#1110)
# ---------------------------------------------------------------------------

#: A fake driver kept from test mode, and an account nobody has driven under.
_GHOST_ID = 9000000000000000001
_STRANGER_ID = 4040


@pytest.mark.parametrize("command", ["reject", "unassign", "release", "sack"])
@pytest.mark.parametrize(
    "picked, typed, words",
    [
        pytest.param(None, None, ("`user`", "`account`"), id="neither"),
        pytest.param(103, "<@103>", ("`user`", "`account`"), id="both"),
        pytest.param(None, "103", ("`account`", "`<@id>`"), id="a-bare-id"),
        pytest.param(
            None, f"<@{_STRANGER_ID}>", ("No driver found for", str(_STRANGER_ID)),
            id="nobody-s-account",
        ),
        pytest.param(
            None, f"<@{_GHOST_ID}>", ("No driver found for", str(_GHOST_ID)),
            id="a-kept-fake-driver",
        ),
    ],
)
async def test_a_command_that_settles_a_driver_refuses_what_names_none(
    tmp_path, command, picked, typed, words,
):
    """The season is in Placements and test mode is off; Conor (103) is a driver, and Ghost, a fake
    driver, is kept from an earlier test mode. The league admin Admin (77) runs `/driver reject`,
    `unassign`, `release` or `sack`, giving neither `user` nor `account`; both, Conor each time;
    Conor's bare ID in `account`; a mention of an account no driver has held; or a mention of
    Ghost. They are refused, seen by them alone: told of the two fields to give one of, told that
    `account` takes a mention typed as `<@id>`, or told that no driver was found for what they
    typed, a kept fake driver appearing in no command [COR-TST-014]. Nothing is asked of the queue,
    and the log channel takes the refusal as its one line."""
    from tests.core.test_driver_move import _ADMIN
    from tests.core.test_driver_test_cog import _asked_by_admin
    from tests.support.change_queue import change_rows
    from tests.support.season_league import season_league
    from tests.support.settings_league import log_lines, said

    league = await season_league(tmp_path)
    await league.write(
        "INSERT INTO driver_profiles (id, discord_user_id, current_state, is_test_driver, "
        "test_display_name) VALUES (90, ?, 'UNASSIGNED', 1, 'Ghost')", str(_GHOST_ID),
    )
    asked = _asked_by_admin(league, f"driver {command}")
    given = {}
    if picked is not None:
        given["user"] = league._member(picked)
    if typed is not None:
        given["account"] = typed
    if command in ("unassign", "release"):
        given["division"] = "Am"

    await undecorate(getattr(DriverCog, command))(DriverCog(league.bot), asked, **given)

    [reply] = said(asked)
    for each in words:
        assert each in reply
    [line] = await log_lines(league)
    assert line.startswith(f"⛔ `/driver {command}` refused for {_ADMIN} — ")
    assert await change_rows(league.db_path) == []


@pytest.mark.parametrize("fault", ["a-server-error", "a-dropped-connection", "a-timeout"])
async def test_a_move_is_not_refused_where_discord_cannot_say_whether_the_driver_has_left(
    tmp_path, fault
):
    """Only Discord's answer that it knows no such member says that a driver has left. The season is
    ongoing; Liam sits at Echo in Pro, and his current account is 9999, 101 being a past one.
    Discord fails (a server error, a dropped connection or a timeout) whenever it is asked for 9999.
    The league admin runs `/driver move` picking 101, into Golf in Am. The move is not refused as
    one of a driver who has left: it is asked of the queue for account 9999, Liam named as his
    signup names him."""
    import json

    import aiohttp

    from tests.core.test_driver_move import _ask_move, _ongoing
    from tests.support.change_queue import change_rows, http_error
    from tests.support.season_league import LIAM, profile_id
    from tests.support.settings_league import log_lines

    league = await _ongoing(tmp_path)
    await league.write(
        "UPDATE driver_profiles SET discord_user_id = '9999' WHERE id = ?", profile_id(LIAM)
    )
    league.fetch_fails[9999] = {
        "a-server-error": http_error(status=500),
        "a-dropped-connection": aiohttp.ServerDisconnectedError(),
        "a-timeout": TimeoutError(),
    }[fault]

    await _ask_move(league, LIAM)

    assert await log_lines(league) == []
    [change] = await change_rows(league.db_path)
    assert change["kind"] == "core.driver_move"
    payload = json.loads(change["payload"])
    assert (payload["discord_user_id"], payload["driver_name"]) == ("9999", "Liam")
